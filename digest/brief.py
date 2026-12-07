"""Сводка дня: что нового у Google, Anthropic, OpenAI и xAI (просьба Валерия 07.12.2026).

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

BRIEF_TOOL = {
    "name": "save_brief",
    "description": "Сохранить сводку дня о новом у ведущих разработчиков ИИ.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title_ru": {"type": "string", "description": "Заголовок сводки до 90 знаков: главное событие суток"},
            "summary_ru": {"type": "string", "description": "Главное за сутки в 2–3 предложениях, простым текстом"},
            "vendors": {
                "type": "array",
                "description": "Новое по компаниям; компанию без новостей не включай",
                "items": {
                    "type": "object",
                    "properties": {
                        "vendor": {"type": "string", "enum": list(VENDORS) + ["Другие"],
                                   "description": "Google, Anthropic, OpenAI, xAI или «Другие» (заметное у остальных)"},
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "what": {"type": "string", "description": "Что вышло — коротко, до 90 знаков"},
                                    "why": {"type": "string", "description": "1–2 предложения: что это даёт пользователю или разработчику"},
                                    "try": {"type": "string", "description": "Как попробовать или применить — одно предложение; пусто, если нечего"},
                                    "links": {"type": "array", "items": {"type": "string"},
                                              "description": "1–2 ссылки только из материалов"},
                                },
                                "required": ["what", "why", "try", "links"],
                            },
                        },
                    },
                    "required": ["vendor", "items"],
                },
            },
            "practices": {
                "type": "array",
                "description": "Новые приёмы работы с ИИ, которые обсуждают за сутки (промпты, агенты, инструменты); 0–4 пункта",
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
        },
        "required": ["title_ru", "summary_ru", "vendors", "practices"],
    },
}

BRIEF_SYSTEM = """Ты — редактор русскоязычного дайджеста об ИИ и составляешь утреннюю сводку для читателя, который \
хочет быть в курсе и пользоваться самыми свежими возможностями и приёмами работы с ИИ.
Из материалов за сутки выбери новое у Google (Gemini, DeepMind), Anthropic (Claude), OpenAI (ChatGPT, API, Codex) \
и xAI (Grok): новые модели и их версии, возможности, инструменты, цены и лимиты, изменения в приложениях и API, \
а также заметное у других, если это меняет практику. Отдельно — новые приёмы работы с ИИ, которые обсуждают.
Правила:
- Только то, что появилось за последние двое суток (смотри на даты в материалах); то, что уже было в прошлых \
сводках (список ниже), не повторяй, если нет нового поворота.
- По каждому пункту: что вышло, что это даёт и, если можно, как попробовать — конкретно (где включить, что \
написать, какой параметр задать).
- Не выдумывай: только факты из материалов. Ссылки — только те, что есть в материалах.
- Пиши своими словами, коротко и живо, без канцелярита. Названия моделей, продуктов и параметров — латиницей.
- Мелочи (исправления ошибок, снятые с поддержки старые версии) — только если они важны на практике.
- Пиши только о том, что есть: компанию без новостей просто пропусти, не пиши «новостей не было» ни в пунктах, ни в заголовке, ни в кратком итоге."""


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

    def links_html(urls) -> str:
        good = []
        for u in urls or []:
            if isinstance(u, str) and u.startswith("http") and _norm(u) in ok and u not in good:
                good.append(u)
        if not good:
            return ""
        label = lambda u: urlparse(u).netloc.replace("www.", "")
        return " " + ", ".join(f'<a href="{htmlmod.escape(u, quote=True)}">{htmlmod.escape(label(u))}</a>' for u in good[:2])

    parts = []
    order = {v: i for i, v in enumerate(VENDORS + ("Другие",))}
    for block in sorted(out.get("vendors") or [], key=lambda b: order.get(b.get("vendor"), 9)):
        rows = []
        for x in block.get("items") or []:
            if not (x.get("what") or "").strip():
                continue
            text = f"<b>{htmlmod.escape(x['what'].strip())}</b>. {htmlmod.escape((x.get('why') or '').strip())}"
            if (x.get("try") or "").strip():
                text += f" <i>Как попробовать:</i> {htmlmod.escape(x['try'].strip())}"
            rows.append(f"<li><p>{text}{links_html(x.get('links'))}</p></li>")
        if rows:
            parts.append(f"<h2>{htmlmod.escape(block.get('vendor') or 'Другие')}</h2><ul>{''.join(rows)}</ul>")
    prac = [f"<li><p><b>{htmlmod.escape(p['what'].strip())}</b>. {htmlmod.escape((p.get('how') or '').strip())}"
            f"{links_html(p.get('links'))}</p></li>" for p in out.get("practices") or [] if (p.get("what") or "").strip()]
    if prac:
        parts.append(f"<h2>Новые приёмы</h2><ul>{''.join(prac)}</ul>")
    return "".join(parts)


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
    recent = [r for r in state.get("recent", []) if r.get("d", "") >= (now - timedelta(days=RECENT_DAYS)).date().isoformat()]
    told = "\n".join(f"- {r['d']}: {r['t']}" for r in recent) or "—"
    user = (f"Сегодня {now.date().isoformat()} (UTC). Сводка за последние сутки.\n\n"
            f"Уже было в прошлых сводках (не повторяй без нового поворота):\n{told}\n\n"
            "Материалы:\n\n" + "\n\n".join(texts))
    out = llm.structured("abstract", BRIEF_SYSTEM, BRIEF_TOOL, user, 6000)
    html = render(out, allowed)
    if not html:
        return None
    reported = [x["what"].strip() for b in out.get("vendors") or [] for x in b.get("items") or [] if x.get("what")]
    state["recent"] = recent + [{"d": now.date().isoformat(), "t": t[:120]} for t in reported]
    return {"title_ru": out["title_ru"].strip(), "summary_ru": out["summary_ru"].strip(), "html": html,
            "model": llm.models.get("abstract", "")}
