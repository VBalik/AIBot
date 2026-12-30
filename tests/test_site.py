"""Проверка страницы-приложения в настоящем браузере (Chromium/Playwright) на тестовых данных из test_build.py.

Запуск: python tests/test_build.py && python tests/test_site.py
Скриншоты сохраняются в tests/out/.
"""
import base64, copy, functools, http.server, json, os, re, shutil, threading
from pathlib import Path

os.environ["PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS"] = "1"  # route видит и запросы service worker
from playwright.sync_api import sync_playwright  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAGElEQVR4nGNk+M+AFTDhEh8VAAJEAQGzAA2DAAFB2AB6Fb7lyAAAAABJRU5ErkJggg==")

GOOGLE_FONT_HITS = []
FONT_LOADED = """[...document.fonts].some(f => f.family.replace(/"/g, '') === 'Onest' && f.status === 'loaded')"""

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "out"
PASSWORD = "тест-пароль"

# Данные для интерфейса: те же, что после test_build.py, но Latent Space и Simon Willison — в разделе «Новости»
UI = OUT / "data-ui"
shutil.rmtree(UI, ignore_errors=True)
shutil.copytree(OUT / "data", UI)
feed = json.loads((UI / "feed.json").read_text())
feed.pop("windows", None)  # даты в данных фиксированные; окна свежести проверяются отдельно, в конце
for s in feed["sources"]:
    s["kind"] = "news" if s["id"] in ("latentspace", "willison") else "analysis"
feed["source_history"] = [{"at": "2026-11-16T09:00:00Z", "kind": "removed", "id": "willison", "name": "Simon Willison",
                           "why": "в разделе «новости» его меньше всего читали и хуже всего оценивали"}]
feed["source_candidates"] = [{"id": "goedecke", "kind": "analysis", "name": "Sean Goedecke", "site": "https://www.seangoedecke.com",
                              "total": 8.4, "verdict": "Сильный автор об инженерии с ИИ."}]
for s in feed["sources"]:
    if s["id"] == "willison":
        s["active"] = False
# фирменные значки: у Import AI есть, у Interconnects файл пропал (страница должна показать буквы)
from PIL import Image as _Image  # noqa: E402
(UI / "icons").mkdir(exist_ok=True)
_Image.new("RGBA", (160, 160), (196, 60, 40, 255)).save(UI / "icons" / "importai.png")
for s in feed["sources"]:
    if s["id"] == "importai":
        s["icon"] = "icons/importai.png?v=t1"
    if s["id"] == "interconnects":
        s["icon"] = "icons/missing.png?v=1"
feed["source_candidates"][0]["icon"] = "icons/importai.png?v=t1"
# вкладка «Мнения»: посты X (по сводке AINews) и Bluesky
feed["sources"] += [
    {"id": "xposts", "kind": "social", "symbol": "X", "name": "X", "author": "самые обсуждаемые посты по сводке AINews",
     "about": "Самые обсуждаемые посты об ИИ в X", "site": "https://x.com", "hue": 210, "active": True},
    {"id": "bluesky", "kind": "social", "symbol": "Bs", "name": "Bluesky", "author": "исследователи и авторы",
     "about": "Посты об ИИ исследователей в Bluesky", "site": "https://bsky.app", "hue": 200, "active": True},
]
feed["items"] += [
    {"id": "xposts-k1", "source": "xposts", "title_en": "Пост @karpathy в X", "title_ru": "Андрей Карпатый: агенты — новая среда разработки",
     "abstract": "Карпатый считает, что агенты уже заменяют привычную среду разработки, хотя большинство этого пока не заметило.",
     "url": "https://x.com/karpathy/status/104", "published": "2026-12-06T00:00:00Z", "added": "2026-12-06T10:00:00Z",
     "score": 8, "words_en": 14, "full": "pending", "who": "Andrej Karpathy", "handle": "@karpathy", "net": "x"},
    {"id": "bluesky-g1", "source": "bluesky", "title_en": "Пост Gary Marcus в Bluesky", "title_ru": "Гэри Маркус: масштабирование упёрлось в стену",
     "abstract": "Маркус снова утверждает, что рост моделей перестал давать прежний прирост, и приводит новые данные.",
     "url": "https://bsky.app/profile/garymarcus.bsky.social/post/g1", "published": "2026-12-06T00:00:00Z",
     "added": "2026-12-06T09:00:00Z", "score": 7, "words_en": 30, "full": "pending", "who": "Gary Marcus",
     "handle": "@garymarcus.bsky.social", "net": "bluesky"},
]
# вкладка «Сводка»: открытый файл без шифрования
feed["sources"].append({"id": "brief", "kind": "brief", "symbol": "Св", "name": "Сводка дня", "author": "пишет ИИ по материалам за сутки",
                        "about": "Что нового у Google, Anthropic, OpenAI и xAI", "site": "https://aidigestbot.netlify.app", "hue": 40, "active": True})
feed["items"].append({"id": "brief-2026-12-07", "source": "brief", "title_en": "Сводка за 2026-12-07",
                      "title_ru": "Gemini 4 Neon в Поиске и Sol в Codex", "abstract": "Google выкатил Neon в Поиск, OpenAI перевёл Codex на Sol.",
                      "url": "https://aidigestbot.netlify.app/#/p/brief-2026-12-07", "published": "2026-12-07T05:01:00Z",
                      "added": "2026-12-07T05:01:00Z", "score": 10, "words_en": 0, "full": "plain", "engine": "openai", "model": "gpt-6.1-sol"})
(UI / "full" / "brief-2026-12-07.json").write_text(json.dumps({"plain": True, "engine": "openai", "model": "gpt-6.1-sol",
    "html": '<h2>Google</h2><ul><li><p><b>Neon в Поиске</b>. Ответы сложнее. <a href="https://blog.google/x">blog.google</a></p></li></ul>'
            '<h2>Новые приёмы</h2><ul><li><p><b>Тесты сначала</b>. Попросите агента написать тесты.</p></li></ul>'}, ensure_ascii=False))
(UI / "feed.json").write_text(json.dumps(feed, ensure_ascii=False))
ITEM = {it["source"]: it for it in feed["items"]}


