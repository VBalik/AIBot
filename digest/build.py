#!/usr/bin/env python3
"""
AI Digest — сборщик данных для страницы.

Читает RSS-ленты из digest/feeds.py и для каждого нового поста:
  1. оценивает интересность (1–10);
  2. для интересных пишет русский заголовок и абстракт на 3–5 предложений;
  3. делает полный литературный перевод и шифрует его паролем DIGEST_PASSWORD.

Движки: OpenAI (OPENAI_API_KEY), Gemini (GEMINI_API_KEY) или Claude (ANTHROPIC_API_KEY); при PROVIDER=auto
берётся первый, для которого есть ключ, в этом порядке.
Для сравнения первые COMPARE_LIMIT постов дополнительно переводят второй движок (если заданы оба ключа)
и/или более дешёвая модель того же движка (COMPARE_MODEL, для Claude по умолчанию Haiku) —
на странице появляется переключатель, чтобы сравнить качество.

Результат — каталог данных (в GitHub он живёт в ветке `data`):
  feed.json        список постов с абстрактами + параметры шифрования
  full/<id>.json   полный перевод: gzip(JSON) → AES-256-GCM, ключ = PBKDF2-SHA256(пароль)
  full/<id>--<вариант>.json  перевод для сравнения (вариант = движок или модель)
  state.json       какие посты уже видели и с какой оценкой

Запуск:
  python digest/build.py --data ./data
  python digest/build.py --data ./data --max-translations 0   # только оценки и абстракты
"""
from __future__ import annotations

import argparse
import base64
import calendar
import gzip
import hashlib
import html
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import anthropic
import feedparser
import trafilatura
import httpx
from bs4 import BeautifulSoup, Comment
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feeds import FEEDS  # noqa: E402,F401  (начальный набор; действующий список — в data/sources.json)
from sources import SourceBook  # noqa: E402
import feedback as fbmod  # noqa: E402
import review  # noqa: E402
import radar as radarmod  # noqa: E402
import social as socialmod  # noqa: E402
import brief as briefmod  # noqa: E402
import icons as iconsmod  # noqa: E402
import telegram  # noqa: E402

log = logging.getLogger("ai-digest")

DEFAULT_INTERESTS = """\
- тестирование и честная оценка новых моделей: что они реально умеют и где ломаются;
- бизнесы и продукты на основе ИИ, экономика и стратегия AI-компаний;
- практическое применение LLM и AI-агентов, программирование с ИИ;
- AI для науки: химия, материаловедение, катализ, энергетика;
- идеи о дальнейшем развитии ИИ от ведущих исследователей и мыслителей;
- безопасность и надёжность AI-систем.
Неинтересно: мелкие заметки, анонсы мероприятий и вакансий, пересказы чужих новостей без собственного анализа."""


# ---------------------------------------------------------------------------
# Настройки
# ---------------------------------------------------------------------------

def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


# Свежесть и частота обновления разделов (решение Валерия 19.12.2026).
# SECTION_HOURS — как часто сервер проверяет источники раздела (сборщик запускается примерно раз в два часа,
# раздел обрабатывается, если с его прошлой проверки прошло не меньше SECTION_HOURS − SECTION_SLACK_MIN).
# WINDOWS — что показывает страница (уходит в feed.json, страница берёт оттуда — правка не требует деплоя):
#   hours — предельный возраст записи; hot_hours — для очень цитируемых постов «Мнений» (hot в элементе);
#   latest — «Сводка»: только последняя; min_score — «Аналитика»: только самое резонансное.
# Новые посты старше предела своего раздела сервер не оценивает (не тратит модель).
SECTION_HOURS = {"social": 2, "brief": 4, "news": 4, "analysis": 12}
SECTION_SLACK_MIN = 30
WINDOWS = {
    "social": {"hours": 24, "hot_hours": 36},
    "brief": {"hours": 24, "latest": True},
    "news": {"hours": 47},
    # 30.12.2026: за 72 ч и с оценкой 8+ раздел больше недели стоял пустым (в праздники блоги пишут редко,
    # 8+ получал примерно один текст из четырёх) — Валерий попросил удлинить срок: неделя и оценка 7+
    "analysis": {"hours": 168, "min_score": 7},
}
KIND_MIN_SCORE = {"analysis": WINDOWS["analysis"]["min_score"]}
ANALYSIS_HINT = ("Раздел «Аналитика»: 8+ — только резонансные тексты влиятельных авторов, которые широко обсуждают, "
                 "цитируют и на которые ссылаются (новая сильная мысль, важное исследование, громкий прогноз). "
                 "7 — сильный текст влиятельного автора с собственной мыслью; рядовой пост или пересказ — не выше 6.")
# «Мнения»: очень цитируемый или резонансный пост (показывается до hot_hours)
HOT_X_REACTIONS = 5000      # реакций в «Top tweets» AINews
# выборка Grok: ветка grok, файл picks.json (только ссылки, ники и числа — ветка публичная, как и data)
GROK_PICKS_URL = "https://raw.githubusercontent.com/VBalik/AIBot/grok/picks.json"
HOT_X_CITES = 3             # или сводка AINews сослалась на пост столько раз
# «Мнения»: один человек не должен занимать раздел (21.12.2026 у Моллика было 18 постов из 45 за неделю).
# От автора — не чаще одного показанного поста за AUTHOR_GAP_HOURS, не больше AUTHOR_WEEK_MAX за 7 дней,
# и модель оценивает не больше AUTHOR_DAY_TRIES его постов за сутки.
AUTHOR_GAP_HOURS = 20
AUTHOR_WEEK_MAX = 3
AUTHOR_DAY_TRIES = 3
HOT_BSKY_REACTIONS = 300    # лайки + 2×репосты + 3×цитаты


def kind_of(feed: dict) -> str:
    return feed.get("kind", "analysis")


def max_age(kind: str) -> timedelta:
    w = WINDOWS.get(kind, {})
    return timedelta(hours=w.get("hot_hours", w.get("hours", 24 * 10)))


def due_sections(state: dict, now: datetime, force: bool = False) -> set[str]:
    """Разделы, которые пора обновить: с прошлой проверки прошло SECTION_HOURS (с запасом SECTION_SLACK_MIN)."""
    last = state.get("sections", {})
    out = set()
    for kind, hours in SECTION_HOURS.items():
        t = last.get(kind)
        if force or not t or now - _parse_iso(t) >= timedelta(hours=hours, minutes=-SECTION_SLACK_MIN):
            out.add(kind)
    return out


PROVIDERS = ("openai", "gemini", "claude")  # порядок выбора при PROVIDER=auto: сначала движки с кредитами подписок


