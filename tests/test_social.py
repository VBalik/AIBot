"""Вкладка «Мнения»: посты X по сводке AINews и посты Bluesky.

    python tests/test_social.py

Без сети и без настоящих моделей: лента latent.space, сервис встраивания X, API Bluesky и модель подменены.
"""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "digest"))

import build  # noqa: E402
import review  # noqa: E402
import social  # noqa: E402
from sources import SourceBook  # noqa: E402
import feeds  # noqa: E402

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def a(handle, sid, text=None):
    return (f'<a href="https://x.com/{handle}/status/{sid}?utm_source=latent.space&amp;utm_medium=ainews" '
            f'target="_blank">{text or "@" + handle}</a>')


# вёрстка выпуска AINews: h1-разделы, группы — <p><b>…</b></p>, в конце Top tweets с числом реакций
RECAP = f"""<div><h1>AI Twitter Recap</h1></div>
<div><p><b>Open models</b></p></div><div><ul>
 <li><p><b>Release</b>: Alibaba released {a("Alibaba_Qwen", 101, "Qwen4")} ({a("rasbt", 102)}).</p></li>
 <li><p><b>Eval</b>: scores ({a("rasbt", 102)}, {a("ArtificialAnlys", 103, "AA")}); cost ({a("ArtificialAnlys", 103, "AA")}).</p></li>
</ul></div>
<div><p><b>Opinions</b></p></div><div><ul>
 <li><p><b>Karpathy</b>: thoughts on agents ({a("karpathy", 104)}); echoed by ({a("karpathy", 104)}) and ({a("karpathy", 104)}).</p></li>
 <li><p><b>Once</b>: mentioned once ({a("someone", 105)}).</p></li>
</ul></div>
<div><p><b>Top tweets (by engagement)</b></p></div><div><ul>
 <li><p>{a("Alibaba_Qwen", 101, "Qwen4 open-weight release")} — 27.7K </p></li>
 <li><p>{a("sama", 106, "Altman on the next decade")} — 1.2M </p></li>
 <li><p>{a("deleted", 107, "A deleted post")} — 900 </p></li>
</ul></div><hr>
<div id="ai-reddit-recap"><h1>AI Reddit Recap</h1><p>{a("reddit", 999)} {a("reddit", 999)}</p></div>"""


def latent_feed() -> str:
    def item(title, link, days, content):
        return (f"<item><title>{title}</title><link>{link}</link><guid>{link}</guid>"
                f"<pubDate>{format_datetime(NOW - timedelta(days=days))}</pubDate>"
                f"<content:encoded><![CDATA[{content}]]></content:encoded></item>")
    items = (item("[AINews] Qwen4 is here", "https://www.latent.space/p/ainews-qwen4", 0, RECAP)
             + item("The Case for AI Systems Engineering", "https://www.latent.space/p/ai-systems", 0, "<p>essay</p>")
             + item("[AINews] Old issue", "https://www.latent.space/p/ainews-old", 9, RECAP))
    return ('<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
            f"<channel><title>Latent.Space</title>{items}</channel></rss>")


TWEETS = {
    "101": ("Qwen", "We release Qwen4-35B-A3B under Apache 2.0. "),
    "106": ("Sam Altman", "The next decade of AI will look nothing like the last one; "),
    "104": ("Andrej Karpathy", "Agents are the new IDE, and most people have not noticed yet. "),
    "103": ("Artificial Analysis", "Qwen4 scores 25 on our Intelligence Index. "),
    "102": ("Sebastian Raschka", "Gated DeltaNet in 30 of 40 layers, and three more things about it… "),  # длинный: X обрезал
    "108": ("Yann LeCun", "Regulation like this would only entrench incumbents and kill open models. "),
}


