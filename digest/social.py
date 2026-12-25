"""Мнения: самые обсуждаемые посты об ИИ из X и Bluesky (просьба Валерия 07.12.2026).

Вкладка «Мнения» (на странице — первая, левее «Новостей»). Два источника, оба бесплатные:

X — через AINews. API X платный ($0,005 за пост), поэтому посты отбирает ежедневная сводка AINews
(latent.space, она уже среди источников): в разделе «AI Twitter Recap» около 80–100 ссылок на посты в X,
а в конце — «Top tweets (by engagement)» с числом реакций. Кандидаты выпуска: сначала посты из «Top tweets»
по убыванию реакций, потом те, на которые сводка сослалась несколько раз. Текст поста берётся у самого X
через его открытый сервис встраивания (publish.twitter.com/oembed: без ключа и без лимита). Длинные посты
X отдаёт там обрезанными («…») — тогда остаётся ссылка на оригинал.

Bluesky — открытый API (public.api.bsky.app, без ключа): свежие посты (без ответов и репостов) людей из
списка `accounts`; кандидаты — посты не моложе `min_age_hours` (реакции успели набраться), по убыванию
реакций: лайки + 2 × репосты + 3 × цитаты; от каждого автора — один пост за день.

Тексты постов в state.json не хранятся (ветка публичная): там только ссылки, имена и числа; текст
запрашивается заново, когда он нужен (оценка, перевод). Дальше посты идут обычным путём: оценка моделью
(`score_hint` — что ценно в этом разделе), абстракт (`abstract_hint` — короткий пересказ своими словами,
он открыт всем) и полный перевод под паролем, как у статей.
"""
from __future__ import annotations

import html as htmlmod
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("digest.social")

UA = {"User-Agent": "Mozilla/5.0 (ai-digest; personal RSS reader)"}
OEMBED = "https://publish.twitter.com/oembed?omit_script=1&dnt=true&url="
BSKY = "https://public.api.bsky.app/xrpc/"
KEEP_DAYS = 14
MAX_PER_ISSUE_CANDIDATES = 40   # кандидатов из выпуска; дальше их фильтрует список авторитетов (x_authorities)
AUTO_CHECK_HOURS = 20           # Bluesky: новых авторов ищем не чаще раза в сутки
AUTO_KEEP_DAYS = 30             # авто-автор без заметных постов за 30 дней выбывает
CITE_DAYS = 14                  # окно, в котором считаются цитирования и упоминания
GROK_MAX = 30                   # постов из одной выборки Grok
STATUS_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/(\w{1,15})/status/(\d+)")
ENGAGEMENT_RE = re.compile(r"[—–-]\s*([\d.,]+)\s*([KkMm]?)\s*$")


def http_get(url: str) -> str:
    r = httpx.get(url, timeout=40, follow_redirects=True, headers=UA)
    r.raise_for_status()
    return r.text


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _day(d: datetime) -> datetime:
    return d.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _number(value: str, suffix: str) -> int:
    n = float(value.replace(",", ""))
    return int(round(n * {"k": 1e3, "m": 1e6}.get(suffix.lower(), 1)))


# ---------------------------------------------------------------------------
# X через AINews
# ---------------------------------------------------------------------------

def parse_recap(content: str) -> list[dict]:
    """Кандидаты из раздела «AI Twitter Recap» выпуска AINews: [{u, h, n, e, t}] в порядке важности.
    n — сколько раз сводка сослалась на пост, e — реакции из «Top tweets (by engagement)», t — подпись сводки.
    Порядок: Top tweets по реакциям, затем процитированные несколько раз, затем остальные (по месту в сводке):
    кто из авторов авторитетен, решает x_authorities, поэтому кандидатов берётся с запасом."""
    items = _recap_stats(content)
    top = sorted((s for s in items if s["e"]), key=lambda s: -s["e"])
    cited = sorted((s for s in items if not s["e"] and s["n"] >= 2), key=lambda s: (-s["n"], s["i"]))
    rest = [s for s in items if not s["e"] and s["n"] < 2]
    return [{k: v for k, v in s.items() if k != "i"} for s in (top + cited + rest)[:MAX_PER_ISSUE_CANDIDATES]]