@dataclass
class Config:
    anthropic_key: str = ""
    gemini_key: str = ""
    openai_key: str = ""
    password: str = ""
    provider: str = "auto"           # openai | gemini | claude | auto (= первый, у которого есть ключ)
    compare_provider: str = "auto"   # другой движок для сравнения: openai | gemini | claude | off | auto (= все остальные с ключами)
    compare_limit: int = 3           # сколько постов перевести каждым вариантом для сравнения
    compare_model: str = "auto"      # ещё один переводчик того же движка: имя модели | off | auto (Claude → Haiku)
    # Claude (по умолчанию экономно: перевод Sonnet ≈ $4/мес, отбор и абстракты Haiku)
    claude_model_score: str = "claude-haiku-5-5"
    claude_model_abstract: str = "claude-haiku-5-5"
    claude_model_translate: str = "claude-sonnet-5-5"
    # Gemini
    gemini_model_score: str = "gemini-3.1-flash-lite"
    gemini_model_abstract: str = "gemini-3.1-pro-preview"
    gemini_model_translate: str = "gemini-3.1-pro-preview"
    gemini_thinking: str = "LOW"     # MINIMAL | LOW | MEDIUM | HIGH; пусто — по умолчанию модели
    # OpenAI (оплачивается кредитами подписки ChatGPT Pro)
    openai_model_score: str = "gpt-6-luna"
    openai_model_abstract: str = "gpt-6.1-sol"
    # gpt-6.2-sol ($2/$10) в 5 раз дешевле gpt-6-astra ($10/$50); решение Валерия 21.11.2026
    openai_model_translate: str = "gpt-6.2-sol"
    openai_effort: str = "low"       # reasoning.effort: low | medium | high | xhigh | max; пусто — по умолчанию модели
    show_min_score: int = 6          # с этой оценки пост попадает на страницу (абстракт)
    translate_min_score: int = 6     # с этой оценки делается полный перевод
    max_translations_per_run: int = 4
    max_translate_chars: int = 70000  # длиннее (например, расшифровки подкастов) — только абстракт
    lookback_days: int = 10
    keep_items: int = 300
    chunk_chars: int = 9000
    kdf_iterations: int = 310000
    interests: str = DEFAULT_INTERESTS
    # Telegram-зеркало: в личный чат или закрытый канал — полные переводы, в публичный — только абстракты
    telegram_token: str = ""
    telegram_chat_id: str = ""
    telegram_max_posts: int = 2      # сколько статей отправлять за прогон (пока отлаживаем — немного)
    site_url: str = "https://aidigestbot.netlify.app"
    # оценки и чтение (закрытый репозиторий, куда пишет страница) и еженедельный пересмотр источников
    feedback_token: str = ""
    feedback_repo: str = "VBalik/AIBot-feedback"
    review_every_days: int = 7
    review_force: bool = False
    brief_force: bool = False        # BRIEF=force: переписать сводку сейчас, не дожидаясь её срока
    sections_force: bool = False     # SECTIONS=all: обновить все разделы сейчас, не дожидаясь их срока
    review_min_score: float = 7.5    # кандидат слабее этого не добавляется
    review_keep_score: float = 1.0   # источник с баллом интереса выше (и без перевеса 👎) не убирается
    review_grace_days: int = 21      # новый источник не убирается, пока не накопит три недели статистики
    review_max_candidates: int = 8   # сколько кандидатов в неделю оценивать моделью

    @classmethod
    def from_env(cls) -> "Config":
        e = lambda name, attr: _env(name, str(getattr(cls, attr)))
        return cls(
            anthropic_key=_env("ANTHROPIC_API_KEY", ""),
            gemini_key=_env("GEMINI_API_KEY", ""),
            openai_key=_env("OPENAI_API_KEY", ""),
            password=_env("DIGEST_PASSWORD", ""),
            provider=e("PROVIDER", "provider").lower(),
            compare_provider=e("COMPARE_PROVIDER", "compare_provider").lower(),
            compare_limit=int(e("COMPARE_LIMIT", "compare_limit")),
            compare_model=e("COMPARE_MODEL", "compare_model"),
            claude_model_score=e("CLAUDE_MODEL_SCORE", "claude_model_score"),
            claude_model_abstract=e("CLAUDE_MODEL_ABSTRACT", "claude_model_abstract"),
            claude_model_translate=e("CLAUDE_MODEL_TRANSLATE", "claude_model_translate"),
            gemini_model_score=e("GEMINI_MODEL_SCORE", "gemini_model_score"),
            gemini_model_abstract=e("GEMINI_MODEL_ABSTRACT", "gemini_model_abstract"),
            gemini_model_translate=e("GEMINI_MODEL_TRANSLATE", "gemini_model_translate"),
            gemini_thinking=e("GEMINI_THINKING_LEVEL", "gemini_thinking").upper(),
            openai_model_score=e("OPENAI_MODEL_SCORE", "openai_model_score"),
            openai_model_abstract=e("OPENAI_MODEL_ABSTRACT", "openai_model_abstract"),
            openai_model_translate=e("OPENAI_MODEL_TRANSLATE", "openai_model_translate"),
            openai_effort=e("OPENAI_REASONING_EFFORT", "openai_effort").lower(),
            show_min_score=int(e("SHOW_MIN_SCORE", "show_min_score")),
            translate_min_score=int(e("TRANSLATE_MIN_SCORE", "translate_min_score")),
            max_translations_per_run=int(e("MAX_TRANSLATIONS_PER_RUN", "max_translations_per_run")),
            max_translate_chars=int(e("MAX_TRANSLATE_CHARS", "max_translate_chars")),
            lookback_days=int(e("LOOKBACK_DAYS", "lookback_days")),
            keep_items=int(e("KEEP_ITEMS", "keep_items")),
            interests=_env("INTERESTS", DEFAULT_INTERESTS).replace("\\n", "\n"),
            telegram_token=_env("TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=_env("TELEGRAM_CHAT_ID", "").strip(),
            telegram_max_posts=int(e("TELEGRAM_MAX_POSTS_PER_RUN", "telegram_max_posts")),
            site_url=e("SITE_URL", "site_url"),
            feedback_token=_env("FEEDBACK_TOKEN", ""),
            feedback_repo=e("FEEDBACK_REPO", "feedback_repo"),
            review_every_days=int(e("REVIEW_EVERY_DAYS", "review_every_days")),
            review_force=_env("REVIEW", "").lower() in ("1", "true", "yes", "force"),
            brief_force=_env("BRIEF", "").lower() in ("1", "true", "yes", "force"),
            sections_force=_env("SECTIONS", "").lower() in ("1", "true", "yes", "all", "force"),
            review_min_score=float(e("REVIEW_MIN_SCORE", "review_min_score")),
            review_keep_score=float(e("REVIEW_KEEP_SCORE", "review_keep_score")),
            review_grace_days=int(e("REVIEW_GRACE_DAYS", "review_grace_days")),
            review_max_candidates=int(e("REVIEW_MAX_CANDIDATES", "review_max_candidates")),
        )

    def main_provider(self) -> str:
        if self.provider != "auto":
            return self.provider
        return next((p for p in PROVIDERS if self.has_key(p)), "claude")

    def compare_providers(self) -> list[str]:
        """Другие движки, которыми переводить для сравнения."""
        main = self.main_provider()
        want = self.compare_provider
        if want in ("", "off", "none", "no", "0") or self.compare_limit <= 0:
            return []
        candidates = PROVIDERS if want == "auto" else (want,)
        return [p for p in candidates if p != main and self.has_key(p)]

    def has_key(self, provider: str) -> bool:
        return bool({"openai": self.openai_key, "gemini": self.gemini_key, "claude": self.anthropic_key}.get(provider))

    def translate_model(self, provider: str) -> str:
        return {"openai": self.openai_model_translate, "gemini": self.gemini_model_translate}.get(
            provider, self.claude_model_translate)

    def variants(self) -> list[tuple[str, str, str]]:
        """Дополнительные переводы для сравнения: (вариант, движок, модель-переводчик)."""
        if self.compare_limit <= 0:
            return []
        main = self.main_provider()
        out = [(p, p, self.translate_model(p)) for p in self.compare_providers()]
        want = self.compare_model.strip()
        if want.lower() == "auto":
            want = "claude-haiku-5-5" if main == "claude" and "haiku" not in self.claude_model_translate else ""
        if want.lower() not in ("", "off", "none", "no", "0") and want != self.translate_model(main):
            out.append((want, main, want))
        return out

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Ленты и очистка HTML
# ---------------------------------------------------------------------------

@dataclass
class Post:
    id: str
    feed: dict
    title: str
    url: str
    published: datetime
    html: str
    paywalled: bool = False
    # текст, который скачивается только когда нужен (посты X: в state.json текстов нет — ветка публичная)
    loader: Callable[[], str] | None = None
    meta: dict = field(default_factory=dict)  # поля элемента feed.json от источника (вкладка «Мнения»: who, handle, net)
    issue: datetime | None = None  # выпуск подборки или день (лимит max_per_issue); по умолчанию — published

    @property
    def text(self) -> str:
        return BeautifulSoup(self.html, "html.parser").get_text("\n", strip=True)


HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "ul", "ol", "li", "pre", "blockquote", "table", "thead", "tbody",
                     "tr", "td", "th", "hr", "figure", "figcaption"}
INLINE = {"a", "b", "strong", "i", "em", "code", "br", "img", "sup", "sub", "s", "del", "u"}
DROP_TAGS = ["script", "style", "iframe", "svg", "button", "form", "input", "noscript",
             "video", "audio", "source", "object", "embed"]
DROP_CLASS_RE = re.compile(r"subscri|share|button|social|paywall|header-anchor|image-link-expand", re.I)
PAYWALL_RE = re.compile(r">\s*Read more\s*<|paid subscribers|Keep reading with a \d+-day free trial|"
                        r"This post is for paid subscribers|Upgrade to paid", re.I)