def oembed(url: str) -> str:
    sid = url.rsplit("/", 1)[-1]
    if sid not in TWEETS:
        raise RuntimeError("404 Not Found")  # пост удалён
    who, text = TWEETS[sid]
    html = (f'<blockquote class="twitter-tweet" data-dnt="true"><p lang="en" dir="ltr">{text}'
            f'<a href="https://t.co/abc">https://t.co/abc</a> <a href="https://t.co/pic">pic.twitter.com/pic</a></p>'
            f'&mdash; {who} (@h) <a href="https://x.com/h/status/{sid}?ref_src=twsrc%5Etfw">December 4, 2026</a></blockquote>\n')
    return json.dumps({"url": url, "author_name": who, "html": html, "provider_name": "X"})


def bsky_post(handle, rkey, text, hours, likes=0, reposts=0, quotes=0, reply=False, facets=None, name=None):
    record = {"text": text, "createdAt": (NOW - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")}
    if reply:
        record["reply"] = {"parent": {}}
    if facets:
        record["facets"] = facets
    return {"post": {"uri": f"at://did:plc:x/app.bsky.feed.post/{rkey}", "author": {"handle": handle, "displayName": name or handle},
                     "record": record, "likeCount": likes, "repostCount": reposts, "quoteCount": quotes}}


LONG_RU = "Модели рассуждений меняют всё: " + "мысль " * 20
BSKY = {
    "garymarcus.bsky.social": [
        bsky_post("garymarcus.bsky.social", "g1", "Scaling has hit a wall, and here is the evidence nobody wants to look at. " * 2,
                  hours=20, likes=400, reposts=60, quotes=20, name="Gary Marcus"),
        bsky_post("garymarcus.bsky.social", "g2", "Too fresh: just posted and nobody reacted yet, but it is long enough to count.",
                  hours=1, likes=900),
        bsky_post("garymarcus.bsky.social", "g3", "A reply in a thread that is long enough to be a post on its own, really.",
                  hours=10, likes=500, reply=True),
        {**bsky_post("someoneelse.bsky.social", "r1", "Reposted text from someone else that is long enough to be a post.",
                     hours=10, likes=999), "reason": {"$type": "app.bsky.feed.defs#reasonRepost"}},
        bsky_post("garymarcus.bsky.social", "g4", "Low engagement post that is long enough to be considered by the filter.",
                  hours=10, likes=3),
        bsky_post("garymarcus.bsky.social", "g5", "Old post from last week that is long enough to be considered by the filter.",
                  hours=24 * 7, likes=5000),
    ],
    "tedunderwood.com": [
        # репост Мелани Митчелл и цитата Чоллета: так находятся новые авторы
        {**bsky_post("melaniemitchell.bsky.social", "m1", "Reposted thought on abstraction and analogy in AI systems.",
                     hours=10, likes=50), "reason": {"$type": "app.bsky.feed.defs#reasonRepost"}},
        {"post": {**bsky_post("tedunderwood.com", "t1", "Quote with a short comment.", hours=10, likes=1)["post"],
                  "embed": {"$type": "app.bsky.embed.record#view",
                            "record": {"author": {"handle": "fchollet.bsky.social"}}}}},
        {**bsky_post("lowfollowers.bsky.social", "l1", "Reposted post by a small account about AI.", hours=10),
         "reason": {"$type": "app.bsky.feed.defs#reasonRepost"}},
    ],
    "emollick.bsky.social": [
        {**bsky_post("melaniemitchell.bsky.social", "m1", "Reposted thought on abstraction and analogy in AI systems.",
                     hours=10, likes=50), "reason": {"$type": "app.bsky.feed.defs#reasonRepost"}},
        {"post": {**bsky_post("emollick.bsky.social", "q1", "Quote", hours=10)["post"],
                  "embed": {"$type": "app.bsky.embed.recordWithMedia#view",
                            "record": {"record": {"author": {"handle": "fchollet.bsky.social"}}}}}},
        {**bsky_post("lowfollowers.bsky.social", "l1", "Reposted post by a small account about AI.", hours=10),
         "reason": {"$type": "app.bsky.feed.defs#reasonRepost"}},
        # второй пост того же дня — меньше реакций: от автора за день берётся один
        bsky_post("emollick.bsky.social", "e2", "Another long thought about AI in education and work, posted the same day.",
                  hours=8, likes=150, name="Ethan Mollick"),
        bsky_post("emollick.bsky.social", "e1", LONG_RU + " ссылка: example.com/l…", hours=8, likes=200, reposts=30,
                  name="Ethan Mollick",
                  facets=[{"index": {"byteStart": len((LONG_RU + " ссылка: ").encode()), "byteEnd": len((LONG_RU + " ссылка: example.com/l…").encode())},
                           "features": [{"$type": "app.bsky.richtext.facet#link", "uri": "https://example.com/long/path"}]}]),
    ],
}
GETS = []
PROFILES = {
    "melaniemitchell.bsky.social": {"followersCount": 27000, "displayName": "Melanie Mitchell",
                                    "description": "Professor at Santa Fe Institute. AI, cognitive science."},
    "fchollet.bsky.social": {"followersCount": 90000, "displayName": "François Chollet",
                             "description": "Deep learning, ARC Prize."},
    "lowfollowers.bsky.social": {"followersCount": 300, "displayName": "Small", "description": "AI fan"},
}


def fake_get(url: str) -> str:
    GETS.append(url)
    if "getProfiles" in url:
        actors = [unquote(x.split("=", 1)[1]) for x in url.split("?", 1)[1].split("&")]
        return json.dumps({"profiles": [{"handle": h, **PROFILES[h]} for h in actors if h in PROFILES]})
    if url == "https://www.latent.space/feed":
        return latent_feed()
    if url.startswith(social.OEMBED):
        return oembed(unquote(url[len(social.OEMBED):]))
    if "getAuthorFeed" in url:
        actor = unquote(url.split("actor=")[1].split("&")[0])
        if actor not in BSKY:
            raise RuntimeError("400 Profile not found")
        return json.dumps({"feed": BSKY[actor]})
    raise AssertionError(f"неожиданный запрос {url}")


def check_parse():
    tw = social.parse_recap(RECAP)
    # Top tweets по реакциям (1.2M > 27.7K > 900), затем процитированные несколько раз (karpathy 3, rasbt 2);
    # один раз упомянутые и ссылки из раздела Reddit — нет; метки utm срезаны
    # с 21.12.2026 и один раз упомянутые (в конце): кто из авторов годится, решает список авторитетов
    assert [t["h"] for t in tw] == ["sama", "Alibaba_Qwen", "deleted", "karpathy", "rasbt", "ArtificialAnlys", "someone"], tw
    assert social.recap_authors(RECAP) == {"sama": 1, "alibaba_qwen": 2, "deleted": 1, "karpathy": 3, "rasbt": 2,
                                           "artificialanlys": 2, "someone": 1}
    assert tw[0] == {"u": "https://x.com/sama/status/106", "h": "sama", "n": 1, "e": 1200000, "t": "Altman on the next decade"}
    assert tw[1]["e"] == 27700 and tw[1]["n"] == 2 and tw[3]["n"] == 3 and tw[3]["t"] == ""
    assert social.parse_recap("<p>no recap</p>") == []

    got = social.oembed_post(fake_get, "https://x.com/karpathy/status/104")
    assert got["who"] == "Andrej Karpathy"
    assert got["html"].startswith("<p>Agents are the new IDE") and "pic.twitter.com" not in got["html"], got
    assert '<a href="https://t.co/abc">' in got["html"] and "December 4" not in got["html"]
    assert social.oembed_post(fake_get, "https://x.com/deleted/status/107") is None

    # ссылки Bluesky — по байтовым смещениям facets (в тексте кириллица), сокращённый адрес — полным
    html = social.bsky_html(BSKY["emollick.bsky.social"][-1]["post"]["record"])
    assert '<a href="https://example.com/long/path">example.com/l…</a>' in html, html
    assert html.startswith("<p>Модели рассуждений")


class FakeLLM:
    name = "fake"
    models = {"translate": "fake-translate"}


class FakeWriter:
    """Модель: пост Qwen — анонс (6), Artificial Analysis — 5 (ниже порога), остальные — 8."""

    def __init__(self):
        self.llm = FakeLLM()
        self.variant = "fake"
        self.scored = []

    def score(self, post):
        assert post.text, post.url  # текст поста получен до оценки
        self.scored.append(post.url)
        assert "score_hint" in post.feed and post.feed["kind"] == "social"
        if "Intelligence Index" in post.text:
            return 5, "тест"
        return (6 if "Qwen4-35B" in post.text else 8), "тест"  # 6 — анонс: ниже порога раздела 7

    def abstract(self, post):
        cut = " (начало)" if post.meta.get("cut") else ""
        return {"title_ru": "Заголовок: " + post.feed["name"], "abstract_ru": "Пересказ своими словами." + cut}

    def translate(self, post):
        assert post.text
        return "<p>Перевод поста.</p>"


SEED = [f for f in feeds.SOCIAL]
for f in SEED:
    if f["id"] == "bluesky":
        f["accounts"] = ["garymarcus.bsky.social", "emollick.bsky.social", "tedunderwood.com", "gone.bsky.social"]
    if f["id"] == "xposts":
        # в тесте: «deleted» — авторитет (проверка поста без текста), Qwen — тоже (анонс с оценкой 6),
        # Artificial Analysis — аккаунт компании, «someone» — случайный автор
        f["authorities"] = ["sama", "karpathy", "rasbt", "deleted", "Alibaba_Qwen", "ArtificialAnlys"]
        f["orgs"] = ["ArtificialAnlys"]


def make_data():
    root = Path(tempfile.mkdtemp()) / "data"
    data = build.DataDir.__new__(build.DataDir)
    data.root = root
    (root / "full").mkdir(parents=True)
    data.state = {"version": 1, "posts": {}}
    data.crypto = None
    data.items = {}
    data.sources = SourceBook(root / "sources.json", seed=SEED)
    return data


def no_fetch(feed):
    raise AssertionError(f"соцсети не читаются как обычные ленты: {feed['id']}")


def check_run():
    cfg = build.Config(password="p", lookback_days=10, max_translations_per_run=1, compare_provider="off", compare_model="off")
    data = make_data()
    vault = build.Vault("p", None, 1000)
    w = FakeWriter()
    stats = build.run(cfg, data, w, vault, fetch=no_fetch, social_get=fake_get)
    assert stats["errors"] == 0, data.state["last_run"]
    items = {it["url"]: it for it in data.items.values()}
    # X: «deleted» без текста; AA (5) и анонс Qwen (6) ниже порога раздела 7; Альтман, Карпатый, Рашка — 8
    # компании и случайные авторы до модели не доходят
    assert not any("someone" in u or "ArtificialAnlys" in u for u in w.scored), w.scored
    x = sorted(u for u, it in items.items() if it["source"] == "xposts")
    assert x == ["https://x.com/karpathy/status/104", "https://x.com/rasbt/status/102", "https://x.com/sama/status/106"], x
    k = items["https://x.com/karpathy/status/104"]
    assert k["who"] == "Andrej Karpathy" and k["handle"] == "@karpathy" and k["net"] == "x" and "via" not in k, k
    # Bluesky: свежий (1 час), ответ, репост, слабый и старый — нет; кириллица и ссылки — да
    b = sorted(u for u, it in items.items() if it["source"] == "bluesky")
    assert b == ["https://bsky.app/profile/emollick.bsky.social/post/e1",
                 "https://bsky.app/profile/garymarcus.bsky.social/post/g1"], b
    g = items["https://bsky.app/profile/garymarcus.bsky.social/post/g1"]
    assert g["who"] == "Gary Marcus" and g["net"] == "bluesky", g
    # свежесть (19.12.2026): точное время поста, реакции и признак «очень цитируемый» (окно 36 ч вместо 24)
    assert not g["published"].endswith("T00:00:00Z") and g["published"] >= build._iso(NOW - timedelta(hours=24)), g
    sama = items["https://x.com/sama/status/106"]
    assert sama["eng"] == 1200000 and sama["hot"] is True, sama
    assert social.x_time("https://x.com/karpathy/status/1886192184808149383").isoformat().startswith("2025-02-02T23:17:15")
    assert social.x_time("https://x.com/h/status/104") is None
    # старые записи X получают точное время поста при следующем прогоне
    old = {"id": "x-old", "source": "xposts", "net": "x", "url": "https://x.com/karpathy/status/1886192184808149383",
           "published": "2025-02-02T00:00:00Z", "added": "2025-02-02T10:00:00Z", "title_ru": "t", "abstract": "a",
           "full": "ok", "score": 8, "words_en": 5}
    d2 = make_data()
    d2.items = {"x-old": dict(old)}
    build.run(cfg, d2, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get)
    assert d2.items["x-old"]["published"] == "2025-02-02T23:17:15Z", d2.items["x-old"]
    # короткие посты переводятся все, хотя лимит статей за прогон — один, и не тратят его
    assert all(it["full"] == "ok" for it in data.items.values()), {u: it["full"] for u, it in items.items()}
    statuses = {p["url"] if "url" in p else p["title"]: p["status"] for p in data.state["posts"].values()}
    assert "no_text" in statuses.values() and "skipped" in statuses.values(), statuses
    # в публичных данных — ссылки, имена и числа, но не тексты постов
    public = json.dumps(data.state, ensure_ascii=False) + json.dumps(list(data.items.values()), ensure_ascii=False)
    for _, text in TWEETS.values():
        assert text.strip() not in public
    assert "Scaling has hit a wall" not in public
    assert set(data.state["social"]["x"]) == {"https://www.latent.space/p/ainews-qwen4"}  # старый выпуск не разобран
    blob = json.loads((data.root / "full" / f"{k['id']}.json").read_text())
    assert "Перевод поста" in vault.decrypt_json(blob)["html"] and "Целиком" not in vault.decrypt_json(blob)["html"]
    # длинный пост X обрезан («…» и ссылка t.co): пересказ знает об этом, перевод честно назван началом
    r = items["https://x.com/rasbt/status/102"]
    assert r["cut"] is True and k["cut"] is False and r["abstract"].endswith("(начало)"), r
    rhtml = vault.decrypt_json(json.loads((data.root / "full" / f"{r['id']}.json").read_text()))["html"]
    assert "Это начало длинного поста" in rhtml and 'href="https://x.com/rasbt/status/102"' in rhtml, rhtml
    got = social.oembed_post(fake_get, "https://x.com/rasbt/status/102")
    assert got["cut"] and "t.co/abc" not in got["html"], got
    # пост, показанный до проверки обрезки, переписывается: новый пересказ и перевод с пометкой
    d3 = make_data()
    d3.items = {r["id"]: {**{x: v for x, v in r.items() if x != "cut"}, "abstract": "старый пересказ обрывка"}}
    build.run(cfg, d3, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get)
    r3 = d3.items[r["id"]]
    assert r3["cut"] is True and r3["abstract"].endswith("(начало)") and r3["full"] == "ok", r3

    # второй прогон: выпуск не разбирается заново, новые посты не оцениваются, текст X не запрашивается
    GETS.clear()
    w2 = FakeWriter()
    build.run(cfg, data, w2, vault, fetch=no_fetch, social_get=fake_get)
    assert w2.scored == [], w2.scored
    assert not any(u.startswith(social.OEMBED) for u in GETS), GETS
    assert data.state["last_run"]["errors"] == [] and data.state["last_run"]["stats"]["new"] == 0


def check_authorities_and_authors():
    # X: авторитет — из списка или тот, кого AINews цитировала в 4+ выпусках за 14 дней; компании — никогда
    feed = {"authorities": ["Karpathy"], "orgs": ["OpenAI"], "min_issues": 4}
    st = {"x": {f"i{n}": {"d": "2026-12-20T00:00:00Z", "tw": [], "a": {"frequent": 1, "openai": 5}} for n in range(4)}}
    st["x"]["i0"]["a"]["rare"] = 3  # много ссылок, но в одном выпуске
    assert social.Social(st, get=fake_get).x_authorities(feed) == {"karpathy", "frequent"}
    # старые выпуски без поля «a» — авторы из кандидатов
    st2 = {"x": {f"i{n}": {"d": "2026-12-20T00:00:00Z", "tw": [{"h": "Someone", "n": 1}]} for n in range(4)}}
    assert "someone" in social.Social(st2, get=fake_get).x_authorities(feed)

    # лимит на автора: не чаще раза в 20 часов, не больше трёх за неделю, не больше трёх попыток модели за сутки
    now = NOW
    hist = {"@m": [(now - timedelta(hours=5), True)]}
    assert build.author_busy(hist, "@M", now, now) == "gap"
    assert build.author_busy(hist, "@m", now + timedelta(hours=21), now) is None
    hist = {"@m": [(now - timedelta(days=d), True) for d in (1, 2, 3)]}
    assert build.author_busy(hist, "@m", now, now) == "week"
    hist = {"@m": [(now - timedelta(hours=h), False) for h in (1, 2, 3)]}
    assert build.author_busy(hist, "@m", now, now) == "tries"
    assert build.author_busy(hist, "@other", now, now) is None


def check_author_limit_and_discovery():
    cfg = build.Config(password="p", lookback_days=10, max_translations_per_run=1, compare_provider="off", compare_model="off",
                       sections_force=True)  # каждый прогон — все разделы
    data = make_data()
    vault = build.Vault("p", None, 1000)
    build.run(cfg, data, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get)
    # найдены новые авторы: Митчелл и Чоллета репостят/цитируют двое из списка; у маленького аккаунта мало подписчиков
    bs = data.state["social"]["bsky"]
    assert set(bs["auto"]) == {"melaniemitchell.bsky.social", "fchollet.bsky.social"}, bs["auto"]
    assert bs["auto"]["fchollet.bsky.social"]["by"] == ["emollick.bsky.social", "tedunderwood.com"]
    assert "lowfollowers.bsky.social" in bs["rejected"]
    # в публичных данных — только ручки и числа
    assert "abstraction and analogy" not in json.dumps(data.state)

    # следующий прогон: новых авторов читают, профили раньше чем через сутки снова не запрашивают
    BSKY["melaniemitchell.bsky.social"] = [
        bsky_post("melaniemitchell.bsky.social", "mm1", "Analogy-making remains the core unsolved problem in AI, and here is why: models still fail on novel tasks.",
                  hours=9, likes=300, name="Melanie Mitchell")]
    # у Моллика новый, ещё более обсуждаемый пост через 2 часа после показанного — в раздел не идёт
    BSKY["emollick.bsky.social"].append(
        bsky_post("emollick.bsky.social", "e3", "A third long thought about AI agents in organisations, very popular.",
                  hours=7, likes=900, name="Ethan Mollick"))
    GETS.clear()
    w = FakeWriter()
    build.run(cfg, data, w, vault, fetch=no_fetch, social_get=fake_get)
    assert any("melaniemitchell.bsky.social" in u for u in GETS if "getAuthorFeed" in u)
    assert not any("getProfiles" in u for u in GETS), GETS
    assert "https://bsky.app/profile/melaniemitchell.bsky.social/post/mm1" in w.scored, w.scored
    assert not any("emollick" in u for u in w.scored), w.scored
    shown = [it for it in data.items.values() if it.get("handle") == "@emollick.bsky.social"]
    assert len(shown) == 1, shown
    assert data.state["posts"][shown[0]["id"]]["handle"] == "@emollick.bsky.social"

    # авто-автор без заметных постов месяц — выбывает
    bs["auto"]["fchollet.bsky.social"]["added"] = "2026-01-01T00:00:00Z"
    bs["auto"]["fchollet.bsky.social"].pop("good", None)
    build.run(cfg, data, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get)
    assert "fchollet.bsky.social" not in bs["auto"] and "melaniemitchell.bsky.social" in bs["auto"]
    del BSKY["melaniemitchell.bsky.social"]
    BSKY["emollick.bsky.social"].pop()


def check_grok():
    # выборка Grok: свежая — берётся; компании, уже пришедшее из AINews, кривые ссылки и повторы — нет
    cfg = build.Config(password="p", lookback_days=10, max_translations_per_run=1, compare_provider="off", compare_model="off")
    data = make_data()
    vault = build.Vault("p", None, 1000)
    picks = {"at": build._iso(NOW - timedelta(hours=1)), "posts": [
        {"url": "https://x.com/ylecun/status/108", "handle": "ylecun", "likes": 3193, "replies": 73, "reposts": 570,
         "quotes": 29, "why": "LeCun против регулирования"},
        {"url": "https://x.com/ylecun/status/108?s=20", "handle": "ylecun"},          # повтор
        {"url": "https://x.com/OpenAI/status/109", "handle": "OpenAI", "likes": 35000},  # компания (в orgs)
        {"url": "https://x.com/karpathy/status/104", "handle": "karpathy"},           # уже есть в AINews
        {"url": "https://twitter.com/i/web/status/abc", "handle": "x"},               # не ссылка на пост
        {"url": "https://x.com/ghost/status/110", "handle": "ghost", "likes": "много"},  # выдуманная: X не отдаст текст
    ]}
    for f in data.sources.active():
        if f["id"] == "xposts":
            f["orgs"] = ["ArtificialAnlys", "OpenAI"]
    w = FakeWriter()
    build.run(cfg, data, w, vault, fetch=no_fetch, social_get=fake_get, grok=picks)
    grok_scored = [u for u in w.scored if u.rsplit("/", 1)[-1] in ("108", "109", "110")]
    assert grok_scored == ["https://x.com/ylecun/status/108"], w.scored
    lecun = next(it for it in data.items.values() if it["url"] == "https://x.com/ylecun/status/108")
    assert lecun["who"] == "Yann LeCun" and lecun["found"] == "grok" and lecun["eng"] == 3193 + 1140 + 87 + 146, lecun
    assert "Regulation like this" not in json.dumps(data.state) + json.dumps(list(data.items.values()))
    assert sum(1 for p in data.state["posts"].values() if p.get("status") == "no_text" and "ghost" in p["title"]) == 1
    # большая выборка: из одной выборки Grok модель смотрит до 25 постов (у сводки AINews — до 10)
    for n in range(200, 230):
        TWEETS[str(n)] = (f"Author {n}", f"Opinion number {n} about where AI is going next year. ")
    big = {"at": build._iso(NOW - timedelta(minutes=30)),
           "posts": [{"url": f"https://x.com/author{n}/status/{n}", "likes": 100} for n in range(200, 230)]}
    w3 = FakeWriter()
    build.run(build.Config(password="p", lookback_days=10, max_translations_per_run=1, compare_provider="off",
                           compare_model="off", sections_force=True), data, w3, vault, fetch=no_fetch,
              social_get=fake_get, grok=big)
    assert len([u for u in w3.scored if "/author" in u]) == 25, len(w3.scored)
    for n in range(200, 230):
        del TWEETS[str(n)]
    # устаревшая выборка (старше окна раздела) не читается
    soc = social.Social({"x": {}}, get=fake_get)
    old = {**picks, "at": build._iso(NOW - timedelta(days=5))}
    assert soc.grok_candidates({"orgs": []}, old, NOW - timedelta(days=3)) == []
    assert soc.grok_candidates({"orgs": []}, None, NOW) == [] and soc.grok_candidates({}, {"at": "x"}, NOW) == []

    # файл выборки — из ветки grok; нет файла — None
    import httpx
    url = "https://raw.githubusercontent.com/VBalik/AIBot/grok/picks.json"

    def get(u):
        if u == url:
            return json.dumps(picks)
        raise httpx.HTTPStatusError("404", request=httpx.Request("GET", u), response=httpx.Response(404))
    assert social.load_picks(url, get) == picks
    assert social.load_picks(url + ".none", get) is None
    assert build.GROK_PICKS_URL == url


def check_grok_min_score():
    # у постов из выборки Grok свой порог (grok_min_score), у остальных — min_score ленты
    from types import SimpleNamespace
    feed = {"min_score": 7, "grok_min_score": 6}
    grok = SimpleNamespace(meta={"found": "grok"}, feed=feed)
    ainews = SimpleNamespace(meta={}, feed=feed)
    assert build.feed_min_score(feed, grok) == 6
    assert build.feed_min_score(feed, ainews) == 7
    assert build.feed_min_score({"min_score": 7}, grok) == 7


def check_grok_full_texts():
    # полный текст длинного поста приходит от Grok зашифрованным; берётся, только если начинается как у X
    cfg = build.Config(password="p", lookback_days=10, max_translations_per_run=1, compare_provider="off", compare_model="off")
    vault = build.Vault("p", None, 1000)
    full = ("Gated DeltaNet in 30 of 40 layers, and three more things about it: speed, memory and quality. "
            "Here is the rest of the long post that X does not show.\n\nSecond paragraph https://example.com/x")
    picks = {"at": build._iso(NOW), "posts": [], "texts": vault.encrypt_json({"102": full})}
    assert social.picks_texts(picks, vault.decrypt_json) == {"102": full}
    assert social.picks_texts({"texts": {"iv": "AAAA", "ct": "AAAA"}}, vault.decrypt_json) == {}  # чужой шифр
    assert social.matches_start(full, "<p>Gated DeltaNet in 30 of 40 layers, and three more things about it… </p>")
    assert not social.matches_start("Totally different words here, nothing alike at all in this post text.",
                                    "<p>Gated DeltaNet in 30 of 40 layers, and three more things about it… </p>")
    data = make_data()
    build.run(cfg, data, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get, grok=picks)
    r = next(it for it in data.items.values() if it["url"] == "https://x.com/rasbt/status/102")
    html = vault.decrypt_json(json.loads((data.root / "full" / f"{r['id']}.json").read_text()))["html"]
    assert r["cut"] is False and not r["abstract"].endswith("(начало)") and "Это начало" not in html, r
    # текст Grok не совпал с началом у X — остаётся честная пометка «начало»
    bad = {**picks, "texts": vault.encrypt_json({"102": "Something Grok made up instead of the post, long enough to check."})}
    d2 = make_data()
    build.run(cfg, d2, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get, grok=bad)
    r2 = next(it for it in d2.items.values() if it["url"] == "https://x.com/rasbt/status/102")
    assert r2["cut"] is True, r2
    # уже показанный обрывок переписывается, когда Grok присылает полный текст
    cfg.sections_force = True  # следующий прогон раздела (иначе он через 2 часа)
    build.run(cfg, d2, FakeWriter(), vault, fetch=no_fetch, social_get=fake_get, grok=picks)
    r3 = d2.items[r2["id"]]
    assert r3["cut"] is False and r3["full"] == "ok" and not r3["abstract"].endswith("(начало)"), r3
    # открытый текст поста в публичные данные не попадает
    public = json.dumps(d2.state, ensure_ascii=False) + json.dumps(list(d2.items.values()), ensure_ascii=False)
    assert "Second paragraph" not in public


def check_review_kinds():
    # пересмотр источников не ломается на разделе «Мнения» и не трогает его
    assert review.KIND_RU["social"] == "мнения"
    data = make_data()
    assert all(s["kind"] == "social" for s in data.sources.active())


if __name__ == "__main__":
    check_parse()
    check_run()
    check_authorities_and_authors()
    check_author_limit_and_discovery()
    check_grok()
    check_grok_min_score()
    check_grok_full_texts()
    check_review_kinds()
    print("МНЕНИЯ (X ЧЕРЕЗ AINEWS И BLUESKY): ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