def recap_authors(content: str) -> dict[str, int]:
    """Все авторы постов, на которые сослалась сводка: {ник в нижнем регистре: число ссылок}.
    По ним видно, кого в X обсуждают постоянно (x_authorities)."""
    out: dict[str, int] = {}
    for s in _recap_stats(content):
        h = s["h"].lower()
        out[h] = out.get(h, 0) + s["n"]
    return out


def _recap_stats(content: str) -> list[dict]:
    soup = BeautifulSoup(content or "", "html.parser")
    start = next((h for h in soup.find_all(["h1", "h2"]) if "twitter recap" in h.get_text().lower()), None)
    if start is None:
        return []
    level = start.name
    stats: dict[str, dict] = {}
    order: list[str] = []
    in_top = False
    for el in start.find_all_next():
        if el.name in ("h1", "h2") and el.name <= level and el is not start:
            break  # следующий раздел (Reddit, Discord)
        if el.name == "p" and el.find("b") and el.get_text(strip=True) == el.find("b").get_text(strip=True):
            in_top = "top tweets" in el.get_text().lower()  # подзаголовок группы
            continue
        if el.name != "a":
            continue
        m = STATUS_RE.match(el.get("href", ""))
        if not m:
            continue
        handle, sid = m.group(1), m.group(2)
        s = stats.get(sid)
        if s is None:
            s = stats[sid] = {"u": f"https://x.com/{handle}/status/{sid}", "h": handle, "n": 0, "e": 0, "t": "", "i": len(order)}
            order.append(sid)
        s["n"] += 1
        if in_top:
            li = el.find_parent("li")
            tail = li.get_text(" ", strip=True) if li else ""
            em = ENGAGEMENT_RE.search(tail)
            if em:
                s["e"] = max(s["e"], _number(em.group(1), em.group(2)))
            label = el.get_text(" ", strip=True)
            if label and not label.startswith("@"):
                s["t"] = label[:120]
    return list(stats.values())


def oembed_post(get, url: str) -> dict | None:
    """Текст поста X из сервиса встраивания: {html, who}; None — пост удалён, закрыт или сервис не ответил."""
    try:
        data = json.loads(get(OEMBED + quote(url, safe="")))
    except Exception as exc:  # noqa: BLE001
        log.info("Пост X не получен (%s): %s", url, exc)
        return None
    soup = BeautifulSoup(data.get("html") or "", "html.parser")
    p = soup.find("p")
    if p is None:
        return None
    for a in p.find_all("a"):
        text = a.get_text(strip=True)
        if text.startswith("pic.twitter.com") or text.startswith("pic.x.com"):
            a.decompose()  # картинка или видео: на странице их нет, ссылка на оригинал рядом
        else:
            a.attrs = {"href": a.get("href", "")}
    for tag in p.find_all(True):
        if tag.name not in ("a", "br"):
            tag.unwrap()
    cut = _cut_tail(p)
    body = p.decode_contents().strip()
    if not BeautifulSoup(body, "html.parser").get_text(strip=True):
        return None
    return {"html": f"<p>{body}</p>", "who": (data.get("author_name") or "").strip(), "cut": cut}


def _cut_tail(p) -> bool:
    """Длинный пост X отдаёт обрезанным: текст кончается «…», за ним ссылка t.co на сам пост.
    Ссылку убираем (она ведёт на оригинал, а он и так рядом) и сообщаем, что пост неполный."""
    links = p.find_all("a")
    last = links[-1] if links else None
    if last is not None and "t.co/" in last.get("href", "") and not (last.next_sibling or "").strip() \
            and str(last.previous_sibling or "").rstrip().endswith(("…", "...")):
        last.decompose()
    text = p.get_text(" ", strip=True)
    return text.endswith(("…", "..."))


# ---------------------------------------------------------------------------
# Bluesky
# ---------------------------------------------------------------------------