def sanitize_html(raw: str) -> BeautifulSoup:
    """Оставляет только смысловую разметку: абзацы, заголовки, списки, цитаты, код, ссылки, картинки."""
    soup = BeautifulSoup(raw or "", "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for t in soup.find_all(DROP_TAGS):
        t.decompose()
    for t in soup.find_all(True):
        if getattr(t, "decomposed", False):
            continue
        cls = " ".join(t.get("class") or [])
        if cls and DROP_CLASS_RE.search(cls):
            t.decompose()
    for a in soup.find_all("a"):  # ссылка-обёртка вокруг картинки -> просто картинка
        img = a.find("img")
        if img is not None:
            a.replace_with(img)
    for t in soup.find_all(True):
        if t.name not in BLOCKS | INLINE:
            t.unwrap()
            continue
        keep = {"a": ("href",), "img": ("src", "alt")}.get(t.name, ())
        t.attrs = {k: v for k, v in t.attrs.items() if k in keep}
        if t.name == "a" and not str(t.get("href", "")).startswith(("http://", "https://")):
            t.attrs.pop("href", None)
    for img in soup.find_all("img"):
        if not str(img.get("src", "")).startswith("https://"):
            img.decompose()
    for t in soup.find_all(["p", "li", "figcaption", *HEADINGS]):
        if not t.get_text(strip=True) and t.find("img") is None:
            t.decompose()
    return soup


def chunk_html(soup: BeautifulSoup, limit: int) -> list[str]:
    """Режет документ на фрагменты по границам верхнеуровневых блоков."""
    chunks, cur = [], ""
    for node in list(soup.contents):
        s = str(node).strip()
        if not s:
            continue
        if cur and len(cur) + len(s) > limit:
            chunks.append(cur)
            cur = ""
        cur += s + "\n"
    if cur.strip():
        chunks.append(cur)
    return chunks


def post_id(feed: dict, guid: str) -> str:
    return feed["id"] + "-" + hashlib.sha1(guid.encode("utf-8")).hexdigest()[:10]


def parse_feed(feed: dict, raw: bytes | str) -> list[Post]:
    parsed = feedparser.parse(raw)
    exclude = re.compile(feed["exclude"]) if feed.get("exclude") else None
    include = re.compile(feed["include"]) if feed.get("include") else None
    posts = []
    for e in parsed.entries:
        title = html.unescape(e.get("title", "")).strip()
        if exclude and exclude.search(title):
            continue
        if include and not include.search(title):
            continue
        url = e.get("link", "")
        guid = e.get("id") or url
        if not guid:
            continue
        tm = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime.fromtimestamp(calendar.timegm(tm), timezone.utc) if tm else _now()
        body = ""
        if e.get("content"):
            body = max((c.get("value", "") for c in e.content), key=len)
        if len(body) < len(e.get("summary", "")):
            body = e.get("summary", "")
        posts.append(Post(id=post_id(feed, guid), feed=feed, title=title, url=url, published=published,
                          html=body,
                          paywalled=feed.get("paywall", True) and bool(PAYWALL_RE.search(body[-3000:]))))
    return posts


def fetch_feed(feed: dict) -> list[Post]:
    r = httpx.get(feed["url"], timeout=60, follow_redirects=True,
                  headers={"User-Agent": "Mozilla/5.0 (ai-digest; personal RSS reader)"})
    r.raise_for_status()
    return parse_feed(feed, r.content)


def fetch_article(url: str) -> str | None:
    """Полный текст со страницы статьи (для лент, где только начало): основной текст по разметке trafilatura."""
    r = httpx.get(url, timeout=40, follow_redirects=True,
                  headers={"User-Agent": "Mozilla/5.0 (ai-digest; personal RSS reader)"})
    if r.status_code != 200:
        return None
    out = trafilatura.extract(r.text, url=url, output_format="html", include_images=True, include_links=True,
                              include_formatting=True, include_tables=True, favor_recall=True)
    if not out:
        return None
    soup = BeautifulSoup(out, "html.parser")
    body = soup.body or soup
    for h1 in body.find_all("h1")[:1]:  # заголовок статьи уже есть в шапке
        h1.decompose()
    return body.decode_contents()


def complete_post(post: Post, article=fetch_article) -> Post:
    """Для лент с выдержками (fetch_article) подставляет полный текст со страницы, если он заметно длиннее.
    У постов с loader (X) текст скачивается здесь — только когда он нужен."""
    if post.loader is not None and not post.html:
        try:
            post.html = post.loader() or ""
        except Exception as exc:  # noqa: BLE001
            log.warning("Текст %s не получен: %s", post.url, exc)
        return post
    if not post.feed.get("fetch_article"):
        return post
    short = len(post.text)
    if short >= 2500:
        return post
    try:
        full = article(post.url)
    except Exception as exc:  # noqa: BLE001
        log.warning("Статья %s не скачалась: %s", post.url, exc)
        return post
    if full and len(BeautifulSoup(full, "html.parser").get_text()) > max(post.feed.get("article_min", 1500), 1.5 * short):
        post.html = full
    return post


# ---------------------------------------------------------------------------
# Claude
# ---------------------------------------------------------------------------

SCORE_TOOL = {
    "name": "rate_post",
    "description": "Оценить, насколько пост интересен читателю.",
    "input_schema": {
        "type": "object",
        "properties": {
            "score": {"type": "integer", "minimum": 1, "maximum": 10,
                      "description": "1 = неинтересно, 10 = обязательно к прочтению"},
            "reason": {"type": "string", "description": "Одно короткое предложение по-русски: почему такая оценка"},
        },
        "required": ["score", "reason"],
    },
}

ABSTRACT_TOOL = {
    "name": "save_abstract",
    "description": "Сохранить русский заголовок и абстракт поста.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title_ru": {"type": "string",
                         "description": "Литературный перевод заголовка на русский, до 110 знаков"},
            "abstract_ru": {"type": "string",
                            "description": "Абстракт по-русски: 3–5 предложений, 350–750 знаков, простым текстом"},
        },
        "required": ["title_ru", "abstract_ru"],
    },
}

# Вкладка «Мнения» (digest/social.py): посты в X и Bluesky короткие — пересказ на одно-два предложения
SOCIAL_ABSTRACT_TOOL = {
    "name": "save_abstract",
    "description": "Сохранить русский заголовок и пересказ поста из соцсети.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title_ru": {"type": "string",
                         "description": "Заголовок по-русски до 90 знаков: «Имя Фамилия: суть мысли»; "
                                        "для аккаунта компании — её название латиницей"},
            "abstract_ru": {"type": "string",
                            "description": "Пересказ мысли поста своими словами: 1–2 предложения, до 300 знаков, простым текстом"},
        },
        "required": ["title_ru", "abstract_ru"],
    },
}
SOCIAL_ABSTRACT_HINT = """Перед тобой не статья, а пост в соцсети (X или Bluesky). Перескажи его мысль своими словами в одном-двух предложениях, без цитат; если пост — реплика к новости, коротко назови и саму новость. Заголовок — «Имя Фамилия: суть мысли» (имя в русской транскрипции)."""

ABSTRACT_SYSTEM = """Ты — редактор русскоязычного дайджеста лучших англоязычных текстов об искусственном интеллекте.
Напиши абстракт поста на 3–5 предложений своими словами:
- о чём текст и какой главный тезис или результат у автора;
- ключевые факты, цифры, названия моделей и компаний, если они важны;
- чем это ценно для читателя — что из этого следует.
Если это интервью или подкаст — назови собеседника и 2–3 его главные мысли.
Если перед тобой только начало платного поста — опиши то, что видно, и не домысливай остальное.
Пиши живым литературным русским языком, без канцелярита, без вводных «В этом посте автор…» и без цитат.
Названия моделей, компаний и продуктов — в оригинале латиницей; имена людей — в русской транскрипции."""

TRANSLATOR_SYSTEM = """Ты — профессиональный литературный переводчик научно-популярных и технических текстов \
об искусственном интеллекте с английского на русский. Твои переводы читаются так, будто текст изначально \
написан по-русски хорошим автором.

Точность
- Переводи всё полностью: ничего не пропускай, не сокращай, не пересказывай и не добавляй от себя.
- Сохраняй смысл, оттенки, иронию и интонацию автора. Авторское «I» — от первого лица.
- Цитаты из других источников внутри текста тоже переводи.

Русский язык
- Перестраивай фразы под русский синтаксис; избегай калек («сделать смысл», «в конце дня»), \
лишних местоимений, цепочек существительных и пассива там, где по-русски естественнее актив.
- Идиомы передавай русскими эквивалентами по смыслу, а не дословно.
- Кавычки «ёлочки» (внутренние „лапки“), длинное тире —, типографика по нормам русского языка.
- Числа: в обычном тексте — десятичная запятая и пробел между разрядами (1,5; 10 000); в коде и URL — без изменений.

Терминология
- Устоявшиеся русские термины используй, где они есть: языковая модель, обучение с подкреплением, \
веса модели, вывод (inference), контекстное окно, рассуждение.
- Где русского термина нет или он не прижился, оставляй английский: prompt injection, fine-tuning, \
embeddings, RAG; benchmark — «бенчмарк». Будь последователен во всём тексте.
- Названия компаний, моделей, продуктов, библиотек, статей и сайтов — в оригинале латиницей \
(Claude, OpenAI, GPT, Hugging Face). Имена людей — в устоявшейся русской транскрипции \
(Саймон Уиллисон, Итан Моллик, Джек Кларк).

Разметка
- Вход — HTML-фрагмент. Сохраняй все теги и атрибуты в точности на своих местах, переводи только текст \
(включая alt у картинок и подписи).
- Содержимое <code> и <pre>, URL и атрибуты href/src не переводи и не меняй.
- Верни только переведённый HTML — без пояснений, комментариев и обёрток ```."""


class TruncatedOutput(Exception):
    """Ответ модели упёрся в лимит длины — фрагмент нужно разделить."""


class ClaudeLLM:
    name, label = "claude", "Claude"

    def __init__(self, cfg: Config, client: anthropic.Anthropic | None = None):
        self.models = {"score": cfg.claude_model_score, "abstract": cfg.claude_model_abstract,
                       "translate": cfg.claude_model_translate}
        self.client = client or anthropic.Anthropic(api_key=cfg.anthropic_key or None)

    def structured(self, step: str, system: str, tool: dict, user: str, max_tokens: int) -> dict:
        resp = self.client.messages.create(
            model=self.models[step], max_tokens=max_tokens, system=system,
            tools=[tool], tool_choice={"type": "tool", "name": tool["name"]},
            messages=[{"role": "user", "content": user}],
        )
        for block in resp.content:
            if block.type == "tool_use":
                return block.input
        raise RuntimeError(f"Claude не вернул результат ({resp.stop_reason})")

    def text(self, step: str, system: str, user: str) -> str:
        with self.client.messages.stream(
            model=self.models[step], max_tokens=16000, system=system,
            messages=[{"role": "user", "content": user}],
        ) as stream:
            msg = stream.get_final_message()
        if msg.stop_reason == "max_tokens":
            raise TruncatedOutput()
        return "".join(b.text for b in msg.content if b.type == "text")


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def to_gemini_schema(schema: dict) -> dict:
    """JSON Schema из описания инструмента → подмножество OpenAPI, которое понимает responseSchema Gemini."""
    out: dict = {}
    if "type" in schema:
        out["type"] = str(schema["type"]).upper()
    if "description" in schema:
        out["description"] = schema["description"]
    if "properties" in schema:
        out["properties"] = {k: to_gemini_schema(v) for k, v in schema["properties"].items()}
    if "required" in schema:
        out["required"] = list(schema["required"])
    if "items" in schema:
        out["items"] = to_gemini_schema(schema["items"])
    return out


