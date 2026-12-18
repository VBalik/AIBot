"""Сводка дня: главные события ИИ за сутки (просьба Валерия 07.12.2026; формат — 18.12.2026).

Формат 18.12.2026 («как у Alex Krol»): вступление, до 10 событий нумерованным списком от важного к менее
важному (кто и что сделал, цифры, что это значит, «Справка» с объяснением терминов, ссылка), вывод в конце.

«Сам составляй такой синтетический дайджест за один день, что вышло нового, чтобы мне быть в теме,
обладать самыми последними передовыми техниками использования ИИ». Вкладка «Сводка» — вторая, после «Мнений».

Раз в сутки (первый прогон после BRIEF_HOUR_UTC) модель шага abstract пишет по-русски сводку за прошедшие
сутки: новое по каждой из четырёх компаний (модели, возможности, цены, инструменты — что это даёт и как
попробовать) и новые приёмы работы с ИИ. Материал:
  - официальные списки изменений и новости компаний (OFFICIAL): списки изменений Claude, Gemini API,
    OpenAI API, ChatGPT, xAI API и ленты новостей — проверены с серверов GitHub 07.12.2026 (Page probe);
  - свежий выпуск AINews (лента latent.space, полный текст: что обсуждали в X, Reddit, Discord);
  - всё, что дайджест сам отобрал за сутки (заголовки и абстракты всех вкладок);
  - заголовки свежего выпуска TLDR AI (из state.json radar).
Ссылки в сводке — только из этих материалов (остальные выбрасываются). Сводка — собственный текст, а не
перевод, поэтому она открыта всем: файл full/<id>.json без шифрования, в элементе feed.json full = "plain".
Чтобы новости не повторялись изо дня в день, модель видит заголовки пунктов прошлых сводок (state.brief.recent).
"""
from __future__ import annotations

import calendar
import html as htmlmod
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import feedparser
import httpx
import trafilatura
from bs4 import BeautifulSoup

log = logging.getLogger("digest.brief")

BRIEF_HOUR_UTC = 5          # 6–7 утра в Цюрихе: сводка готова к утру
PAGE_CHARS = 4500           # сколько знаков брать с начала страницы списка изменений (там новое — первым)
AINEWS_CHARS = 30000
RECENT_DAYS = 6             # сколько дней помнить пункты прошлых сводок
UA = {"User-Agent": "Mozilla/5.0 (ai-digest; personal RSS reader)"}
VENDORS = ("Google", "Anthropic", "OpenAI", "xAI")

OFFICIAL = [
    ("Anthropic", "page", "https://docs.claude.com/en/release-notes/overview"),
    ("Anthropic", "page", "https://docs.claude.com/en/release-notes/claude-apps"),
    ("Anthropic", "page", "https://www.anthropic.com/news"),
    ("OpenAI", "rss", "https://openai.com/news/rss.xml"),
    ("OpenAI", "page", "https://developers.openai.com/changelog"),
    ("OpenAI", "page", "https://help.openai.com/en/articles/6825453-chatgpt-release-notes"),
    ("Google", "page", "https://ai.google.dev/gemini-api/docs/changelog"),
    ("Google", "rss", "https://blog.google/technology/ai/rss/"),
    ("Google", "rss", "https://deepmind.google/blog/rss.xml"),
    ("xAI", "page", "https://docs.x.ai/docs/release-notes"),
]

MAX_EVENTS = 10