def bsky_html(record: dict) -> str:
    """Текст поста Bluesky в HTML: ссылки из facets (в тексте они бывают сокращены), переносы строк."""
    text = record.get("text") or ""
    raw = text.encode("utf-8")
    links = []
    for f in record.get("facets") or []:
        uri = next((x.get("uri") for x in f.get("features", []) if x.get("$type", "").endswith("#link")), None)
        idx = f.get("index") or {}
        if uri and 0 <= idx.get("byteStart", -1) < idx.get("byteEnd", -1) <= len(raw):
            links.append((idx["byteStart"], idx["byteEnd"], uri))
    out, pos = [], 0
    for a, b, uri in sorted(links):
        if a < pos:
            continue
        out.append(htmlmod.escape(raw[pos:a].decode("utf-8", "replace")))
        out.append(f'<a href="{htmlmod.escape(uri, quote=True)}">{htmlmod.escape(raw[a:b].decode("utf-8", "replace"))}</a>')
        pos = b
    out.append(htmlmod.escape(raw[pos:].decode("utf-8", "replace")))
    body = "".join(out).strip().replace("\n\n", "</p><p>").replace("\n", "<br>")
    return f"<p>{body}</p>" if body else ""


def bsky_url(post: dict) -> str:
    rkey = post["uri"].rsplit("/", 1)[-1]
    return f"https://bsky.app/profile/{post['author']['handle']}/post/{rkey}"


def bsky_engagement(post: dict) -> int:
    """Насколько пост обсуждают: лайки + 2 × репосты + 3 × цитаты + 2 × ответы."""
    return (int(post.get("likeCount") or 0) + 2 * int(post.get("repostCount") or 0)
            + 3 * int(post.get("quoteCount") or 0) + 2 * int(post.get("replyCount") or 0))


# ---------------------------------------------------------------------------