class GeminiLLM:
    """Gemini API через REST (без SDK): ключ в заголовке x-goog-api-key."""
    name, label = "gemini", "Gemini"
    RETRY_STATUSES = (429, 500, 502, 503, 504)

    def __init__(self, cfg: Config, http: httpx.Client | None = None):
        self.key = cfg.gemini_key
        self.thinking = cfg.gemini_thinking.strip().upper()
        self.models = {"score": cfg.gemini_model_score, "abstract": cfg.gemini_model_abstract,
                       "translate": cfg.gemini_model_translate}
        self.http = http or httpx.Client(timeout=httpx.Timeout(900, connect=30))

    def _generate(self, step: str, system: str, user: str, max_tokens: int, schema: dict | None = None):
        gen: dict = {"maxOutputTokens": max_tokens}
        if self.thinking:
            gen["thinkingConfig"] = {"thinkingLevel": self.thinking}
        if schema:
            gen["responseMimeType"] = "application/json"
            gen["responseSchema"] = schema
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": gen,
        }
        url = GEMINI_URL.format(model=self.models[step])
        for attempt in range(5):
            r = self.http.post(url, json=body, headers={"x-goog-api-key": self.key})
            if r.status_code == 429 and "limit: 0" in r.text:
                # не перегрузка, а модель недоступна на бесплатном уровне — повторять бессмысленно
                raise RuntimeError(f"Модель {self.models[step]} недоступна на бесплатном уровне Gemini API. "
                                   "Включите оплату проекта в AI Studio (Set up billing) или выберите бесплатную "
                                   "модель Flash в переменных GEMINI_MODEL_*.")
            if r.status_code in self.RETRY_STATUSES and attempt < 4:
                wait = min(120, 10 * 2 ** attempt)
                log.warning("Gemini %s, повтор через %d с", r.status_code, wait)
                time.sleep(wait)
                continue
            break
        if r.status_code != 200:
            try:
                detail = r.json().get("error", {}).get("message", "")
            except Exception:
                detail = r.text[:300]
            raise RuntimeError(f"Gemini {r.status_code} ({self.models[step]}): {detail}")
        data = r.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini не вернул ответ: {data.get('promptFeedback')}")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return text, cand.get("finishReason", "")

    def structured(self, step: str, system: str, tool: dict, user: str, max_tokens: int) -> dict:
        # в лимит Gemini входят и «размышления», поэтому даём запас
        text, reason = self._generate(step, system, user, max_tokens + 8192, to_gemini_schema(tool["input_schema"]))
        if reason == "MAX_TOKENS":
            raise RuntimeError("Gemini: ответ обрезан по длине")
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
        return json.loads(text)

    def text(self, step: str, system: str, user: str) -> str:
        text, reason = self._generate(step, system, user, 32768)
        if reason == "MAX_TOKENS":
            raise TruncatedOutput()
        return text


OPENAI_URL = "https://api.openai.com/v1/responses"


def to_openai_schema(schema: dict) -> dict:
    """JSON Schema для строгого structured output OpenAI: без min/max, все поля обязательны, без лишних полей."""
    out: dict = {}
    if "type" in schema:
        out["type"] = schema["type"]
    if "description" in schema:
        out["description"] = schema["description"]
    if "properties" in schema:
        out["properties"] = {k: to_openai_schema(v) for k, v in schema["properties"].items()}
        out["required"] = list(schema["properties"])
        out["additionalProperties"] = False
    if "items" in schema:
        out["items"] = to_openai_schema(schema["items"])
    return out


class OpenAILLM:
    """OpenAI Responses API через REST (без SDK)."""
    name, label = "openai", "OpenAI"
    RETRY_STATUSES = (429, 500, 502, 503, 504)

    def __init__(self, cfg: Config, http: httpx.Client | None = None):
        self.key = cfg.openai_key
        self.effort = cfg.openai_effort.strip().lower()
        self.models = {"score": cfg.openai_model_score, "abstract": cfg.openai_model_abstract,
                       "translate": cfg.openai_model_translate}
        self.http = http or httpx.Client(timeout=httpx.Timeout(900, connect=30))

    def _respond(self, step: str, system: str, user: str, max_tokens: int, schema: dict | None = None,
                 schema_name: str = "result"):
        body: dict = {"model": self.models[step], "instructions": system, "input": user,
                      "max_output_tokens": max_tokens, "store": False}
        if self.effort:
            body["reasoning"] = {"effort": self.effort}
        if schema:
            body["text"] = {"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": True}}
        for attempt in range(5):
            r = self.http.post(OPENAI_URL, json=body, headers={"Authorization": f"Bearer {self.key}"})
            if r.status_code == 400 and "reasoning" in body and "reasoning" in r.text.lower():
                log.warning("OpenAI: модель %s не принимает reasoning.effort=%s, повторяю без него",
                            self.models[step], self.effort)
                body.pop("reasoning")
                continue
            if r.status_code == 429 and "insufficient_quota" in r.text:
                raise RuntimeError("OpenAI: закончились кредиты API. Проверьте баланс на platform.openai.com "
                                   "(Settings → Billing) или активацию кредитов ChatGPT Pro.")
            if r.status_code in self.RETRY_STATUSES and attempt < 4:
                wait = min(120, 10 * 2 ** attempt)
                log.warning("OpenAI %s, повтор через %d с", r.status_code, wait)
                time.sleep(wait)
                continue
            break
        if r.status_code != 200:
            try:
                detail = r.json().get("error", {}).get("message", "")
            except Exception:
                detail = r.text[:300]
            raise RuntimeError(f"OpenAI {r.status_code} ({self.models[step]}): {detail}")
        data = r.json()
        texts = []
        for item in data.get("output") or []:
            if item.get("type") != "message":
                continue  # reasoning и прочие служебные элементы
            for c in item.get("content") or []:
                if c.get("type") == "refusal":
                    raise RuntimeError(f"OpenAI отказался отвечать: {c.get('refusal', '')[:200]}")
                if c.get("type") == "output_text":
                    texts.append(c.get("text", ""))
        cut = data.get("status") == "incomplete" and \
            (data.get("incomplete_details") or {}).get("reason") == "max_output_tokens"
        return "".join(texts), cut

    def structured(self, step: str, system: str, tool: dict, user: str, max_tokens: int) -> dict:
        # в лимит входят и токены размышлений, поэтому даём запас
        text, cut = self._respond(step, system, user, max_tokens + 8192,
                                  to_openai_schema(tool["input_schema"]), tool["name"])
        if cut:
            raise RuntimeError("OpenAI: ответ обрезан по длине")
        return json.loads(text)

    def text(self, step: str, system: str, user: str) -> str:
        text, cut = self._respond(step, system, user, 32768)
        if cut:
            raise TruncatedOutput()
        return text


def make_llm(provider: str, cfg: Config, translate_model: str | None = None):
    if provider == "openai":
        if not cfg.openai_key:
            raise SystemExit("Не задан OPENAI_API_KEY")
        llm = OpenAILLM(cfg)
    elif provider == "gemini":
        if not cfg.gemini_key:
            raise SystemExit("Не задан GEMINI_API_KEY")
        llm = GeminiLLM(cfg)
    elif provider == "claude":
        if not cfg.anthropic_key:
            raise SystemExit("Не задан ANTHROPIC_API_KEY")
        llm = ClaudeLLM(cfg)
    else:
        raise SystemExit(f"Неизвестный PROVIDER: {provider} (нужно openai, gemini или claude)")
    if translate_model:
        llm.models["translate"] = translate_model
    return llm