def stub_external(ctx):
    """В песочнице нет интернета: картинки с CDN подменяются заглушками, GitHub API — имитацией.
    Шрифт Onest лежит рядом со страницей; к Google Fonts страница ходить не должна."""
    ctx.route("https://fonts.googleapis.com/**", lambda r: (GOOGLE_FONT_HITS.append(r.request.url), r.abort()))
    ctx.route("https://fonts.gstatic.com/**", lambda r: (GOOGLE_FONT_HITS.append(r.request.url), r.abort()))
    ctx.route("https://substackcdn.com/**", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
    # счётчик просмотров (функция Netlify): здесь его нет, отвечает имитация
    ctx.route("**/api/views**", lambda r: (VIEWS.append(r.request.method),
                                           r.fulfill(status=200, json={"day": 5, "today": 3, "total": 41, "since": None})))
    return ctx


VIEWS = []


# ---------- имитация GitHub API (закрытый репозиторий с оценками) ----------
GH = {"puts": [], "files": {}}
OTHER = {"version": 1, "device": "d-ipad", "name": "iPad", "updated_at": "2026-11-18T08:00:00Z",
         "ratings": {ITEM["dwarkesh"]["id"]: {"v": 1, "at": "2026-11-18T08:00:00Z", "s": "dwarkesh"}},
         "reads": {}, "pins": {}, "restore": {}}


def github(route):
    req = route.request
    assert req.headers.get("authorization") == "Bearer test-token", req.headers
    path = req.url.split("/contents/", 1)[1]
    cors = {"Access-Control-Allow-Origin": "*"}
    if req.method == "GET" and path == "devices":
        files = [{"type": "file", "name": "d-ipad.json", "path": "devices/d-ipad.json"}] + \
                [{"type": "file", "name": p.split("/")[-1], "path": p} for p in GH["files"]]
        return route.fulfill(status=200, json=files, headers=cors)
    if req.method == "GET" and path == "devices/d-ipad.json":
        return route.fulfill(status=200, json={"sha": "s0", "content": base64.b64encode(json.dumps(OTHER).encode()).decode()}, headers=cors)
    if req.method == "GET":
        if path in GH["files"]:
            return route.fulfill(status=200, json={"sha": GH["files"][path], "content": ""}, headers=cors)
        return route.fulfill(status=404, json={"message": "Not Found"}, headers=cors)
    if req.method == "PUT":
        body = json.loads(req.post_data)
        GH["puts"].append((path, body))
        GH["files"][path] = f"s{len(GH['puts'])}"
        return route.fulfill(status=201, json={"content": {"sha": GH["files"][path]}}, headers=cors)
    return route.fulfill(status=204, headers=cors)


def touch(page, sel, y0, y1, steps=8):
    """Жест пальцем по вертикали (для «потяните, чтобы обновить»)."""
    page.evaluate("""([sel, y0, y1, steps]) => {
      const el = document.querySelector(sel);
      const mk = (y) => new Touch({ identifier: 1, target: el, clientX: 150, clientY: y });
      const fire = (type, t) => el.dispatchEvent(new TouchEvent(type, { touches: type === 'touchend' ? [] : [t],
        targetTouches: type === 'touchend' ? [] : [t], changedTouches: [t], bubbles: true, cancelable: true }));
      fire('touchstart', mk(y0));
      for (let i = 1; i <= steps; i++) fire('touchmove', mk(y0 + (y1 - y0) * i / steps));
      fire('touchend', mk(y1));
    }""", [sel, y0, y1, steps])


handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
handler.log_message = lambda *a: None
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://localhost:{srv.server_port}/site/index.html?data=/tests/out/data-ui/"
BASE = f"http://localhost:{srv.server_port}/"

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1"
ANDROID_UA = "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36"

errors = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = stub_external(browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                           user_agent=IPHONE_UA))  # iPhone: перехват касания строки состояния
    ctx.route("https://api.github.com/**", github)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    # 404 от GitHub API на ещё не созданный файл устройства — штатный ответ, не ошибка страницы
    page.on("console", lambda m: m.type == "error" and "ERR_TUNNEL_CONNECTION_FAILED" not in m.text
            and "api.github.com" not in (m.location or {}).get("url", "")
            and "icons/missing.png" not in (m.location or {}).get("url", "") and errors.append(m.text))  # значок пропал нарочно

    page.goto(URL)
    page.wait_for_selector("#pane-analysis .entry")
    # два раздела: аналитика (3 текста) и новости (1)
    assert page.locator("#pane-analysis .entry").count() == 3
    assert page.locator("#pane-news .entry").count() == 1
    # три раздела: слева «Мнения», начинаем с новостей (вторая панель)
    assert [b.get_attribute("data-kind") for b in page.locator(".tabs button").all()] == ["social", "brief", "news", "analysis"]
    assert page.get_attribute("#tab-news", "aria-selected") == "true"
    assert abs(page.evaluate("document.getElementById('pager').scrollLeft") - 780) < 2
    # четыре вкладки помещаются в одну строку на iPhone
    tabs = [page.locator(f"#tab-{k}").bounding_box() for k in ("social", "brief", "news", "analysis")]
    assert len({round(b["y"]) for b in tabs}) == 1 and tabs[-1]["x"] + tabs[-1]["width"] <= 390, tabs
    # строка источников — только открытого раздела; число текстов стоит рядом со значком
    n_all = lambda k: page.locator(f'.strip[data-kind="{k}"] button[data-f="all"]').text_content()
    assert (n_all("news"), n_all("analysis"), n_all("social")) == ("Все1", "Все3", "Все2")
    assert page.is_visible('.strip[data-kind="news"]') and page.is_hidden('.strip[data-kind="analysis"]')
    # красная точка — под открытым разделом
    mid = lambda s, pg=page: (lambda b: b["x"] + b["width"] / 2)(pg.locator(s).bounding_box())
    assert abs(mid("#dot") - mid("#tab-news")) < 1.5
    assert page.inner_text("#updated").startswith("Обновлено ")
    # под названием — версия и просмотры «сегодня/всего»; браузер под управлением программы не считается
    page.wait_for_function("document.getElementById('release').textContent.endsWith('3/41')")
    assert page.inner_text("#release") == "1.5, 3/41", page.inner_text("#release")
    assert VIEWS and set(VIEWS) == {"GET"}, VIEWS
    st_box, name_box = page.locator(".status").bounding_box(), page.locator("#to-top").bounding_box()
    assert abs(st_box["x"] - name_box["x"]) < 1 and st_box["y"] >= name_box["y"] + name_box["height"] - 1, (st_box, name_box)
    page.wait_for_function(FONT_LOADED, timeout=10000)  # свой шрифт загрузился и используется
    for sel in (".brand", ".entry-abstract", ".entry-title"):
        fam = page.evaluate(f"getComputedStyle(document.querySelector({sel!r})).fontFamily")
        assert fam.replace('"', "").startswith("Onest"), (sel, fam)
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / "1b-news.png"))

    # переключение разделов: кнопкой и смахиванием (аналитика — справа)
    page.click("#tab-analysis")
    page.wait_for_function("document.getElementById('pager').scrollLeft > 1100")
    assert page.get_attribute("#tab-analysis", "aria-selected") == "true"
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / "1-list.png"))
    page.evaluate("const p = document.getElementById('pager'); p.scrollTo({left: 0}); p.dispatchEvent(new Event('scroll'))")
    page.wait_for_function("document.getElementById('tab-social').getAttribute('aria-selected') === 'true'")
    # «Мнения»: посты X и Bluesky — автор и соцсеть вместо источника, без «минут чтения»
    assert page.locator("#pane-social .entry").count() == 2
    metas = page.locator("#pane-social .by b").all_inner_texts()
    assert metas[0].startswith("Andrej Karpathy в X"), metas
    assert metas[1].startswith("Gary Marcus в Bluesky"), metas
    assert "в X" in page.inner_text("#pane-social .source-note") and "и в Bluesky" in page.inner_text("#pane-social .source-note")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / "1g-social.png"))
    page.click('#pane-social .entry:has-text("Карпатый") .entry-title')
    page.wait_for_selector("#reader:not([hidden]) .doc-source")
    src_text = page.inner_text("#reader .doc-source b") + " | " + page.inner_text("#reader .doc-source div")
    assert src_text.startswith("Andrej Karpathy | Andrej Karpathy") and "@karpathy, пост в X" in src_text, src_text
    assert page.locator("#bar-rate .rate button").count() == 4  # действия — в панели внизу
    assert "Andrej Karpathy в X" in page.inner_text("#reader .doc-end") and "Оригинал:" not in page.inner_text("#reader .doc-meta")
    page.screenshot(path=str(OUT / "1h-social-reader.png"))
    page.go_back()
    page.wait_for_selector("#reader", state="hidden")
    # «Сводка»: одна плитка — фильтр не нужен; открывается без пароля, оригинала нет
    page.click("#tab-brief")
    page.wait_for_function("document.getElementById('tab-brief').getAttribute('aria-selected') === 'true'")
    assert page.locator("#pane-brief .entry").count() == 1 and page.is_hidden('.strip[data-kind="brief"] .filters')
    assert "каждые 4 часа" in page.inner_text("#pane-brief .source-note")
    meta = page.inner_text("#pane-brief .by b")
    assert meta.startswith("Сводка дня"), meta
    assert page.inner_text("#pane-brief .entry-state") == "Полная сводка"
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / "1i-brief.png"))
    page.click("#pane-brief .entry-title")
    page.wait_for_selector("#reader:not([hidden]) .prose h2")
    assert page.inner_text("#reader .prose h2") == "Google" and page.is_hidden("#orig")
    assert page.get_attribute("#bar-rate .rate", "data-rate") == "brief-2026-12-07" and "Модель:" in page.inner_text("#reader .doc-end")
    page.screenshot(path=str(OUT / "1j-brief-reader.png"))
    page.go_back()
    page.wait_for_selector("#reader", state="hidden")
    page.evaluate("const p = document.getElementById('pager'); p.scrollTo({left: p.clientWidth * 3}); p.dispatchEvent(new Event('scroll'))")
    page.wait_for_function("document.getElementById('tab-analysis').getAttribute('aria-selected') === 'true'")
    assert page.evaluate("localStorage.getItem('aid.kind')") == "analysis"

    # к началу ленты: касание заголовка и строки состояния iOS (система прокручивает документ к 0)
    # строка бренда уезжает вместе с лентой, разделы и источники остаются на виду
    page.evaluate("document.getElementById('pane-analysis').scrollTop = 600")
    page.wait_for_function("document.querySelector('.row1').getBoundingClientRect().bottom <= 0.5")
    assert page.locator("#tab-analysis").bounding_box()["y"] >= 0 and page.locator('.strip[data-kind="analysis"]').bounding_box()["y"] > 0
    page.evaluate("document.getElementById('to-top').click()")
    page.wait_for_function("document.getElementById('pane-analysis').scrollTop === 0")
    page.wait_for_function("window.scrollY === 1")  # страница «взвела» перехват касания строки состояния
    page.evaluate("document.getElementById('pane-analysis').scrollTop = 600")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_function("document.getElementById('pane-analysis').scrollTop === 0")
    page.wait_for_function("window.scrollY === 1", timeout=5000)  # и снова готова

    # фильтр по источнику внутри раздела
    # фирменные значки вместо букв; не загрузился — снова буквы; число текстов — кружок у угла
    page.wait_for_function("""(() => { const i = document.querySelector('.strip[data-kind="analysis"] button[data-f="importai"] .tile.logo img');
                                 return i && i.complete && i.naturalWidth === 160; })()""")
    page.wait_for_function("""!document.querySelector('.strip[data-kind="analysis"] button[data-f="interconnects"] .tile').classList.contains('logo')""")
    assert page.locator(f'.entry[data-id="{ITEM["importai"]["id"]}"] .tile.xs.logo img').count() == 1
    sym = page.inner_text('.strip[data-kind="analysis"] button[data-f="interconnects"] .tile .sym')
    assert sym and page.is_visible('.strip[data-kind="analysis"] button[data-f="interconnects"] .tile .sym'), sym
    # число — справа от значка, на одной линии с ним
    tb = page.locator('.strip[data-kind="analysis"] button[data-f="importai"] .tile').bounding_box()
    assert page.locator('.strip[data-kind="analysis"] button[data-f="importai"]').text_content().endswith("1")
    page.screenshot(path=str(OUT / "1e-logos.png"), clip={"x": 0, "y": tb["y"] - 30, "width": 390, "height": 260})

    page.click('.strip[data-kind="analysis"] button[data-f="importai"]')
    assert page.locator("#pane-analysis .entry").count() == 1
    assert "Джек Кларк" in page.inner_text("#pane-analysis .source-note")
    total = re.sub(r"\D", "", page.locator('.strip[data-kind="analysis"] button[data-f="all"]').text_content())
    assert f"Показаны только его тексты: 1 из {total}" in page.inner_text("#pane-analysis .filter-on")
    # у выбранного источника появляется название; повторное касание снимает фильтр
    assert "Import AI" in page.inner_text('.strip[data-kind="analysis"] button[data-f="importai"]')
    page.screenshot(path=str(OUT / "1f-filter.png"), clip={"x": 0, "y": 0, "width": 390, "height": 300})
    page.click('.strip[data-kind="analysis"] button[data-f="importai"]')
    assert page.locator("#pane-analysis .entry").count() == int(total)
    page.click('.strip[data-kind="analysis"] button[data-f="importai"]')
    page.click("#pane-analysis [data-show-all]")  # «Показать все» прямо под описанием источника
    assert page.locator("#pane-analysis .entry").count() == int(total)
    assert page.get_attribute('.strip[data-kind="analysis"] button[data-f="all"]', "aria-pressed") == "true"
    # фильтр не переживает перезапуск приложения: после перезагрузки снова все тексты
    page.click('.strip[data-kind="analysis"] button[data-f="importai"]')
    page.reload()
    page.wait_for_selector("#pane-analysis .entry")
    assert page.locator("#pane-analysis .entry").count() == int(total)
    page.click("#tab-analysis")
    page.wait_for_function("window.scrollY === 1")

    # действия, как под ответом Claude: скопировать, поделиться, палец вверх, палец вниз — справа, без подписей и рамок
    ia = ITEM["importai"]["id"]
    bar = f'.entry[data-id="{ia}"] .rate'
    up, down, cp, sh = f"{bar} .up", f"{bar} .down", f"{bar} .act-copy", f"{bar} .act-share"
    xs = [page.locator(x).bounding_box()["x"] for x in (cp, sh, up, down)]
    assert xs == sorted(xs), xs
    assert all(page.inner_text(x).strip() == "" for x in (cp, sh, up, down))
    assert page.evaluate(f"getComputedStyle(document.querySelector('{up}')).borderTopWidth") == "0px"  # без кружков
    # рукава на одной горизонтали: центр рукава (y=16 у «вверх», y=8 у «вниз») совпадает с центром рамки
    assert page.get_attribute(f"{up} svg", "viewBox") == "0 3 24 26" and page.get_attribute(f"{down} svg", "viewBox") == "0 -5 24 26"
    su, sd = page.locator(f"{up} svg").bounding_box(), page.locator(f"{down} svg").bounding_box()
    sc = page.locator(f"{cp} svg").bounding_box()
    assert abs(su["y"] - sd["y"]) < 0.5 and abs(su["height"] - sd["height"]) < 0.5, (su, sd)
    assert abs((sc["y"] + sc["height"] / 2) - (su["y"] + su["height"] / 2)) < 1.5, (sc, su)  # все значки на одной линии
    # справа, на одной линии со строкой состояния («Полный перевод» / «Переводится»)
    ab = page.locator(f'.entry[data-id="{ia}"] .entry-abstract').bounding_box()
    st = page.locator(f'.entry[data-id="{ia}"] .entry-state').bounding_box()
    assert abs((sd["x"] + sd["width"]) - (ab["x"] + ab["width"])) < 2.5, (sd, ab)
    assert abs((su["y"] + su["height"] / 2) - (st["y"] + st["height"] / 2)) < 2, (su, st)
    state_text = page.evaluate(f"(() => {{ const r = document.createRange(); r.selectNodeContents(document.querySelector('.entry[data-id=\"{ia}\"] .entry-state')); return r.getBoundingClientRect().right; }})()")
    assert state_text < sc["x"], (state_text, sc)  # текст состояния не заходит под значки
    page.screenshot(path=str(OUT / "1d-actions.png"), clip={"x": 0, "y": st["y"] - 140, "width": 390, "height": 190})
    # скопировать: заголовок, абстракт и ссылка; значок ненадолго становится галочкой
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async (t) => { window.__copied = t; }}});
                     navigator.share = async (d) => { window.__shared = d; };""")
    page.click(cp)
    page.wait_for_function("window.__copied !== undefined")
    copied = page.evaluate("window.__copied")
    assert copied.startswith(ITEM["importai"]["title_ru"]) and ITEM["importai"]["abstract"] in copied and ITEM["importai"]["url"] in copied, copied
    assert "done" in page.get_attribute(cp, "class") and page.get_attribute(cp, "aria-label") == "Скопировано"
    page.wait_for_function(f"!document.querySelector('{cp}').classList.contains('done')", timeout=4000)
    # поделиться: абстракт и ссылка на оригинал
    page.click(sh)
    page.wait_for_function("window.__shared !== undefined")
    shared = page.evaluate("window.__shared")
    assert shared["url"] == ITEM["importai"]["url"] and ITEM["importai"]["abstract"] in shared["text"], shared
    page.click(up)
    assert page.get_attribute(up, "aria-pressed") == "true"
    fb = page.evaluate("JSON.parse(localStorage.getItem('aid.fb'))")
    assert fb["ratings"][ia]["v"] == 1 and fb["ratings"][ia]["s"] == "importai"
    page.click(up)
    assert page.get_attribute(up, "aria-pressed") == "false"
    page.click(down)
    assert page.get_attribute(down, "aria-pressed") == "true" and page.get_attribute(up, "aria-pressed") == "false"
    page.click(up)  # итог: «Интересно»

    # открыть пост: нужен пароль
    page.click('#pane-analysis .entry a:has-text("Import AI 481")')
    page.wait_for_selector("#unlock")
    assert page.url.endswith("#/p/" + ia)
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / "2-locked.png"))
    page.fill("#pw", "неверный")
    page.click("#unlock button")
    page.wait_for_selector("#pw-err:not([hidden])")
    page.fill("#pw", PASSWORD)
    page.click("#unlock button")
    page.wait_for_selector(".prose")
    page.evaluate("document.getElementById('reader').scrollTop = 0")
    prose = page.inner_text(".prose")
    assert "Крупные языковые модели" in prose and "def f(x):" in prose
    assert "Gemini" in page.inner_text("#engine-line")
    assert page.get_attribute(f'#bar-rate .rate[data-rate="{ia}"] .up', "aria-pressed") == "true"  # оценка видна и в читалке
    # в статье «скопировать» берёт весь перевод, а «поделиться» — по-прежнему только абстракт и ссылку
    page.evaluate("window.__copied = undefined; window.__shared = undefined")
    page.click(f'#bar-rate .rate[data-rate="{ia}"] .act-copy')
    page.wait_for_function("window.__copied !== undefined")
    assert "def f(x):" in page.evaluate("window.__copied")
    page.click(f'#bar-rate .rate[data-rate="{ia}"] .act-share')
    page.wait_for_function("window.__shared !== undefined")
    assert "def f(x):" not in json.dumps(page.evaluate("window.__shared"), ensure_ascii=False)
    # панель действий — внизу экрана, целиком на виду; разделы и источники видны и в статье
    bb = page.locator(".reader-bar").bounding_box()
    assert bb["x"] >= 8 and bb["x"] + bb["width"] <= 382 and 844 - 90 < bb["y"] and bb["y"] + bb["height"] <= 844, bb
    assert page.locator("#tab-analysis").bounding_box()["y"] >= 0
    assert "here" in page.get_attribute('.strip[data-kind="analysis"] button[data-f="importai"]', "class")
    rt, hd = page.locator("#reader").bounding_box()["y"], page.locator(".topbar").bounding_box()
    assert abs(rt - (hd["y"] + hd["height"])) < 1.5, (rt, hd)  # статья начинается сразу под шапкой

    # переключатель Gemini / Claude: у этого поста два перевода
    assert page.locator(".engines button").count() == 2
    assert page.get_attribute('.engines button[data-engine="gemini"]', "aria-pressed") == "true"
    assert page.inner_text('.engines button[data-engine="gemini"]') == "Gemini Pro"
    assert page.inner_text('.engines button[data-engine="claude"]') == "Claude Sonnet"
    page.click('.engines button[data-engine="claude"]')
    page.wait_for_function("document.querySelector('.prose') && document.querySelector('.prose').innerText.includes('Большие языковые модели')")
    assert "Claude" in page.inner_text("#engine-line")
    page.screenshot(path=str(OUT / "3b-reader-claude.png"))
    page.click('.engines button[data-engine="gemini"]')
    page.wait_for_function("document.querySelector('.prose') && document.querySelector('.prose').innerText.includes('Крупные')")
    assert page.locator(".prose img").count() == 1 and page.locator(".prose blockquote").count() == 1
    assert page.locator(".prose a[target=_blank]").count() >= 1
    page.screenshot(path=str(OUT / "3-reader.png"))

    # оформление «Аа», как в Apple Books: размер, тема, шрифт, интервал, поля, выравнивание, жирный
    page.click("#aa")
    page.wait_for_selector("#sheet-aa:not([hidden])")
    assert page.locator("#themes button").count() == 6
    fonts = page.eval_on_selector_all("#fonts button", "bs => bs.map(b => b.dataset.font)")
    assert fonts[:3] == ["onest", "sf", "ny"], fonts
    page.click("#size-up")
    page.click("#size-up")
    assert page.evaluate("getComputedStyle(document.querySelector('.prose')).fontSize") == "20px"
    page.click('#themes button[data-theme="paper"]')
    assert page.evaluate("getComputedStyle(document.getElementById('reader')).backgroundColor") == "rgb(243, 238, 228)"
    page.click('#fonts button[data-font="ny"]')
    assert "ui-serif" in page.evaluate("getComputedStyle(document.querySelector('.prose')).fontFamily")
    page.click('#opt-lh button[data-lh="1.85"]')
    pad = lambda sel: page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).paddingLeft")
    assert pad(".doc") == "20px" and pad("#aa-sample") == "20px" and pad("#pane-news .pane-inner") == "20px"
    page.click('#opt-margin button[data-margin="wide"]')
    # поля видны сразу: в образце, в статье и в ленте под листом
    got = [pad(s) for s in (".doc", "#aa-sample", "#pane-news .pane-inner", ".row1")]
    assert got == ["36px"] * 4, got
    page.click("#opt-justify")
    page.click("#opt-bold")
    assert page.evaluate("getComputedStyle(document.querySelector('.prose p')).textAlign") == "justify"
    assert int(page.evaluate("getComputedStyle(document.querySelector('.prose p')).fontWeight")) >= 500
    # лист пролистан к нижним настройкам, а образец текста всё равно на виду
    card_top, card_scroll = page.evaluate("(() => { const c = document.querySelector('#sheet-aa .sheet-card'); return [c.getBoundingClientRect().top, c.scrollTop]; })()")
    sample = page.locator("#aa-sample").bounding_box()
    assert card_scroll > 100 and sample["y"] >= card_top - 1 and sample["y"] + sample["height"] < 844 / 2, (card_top, card_scroll, sample)
    page.screenshot(path=str(OUT / "3c-aa-sheet.png"))
    page.click("#sheet-aa [data-close]")
    page.wait_for_selector("#sheet-aa", state="hidden")
    page.evaluate("document.getElementById('reader').scrollTop = 0")
    page.screenshot(path=str(OUT / "3d-reader-paper.png"))
    # тема и шрифт действуют на весь дайджест, а не только на статью
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(243, 238, 228)"
    ab_style = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('.entry-abstract')); return [s.fontFamily, s.fontSize, s.fontWeight, s.textAlign]; })()")
    assert "ui-serif" in ab_style[0] and abs(float(ab_style[1][:-2]) - 17 * 20 / 18) < 0.2 and int(ab_style[2]) >= 500 and ab_style[3] == "justify", ab_style
    assert page.evaluate("document.querySelector('meta[name=theme-color]').content") == "#F3EEE4"
    saved = page.evaluate("JSON.parse(localStorage.getItem('aid.reading'))")
    assert saved == {"theme": "paper", "font": "ny", "size": 20, "lh": "1.85", "margin": "wide", "justify": True, "bold": True}, saved
    page.click("#aa")
    page.click('#themes button[data-theme="quiet"]')
    page.click("#sheet-aa [data-close]")
    page.screenshot(path=str(OUT / "3e-reader-quiet.png"))
    assert page.evaluate("getComputedStyle(document.querySelector('.topbar')).backgroundColor") == "rgb(74, 74, 77)"  # «Тихая» — и шапка
    page.click("#aa")
    page.click("#aa-reset")
    page.click("#sheet-aa [data-close]")
    assert page.evaluate("getComputedStyle(document.querySelector('#pane-news .pane-inner')).paddingLeft") == "20px"
    assert page.evaluate("JSON.parse(localStorage.getItem('aid.reading')).theme") == "original"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"
    assert page.evaluate("getComputedStyle(document.querySelector('.entry-abstract')).fontSize") == "17px"

    # учёт чтения: долистал до конца — текст дочитан
    page.evaluate("const r = document.getElementById('reader'); r.scrollTop = r.scrollHeight; r.dispatchEvent(new Event('scroll'))")
    page.wait_for_timeout(200)
    page.evaluate("document.getElementById('reader').scrollTop = 900")
    page.screenshot(path=str(OUT / "4-reader-scrolled.png"))

    # назад к ленте: текст отмечен прочитанным
    page.click("#back")
    page.wait_for_selector("#reader", state="hidden")
    assert "#/p/" not in page.url
    fb = page.evaluate("JSON.parse(localStorage.getItem('aid.fb'))")
    assert fb["reads"][ia]["p"] >= 0.95 and fb["reads"][ia]["s"] == "importai", fb["reads"]
    assert "is-read" in page.get_attribute(f'.entry[data-id="{ia}"]', "class")

    # платный пост — только абстракт
    page.click('#pane-analysis .entry a:has-text("экономика открытых моделей")')
    page.wait_for_selector(".notice")
    assert "подписчикам" in page.inner_text(".notice")
    page.go_back()
    page.wait_for_selector("#reader", state="hidden")

    # из статьи сразу в другой раздел и к другому источнику
    page.click('#pane-analysis .entry a:has-text("экономика открытых моделей")')
    page.wait_for_selector("#reader:not([hidden])")
    page.click("#tab-news")
    page.wait_for_selector("#reader", state="hidden")
    page.wait_for_function("Math.abs(document.getElementById('pager').scrollLeft - 780) < 5")
    assert "#/p/" not in page.url and page.get_attribute("#tab-news", "aria-selected") == "true"
    page.click("#tab-analysis")
    page.wait_for_function("Math.abs(document.getElementById('pager').scrollLeft - 1170) < 5")
    page.click('#pane-analysis .entry a:has-text("экономика открытых моделей")')
    page.wait_for_selector("#reader:not([hidden])")
    page.click('.strip[data-kind="analysis"] button[data-f="importai"]')
    page.wait_for_selector("#reader", state="hidden")
    assert page.locator("#pane-analysis .entry").count() == 1
    page.click("#pane-analysis [data-show-all]")

    # длинный абстракт сокращён до четырёх строк, «Ещё» открывает его целиком
    more = page.evaluate("""(() => { const e = document.querySelector('#pane-analysis .entry'), a = e.querySelector('.entry-abstract');
      a.textContent = 'Длинный абстракт про модели. '.repeat(30); markClamped(e.parentNode);
      const before = a.clientHeight, b = e.querySelector('.more'), seen = !b.hidden; b.click();
      return [seen, before, a.clientHeight, b.hidden]; })()""")
    assert more[0] and more[2] > more[1] * 2 and more[3], more

    # «Аа» открывается и из настроек; образец текста показывает выбранную тему
    page.click("#open-settings")
    page.click("#open-aa")
    page.wait_for_selector("#sheet-aa:not([hidden])")
    assert page.is_hidden("#sheet-settings")
    page.click('#themes button[data-theme="calm"]')
    assert page.evaluate("getComputedStyle(document.getElementById('aa-sample')).backgroundColor") == "rgb(238, 226, 203)"
    assert page.evaluate("getComputedStyle(document.querySelector('.pane')).backgroundColor") in ("rgba(0, 0, 0, 0)", "rgb(238, 226, 203)")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(238, 226, 203)"  # фон ленты сменился
    page.screenshot(path=str(OUT / "3f-aa-from-settings.png"))
    page.click('#themes button[data-theme="original"]')
    page.click("#sheet-aa [data-close]")

    # для друзей: в источниках только список, без рейтинга, закрепления, кандидатов и замен
    assert page.evaluate("document.documentElement.classList.contains('owner')") is False
    page.click("#open-sources")
    page.wait_for_selector("#sheet-sources:not([hidden])")
    assert page.locator("#ranking.plain li").count() == 3
    assert page.locator("#ranking button[data-pin]").count() == 0 and page.locator("#ranking .bar").count() == 0
    assert page.is_hidden("#ranking-h") and page.is_hidden("#candidates") and page.is_hidden("#history")
    assert "Откуда берутся тексты" in page.inner_text("#src-explain")
    page.screenshot(path=str(OUT / "9a-sources-friends.png"))
    page.click("#sheet-sources [data-close]")
    # в настройках нет синхронизации; пять быстрых касаний версии включают режим владельца
    page.click("#open-settings")
    page.wait_for_selector("#sheet-settings:not([hidden])")
    assert page.is_hidden("#sync-form") and page.is_visible("#forget")  # пароль на этом устройстве введён
    for _ in range(4):
        page.click("#app-version")
    assert page.is_hidden("#sync-form")
    page.click("#app-version")
    assert page.is_visible("#sync-form") and page.evaluate("localStorage.getItem('aid.owner')") == "1"
    page.click("#sheet-settings [data-close]")

    # источники у владельца: рейтинг раздела, закрепление, история и «вернуть»
    page.click("#open-sources")
    page.wait_for_selector("#sheet-sources:not([hidden])")
    rows = page.locator("#ranking li")
    assert rows.count() == 3  # importai, dwarkesh, interconnects
    assert "Import AI" in rows.nth(0).inner_text() and "👍 1" in rows.nth(0).inner_text()
    page.click('#ranking button[data-pin="interconnects"]')
    assert page.get_attribute('#ranking button[data-pin="interconnects"]', "aria-pressed") == "true"
    assert "Sean Goedecke" in page.inner_text("#candidates")
    page.screenshot(path=str(OUT / "9-sources.png"))
    page.click('#src-tabs button[data-kind="news"]')
    assert page.locator("#ranking li").count() == 1  # Latent Space (Willison убран)
    assert "Убран: Simon Willison" in page.inner_text("#history")
    page.click('#history button[data-restore="willison"]')
    assert "Вернётся" in page.inner_text("#history")
    fb = page.evaluate("JSON.parse(localStorage.getItem('aid.fb'))")
    assert fb["pins"]["interconnects"]["v"] is True and "willison" in fb["restore"]
    page.click("#sheet-sources [data-close]")

    # синхронизация оценок через GitHub: свой файл уходит, оценка с iPad приходит
    page.click("#open-settings")
    page.wait_for_selector("#sheet-settings:not([hidden])")
    assert "Версия приложения" in page.inner_text("#app-version")
    page.fill("#gh-token", "test-token")
    page.click("#sync-form button[type=submit]")
    page.wait_for_function("document.getElementById('sync-status').textContent.includes('Устройств: 2')", timeout=10000)
    assert "Синхронизировано" in page.inner_text("#sync-status")
    path, body = GH["puts"][-1]
    assert path.startswith("devices/d-") and path.endswith(".json")
    doc = json.loads(base64.b64decode(body["content"]).decode())
    assert doc["ratings"][ia]["v"] == 1 and doc["pins"]["interconnects"]["v"] and doc["reads"][ia]["p"] >= 0.95
    page.screenshot(path=str(OUT / "10-settings.png"))
    page.click("#sheet-settings [data-close]")
    dw = ITEM["dwarkesh"]["id"]
    assert page.get_attribute(f'.entry[data-id="{dw}"] .rate .up', "aria-pressed") == "true"  # оценка с iPad
    n_puts = len(GH["puts"])
    page.click(f'.entry[data-id="{dw}"] .rate .down')
    page.wait_for_function(f"window.__n = {n_puts}; true")
    page.wait_for_timeout(4600)  # отправка через 4 секунды после последней оценки
    assert len(GH["puts"]) == n_puts + 1 and GH["puts"][-1][1].get("sha"), GH["puts"][-1]

    # «потяните, чтобы обновить»: на сервере появился новый текст
    fresh = copy.deepcopy(ITEM["latentspace"])
    fresh.update(id="latentspace-fresh00001", title_ru="Свежая новость про агентов", added="2026-11-18T09:00:00Z",
                 published="2026-11-18T08:30:00Z", full="pending")
    feed2 = json.loads((UI / "feed.json").read_text())
    feed2["items"].insert(0, fresh)
    (UI / "feed.json").write_text(json.dumps(feed2, ensure_ascii=False))
    page.click("#tab-news")
    page.wait_for_function("Math.abs(document.getElementById('pager').scrollLeft - 780) < 5")
    touch(page, "#pane-news", 120, 420)
    page.wait_for_selector('#pane-news .entry.is-new:has-text("Свежая новость")', timeout=10000)
    assert "1 новый текст" in page.inner_text("#toast")
    page.screenshot(path=str(OUT / "11-pulled.png"))
    touch(page, "#pane-news", 120, 160)  # слишком короткий жест — не обновляет
    page.wait_for_timeout(300)

    # повторный визит: пароль запомнен, прямая ссылка открывает перевод сразу
    bfl = ITEM["latentspace"]["id"]
    page.goto(URL + "#/p/" + bfl)
    page.wait_for_selector(".prose")
    assert page.locator(".engines").count() == 0
    page.click("#back")
    page.wait_for_selector("#reader", state="hidden")

    # Android (17.12.2026): лента не прыгает вверх, когда открыли и закрыли статью, а документ сполз к 0
    # (Chrome прячет и показывает адресную строку); перехвата строки состояния iOS здесь нет
    andr = stub_external(browser.new_context(viewport={"width": 412, "height": 839}, device_scale_factor=2.6, is_mobile=True,
                                             has_touch=True, user_agent=ANDROID_UA))
    ap = andr.new_page()
    ap.on("pageerror", lambda e: errors.append(str(e)))
    ap.goto(URL)
    ap.wait_for_selector("#pane-news .entry")
    ap.wait_for_timeout(500)
    assert ap.evaluate("window.scrollY") == 0 and not ap.evaluate("document.documentElement.classList.contains('ios')")
    ap.evaluate("const p = document.getElementById('pane-news'); p.querySelector('.entries').style.paddingBottom = '3000px'; p.scrollTop = 900")
    ap.locator("#pane-news .entry a").first.evaluate("a => a.click()")
    ap.wait_for_selector("#reader:not([hidden])")
    ap.set_viewport_size({"width": 412, "height": 895})  # адресная строка спряталась
    ap.evaluate("window.scrollTo(0, 0)")
    ap.evaluate("document.getElementById('pane-news').scrollTop = 0")  # что бы ни сдвинуло ленту под статьёй
    ap.wait_for_timeout(300)
    ap.go_back()
    ap.wait_for_selector("#reader", state="hidden")
    ap.set_viewport_size({"width": 412, "height": 839})
    ap.evaluate("window.scrollTo(0, 0)")
    ap.wait_for_timeout(800)
    assert ap.evaluate("document.getElementById('pane-news').scrollTop") == 900
    andr.close()

    # тёмная тема
    dark = stub_external(browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="dark", is_mobile=True))
    dp = dark.new_page()
    dp.goto(URL)
    dp.wait_for_selector(".entry")
    dp.wait_for_timeout(300)
    dp.screenshot(path=str(OUT / "5-dark.png"))
    # на новом устройстве без пароля ссылки «Забыть пароль» нет (раньше её показывало правило all: unset)
    dp.click("#open-settings")
    dp.wait_for_selector("#sheet-settings:not([hidden])")
    assert dp.is_hidden("#forget") and dp.is_hidden("#sync-form")
    assert "спросят один раз" in dp.inner_text("#pw-state")
    dp.click("#sheet-settings [data-close]")

    # иконка для экрана «Домой»: 180×180 без прозрачности, иконки манифеста на месте
    from PIL import Image
    import io
    touch = page.get_attribute('link[rel="apple-touch-icon"]', "href")
    r = page.request.get(BASE + "site/" + touch)
    assert r.ok, touch
    img = Image.open(io.BytesIO(r.body()))
    assert img.size == (180, 180) and img.mode in ("RGB", "P") and "transparency" not in img.info, (img.size, img.mode)
    man = page.request.get(BASE + "site/manifest.webmanifest").json()
    for ic in man["icons"]:
        got = Image.open(io.BytesIO(page.request.get(BASE + "site/" + ic["src"]).body()))
        assert f"{got.size[0]}x{got.size[1]}" == ic["sizes"], ic

    # первоисточник из подборки TLDR AI подписан сайтом статьи
    feed_r = json.loads((UI / "feed.json").read_text())
    feed_r["sources"].append({"id": "tldrai", "kind": "news", "symbol": "Tl", "name": "TLDR AI", "author": "редакция TLDR",
                              "about": "Из ежедневной подборки берутся только первоисточники", "site": "https://tldr.tech/ai",
                              "hue": 60, "active": True})
    rad = copy.deepcopy(ITEM["latentspace"])
    rad.update(id="tldrai-0123456789", source="tldrai", via="openai.com", url="https://openai.com/index/inside-the-codex-sandbox/",
               title_ru="Как устроена песочница Codex", full="pending", added="2026-11-18T07:00:00Z", alt=[])
    feed_r["items"].insert(0, rad)
    (UI / "feed.json").write_text(json.dumps(feed_r, ensure_ascii=False))

    # шапка: слева название по краю ленты, справа источники и шестерёнка; «Обновить» на телефоне не нужен
    page.goto(URL)
    page.wait_for_selector("#pane-news .entry")
    page.click("#tab-news")
    page.wait_for_selector('#pane-news .entry:has-text("Как устроена песочница Codex")')
    meta = page.inner_text('#pane-news .entry:has-text("Как устроена песочница Codex") .by b')
    assert meta.startswith("openai.com через TLDR AI"), meta
    page.click('#pane-news .entry:has-text("Как устроена песочница Codex") .entry-title')
    page.wait_for_selector("#reader:not([hidden]) .doc-source")
    src_txt = page.inner_text(".doc-source")
    assert "openai.com" in src_txt and "найдено в подборке TLDR AI" in src_txt, src_txt
    page.click("#back")
    page.wait_for_selector("#reader", state="hidden")
    xs = [page.locator(s).bounding_box()["x"] for s in ("#to-top", "#open-sources", "#open-settings")]
    assert xs[0] < xs[1] < xs[2], xs
    text_x = page.evaluate("(() => { const e = document.querySelector('#pane-news .pane-inner'); return e.getBoundingClientRect().left + parseFloat(getComputedStyle(e).paddingLeft); })()")
    assert abs(xs[0] - text_x) < 1, (xs, text_x)
    assert page.is_hidden("#refresh-btn")
    page.screenshot(path=str(OUT / "1c-header.png"), clip={"x": 0, "y": 0, "width": 390, "height": 140})

    # iPad вертикально: один раздел и переключатель, как на телефоне (три колонки по 270 px читать неудобно)
    tall = stub_external(browser.new_context(viewport={"width": 820, "height": 1180}, device_scale_factor=2))
    tp = tall.new_page()
    tp.goto(URL)
    tp.wait_for_selector("#pane-news .entry")
    assert tp.is_visible(".tabs")
    tall.close()
    # iPad горизонтально — тоже вкладки (четыре колонки по 290 px читать неудобно)
    land = stub_external(browser.new_context(viewport={"width": 1180, "height": 820}, device_scale_factor=2))
    lp = land.new_page()
    lp.goto(URL)
    lp.wait_for_selector("#pane-news .entry")
    assert lp.is_visible(".tabs")
    # статья открывается справа, лента остаётся слева; следующая заменяет открытую, «Назад» закрывает
    lp.click("#tab-analysis")
    lp.wait_for_function("Math.abs(document.getElementById('pager').scrollLeft - 3540) < 5")
    first, second = lp.locator("#pane-analysis .entry").nth(0), lp.locator("#pane-analysis .entry").nth(1)
    first.locator(".entry-title").click()
    lp.wait_for_selector("#reader:not([hidden])")
    lp.wait_for_timeout(400)
    rb, eb = lp.locator("#reader").bounding_box(), first.bounding_box()
    assert eb["x"] >= 0 and eb["x"] + eb["width"] <= rb["x"] + 1 and rb["x"] + rb["width"] <= 1181, (eb, rb)
    second.locator(".entry-title").click()
    lp.wait_for_function("document.querySelectorAll('.entry.is-open').length === 1 && document.querySelectorAll('#pane-analysis .entry')[1].classList.contains('is-open')")
    lp.screenshot(path=str(OUT / "6b-split.png"))
    lp.click("#back")
    lp.wait_for_selector("#reader", state="hidden")
    assert "#/p/" not in lp.url
    land.close()
    # большой монитор: четыре раздела рядом, без переключателя, «Мнения» слева, «Сводка» второй
    wide = stub_external(browser.new_context(viewport={"width": 1680, "height": 1000}, device_scale_factor=2))
    wp = wide.new_page()
    wp.goto(URL)
    wp.wait_for_selector("#pane-news .entry")
    assert wp.is_hidden(".tabs")
    assert all(wp.is_visible(f'.strip[data-kind="{k}"]') for k in ("social", "brief", "news", "analysis"))
    box_s, box_b, box_n, box_a = (wp.locator(f"#pane-{k}").bounding_box() for k in ("social", "brief", "news", "analysis"))
    assert box_s["x"] < box_b["x"] < box_n["x"] < box_a["x"] and box_a["x"] + box_a["width"] <= 1680 + 1, (box_s, box_b, box_n, box_a)
    wp.wait_for_timeout(300)
    wp.screenshot(path=str(OUT / "6-ipad.png"))
    # компьютер: источники, не поместившиеся в строку, листаются колесом и стрелками (22.12.2026)
    st = '.strip[data-kind="analysis"]'
    fits = lambda sel: wp.evaluate("""(sel) => { const b = document.querySelector(sel).getBoundingClientRect(),
        f = document.querySelector(sel).closest('.filters').getBoundingClientRect(); return b.left >= f.left - 1 && b.right <= f.right + 1; }""", sel)
    # в тестовых данных источников мало, поэтому строка сужается
    wp.add_style_tag(content=f"{st} {{ width: 130px }}")
    wp.wait_for_selector(f"{st}.can-next:not(.can-prev)")
    assert wp.is_visible(f"{st} .nudge.next") and wp.is_hidden(f"{st} .nudge.prev") and not fits(f"{st} .filters > :last-child")
    wp.hover(f'{st} button[data-f="all"]')
    wp.mouse.wheel(0, 600)
    wp.wait_for_selector(f"{st}.can-prev:not(.can-next)")
    assert fits(f"{st} .filters > :last-child")
    for _ in range(6):
        if wp.is_hidden(f"{st} .nudge.prev"):
            break
        wp.click(f"{st} .nudge.prev")
        wp.wait_for_timeout(500)
    assert wp.eval_on_selector(f"{st} .filters", "f => f.scrollLeft") <= 1 and fits(f"{st} .filters > :first-child")
    wp.add_style_tag(content=f"{st} {{ width: auto !important }}")
    # компьютер (мышь): кнопка «Обновить» и клавиша R вместо жеста «потяните вниз»
    assert wp.is_visible("#refresh-btn")
    fresh2 = copy.deepcopy(ITEM["latentspace"])
    fresh2.update(id="latentspace-fresh00002", title_ru="Ещё одна свежая новость", added="2026-11-18T10:00:00Z",
                  published="2026-11-18T09:30:00Z", full="pending")
    feed3 = json.loads((UI / "feed.json").read_text())
    feed3["items"].insert(0, fresh2)
    (UI / "feed.json").write_text(json.dumps(feed3, ensure_ascii=False))
    wp.click("#refresh-btn")
    wp.wait_for_selector('#pane-news .entry.is-new:has-text("Ещё одна свежая новость")', timeout=10000)
    assert "1 новый текст" in wp.inner_text("#toast")
    wp.wait_for_function("!document.getElementById('refresh-btn').disabled")
    wp.evaluate("document.getElementById('toast').textContent = ''")
    wp.keyboard.press("r")
    wp.wait_for_function("document.getElementById('toast').textContent.includes('Новых текстов нет')", timeout=10000)

    # окна свежести из feed.json (19.12.2026): новости 47 ч, мнения 24 ч (цитируемые 36), аналитика неделя и оценка 7+ (с 30.12.2026),
    # сводка — только последняя за сутки
    import datetime as dt
    ago = lambda h: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    feed4 = json.loads((UI / "feed.json").read_text())
    feed4["windows"] = {"social": {"hours": 24, "hot_hours": 36}, "brief": {"hours": 24, "latest": True},
                        "news": {"hours": 47}, "analysis": {"hours": 168, "min_score": 7}}
    base = {k: v for k, v in ITEM["latentspace"].items() if k not in ("alt",)}
    soc = next(it for it in feed4["items"] if it.get("net") == "x")
    brf = next(it for it in feed4["items"] if it["source"] == "brief")
    ana = ITEM["dwarkesh"]
    mk = lambda src, i, **kw: {**src, "id": f"w-{i}", "title_ru": f"Окно {i}", "added": ago(0), **kw}
    feed4["items"] = sorted([
        mk(base, "news-10h", published=ago(10)), mk(base, "news-50h", published=ago(50)),
        mk(soc, "soc-20h", published=ago(20)), mk(soc, "soc-30h", published=ago(30)),
        mk(soc, "soc-30h-hot", published=ago(30), hot=True), mk(soc, "soc-40h-hot", published=ago(40), hot=True),
        mk(ana, "ana-60h-9", published=ago(60), score=9), mk(ana, "ana-60h-6", published=ago(60), score=6),
        mk(ana, "ana-150h-7", published=ago(150), score=7), mk(ana, "ana-180h-9", published=ago(180), score=9),
        mk(brf, "brief-new", published=ago(2)), mk(brf, "brief-old", published=ago(6)),
    ], key=lambda it: it["published"], reverse=True)
    (UI / "feed.json").write_text(json.dumps(feed4, ensure_ascii=False))
    wp.reload()
    wp.wait_for_selector('#pane-news .entry')
    shown = {k: [t.split("\n")[-1] for t in wp.locator(f"#pane-{k} .entry-title").all_inner_texts()]
             for k in ("social", "brief", "news", "analysis")}
    assert shown == {"social": ["Окно soc-20h", "Окно soc-30h-hot"], "brief": ["Окно brief-new"],
                     "news": ["Окно news-10h"], "analysis": ["Окно ana-60h-9", "Окно ana-150h-7"]}, shown
    assert "47 часов" in wp.inner_text("#pane-news .source-note")
    assert "Лучшее за последнюю неделю" in wp.inner_text("#pane-analysis .source-note"), wp.inner_text("#pane-analysis .source-note")
    # тексты разбиты по дням
    assert wp.locator("#pane-news .day").count() == 1 and wp.locator("#pane-social .day").count() >= 1
    browser.close()

srv.shutdown()
assert not errors, errors
assert not GOOGLE_FONT_HITS, GOOGLE_FONT_HITS
print("ВСЕ ПРОВЕРКИ СТРАНИЦЫ ПРОЙДЕНЫ, скриншоты в", OUT)