BRIEF_TOOL = {
    "name": "save_brief",
    "description": "Сохранить сводку дня: главные события ИИ за сутки, от важного к менее важному.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title_ru": {"type": "string", "description": "Заголовок сводки до 90 знаков: главное событие суток"},
            "summary_ru": {"type": "string", "description": "Вступление в 2–3 предложениях: два-три самых важных "
                           "события суток простыми словами, без вводных «сегодня в мире ИИ»"},
            "events": {
                "type": "array",
                "description": f"Главные события суток, до {MAX_EVENTS}, строго от самого важного к менее важному",
                "items": {
                    "type": "object",
                    "properties": {
                        "lead": {"type": "string", "description": "Первое предложение: кто и что сделал, с названием "
                                 "продукта. Например: «Meta представила Muse Video 2 и Muse Image 2 — новые модели для "
                                 "создания видео и картинок»"},
                        "details": {"type": "string", "description": "2–4 предложения подробностей: цифры, цены, "
                                    "сравнения с конкурентами, где и кому доступно"},
                        "meaning": {"type": "string", "description": "Одно предложение: что это значит и почему важно"},
                        "try": {"type": "string", "description": "Как попробовать — одно предложение с конкретным шагом (где "
                                "включить, что написать, какую команду дать); пусто, если такого шага нет"},
                        "glossary": {"type": "string", "description": "Справка: коротко и просто объясни компании, "
                                     "продукты и термины из пункта, которые знает не каждый (по одному предложению "
                                     "на понятие); пусто, если всё понятно"},
                        "links": {"type": "array", "items": {"type": "string"},
                                  "description": "1–2 ссылки только из материалов, лучше первоисточник"},
                    },
                    "required": ["lead", "details", "meaning", "try", "glossary", "links"],
                },
            },
            "practices": {
                "type": "array",
                "description": "Новые приёмы работы с ИИ, которые обсуждают за сутки (промпты, агенты, инструменты); 0–3 пункта",
                "items": {
                    "type": "object",
                    "properties": {
                        "what": {"type": "string", "description": "Приём — коротко"},
                        "how": {"type": "string", "description": "Как это делать — 1–2 предложения"},
                        "links": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["what", "how", "links"],
                },
            },
            "outro": {"type": "string", "description": "Одно предложение-вывод: куда сдвинулся ИИ за эти сутки"},
        },
        "required": ["title_ru", "summary_ru", "events", "practices", "outro"],
    },
}

BRIEF_SYSTEM = f"""Ты — редактор русскоязычного дайджеста об ИИ и составляешь утреннюю сводку главных событий \
за сутки для умного читателя, который не следит за отраслью каждый день и хочет за пять минут быть в курсе.
Из материалов выбери до {MAX_EVENTS} самых важных событий у любых компаний и лабораторий: новые модели и их \
результаты в тестах, крупные запуски продуктов, научные результаты, деньги и сделки, стандарты, заметные \
цифры рынка. Google, Anthropic, OpenAI и xAI в приоритете, но важное у Meta, Mistral, NVIDIA, DeepSeek, \
Microsoft и других тоже бери.
Порядок — строго по важности: первым то, что сильнее всего меняет отрасль или жизнь читателя.
Каждый пункт:
- первое предложение — кто и что сделал, с названием продукта;
- подробности: конкретные цифры (параметры, результаты тестов, цены, сроки, суммы), с кем сравнивали, где и \
кому доступно;
- одно предложение о том, что это значит;
- «Справка»: простыми словами объясни компании, продукты и термины, которые знает не каждый (что такое \
Mistral, токен, параметры модели, ARC-AGI, MCP и т. п.). Не объясняй одно и то же дважды в одной сводке.
Правила:
- Только то, что появилось за последние двое суток (смотри на даты в материалах); то, что уже было в прошлых \
сводках (список ниже), не повторяй, если нет нового поворота.
- Не выдумывай: только факты и цифры из материалов. Ссылки — только те, что есть в материалах.
- Пиши своими словами, просто и живо, без канцелярита и жаргона, понятно человеку не из IT. Названия моделей, \
продуктов и параметров — латиницей.
- Мелочи (исправления ошибок, снятые с поддержки старые версии) не бери. Если важных событий меньше десяти, \
дай меньше, не добивай мелочью.
- Пиши только о том, что есть: не пиши «новостей не было»."""


def http_get(url: str) -> str:
    r = httpx.get(url, timeout=40, follow_redirects=True, headers=UA)
    r.raise_for_status()
    return r.text


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _norm(url: str) -> str:
    p = urlparse(url.strip())
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    return host + p.path.rstrip("/")


def due(state: dict, now: datetime) -> bool:
    """Пора ли писать сводку: раз в сутки, после BRIEF_HOUR_UTC."""
    return now.hour >= BRIEF_HOUR_UTC and state.get("last_date") != now.date().isoformat()