class Writer:
    """Шаги дайджеста поверх любой модели: оценка, абстракт, полный перевод."""

    def __init__(self, cfg: Config, llm, variant: str | None = None):
        self.cfg = cfg
        self.llm = llm
        self.variant = variant or llm.name  # имя варианта перевода (для файла full/<id>--<variant>.json)

    def score(self, post: Post) -> tuple[int, str]:
        system = ("Ты отбираешь посты для персонального дайджеста лучших текстов об ИИ. Интересы читателя:\n"
                  f"{self.cfg.interests}\n\nОценивай строго: 7+ ставь только тому, что действительно стоит прочитать; "
                  "оригинальный анализ и собственные эксперименты автора ценнее пересказа новостей.")
        if post.feed.get("score_hint"):
            system += "\n\n" + post.feed["score_hint"]
        if kind_of(post.feed) == "analysis":
            system += "\n\n" + ANALYSIS_HINT
        user = (f"Источник: {post.feed['name']} ({post.feed['author']})\nЗаголовок: {post.title}\n"
                f"{'(Это только начало платного поста.)' if post.paywalled else ''}\n\n"
                f"Текст (начало):\n{post.text[:12000]}")
        out = self.llm.structured("score", system, SCORE_TOOL, user, 300)
        return max(1, min(10, int(out["score"]))), str(out.get("reason", "")).strip()

    def abstract(self, post: Post) -> dict:
        user = (f"Источник: {post.feed['name']} ({post.feed['author']})\nЗаголовок: {post.title}\n"
                f"{'(Это только бесплатное начало платного поста.)' if post.paywalled else ''}\n\n"
                f"Текст:\n{post.text[:100000]}")
        if post.feed.get("kind") == "social":  # пост в соцсети: короткий пересказ своими словами
            if post.meta.get("cut"):
                user += ("\n\n(Пост длинный, X отдал только его начало. Перескажи то, что есть, как законченную мысль; "
                         "не упоминай фрагмент, обрыв или то, чего в тексте нет.)")
            out = self.llm.structured("abstract", ABSTRACT_SYSTEM + "\n\n" + SOCIAL_ABSTRACT_HINT,
                                      SOCIAL_ABSTRACT_TOOL, user, 800)
        else:
            out = self.llm.structured("abstract", ABSTRACT_SYSTEM, ABSTRACT_TOOL, user, 1200)
        return {"title_ru": out["title_ru"].strip(), "abstract_ru": out["abstract_ru"].strip()}

    # --- полный перевод -------------------------------------------------
    def _translate_chunk(self, chunk: str, context: str, post: Post, label: str) -> str:
        user = f"Источник: {post.feed['name']} — «{post.title}». {label}.\n"
        if context:
            user += ("\nКонец перевода предыдущего фрагмента — только для единообразия терминов и стиля, "
                     f"не переводи и не повторяй его:\n<context>\n{context}\n</context>\n")
        user += f"\nПереведи HTML-фрагмент:\n<source>\n{chunk}\n</source>"
        text = self.llm.text("translate", TRANSLATOR_SYSTEM, user).strip()
        text = re.sub(r"^```(?:html)?\s*|\s*```$", "", text)
        text = re.sub(r"^\s*<(?:source|translation)>\s*|\s*</(?:source|translation)>\s*$", "", text)
        return text

    def _translate_safe(self, chunk: str, context: str, post: Post, label: str) -> str:
        try:
            return self._translate_chunk(chunk, context, post, label)
        except TruncatedOutput:
            nodes = [str(n) for n in BeautifulSoup(chunk, "html.parser").contents if str(n).strip()]
            if len(nodes) < 2:
                raise RuntimeError("Слишком длинный неделимый фрагмент для перевода")
            mid = len(nodes) // 2
            first = self._translate_safe("\n".join(nodes[:mid]), context, post, label + " (часть 1)")
            ctx = BeautifulSoup(first, "html.parser").get_text(" ", strip=True)[-1500:]
            return first + "\n" + self._translate_safe("\n".join(nodes[mid:]), ctx, post, label + " (часть 2)")

    def translate(self, post: Post) -> str:
        """Полный перевод поста. Возвращает очищенный HTML."""
        chunks = chunk_html(sanitize_html(post.html), self.cfg.chunk_chars)
        if not chunks:
            raise RuntimeError("Пустой текст поста")
        parts, context = [], ""
        for i, ch in enumerate(chunks):
            tr = self._translate_safe(ch, context, post, f"Фрагмент {i + 1} из {len(chunks)}")
            parts.append(tr)
            context = BeautifulSoup(tr, "html.parser").get_text(" ", strip=True)[-1500:]
            log.info("    %s: фрагмент %d/%d готов", self.llm.models["translate"], i + 1, len(chunks))
        return str(sanitize_html("\n".join(parts))).strip()


# ---------------------------------------------------------------------------
# Шифрование полных переводов
# ---------------------------------------------------------------------------

CHECK_PLAINTEXT = "ai-digest-ok"


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


class Vault:
    """AES-256-GCM, ключ из пароля через PBKDF2-SHA256. Совместимо с WebCrypto в браузере."""

    def __init__(self, password: str, crypto_meta: dict | None, iterations: int):
        if not password:
            raise SystemExit("Не задан DIGEST_PASSWORD")
        if crypto_meta:
            self.meta = crypto_meta
        else:
            self.meta = {"kdf": "PBKDF2-SHA256", "iterations": iterations, "salt": _b64(os.urandom(16)),
                         "cipher": "AES-256-GCM", "compression": "gzip"}
        salt = base64.b64decode(self.meta["salt"])
        self.key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                              iterations=int(self.meta["iterations"])).derive(password.encode("utf-8"))
        if "check" in self.meta:
            try:
                assert self._decrypt_raw(self.meta["check"]) == CHECK_PLAINTEXT.encode()
            except Exception:
                raise SystemExit("DIGEST_PASSWORD не совпадает с паролем, которым зашифрованы прежние переводы. "
                                 "Верните старый пароль или удалите ветку data, чтобы начать заново.")
        else:
            self.meta["check"] = self._encrypt_raw(CHECK_PLAINTEXT.encode())

    def _encrypt_raw(self, data: bytes) -> dict:
        iv = os.urandom(12)
        return {"iv": _b64(iv), "ct": _b64(AESGCM(self.key).encrypt(iv, data, None))}

    def _decrypt_raw(self, blob: dict) -> bytes:
        return AESGCM(self.key).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]), None)

    def encrypt_json(self, obj) -> dict:
        return self._encrypt_raw(gzip.compress(json.dumps(obj, ensure_ascii=False).encode("utf-8"), mtime=0))

    def decrypt_json(self, blob: dict):
        return json.loads(gzip.decompress(self._decrypt_raw(blob)))


# ---------------------------------------------------------------------------
# Каталог данных
# ---------------------------------------------------------------------------

def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def _write_json(path: Path, obj, compact: bool = False) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None,
                      indent=None if compact else 1)
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class DataDir:
    def __init__(self, root: Path):
        self.root = root
        (root / "full").mkdir(parents=True, exist_ok=True)
        self.state = _load_json(root / "state.json", {"version": 1, "posts": {}})
        feed = _load_json(root / "feed.json", {})
        self.crypto = feed.get("crypto")
        self.items: dict[str, dict] = {it["id"]: it for it in feed.get("items", [])}
        self.sources = SourceBook(root / "sources.json")

    def compare_done(self) -> dict:
        done = self.state.get("compare_done")
        if not isinstance(done, dict):
            done = self.state["compare_done"] = {}
        return done

    def seen(self, pid: str) -> bool:
        return pid in self.state["posts"]

    def mark(self, post: Post, status: str, score=None, reason=None) -> None:
        self.state["posts"][post.id] = {"status": status, "score": score, "reason": reason, "source": post.feed["id"],
                                        "title": post.title, "published": _iso(post.published)}
        if post.issue is not None and post.issue != post.published:
            self.state["posts"][post.id]["issue"] = _iso(post.issue)
        if post.meta.get("handle"):  # «Мнения»: автор — для лимита постов одного человека (author_busy)
            self.state["posts"][post.id]["handle"] = post.meta["handle"].lower()

    def full_path(self, pid: str, engine: str | None = None) -> Path:
        return self.root / "full" / (f"{pid}--{engine}.json" if engine else f"{pid}.json")

    def trim(self, keep: int, state_days: int = 120) -> None:
        ordered = sorted(self.items.values(), key=lambda it: it["published"], reverse=True)
        for it in ordered[keep:]:
            self.full_path(it["id"]).unlink(missing_ok=True)
            for alt in it.get("alt", []):
                self.full_path(it["id"], alt["id"] if isinstance(alt, dict) else alt).unlink(missing_ok=True)
            del self.items[it["id"]]
        cutoff = _iso(_now() - timedelta(days=state_days))
        self.state["posts"] = {k: v for k, v in self.state["posts"].items()
                               if v.get("published", "") >= cutoff or k in self.items}

    def save(self) -> None:
        items = sorted(self.items.values(), key=lambda it: it["published"], reverse=True)
        feed = {
            "version": 1,
            "updated_at": max((it["added"] for it in items), default=None),
            "built_at": _iso(_now()),  # когда сервер последний раз проверял источники
            "sources": self.sources.public({it["source"] for it in items}),
            # последние замены источников — приложение показывает их на экране источников
            "source_history": self.sources.data["history"][-12:],
            "last_review": self.sources.data.get("last_review"),
            "source_candidates": [{**c, **({"icon": p} if (p := iconsmod.public_path(self.sources, c["id"])) else {})}
                                  for c in self.sources.data.get("candidates", [])[:10]],
            "crypto": self.crypto,
            "windows": WINDOWS,  # что показывает страница в каждом разделе (свежесть, порог «Аналитики»)
            "sections_at": self.state.get("sections", {}),  # когда сервер последний раз обновлял каждый раздел
            "items": items,
        }
        _write_json(self.root / "feed.json", feed)
        _write_json(self.root / "state.json", self.state)
        self.sources.save()


