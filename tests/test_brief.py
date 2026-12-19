"""Сводка: материалы за 24 часа, ссылки только из материалов, каждые 4 часа, открытый файл.

    python tests/test_brief.py

Без сети и без настоящих моделей: официальные страницы, лента AINews и модель подменены.
"""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "digest"))

import brief  # noqa: E402
import build  # noqa: E402
import feeds  # noqa: E402
from sources import SourceBook  # noqa: E402

NOW = datetime(2026, 12, 7, 6, 1, tzinfo=timezone.utc)


def rss(entries):
    items = "".join(f"<item><title>{t}</title><link>{u}</link><pubDate>{format_datetime(d)}</pubDate>"
                    f"<description>{s}</description></item>" for t, u, d, s in entries)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{items}</channel></rss>'


PAGE = ("<html><body><main><h1>Release notes</h1><h2>December 6, 2026</h2><p>{text}</p>"
        "<h2>November 1, 2026</h2><p>Old thing that should not be repeated as new.</p></main></body></html>")
AINEWS = f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>[AINews] Gemini 4 Neon everywhere</title><link>https://www.latent.space/p/ainews-neon</link>
<pubDate>{format_datetime(NOW - timedelta(hours=8))}</pubDate>
<content:encoded><![CDATA[<h1>AI Twitter Recap</h1><p>Neon rolled out
(<a href="https://x.com/Google/status/555?utm_source=latent.space">@Google</a>).</p>]]></content:encoded></item>
</channel></rss>"""

PAGES = {u: PAGE.format(text=f"New feature from {v}: something useful happened in the product.") for v, k, u in brief.OFFICIAL if k == "page"}
PAGES["https://openai.com/news/rss.xml"] = rss([
    ("GPT-6.2 Sol in Codex", "https://openai.com/index/sol-codex", NOW - timedelta(hours=20), "Sol now powers Codex."),
    ("Old news", "https://openai.com/index/old", NOW - timedelta(days=10), "old"),
    ("Yesterday morning", "https://openai.com/index/yday", NOW - timedelta(hours=26), "older than a day"),
])
PAGES["https://blog.google/technology/ai/rss/"] = rss([])
PAGES["https://deepmind.google/blog/rss.xml"] = rss([])
PAGES["https://www.latent.space/feed"] = AINEWS
GETS = []


def fake_get(url):
    GETS.append(url)
    if url in PAGES:
        return PAGES[url]
    raise RuntimeError("404")


class FakeLLM:
    name = "fake"
    models = {"score": "fake-score", "abstract": "fake-abstract", "translate": "fake-translate"}

    def __init__(self):
        self.calls = []

    def structured(self, step, system, tool, user, max_tokens):
        assert step == "abstract" and tool is brief.BRIEF_TOOL
        self.calls.append(user)
        return {
            "title_ru": "Gemini 4 Neon в Поиске и Sol в Codex",
            "summary_ru": "Google выкатил Neon в Поиск, OpenAI перевёл Codex на Sol.",
            "events": [
                {"lead": "OpenAI перевела Codex на Sol", "details": "Быстрее и дешевле", "meaning": "Агенты дешевеют.",
                 "try": "Обновите Codex.", "glossary": "Codex — помощник программиста OpenAI.",
                 "links": ["https://openai.com/index/sol-codex", "https://evil.example.com/x"]},
                {"lead": "Google выкатила Neon в Поиск", "details": "Ответы сложнее.", "meaning": "Поиск умнеет.",
                 "try": "", "glossary": "", "links": ["https://x.com/Google/status/555"]},
                {"lead": " ", "details": "", "meaning": "", "try": "", "glossary": "", "links": []},
            ],
            "practices": [{"what": "Агент проверяет себя тестами", "how": "Попросите сначала написать тесты.", "links": []}],
            "outro": "ИИ ушёл в поиск и код.",
        }


class FakeWriter:
    def __init__(self):
        self.llm = FakeLLM()
        self.variant = "fake"


def make_data():
    root = Path(tempfile.mkdtemp()) / "data"
    data = build.DataDir.__new__(build.DataDir)
    data.root = root
    (root / "full").mkdir(parents=True)
    data.state = {"version": 1, "posts": {}}
    data.crypto = None
    data.items = {"willison-1": {"id": "willison-1", "source": "xposts", "title_ru": "Пост Карпатого", "abstract": "Об агентах.",
                                 "url": "https://x.com/karpathy/status/104", "added": "2026-12-06T20:00:00Z",
                                 "published": "2026-12-06T00:00:00Z", "full": "ok", "who": "Andrej Karpathy"}}
    data.sources = SourceBook(root / "sources.json", seed=list(feeds.BRIEF))
    return data


def no_fetch(feed):
    raise AssertionError(f"сводка — не лента: {feed['id']}")


def check():
    cfg = build.Config(password="p", lookback_days=10, compare_provider="off", compare_model="off")
    data = make_data()
    vault = build.Vault("p", None, 1000)
    w = FakeWriter()
    real_now = build._now
    build._now = lambda: NOW
    try:
        stats = build.run(cfg, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert stats["errors"] == 0 and stats.get("brief") == 1, data.state["last_run"]
        user = w.llm.calls[0]
        assert "GPT-6.2 Sol in Codex" in user and "Old news" not in user  # RSS — только свежее
        assert "Yesterday morning" not in user  # старше 24 часов
        assert "New feature from Anthropic" in user and "Neon rolled out" in user
        assert "@Google (https://x.com/Google/status/555)" in user  # ссылки AINews видны модели
        assert "Пост Карпатого" in user and "Andrej Karpathy" in user  # то, что дайджест отобрал за сутки
        it = data.items["brief-2026-12-07"]
        assert it["full"] == "plain" and it["source"] == "brief" and it["title_ru"].startswith("Gemini 4 Neon")
        assert it["url"] == "https://aidigestbot.netlify.app/#/p/brief-2026-12-07"
        saved = json.loads((data.root / "full" / "brief-2026-12-07.json").read_text())
        html = saved["plain"] and saved["html"]
        # нумерованный список по важности в порядке модели; пустые не выводятся; ссылки — только из материалов
        assert html.startswith("<p>Вот 2 главных события:</p><ol>"), html
        assert html.index("OpenAI перевела Codex на Sol.") < html.index("Google выкатила Neon"), html
        assert 'href="https://openai.com/index/sol-codex"' in html and "evil.example.com" not in html
        assert 'href="https://x.com/Google/status/555"' in html and "Как попробовать:</i> Обновите Codex." in html
        assert "<i>Справка:</i> Codex — помощник программиста OpenAI." in html and html.count("Справка") == 1
        assert "Быстрее и дешевле. Агенты дешевеют." in html
        assert "<h2>Новые приёмы</h2>" in html and html.endswith("<p><b>ИИ ушёл в поиск и код.</b></p>")
        assert [r["t"] for r in data.state["brief"]["recent"]] == ["OpenAI перевела Codex на Sol", "Google выкатила Neon в Поиск"]

        # через час — рано (раз в 4 часа); через 4 часа с теми же материалами модель не вызывается
        build._now = lambda: NOW + timedelta(hours=1)
        build.run(cfg, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert len(w.llm.calls) == 1
        build._now = lambda: NOW + timedelta(hours=4)
        build.run(cfg, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert len(w.llm.calls) == 1 and data.state["sections"]["brief"] == "2026-12-07T10:01:00Z"
        # появился новый материал — через 4 часа сводка переписывается; пункты последних суток не «уже было»
        data.items["x-2"] = {**data.items["willison-1"], "id": "x-2", "title_ru": "Новый пост", "added": "2026-12-07T12:00:00Z"}
        build._now = lambda: NOW + timedelta(hours=8)
        build.run(cfg, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert len(w.llm.calls) == 2 and "Уже было в прошлых сводках (не повторяй без нового поворота):\n—" in w.llm.calls[1]
        assert data.items["brief-2026-12-07"]["published"] == "2026-12-07T14:01:00Z"
        assert len(data.state["brief"]["recent"]) == 2  # пункты прежней версии заменены
        w.llm.calls.pop()
        build._now = lambda: NOW
        # по кнопке (BRIEF=force) — переписывается в тот же день
        cfg_force = build.Config(password="p", lookback_days=10, compare_provider="off", compare_model="off", brief_force=True)
        build.run(cfg_force, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert len(w.llm.calls) == 2
        w.llm.calls.pop()
        build._now = lambda: NOW + timedelta(days=1, hours=1)
        build.run(cfg, data, w, vault, fetch=no_fetch, brief_get=fake_get)
        assert len(w.llm.calls) == 2 and "2026-12-07: OpenAI перевела Codex на Sol" in w.llm.calls[1]

        # всё недоступно — сводки нет, ошибки нет, следующий прогон попробует снова
        data2 = make_data()
        data2.items = {}
        build._now = lambda: NOW
        build.run(cfg, data2, FakeWriter(), vault, fetch=no_fetch, brief_get=lambda u: (_ for _ in ()).throw(RuntimeError("down")))
        assert "brief-2026-12-07" not in data2.items and "last_date" not in data2.state["brief"]
        assert "brief" not in data2.state["sections"]
    finally:
        build._now = real_now


if __name__ == "__main__":
    check()
    print("СВОДКА ДНЯ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