def official_text(get, since: datetime) -> tuple[str, set[str]]:
    """Свежее из официальных источников: RSS — записи с датой не старше since, страницы — начало текста."""
    parts, links = [], set()
    for vendor, kind, url in OFFICIAL:
        try:
            raw = get(url)
        except Exception as exc:  # noqa: BLE001
            log.info("Сводка: %s недоступен: %s", url, exc)
            continue
        if kind == "rss":
            rows = []
            for e in feedparser.parse(raw).entries[:30]:
                t = e.get("published_parsed") or e.get("updated_parsed")
                when = datetime.fromtimestamp(calendar.timegm(t), timezone.utc) if t else None
                if when is None or when < since:
                    continue
                summary = BeautifulSoup(e.get("summary", ""), "html.parser").get_text(" ", strip=True)[:400]
                rows.append(f"- {when.date()} {e.get('title', '').strip()}: {summary} ({e.get('link', '')})")
                links.add(e.get("link", ""))
            if rows:
                parts.append(f"### {vendor}: {url}\n" + "\n".join(rows))
        else:
            text = trafilatura.extract(raw, favor_recall=True) or ""
            if text:
                parts.append(f"### {vendor}: {url} (начало страницы, новое — первым)\n{text[:PAGE_CHARS]}")
                links.add(url)
    return "\n\n".join(parts), links


def ainews_text(get, feed_url: str, since: datetime) -> tuple[str, set[str]]:
    """Свежий выпуск AINews текстом; ссылки на посты X — в скобках, чтобы на них можно было сослаться."""
    try:
        parsed = feedparser.parse(get(feed_url))
    except Exception as exc:  # noqa: BLE001
        log.info("Сводка: лента AINews недоступна: %s", exc)
        return "", set()
    for e in parsed.entries:
        if not re.match(r"^\s*\[AINews\]", e.get("title", "")):
            continue
        t = e.get("published_parsed")
        if not t or datetime.fromtimestamp(calendar.timegm(t), timezone.utc) < since:
            continue
        soup = BeautifulSoup((e.get("content") or [{}])[0].get("value", ""), "html.parser")
        links = {e.get("link", "")}
        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0]
            if re.match(r"https://(x|twitter)\.com/\w+/status/\d+$", href) or href.startswith("https://"):
                links.add(href)
                a.replace_with(f"{a.get_text(' ', strip=True)} ({href})")
        text = soup.get_text("\n", strip=True)
        return f"### AINews: {e.get('title', '').strip()} ({e.get('link', '')})\n{text[:AINEWS_CHARS]}", links
    return "", set()


def own_items_text(items: list[dict], sources: dict, since: str) -> tuple[str, set[str]]:
    rows, links = [], set()
    for it in sorted(items, key=lambda it: it.get("added", ""), reverse=True):
        if it.get("added", "") < since or it.get("source") == "brief":
            continue
        name = it.get("who") or (sources.get(it["source"]) or {}).get("name", it["source"])
        rows.append(f"- [{name}] {it['title_ru']} — {it['abstract']} ({it['url']})")
        links.add(it["url"])
    return ("### Что отобрал дайджест за сутки\n" + "\n".join(rows[:60])) if rows else "", links


def radar_text(radar_state: dict, since: str) -> tuple[str, set[str]]:
    rows, links = [], set()
    for src in radar_state.values():
        for issue in (src.get("issues") or {}).values():
            if issue.get("date", "") < since[:10]:
                continue
            for x in issue.get("links", [])[:25]:
                rows.append(f"- {x.get('t', '')} ({x.get('u', '')})")
                links.add(x.get("u", ""))
    return ("### Заголовки подборки TLDR AI\n" + "\n".join(rows[:40])) if rows else "", links