# ---------------------------------------------------------------------------
# Основной проход
# ---------------------------------------------------------------------------

def feed_min_score(feed: dict, post: Post) -> int:
    """Порог оценки ленты; у постов из выборки Grok свой (grok_min_score): Grok уже отобрал авторитетов."""
    if post.meta.get("found") == "grok" and "grok_min_score" in feed:
        return feed["grok_min_score"]
    return feed.get("min_score", 0)


def with_bonus(score: int, adj: int) -> int:
    """Оценка модели с поправкой по 👍/👎 (feedback.vote_bonus); непрошедший оценку пост (0) не поднимается."""
    return max(1, min(10, score + adj)) if score else 0


def full_status_for(cfg: Config, post: Post, score: int) -> str:
    if score < max(cfg.translate_min_score, feed_min_score(post.feed, post)):
        return "below"
    if post.paywalled:
        return "paywalled"
    if len(post.text) > post.feed.get("max_chars", cfg.max_translate_chars):
        return "too_long"
    return "pending"


def radar_posts(feed: dict, rd: "radarmod.Radar", since: datetime) -> list[Post]:
    """Первоисточники из подборки (TLDR AI) как посты: текста пока нет, он берётся со страницы статьи."""
    posts = []
    # новости устаревают быстро: из подборки берутся только последние дни, а выпуски хранятся 8 недель для пересмотра
    if feed.get("lookback_days"):
        since = max(since, _now() - timedelta(days=feed["lookback_days"]))
    for date, x in rd.primary_links(feed, since, cache_since=_now() - timedelta(days=56)):
        site = radarmod.site_label(x["u"])
        # для модели и страницы источник — сам сайт статьи, а подборка — только «где нашли»
        view = {**feed, "name": site, "author": f"найдено в подборке {feed['name']}"}
        posts.append(Post(id=post_id(feed, radarmod.norm_url(x["u"])), feed=view, title=x["t"], url=x["u"],
                          published=date, html=""))
    return posts


def social_posts(feed: dict, soc: "socialmod.Social", since: datetime, grok: dict | None = None,
                 grok_texts: dict | None = None) -> list[Post]:
    """Вкладка «Мнения»: посты X (кандидаты — из сводки AINews и выборки Grok) и Bluesky (открытый API),
    см. digest/social.py."""
    if feed.get("lookback_days"):
        since = max(since, _now() - timedelta(days=feed["lookback_days"]))
    posts = []
    if feed["radar"] == "x-ainews":
        soc.refresh_x(feed, since)
        for date, tw in soc.x_candidates(feed, since) + soc.grok_candidates(feed, grok, since):
            when = socialmod.x_time(tw["u"]) or date  # время самого поста (из его номера), а не выпуска сводки
            numbers = ", ".join(x for x in (f"реакций {tw['e']}" if tw.get("e") else "",
                                            "отобран Grok по обсуждаемости в X" if tw.get("grok") else
                                            f"ссылок на него в сводке AINews: {tw['n']}") if x)
            post = Post(id=post_id(feed, tw["u"]), feed={**feed, "name": f"X, @{tw['h']}", "author": numbers},
                        title=f"Пост @{tw['h']} в X" + (f": {tw['t']}" if tw.get("t") else ""), url=tw["u"],
                        published=when, issue=date, html="",
                        meta={"handle": "@" + tw["h"], "net": "x", "eng": tw.get("e", 0),
                              "hot": tw.get("e", 0) >= HOT_X_REACTIONS or tw.get("n", 0) >= HOT_X_CITES,
                              **({"found": "grok"} if tw.get("grok") else {})})
            post.loader = _x_loader(soc, post, grok_texts)
            posts.append(post)
    elif feed["radar"] == "bluesky":
        for c in soc.bsky_candidates(feed, since):
            # лимит max_per_issue считается по дню (как по выпуску подборки), показывается точное время поста
            day = c["d"].replace(hour=0, minute=0, second=0, microsecond=0)
            posts.append(Post(id=post_id(feed, c["u"]), feed={**feed, "name": f"Bluesky, {c['who']} (@{c['h']})",
                                                               "author": f"реакций {c['e']}"},
                              title=f"Пост {c['who']} в Bluesky", url=c["u"], published=c["d"], issue=day,
                              html=c["html"], meta={"who": c["who"], "handle": "@" + c["h"], "net": "bluesky",
                                                    "eng": c["e"], "hot": c["e"] >= HOT_BSKY_REACTIONS}))
    return posts


def author_history(data: "DataDir") -> dict[str, list[tuple[datetime, bool]]]:
    """«Мнения»: посты каждого автора, которые уже оценивались, — {ник: [(время поста, показан ли)]}."""
    hist: dict[str, dict[str, tuple[datetime, bool]]] = {}
    for pid, p in data.state["posts"].items():
        if p.get("handle") and p.get("status") in ("shown", "skipped"):
            hist.setdefault(p["handle"], {})[pid] = (_parse_iso(p["published"]), p["status"] == "shown")
    for it in data.items.values():  # посты, показанные до 21.12.2026, когда ник в state ещё не писался
        if it.get("handle") and it.get("net"):
            hist.setdefault(it["handle"].lower(), {}).setdefault(it["id"], (_parse_iso(it["published"]), True))
    return {h: list(v.values()) for h, v in hist.items()}


def author_busy(hist: dict, handle: str, when: datetime, now: datetime) -> str | None:
    """Почему пост автора сейчас не берём (или None): уже был его пост недавно, за неделю их хватает,
    или сегодня модель уже смотрела несколько его постов."""
    past = hist.get(handle.lower(), [])
    shown = [t for t, ok in past if ok]
    if any(abs(when - t) < timedelta(hours=AUTHOR_GAP_HOURS) for t in shown):
        return "gap"
    if sum(1 for t in shown if t >= now - timedelta(days=7)) >= AUTHOR_WEEK_MAX:
        return "week"
    if sum(1 for t, _ in past if t >= now - timedelta(hours=24)) >= AUTHOR_DAY_TRIES:
        return "tries"
    return None


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _x_loader(soc: "socialmod.Social", post: Post, full_texts: dict | None = None):
    def load() -> str:
        got = socialmod.oembed_post(soc.get, post.url)
        if not got:
            return ""
        post.meta["cut"] = bool(got.get("cut"))  # X отдал только начало длинного поста
        full = (full_texts or {}).get(post.url.rsplit("/", 1)[-1])
        if got.get("cut") and full:
            # полный текст прислал Grok; берём его, только если он дословно начинается так же, как пост у X
            if socialmod.matches_start(full, got["html"]):
                got["html"] = socialmod.text_html(full)
                post.meta["cut"] = False
                log.info("Полный текст поста от Grok совпал с началом у X: %s", post.url)
            else:
                log.warning("Текст поста от Grok не совпал с началом у X, остаётся начало: %s", post.url)
        if got["who"]:
            post.meta["who"] = got["who"]
            post.feed = {**post.feed, "name": f"X, {got['who']} ({post.meta['handle']})"}
        return got["html"]
    return load