class Social:
    """Кандидаты вкладки «Мнения». state — state.json["social"]: разобранные выпуски AINews {ссылка: {d, tw}}."""

    def __init__(self, state: dict, get=None):
        self.state = state
        self.state.setdefault("x", {})
        self.get = get or http_get

    # --- X -----------------------------------------------------------------
    def refresh_x(self, feed: dict, since: datetime) -> None:
        """Разбирает новые выпуски AINews из ленты latent.space (каждый — один раз)."""
        import feedparser
        parsed = feedparser.parse(self.get(feed["url"]))
        issues = self.state["x"]
        for e in parsed.entries:
            title = e.get("title", "")
            link = e.get("link", "")
            if not re.match(r"^\s*\[AINews\]", title) or not link or link in issues:
                continue
            try:
                date = parsedate_to_datetime(e.get("published", "")).astimezone(timezone.utc)
            except Exception:  # noqa: BLE001
                continue
            if date < since:
                continue
            content = (e.get("content") or [{}])[0].get("value", "") or e.get("summary", "")
            issues[link] = {"d": date.isoformat(timespec="seconds").replace("+00:00", "Z"), "tw": parse_recap(content),
                            "a": recap_authors(content)}
            log.info("AINews %s: %d кандидатов из X", date.date(), len(issues[link]["tw"]))
        old = (_now() - timedelta(days=KEEP_DAYS)).isoformat()
        for link in [k for k, v in issues.items() if v["d"] < old]:
            del issues[link]

    def x_authorities(self, feed: dict) -> set[str]:
        """Кого в X считать авторитетом (ники в нижнем регистре): начальный список `authorities` из feeds.py
        плюс те, на чьи посты AINews ссылалась не меньше чем в `min_issues` выпусках за 14 дней — то есть кого
        обсуждают постоянно. Аккаунты компаний и продуктов (`orgs`) — не авторы мнений, их нет в списке."""
        orgs = {h.lower() for h in feed.get("orgs", [])}
        seen: dict[str, int] = {}
        for issue in self.state["x"].values():
            authors = issue.get("a") or {tw["h"].lower(): tw.get("n", 1) for tw in issue["tw"]}
            for h in authors:
                seen[h] = seen.get(h, 0) + 1
        frequent = {h for h, n in seen.items() if n >= feed.get("min_issues", 4)}
        return ({h.lower() for h in feed.get("authorities", [])} | frequent) - orgs

    def x_candidates(self, feed: dict, since: datetime) -> list[tuple[datetime, dict]]:
        """Посты авторитетных авторов из свежих выпусков AINews (остальные — компании, политики, случайные
        аккаунты с вирусным постом — в «Мнения» не идут, модель на них не тратится)."""
        allowed = self.x_authorities(feed) if feed.get("authorities") else None
        out = []
        for link, issue in sorted(self.state["x"].items(), key=lambda kv: kv[1]["d"], reverse=True):
            date = datetime.fromisoformat(issue["d"].replace("Z", "+00:00"))
            if date < since:
                continue
            for tw in issue["tw"]:
                if allowed is None or tw["h"].lower() in allowed:
                    out.append((date, tw))
        return out

    # --- X через Grok (выборка с Mac Валерия, 21.12.2026) ----------------------
    def grok_candidates(self, feed: dict, picks: dict | None, since: datetime) -> list[tuple[datetime, dict]]:
        """Посты из выборки Grok (picks.json в ветке grok репозитория AIBot; его дважды в день пишет
        Grok Build на Mac Валерия): {at, posts: [{url, handle, name, likes, replies, reposts, quotes, why}]}.
        Grok сам отбирает самые обсуждаемые посты авторитетных людей; здесь — проверка ссылок, без аккаунтов
        компаний и без постов, которые уже пришли из сводки AINews. Текст поста сервер потом берёт у самого X
        (oEmbed), так что выдуманная ссылка отсеется как пост без текста."""
        if not picks or not isinstance(picks.get("posts"), list):
            return []
        try:
            at = datetime.fromisoformat(str(picks.get("at", "")).replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return []
        if at < since:
            return []
        orgs = {h.lower() for h in feed.get("orgs", [])}
        ainews = {tw["u"].rsplit("/", 1)[-1] for issue in self.state["x"].values() for tw in issue["tw"]}
        out, seen = [], set()
        for p in picks["posts"][:GROK_MAX]:
            m = STATUS_RE.match(str(p.get("url", "")))
            if not m or m.group(1).lower() in orgs or m.group(2) in ainews or m.group(2) in seen:
                continue
            seen.add(m.group(2))
            num = lambda k: int(p.get(k) or 0) if str(p.get(k) or 0).isdigit() else 0  # noqa: E731
            e = num("likes") + 2 * num("reposts") + 3 * num("quotes") + 2 * num("replies")
            out.append((at, {"u": f"https://x.com/{m.group(1)}/status/{m.group(2)}", "h": m.group(1), "e": e,
                             "t": str(p.get("why") or "")[:120], "grok": True}))
        return out

    # --- Bluesky -------------------------------------------------------------
    def bsky_accounts(self, feed: dict) -> list[str]:
        """Начальный список из feeds.py и авторы, найденные автоматически (bsky_discover)."""
        auto = self.state.get("bsky", {}).get("auto", {})
        base = list(feed.get("accounts", []))
        return base + [h for h in auto if h not in base]

    def bsky_candidates(self, feed: dict, since: datetime) -> list[dict]:
        """Свежие посты людей из списка: не ответы и не репосты, не моложе min_age_hours, по убыванию реакций.
        Заодно запоминает, кого эти люди репостят и цитируют, — так находятся новые авторитетные авторы."""
        min_age = timedelta(hours=feed.get("min_age_hours", 6))
        now = _now()
        found = []
        bs = self.state.setdefault("bsky", {})
        cites = bs.setdefault("cites", {})
        auto = bs.setdefault("auto", {})
        accounts = self.bsky_accounts(feed)
        for actor in accounts:
            try:
                data = json.loads(self.get(f"{BSKY}app.bsky.feed.getAuthorFeed?actor={quote(actor)}"
                                           f"&filter=posts_no_replies&limit=30"))
            except Exception as exc:  # noqa: BLE001
                log.info("Bluesky %s недоступен: %s", actor, exc)
                continue
            for item in data.get("feed", []):
                cited = _bsky_cited(item)
                if cited and cited != actor:
                    cites.setdefault(cited, {})[actor] = _iso(now)
                if item.get("reason"):  # репост чужого поста
                    continue
                post = item.get("post") or {}
                record = post.get("record") or {}
                if record.get("reply") or post.get("author", {}).get("handle") != actor:
                    continue
                try:
                    created = datetime.fromisoformat(record["createdAt"].replace("Z", "+00:00")).astimezone(timezone.utc)
                except Exception:  # noqa: BLE001
                    continue
                if created < since or now - created < min_age:
                    continue
                html = bsky_html(record)
                ext = ((post.get("embed") or {}).get("external") or {})
                if ext.get("uri") and ext.get("title"):
                    html += f'<p><a href="{htmlmod.escape(ext["uri"], quote=True)}">{htmlmod.escape(ext["title"])}</a></p>'
                found.append({"u": bsky_url(post), "h": actor, "who": (post["author"].get("displayName") or actor).strip(),
                              "e": bsky_engagement(post), "d": created, "html": html})
        floor = feed.get("min_engagement", 0)
        for f in found:  # авто-автор жив, пока у него бывают заметные посты
            if f["h"] in auto and f["e"] >= floor:
                auto[f["h"]]["good"] = _iso(now)
        self.bsky_discover(feed, accounts)
        # самые активные (Моллик пишет по десятку постов в день) не должны занимать все места: у каждого автора
        # за день — только его самый обсуждаемый пост
        best, seen = [], set()
        for f in sorted((f for f in found if f["e"] >= floor), key=lambda f: -f["e"]):
            key = (f["h"], f["d"].date())
            if key not in seen:
                seen.add(key)
                best.append(f)
        return best


    def bsky_discover(self, feed: dict, accounts: list[str]) -> None:
        """Пополняет список Bluesky раз в сутки: автор, которого за 14 дней репостнули или процитировали не меньше
        `discover_min_cites` разных людей из списка, у которого не меньше `discover_min_followers` подписчиков и
        в профиле есть слова об ИИ, попадает в `state.social.bsky.auto`. Авто-автор без заметных постов
        (реакции ≥ min_engagement) за 30 дней выбывает. Всего авто-авторов — не больше `discover_max`."""
        bs = self.state["bsky"]
        now = _now()
        old = _iso(now - timedelta(days=CITE_DAYS))
        cites = bs["cites"]
        for h in list(cites):
            cites[h] = {m: t for m, t in cites[h].items() if t >= old}
            if not cites[h]:
                del cites[h]
        auto = bs["auto"]
        stale = _iso(now - timedelta(days=AUTO_KEEP_DAYS))
        for h in [h for h, a in auto.items() if max(a.get("good", ""), a["added"]) < stale]:
            log.info("Bluesky: %s выбывает из списка — месяц без заметных постов", h)
            del auto[h]
        if bs.get("checked", "") > _iso(now - timedelta(hours=AUTO_CHECK_HOURS)):
            return
        bs["checked"] = _iso(now)
        known = set(accounts) | set(bs.setdefault("rejected", {}))
        need = feed.get("discover_min_cites", 2)
        pending = sorted((h for h, by in cites.items() if len(by) >= need and h not in known),
                         key=lambda h: -len(cites[h]))[:25]
        room = feed.get("discover_max", 40) - len(auto)
        if not pending or room <= 0:
            return
        try:
            data = json.loads(self.get(f"{BSKY}app.bsky.actor.getProfiles?" + "&".join(f"actors={quote(h)}" for h in pending)))
        except Exception as exc:  # noqa: BLE001
            log.info("Bluesky: профили кандидатов не получены: %s", exc)
            return
        for p in data.get("profiles", []):
            h = p.get("handle")
            if h not in pending:
                continue
            text = f"{p.get('displayName', '')} {p.get('description', '')}"
            if p.get("followersCount", 0) >= feed.get("discover_min_followers", 5000) and AI_WORDS.search(text) and room > 0:
                auto[h] = {"added": _iso(now), "by": sorted(cites[h]), "followers": p.get("followersCount", 0),
                           "who": (p.get("displayName") or h).strip()}
                room -= 1
                log.info("Bluesky: новый автор %s (%s) — его цитируют %s", h, auto[h]["who"], ", ".join(auto[h]["by"]))
            else:
                bs["rejected"][h] = _iso(now)  # не проверяем снова 30 дней
        bs["rejected"] = {h: t for h, t in bs["rejected"].items() if t >= stale}


AI_WORDS = re.compile(r"\b(AI|A\.I\.|ML|LLMs?|NLP|machine learning|deep learning|neural|artificial intelligence|"
                      r"robotics?|computer scien\w*|data scien\w*|alignment|interpretability|tech\w*|research\w*|"
                      r"OpenAI|Anthropic|DeepMind|ИИ)\b", re.I)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _bsky_cited(item: dict) -> str | None:
    """Чей пост этот элемент ленты репостит или цитирует (ручка автора), иначе None."""
    post = item.get("post") or {}
    if item.get("reason"):
        return (post.get("author") or {}).get("handle")
    embed = post.get("embed") or {}
    rec = embed.get("record") or {}
    if "recordWithMedia" in embed.get("$type", ""):
        rec = rec.get("record") or {}
    return (rec.get("author") or {}).get("handle")


def load_picks(url: str, get=None) -> dict | None:
    """Выборка Grok (picks.json); нет файла — None."""
    try:
        return json.loads((get or http_get)(url))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return None
        raise


URL_RE = re.compile(r"https?://\S+")


def _norm(text: str) -> str:
    """Для сверки текстов: без ссылок (X сокращает их до t.co), «…», регистра и лишних пробелов."""
    text = URL_RE.sub(" ", htmlmod.unescape(text)).replace("…", " ").replace("...", " ")
    return re.sub(r"\W+", " ", text.lower()).strip()


def matches_start(full: str, start_html: str) -> bool:
    """Полный текст поста от Grok годится, только если он начинается так же, как начало поста, которое
    отдал сам X (oEmbed): так ловится и пересказ вместо дословного текста, и чужой пост."""
    head = _norm(BeautifulSoup(start_html, "html.parser").get_text(" "))
    body = _norm(full)
    if len(head) < 40 or len(body) <= len(head):
        return False
    head = head.rsplit(" ", 1)[0]  # последнее слово X мог оборвать
    return body.startswith(head)


def text_html(text: str) -> str:
    """Простой текст поста в HTML: абзацы по пустым строкам, переносы, ссылки кликабельны."""
    out = []
    for para in re.split(r"\n\s*\n", text.strip()):
        esc = htmlmod.escape(para.strip())
        esc = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', esc)
        out.append("<p>" + esc.replace("\n", "<br>") + "</p>")
    return "".join(out)


def picks_texts(picks: dict | None, decrypt) -> dict[str, str]:
    """Полные тексты длинных постов из выборки Grok: в picks.json они лежат зашифрованными паролем дайджеста
    (`texts`: {iv, ct} — тот же формат, что у переводов), ветка grok открытая. Ключ — номер поста."""
    blob = (picks or {}).get("texts")
    if not blob:
        return {}
    try:
        got = decrypt(blob)
    except Exception as exc:  # noqa: BLE001
        log.warning("Тексты постов из выборки Grok не расшифрованы: %s", exc)
        return {}
    return {str(k): str(v) for k, v in got.items() if str(k).isdigit() and isinstance(v, str)} \
        if isinstance(got, dict) else {}


def x_time(url: str) -> datetime | None:
    """Время поста X по его номеру (Snowflake: старшие биты — миллисекунды от 04.11.2010 01:42:54.657 UTC)."""
    m = STATUS_RE.match(url or "")
    if not m:
        return None
    sid = int(m.group(2))
    if sid < 1 << 32:  # старые номера (до 2010) времени не содержат
        return None
    return datetime.fromtimestamp(((sid >> 22) + 1288834974657) / 1000, timezone.utc)