def render(out: dict, allowed: set[str]) -> str:
    ok = {_norm(u) for u in allowed if u}
    esc = lambda t: htmlmod.escape((t or "").strip())

    def links_html(urls) -> str:
        label = lambda u: urlparse(u).netloc.replace("www.", "")
        good = []
        for u in urls or []:
            if isinstance(u, str) and u.startswith("http") and _norm(u) in ok and label(u) not in map(label, good):
                good.append(u)
        if not good:
            return ""
        return ", ".join(f'<a href="{htmlmod.escape(u, quote=True)}">{htmlmod.escape(label(u))}</a>' for u in good[:2])

    def sentence(t: str) -> str:
        t = esc(t)
        return t if not t or t[-1] in ".!?…»" else t + "."

    rows = []
    for x in (out.get("events") or [])[:MAX_EVENTS]:
        if not (x.get("lead") or "").strip():
            continue
        body = " ".join(t for t in (f"<b>{sentence(x['lead'])}</b>", sentence(x.get("details")),
                                    sentence(x.get("meaning"))) if t)
        parts = [f"<p>{body}</p>"]
        if (x.get("try") or "").strip():
            parts.append(f"<p><i>Как попробовать:</i> {sentence(x['try'])}</p>")
        if (x.get("glossary") or "").strip():
            parts.append(f"<p><i>Справка:</i> {sentence(x['glossary'])}</p>")
        src = links_html(x.get("links"))
        if src:
            parts.append(f"<p><i>Источник:</i> {src}</p>")
        rows.append(f"<li>{''.join(parts)}</li>")
    html = []
    if rows:
        html.append(f"<p>{_events_word(len(rows))}:</p><ol>{''.join(rows)}</ol>")
    prac = []
    for p in out.get("practices") or []:
        if (p.get("what") or "").strip():
            src = links_html(p.get("links"))
            prac.append(f"<li><p><b>{sentence(p['what'])}</b> {sentence(p.get('how'))}{(' ' + src) if src else ''}</p></li>")
    if prac:
        html.append(f"<h2>Новые приёмы</h2><ul>{''.join(prac)}</ul>")
    if html and (out.get("outro") or "").strip():
        html.append(f"<p><b>{sentence(out['outro'])}</b></p>")
    return "".join(html)


def _events_word(n: int) -> str:
    if n == 1:
        return "Главное событие"
    word = "главных события" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "главных событий"
    return f"Вот {n} {word}"


def build_brief(llm, data, state: dict, feeds: list[dict], radar_state: dict, now: datetime, get=None) -> dict | None:
    """Пишет сводку за сутки; возвращает {title_ru, summary_ru, html, model} или None, если писать не о чем."""
    get = get or http_get
    since = now - timedelta(hours=30)
    since_iso = since.isoformat(timespec="seconds").replace("+00:00", "Z")
    ainews_url = next((f["url"] for f in feeds if f.get("radar") == "x-ainews"), "https://www.latent.space/feed")
    texts, allowed = [], set()
    external = [official_text(get, now - timedelta(days=2)), ainews_text(get, ainews_url, since)]
    for text, links in external + [own_items_text(list(data.items.values()), {s["id"]: s for s in feeds}, since_iso),
                                   radar_text(radar_state, since_iso)]:
        if text:
            texts.append(text)
            allowed |= links
    if not any(text for text, _ in external):  # ни официальных страниц, ни AINews: лучше пропустить, чем выдумывать
        log.warning("Сводка: внешние материалы недоступны")
        return None
    today = now.date().isoformat()  # пункты сегодняшней сводки не мешают её переписать (кнопка brief)
    recent = [r for r in state.get("recent", [])
              if (now - timedelta(days=RECENT_DAYS)).date().isoformat() <= r.get("d", "") < today]
    told = "\n".join(f"- {r['d']}: {r['t']}" for r in recent) or "—"
    user = (f"Сегодня {now.date().isoformat()} (UTC). Сводка за последние сутки.\n\n"
            f"Уже было в прошлых сводках (не повторяй без нового поворота):\n{told}\n\n"
            "Материалы:\n\n" + "\n\n".join(texts))
    out = llm.structured("abstract", BRIEF_SYSTEM, BRIEF_TOOL, user, 12000)
    html = render(out, allowed)
    if not html:
        return None
    reported = [x["lead"].strip() for x in (out.get("events") or [])[:MAX_EVENTS] if (x.get("lead") or "").strip()]
    state["recent"] = recent + [{"d": now.date().isoformat(), "t": t[:120]} for t in reported]
    return {"title_ru": out["title_ru"].strip(), "summary_ru": out["summary_ru"].strip(), "html": html,
            "model": llm.models.get("abstract", "")}