def run(cfg: Config, data: DataDir, writer: Writer, vault: Vault, fetch=fetch_feed,
        extras: list[Writer] | None = None, tg: "telegram.TelegramAPI | None" = None,
        article=fetch_article, fb: "fbmod.Feedback | None" = None, autodiscover=None,
        radar_get=None, social_get=None, brief_get=None, grok: dict | None = None) -> dict:
    data.crypto = vault.meta
    rd = radarmod.Radar(data.state.setdefault("radar", {}), get=radar_get)
    soc = socialmod.Social(data.state.setdefault("social", {}), get=social_get)
    grok_texts = socialmod.picks_texts(grok, vault.decrypt_json)  # полные тексты длинных постов (шифр)
    cutoff = _now() - timedelta(days=cfg.lookback_days)
    started = _now()
    sections = data.state.setdefault("sections", {})
    due = due_sections(data.state, started, cfg.sections_force)
    log.info("Разделы к обновлению: %s", ", ".join(sorted(due)) or "нет")
    # посты X, отобранные до 19.12.2026, датированы днём выпуска AINews — ставим точное время поста
    for it in data.items.values():
        if it.get("net") == "x" and (t := socialmod.x_time(it.get("url", ""))):
            it["published"] = _iso(t)
    live: dict[str, Post] = {}
    stats = {"new": 0, "shown": 0, "translated": 0, "compared": 0, "telegram": 0, "errors": 0, "api_errors": 0,
             "added": [], "removed": [], "suggested": [], "restored": []}
    problems: list[str] = []

    def problem(text: str, api: bool = True) -> None:
        stats["errors"] += 1
        stats["api_errors"] += int(api)
        problems.append(redact(text))

    # 1. Новые посты: оценка и абстракт. Подборки-радары — последними: их ссылки, уже пришедшие из своих лент, — дубли
    known_urls = {radarmod.norm_url(it["url"]) for it in data.items.values()}
    # сколько первоисточников с текстом уже взято из каждого выпуска подборки (лимит max_per_issue)
    taken: dict[tuple[str, str], int] = {}
    for p in data.state["posts"].values():
        if p.get("status") in ("shown", "skipped"):
            key = (p.get("source"), p.get("issue") or p.get("published"))
            taken[key] = taken.get(key, 0) + 1
    authors = author_history(data)  # «Мнения»: лимит постов одного человека
    bonus = fbmod.vote_bonus(fb, data.state["posts"], data.items) if fb is not None else {}
    if bonus:
        log.info("Поправка по 👍/👎: +1 у %d, −1 у %d", sum(b > 0 for b in bonus.values()),
                 sum(b < 0 for b in bonus.values()))
    for feed in sorted(data.sources.active(), key=lambda f: bool(f.get("radar"))):
        if feed.get("kind") == "brief":
            continue  # сводку дня сервер пишет сам (шаг 3б), это не лента
        if kind_of(feed) not in due:
            continue  # раздел обновляется реже (SECTION_HOURS)
        oldest = max(cutoff, _now() - max_age(kind_of(feed)))
        try:
            if feed.get("kind") == "social":
                posts = social_posts(feed, soc, cutoff, grok, grok_texts)
            else:
                posts = radar_posts(feed, rd, cutoff) if feed.get("radar") else fetch(feed)
        except Exception as exc:
            log.warning("Лента %s недоступна: %s", feed["name"], exc)
            problem(f"Лента {feed['name']}: {exc}", api=False)
            continue
        for post in posts:
            live[post.id] = post
            if not feed.get("radar"):
                known_urls.add(radarmod.norm_url(post.url))
            floor = max(cfg.show_min_score, feed_min_score(feed, post), KIND_MIN_SCORE.get(kind_of(feed), 0))
            adj = bonus.get(fbmod.vote_key(feed["id"], post.meta.get("handle"),
                                           radarmod.site_label(post.url) if feed.get("radar") else None), 0)
            # оценка из прошлого прогона: порог раздела снизили (или 👍 дали прибавку) — без повторной оценки
            reuse = None
            if data.seen(post.id):
                prev = data.state["posts"][post.id]
                if (feed.get("radar") or prev.get("status") != "skipped" or with_bonus(prev.get("score") or 0, adj) < floor
                        or post.published < oldest):
                    continue
                reuse = (prev["score"], prev.get("reason") or "")
            if post.published < oldest:
                data.mark(post, "old")  # старше, чем раздел показывает, — модель не тратим
                continue
            if feed.get("radar") and radarmod.norm_url(post.url) in known_urls:
                data.mark(post, "dup")  # уже есть в ленте из своего источника
                continue
            if feed.get("kind") == "social" and post.meta.get("handle"):
                busy = author_busy(authors, post.meta["handle"], post.published, _now())
                if busy:
                    continue  # не помечаем: когда пройдёт время, пост ещё может попасть в раздел
            issue_key = (feed["id"], _iso(post.issue or post.published))
            per_issue = feed.get("grok_per_issue", 25) if post.meta.get("found") == "grok" else feed.get("max_per_issue", 4)
            if feed.get("radar") and taken.get(issue_key, 0) >= per_issue:
                continue  # из этого выпуска уже взято достаточно; не помечаем — вдруг место освободится
            complete_post(post, article)
            if feed.get("radar") and len(post.text) < feed.get("article_min", 500):
                data.mark(post, "no_text")  # первоисточник не отдал текст (например, сайт закрыт для серверов)
                log.info("Без текста первоисточника: %s", post.url)
                continue
            if feed.get("radar"):
                taken[issue_key] = taken.get(issue_key, 0) + 1
            stats["new"] += 1
            try:
                raw, reason = reuse or writer.score(post)
                score = with_bonus(raw, adj)  # на странице — с поправкой, в state.json — оценка модели
                abstract = writer.abstract(post) if score >= floor else None
            except Exception as exc:
                log.error("Не удалось обработать «%s»: %s", post.title, exc)
                problem(f"Оценка/абстракт «{post.title}»: {exc}")
                continue  # повторим в следующий раз
            if abstract:
                data.items[post.id] = {
                    "id": post.id,
                    "source": feed["id"],
                    "title_en": post.title,
                    "title_ru": abstract["title_ru"],
                    "abstract": abstract["abstract_ru"],
                    "url": post.url,
                    "published": _iso(post.published),
                    "added": _iso(_now()),
                    "score": score,
                    "words_en": len(post.text.split()),
                    "full": full_status_for(cfg, post, score),
                }
                if feed.get("kind") == "social":
                    data.items[post.id].update(post.meta)  # автор поста и соцсеть: who, handle, net
                elif feed.get("radar"):
                    data.items[post.id]["via"] = radarmod.site_label(post.url)  # первоисточник; подборка — source
                known_urls.add(radarmod.norm_url(post.url))
                stats["shown"] += 1
            data.mark(post, "shown" if abstract else "skipped", raw, reason)
            if post.meta.get("handle"):
                authors.setdefault(post.meta["handle"].lower(), []).append((post.published, bool(abstract)))
            log.info("[%2d] %-9s %s — %s", score, "показан" if abstract else "пропущен", post.title, reason)
            data.save()

    # 1б. Посты, ошибочно помеченные платными (например, после смены ленты), — пересмотреть
    for it in data.items.values():
        post = live.get(it["id"])
        if it["full"] == "paywalled" and post is not None and not post.paywalled:
            it["full"] = full_status_for(cfg, post, it["score"])
            try:
                fresh = writer.abstract(post)  # прежний абстракт писался как для «начала платного поста»
                it["title_ru"], it["abstract"] = fresh["title_ru"], fresh["abstract_ru"]
            except Exception as exc:
                log.warning("Не удалось обновить абстракт «%s»: %s", post.title, exc)
            log.info("Пост больше не считается платным: %s → %s", post.title, it["full"])
            data.save()

    # 1в. Посты X, показанные до 24.12.2026: проверить, не обрезал ли их X, и если да — переписать
    # абстракт и перевод (раньше модель переводила обрывок как целый пост)
    for it in list(data.items.values()):
        recheck = it.get("cut") and it.get("url", "").rsplit("/", 1)[-1] in grok_texts  # Grok прислал целиком
        if it.get("net") != "x" or ("cut" in it and not recheck) or it["full"] not in ("ok", "pending"):
            continue
        post = live.get(it["id"])
        if post is None or not post.loader:
            continue
        complete_post(post, article)
        if not post.html:
            continue  # X не ответил — проверим в следующий раз
        was_cut, it["cut"] = it.get("cut"), bool(post.meta.get("cut"))
        if not it["cut"]:
            if was_cut:  # был обрывок, теперь полный текст: переписать пересказ и перевод
                try:
                    fresh = writer.abstract(post)
                    it["title_ru"], it["abstract"] = fresh["title_ru"], fresh["abstract_ru"]
                    it["full"] = "pending"
                    log.info("Пост X теперь целиком (текст от Grok), переписывается: %s", post.url)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Не удалось обновить абстракт «%s»: %s", post.title, exc)
            data.save()
            continue
        try:
            fresh = writer.abstract(post)
            it["title_ru"], it["abstract"] = fresh["title_ru"], fresh["abstract_ru"]
            it["full"] = "pending"  # переведём заново, с пометкой «начало длинного поста»
        except Exception as exc:  # noqa: BLE001
            log.warning("Не удалось обновить абстракт обрезанного поста «%s»: %s", post.title, exc)
        log.info("Пост X обрезан, абстракт и перевод переписываются: %s", post.url)
        data.save()

    # 2. Полные переводы: сначала самые свежие
    pending = sorted((it for it in data.items.values() if it["full"] == "pending"),
                     key=lambda it: it["published"], reverse=True)
    for it in pending:
        short = it.get("net") in ("x", "bluesky")  # пост из соцсети: перевод в пару строк, лимит не тратит
        if stats["translated"] - stats.get("social", 0) >= cfg.max_translations_per_run and not short:
            continue
        post = live.get(it["id"])
        if post is None:
            src = data.sources.get(it["source"]) or {}
            if kind_of(src) in due:  # раздел проверен, а поста в ленте уже нет
                it["full"] = "unavailable"
            continue  # иначе переведём, когда раздел снова будут обновлять
        complete_post(post, article)
        if post.feed.get("radar") and len(post.text) < post.feed.get("article_min", 500):
            it["full"] = "unavailable"  # страница первоисточника перестала отдавать текст
            continue
        log.info("Перевожу (%s): %s", writer.llm.models["translate"], post.title)
        try:
            html_ru = writer.translate(post)
        except Exception as exc:
            log.error("Перевод «%s» не удался: %s", post.title, exc)
            problem(f"Перевод «{post.title}»: {exc}")
            it["attempts"] = it.get("attempts", 0) + 1
            if it["attempts"] >= 3:
                it["full"] = "error"
            data.save()
            continue
        if post.meta.get("cut"):  # X отдал только начало поста: так и сказать, а не выдавать отрывок за целое
            it["cut"] = True
            html_ru += (f'<p><em>Это начало длинного поста: X отдаёт сторонним сайтам только его. '
                        f'<a href="{post.url}">Целиком — в X</a>.</em></p>')
        _save_translation(data, vault, it, writer, html_ru)
        it["full"] = "ok"
        it["engine"] = writer.llm.name
        it["model"] = writer.llm.models["translate"]
        it.pop("attempts", None)
        stats["translated"] += 1
        stats["social"] = stats.get("social", 0) + int(short)
        data.save()
        if short:
            continue  # сравнивать переводчиков на постах из пары строк бессмысленно

        # 3. Тот же пост другими переводчиками — для сравнения (первые compare_limit постов каждого варианта)
        done = data.compare_done()
        for ex in extras or []:
            if done.get(ex.variant, 0) >= cfg.compare_limit:
                continue
            log.info("Перевожу для сравнения (%s): %s", ex.llm.models["translate"], post.title)
            try:
                alt_html = ex.translate(post)
            except Exception as exc:
                log.warning("Сравнительный перевод (%s) не удался: %s", ex.variant, exc)
                problem(f"Сравнительный перевод ({ex.variant}) «{post.title}»: {exc}")
                continue
            _save_translation(data, vault, it, ex, alt_html, variant=ex.variant)
            it["alt"] = [a for a in it.get("alt", []) if isinstance(a, dict) and a["id"] != ex.variant] + \
                        [{"id": ex.variant, "model": ex.llm.models["translate"]}]
            done[ex.variant] = done.get(ex.variant, 0) + 1
            stats["compared"] += 1
            data.save()

    # 3б. Сводка дня (digest/brief.py): раз в сутки, по официальным спискам изменений, AINews и всем вкладкам
    bfeed = next((f for f in data.sources.active() if f.get("kind") == "brief"), None)
    bstate = data.state.setdefault("brief", {})
    now = _now()
    if bfeed is not None and ("brief" in due or cfg.brief_force):
        today = now.date().isoformat()
        try:
            got = briefmod.build_brief(writer.llm, data, bstate, data.sources.active(), data.state.get("radar", {}),
                                       now, get=brief_get, force=cfg.brief_force)
        except Exception as exc:  # noqa: BLE001
            log.error("Сводка дня не написана: %s", exc)
            problem(f"Сводка дня: {exc}")
            got = None
        if got:
            pid = f"brief-{today}"
            # сводка — собственный текст сервера, не перевод чужой статьи: файл открытый, без шифрования
            _write_json(data.full_path(pid), {"plain": True, "html": got["html"], "engine": writer.llm.name,
                                              "model": got["model"], "written_at": _iso(now)}, compact=True)
            data.items[pid] = {
                "id": pid, "source": bfeed["id"], "title_en": f"Сводка за {today}", "title_ru": got["title_ru"],
                "abstract": got["summary_ru"], "url": f"{cfg.site_url.rstrip('/')}/#/p/{pid}" if cfg.site_url else "",
                "published": _iso(now), "added": _iso(now), "score": 10, "words_en": 0, "full": "plain",
                "engine": writer.llm.name, "model": got["model"],
            }
            bstate["last_date"] = today
            stats["brief"] = 1
            log.info("Сводка: %s", got["title_ru"])
        if got or bstate.get("unchanged"):
            sections["brief"] = _iso(started)  # не вышло (нет материалов) — попробуем в следующий прогон
        data.save()

    # 4. Зеркало в Telegram
    if tg is not None:
        def load_full(it: dict) -> str:
            return vault.decrypt_json(_load_json(data.full_path(it["id"]), None))["html"]

        tg_state = data.state.setdefault("telegram", {})  # только смещение getUpdates; chat_id сюда не пишем
        stats["telegram"] = telegram.mirror(
            list(data.items.values()), {it["source"]: data.sources.get(it["source"]) or {} for it in data.items.values()},
            load_full, tg_state,
            api=tg, chat_id=cfg.telegram_chat_id, site_url=cfg.site_url, max_posts=cfg.telegram_max_posts,
            problem=lambda text: problem(text, api=False), save=data.save)

    # 5. Источники: вернуть убранные по просьбе, раз в неделю — пересмотр
    if fb is not None:
        stats["restored"] = review.apply_restores(data.sources, fb)
        if review.due(data.sources, cfg.review_every_days, _now()) or cfg.review_force:
            try:
                summary = review.weekly_review(cfg, data, fb, writer.llm, fetch=fetch,
                                               complete=lambda p: complete_post(p, article),
                                               autodiscover=autodiscover, radar_links=rd.links(56))
                stats.update({k: summary[k] for k in ("added", "removed", "suggested")})
            except Exception as exc:  # noqa: BLE001
                log.exception("Пересмотр источников не удался")
                problem(f"Пересмотр источников: {exc}", api=False)
        data.save()

    for kind in due - ({"brief"} if bfeed is not None else set()):
        sections[kind] = _iso(started)  # у сводки отметка ставится в шаге 3б, когда она написана
    data.trim(cfg.keep_items)
    # итог прогона лежит в ветке data — по нему видно, что пошло не так, без доступа к журналу Actions
    data.state["last_run"] = {"at": _iso(_now()), "engine": writer.llm.name, "stats": stats,
                              "errors": problems[:15]}
    data.save()
    return stats


SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_\-*]{6,}|AIza[0-9A-Za-z_\-]{20,}|sk-ant-[A-Za-z0-9_\-*]{6,}"
                       r"|\d{6,}:[A-Za-z0-9_\-]{30,})")  # последнее — токен Telegram-бота


def redact(text: str) -> str:
    """Убирает из текста ошибки всё, похожее на ключ API, и обрезает до разумной длины."""
    return SECRET_RE.sub("[ключ скрыт]", str(text))[:400]


def _save_translation(data: DataDir, vault: Vault, it: dict, writer: Writer, html_ru: str,
                      variant: str | None = None) -> None:
    payload = {"html": html_ru, "engine": writer.llm.name, "model": writer.llm.models["translate"],
               "translated_at": _iso(_now())}
    path = data.full_path(it["id"], variant)
    _write_json(path, vault.encrypt_json(payload), compact=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="AI Digest — сборщик данных")
    ap.add_argument("--data", default="data", help="каталог данных (ветка data)")
    ap.add_argument("--max-translations", type=int, help="сколько полных переводов за проход")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    cfg = Config.from_env()
    if args.max_translations is not None:
        cfg.max_translations_per_run = args.max_translations

    main_name = cfg.main_provider()
    writer = Writer(cfg, make_llm(main_name, cfg))
    extras = [Writer(cfg, make_llm(provider, cfg, translate_model=model), variant=variant)
              for variant, provider, model in cfg.variants()]
    m = writer.llm.models
    log.info("Движок: %s — отбор %s, абстракты %s, перевод %s", writer.llm.label, m["score"], m["abstract"], m["translate"])
    for ex in extras:
        log.info("Сравнение: %s (до %d постов)", ex.llm.models["translate"], cfg.compare_limit)

    data = DataDir(Path(args.data))
    vault = Vault(cfg.password, data.crypto, cfg.kdf_iterations)
    tg = telegram.TelegramAPI(cfg.telegram_token) if cfg.telegram_token else None
    try:
        fb = fbmod.load(cfg.feedback_token, cfg.feedback_repo)
        if cfg.feedback_token:
            log.info("Оценки: устройств %d, оценок %d, прочитано %d", fb.devices, len(fb.ratings), len(fb.reads))
    except Exception as exc:  # noqa: BLE001
        log.warning("Оценки не загрузились: %s", exc)
        print(f"::warning::{redact(str(exc))}")
        fb = fbmod.Feedback()
    try:  # фирменные значки источников: недостающие и устаревшие (раз в 30 дней)
        got = iconsmod.refresh(data.root, data.sources, extra=data.sources.data.get("candidates", [])[:10])
        if got:
            log.info("Значков источников обновлено: %d", got)
    except Exception as exc:  # noqa: BLE001 — без значков страница покажет плитки с буквами
        log.warning("Значки источников не обновились: %s", exc)
    grok = None
    try:  # выборка постов X, которую пишет Grok на Mac Валерия (picks.json в ветке grok этого репозитория)
        grok = socialmod.load_picks(GROK_PICKS_URL)
        if grok:
            log.info("Выборка Grok от %s: постов %d", grok.get("at"), len(grok.get("posts") or []))
    except Exception as exc:  # noqa: BLE001 — без выборки «Мнения» работают как раньше
        log.warning("Выборка Grok не загрузилась: %s", exc)
    stats = run(cfg, data, writer, vault, extras=extras, tg=tg, fb=fb, grok=grok)
    for msg in data.state["last_run"]["errors"][:5]:
        print(f"::warning::{msg}")  # видно прямо на странице прогона в GitHub Actions
    log.info("Готово: новых %(new)d, на страницу %(shown)d, переведено %(translated)d, "
             "для сравнения %(compared)d, в Telegram %(telegram)d, ошибок %(errors)d", stats)
    if stats["api_errors"] and not (stats["shown"] or stats["translated"]):
        # ни один запрос к модели не прошёл — пусть прогон будет красным, а не «успешным» вхолостую
        print(f"::error::Модель не ответила ни разу. Первая ошибка: {data.state['last_run']['errors'][0] if data.state['last_run']['errors'] else '—'}")
        sys.exit(1)


if __name__ == "__main__":
    main()
