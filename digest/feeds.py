"""Источники дайджеста. Чтобы добавить блог — допишите словарь с его RSS/Atom-лентой.

Поля:
    id       — короткий латинский идентификатор (используется в данных и фильтре на странице)
    symbol   — двухбуквенный «химический символ» для плитки на странице
    name     — название блога
    author   — автор(ы) по-русски
    about    — одна фраза: почему стоит читать
    url      — RSS/Atom-лента с полным текстом
    site     — главная страница блога
    exclude  — (необязательно) регулярное выражение: посты с таким заголовком пропускаются
    paywall  — (необязательно) False, если у блога нет платных постов: проверка «Read more / paid subscribers»
               нужна только для Substack, а в бесплатных рассылках такие слова встречаются в призывах подписаться
    kind     — раздел: "analysis" (аналитика, по умолчанию) или "news" (новости)
    include  — (необязательно) регулярное выражение: берутся только посты с таким заголовком
    fetch_article — (необязательно) True: в ленте только начало статьи, полный текст берётся со страницы статьи

Это начальный набор. Действующий список живёт в ветке data (sources.json): раз в неделю сборщик сам
заменяет наименее интересный источник раздела на более сильного кандидата (review.py, candidates.py).
"""

FEEDS = [
    {
        "id": "willison",
        "paywall": False,
        "symbol": "Sw",
        "name": "Simon Willison",
        "author": "Саймон Уиллисон",
        "about": "Сооснователь Django руками тестирует новые модели и агентов, пишет о безопасности и ограничениях",
        "url": "https://simonwillison.net/atom/entries/",  # только длинные статьи
        "site": "https://simonwillison.net",
    },
    {
        "id": "importai",
        "paywall": False,
        "symbol": "Ia",
        "name": "Import AI",
        "author": "Джек Кларк",
        "about": "Сооснователь Anthropic еженедельно разбирает исследования и их последствия для мира",
        # importai.substack.com/feed отдаёт серверам GitHub Actions 403; jack-clark.net — зеркало с полным текстом
        "url": "https://jack-clark.net/feed/",
        "site": "https://importai.substack.com",
    },
    {
        "id": "mollick",
        "symbol": "Mo",
        "name": "One Useful Thing",
        "author": "Итан Моллик",
        "about": "Профессор Уортона: как ИИ меняет работу, обучение и бизнес — с экспериментами",
        "url": "https://www.oneusefulthing.org/feed",
        "site": "https://www.oneusefulthing.org",
    },
    {
        "id": "interconnects",
        "symbol": "Ic",
        "name": "Interconnects",
        "author": "Натан Ламберт",
        "about": "Исследователь AI2 о том, как обучают модели, об открытых моделях и бенчмарках",
        "url": "https://www.interconnects.ai/feed",
        "site": "https://www.interconnects.ai",
    },
    {
        "id": "latentspace",
        "symbol": "Ls",
        "name": "Latent Space",
        "author": "swyx и Алессио Фанелли",
        "about": "AI-инженерия и бизнес: интервью с основателями и инженерами ведущих AI-компаний",
        "url": "https://www.latent.space/feed",
        "site": "https://www.latent.space",
        "exclude": r"^\s*\[AINews\]",  # ежедневные сводки соцсетей — агрегатор, не авторский текст
    },
    {
        "id": "raschka",
        "symbol": "Ra",
        "name": "Ahead of AI",
        "author": "Себастьян Рашка",
        "about": "Глубокие и ясные разборы архитектур LLM и свежих научных работ",
        "url": "https://magazine.sebastianraschka.com/feed",
        "site": "https://magazine.sebastianraschka.com",
    },
    {
        "id": "understandingai",
        "symbol": "Ua",
        "name": "Understanding AI",
        "author": "Тимоти Б. Ли",
        "about": "Технический журналист объясняет, что на самом деле происходит в индустрии ИИ",
        "url": "https://www.understandingai.org/feed",
        "site": "https://www.understandingai.org",
    },
    {
        "id": "normaltech",
        "symbol": "Nt",
        "name": "AI as Normal Technology",
        "author": "Арвинд Нараянан и Саяш Капур",
        "about": "Профессора Принстона — трезвый взгляд на возможности, риски и будущее ИИ",
        "url": "https://www.normaltech.ai/feed",
        "site": "https://www.normaltech.ai",
    },
    {
        "id": "karpathy",
        "paywall": False,
        "symbol": "Ka",
        "name": "Andrej Karpathy",
        "author": "Андрей Карпатый",
        "about": "Сооснователь OpenAI, экс-глава AI в Tesla: редкие, но ключевые тексты",
        "url": "https://karpathy.bearblog.dev/feed/",
        "site": "https://karpathy.bearblog.dev",
    },
    {
        "id": "dwarkesh",
        "symbol": "Dw",
        "name": "Dwarkesh Podcast",
        "author": "Дваркеш Патель",
        "about": "Долгие интервью с ведущими умами ИИ о том, куда всё движется",
        "url": "https://www.dwarkesh.com/feed",
        "site": "https://www.dwarkesh.com",
    },
    {
        "id": "evans",
        "paywall": False,
        "symbol": "Be",
        "name": "Benedict Evans",
        "author": "Бенедикт Эванс",
        "about": "Аналитик технологических рынков: стратегия, бизнес-модели и экономика ИИ",
        "url": "https://www.ben-evans.com/benedictevans?format=rss",
        "site": "https://www.ben-evans.com",
    },
]

# Раздел «Новости» (добавлен 18.11.2026). Ленты проверены workflow «Feed check» с серверов GitHub.
NEWS = [
    {
        "id": "mittrai",
        "kind": "news",
        "paywall": False,
        "symbol": "Mt",
        "name": "MIT Technology Review",
        "author": "редакция MIT Technology Review",
        "about": "Журнал MIT: репортажи и расследования о том, как ИИ меняет индустрии и общество",
        "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        "site": "https://www.technologyreview.com/topic/artificial-intelligence/",
    },
    {
        "id": "decoder",
        "kind": "news",
        "paywall": False,
        "fetch_article": True,
        "symbol": "Dc",
        "name": "The Decoder",
        "author": "редакция The Decoder",
        "about": "Ежедневные новости ИИ: релизы моделей, исследования, индустрия",
        "url": "https://the-decoder.com/feed/",
        "site": "https://the-decoder.com",
    },
    {
        "id": "arsai",
        "kind": "news",
        "paywall": False,
        "fetch_article": True,
        "symbol": "Ar",
        "name": "Ars Technica AI",
        "author": "Бендж Эдвардс и редакция Ars Technica",
        "about": "Подробные новости об ИИ с трезвым взглядом на хайп",
        "url": "https://arstechnica.com/ai/feed/",
        "site": "https://arstechnica.com/ai/",
    },
    {
        "id": "willisonlinks",
        "kind": "news",
        "paywall": False,
        "symbol": "Wl",
        "name": "Simon Willison: ссылки",
        "author": "Саймон Уиллисон",
        "about": "Короткие комментарии к главным событиям дня: релизы, инструменты, исследования",
        "url": "https://simonwillison.net/atom/links/",
        "site": "https://simonwillison.net",
    },
    {
        "id": "bensbites",
        "kind": "news",
        "symbol": "Bb",
        "name": "Ben's Bites",
        "author": "Бен Тосселл",
        "about": "Рассылка о новинках ИИ: продукты, инструменты, сделки — коротко и по делу",
        "url": "https://www.bensbites.com/feed",
        "site": "https://www.bensbites.com",
    },
    {
        "id": "ainews",
        "kind": "news",
        "paywall": False,
        "include": r"^\s*\[AINews\]",
        "max_chars": 15000,  # сводки огромные (40–50 тыс. знаков): только абстракт, без полного перевода
        "symbol": "An",
        "name": "AINews",
        "author": "swyx и smol.ai",
        "about": "Ежедневная сводка того, что обсуждало AI-сообщество: X, Reddit, Discord",
        "url": "https://www.latent.space/feed",
        "site": "https://news.smol.ai",
    },
    {
        # не блог, а подборка ссылок: пересказы не переводятся, берутся первоисточники (см. digest/radar.py)
        "id": "tldrai",
        "kind": "news",
        "late": True,              # добавлен 19.11.2026, в существующий список — один раз
        "radar": "tldr",
        "paywall": False,
        "fetch_article": True,
        "article_min": 500,        # в ленте текста нет совсем: годится любой текст со страницы статьи от 500 знаков
        "min_score": 7,            # строже обычного: первоисточников много, переводить только сильные
        "max_per_issue": 4,        # не больше четырёх первоисточников из одного выпуска
        "lookback_days": 4,        # первоисточники — только из выпусков последних четырёх дней
        "symbol": "Tl",
        "name": "TLDR AI",
        "author": "редакция TLDR",
        "about": "Из ежедневной подборки берутся только первоисточники: блоги лабораторий и исследовательских центров",
        "url": "https://tldr.tech/api/rss/ai",
        "site": "https://tldr.tech/ai",
    },
]

# Вкладка «Мнения» (первая на странице): что пишут о развитии ИИ влиятельные люди — посты X и Bluesky.
# Просьба Валерия 07.12.2026; X — бесплатно через сводку AINews, Bluesky — открытый API (см. digest/social.py).
SOCIAL_SCORE_HINT = (
    "Это пост в соцсети, а не статья, и раздел для него — «Мнения»: что думают о развитии ИИ влиятельные люди "
    "(исследователи, основатели и руководители лабораторий, известные аналитики и критики). Ставь 7–10 содержательным "
    "мнениям, прогнозам, спорным тезисам, важным наблюдениям и инсайдам о будущем ИИ и его последствиях; "
    "6 — заметным анонсам компаний и моделей, которые активно обсуждают; 1–5 — рекламе, шуткам без мысли, "
    "мелким техническим подробностям, ссылкам без своего мнения. Короткий пост — не недостаток. "
    "Важен автор: 7 и выше — только если он сам авторитет в ИИ (известный исследователь, основатель или руководитель "
    "лаборатории, признанный инженер, аналитик, журналист или критик, который пишет об ИИ годами). Аккаунт компании "
    "или продукта, политик (кроме высказываний, которые прямо меняют политику в области ИИ), агрегатор новостей, "
    "инфлюенсер без своей экспертизы, случайный автор вирусного поста — не выше 6, даже если пост широко обсуждают."
)

# X: кого считать авторитетом (ники без @, регистр не важен). Плюс к ним сервер сам добавляет тех, на чьи посты
# сводка AINews ссылалась не меньше чем в min_issues выпусках за 14 дней (social.Social.x_authorities).
X_AUTHORITIES = [
    # исследователи и инженеры
    "karpathy", "ylecun", "geoffreyhinton", "JeffDean", "fchollet", "AndrewYNg", "drfeifei", "DrJimFan", "_jasonwei",
    "polynoamial", "hardmaru", "rasbt", "jeremyphoward", "lilianweng", "johnschulman2", "ilyasut", "NoamShazeer",
    "ch402", "NeelNanda5", "janleike", "AmandaAskell", "sleepinyourhat", "ShaneLegg", "percyliang", "chrmanning",
    "tri_dao", "srush_nlp", "yoavgo", "giffmana", "sebastienbubeck", "DanHendrycks", "NotTomBrown", "_aidan_clark_",
    "thsottiaux", "bcherny", "eliebakouch", "natolambert", "simonw", "swyx", "Thom_Wolf", "ClementDelangue",
    "JeanRemiKing", "MarkChen90", "woj_zaremba", "gdb", "aidan_mclau", "tszzl", "nearcyan", "teortaxesTex",
    "kipperrii", "jxmnop", "ESYudkowsky", "Miles_Brundage", "hlntnr", "jackclarkSF", "ajeya_cotra",
    "peterwildeford", "deanwball", "TheZvi", "emollick", "random_walker", "sayashk", "GaryMarcus", "tegmark",
    "erikbryn", "tylercowen", "benedictevans", "dwarkesh_sp", "kevinroose", "CaseyNewton", "timnitGebru",
    "emilymbender", "mmitchell_ai", "rodneyabrooks", "stevesi", "nathanbenaich", "eladgil", "pmarca", "paulg",
    "natfriedman", "danielgross", "vkhosla", "reidhoffman", "DavidSacks",
    # руководители лабораторий и компаний — как люди, а не аккаунты компаний
    "sama", "DarioAmodei", "demishassabis", "mustafasuleyman", "alexandr_wang", "arthurmensch", "sundarpichai",
    "satyanadella", "elonmusk", "finkd", "OfficialLoganK", "kevinweil", "mikeyk", "alexalbert__", "jaredkaplan",
    "_philschmid",
]
# аккаунты компаний, продуктов и рейтингов: их анонсы — в «Новостях» и «Сводке», не в «Мнениях»
X_ORGS = [
    "OpenAI", "OpenAIDevs", "ChatGPTapp", "ChatGPT", "AnthropicAI", "claudeai", "ClaudeDevs", "GoogleDeepMind",
    "GoogleAI", "GoogleResearch", "GeminiApp", "NewsFromGoogle", "Google", "AIatMeta", "MetaAI", "xai", "grok",
    "huggingface", "MistralAI", "deepseek_ai", "Alibaba_Qwen", "Kling_ai", "NanoBanana", "cohere", "ideogram_ai",
    "ArtificialAnlys", "arena", "lmarena_ai", "ValsAI", "perplexity_ai", "cursor_ai", "nvidia", "NVIDIAAI",
    "Microsoft", "MSFTResearch", "physical_int", "ZhihuFrontier", "Kalshi", "build", "LuminaBench", "axiommathai",
    "WeightSpaceLabs", "rowancheung", "kimmonismus", "_akhaliq", "omarsar0", "wallstengine", "ns123abc",
]
SOCIAL = [
    {
        "id": "xposts",
        "kind": "social",
        "late": True,              # добавлен 07.12.2026, в существующий список — один раз
        "radar": "x-ainews",
        "paywall": False,
        "article_min": 40,         # пост короткий: годится любой текст от 40 знаков
        "min_score": 7,            # анонсы компаний (6) — нет: раздел для мнений и прогнозов
        "max_per_issue": 10,       # из одной сводки AINews модель оценивает не больше десяти постов
        "lookback_days": 3,
        "authorities": X_AUTHORITIES,  # только посты авторитетных людей (21.12.2026)
        "orgs": X_ORGS,
        "min_issues": 4,           # кого AINews цитировала в 4+ выпусках за 14 дней — тоже авторитет
        "grok_per_issue": 25,      # из одной выборки Grok (дважды в день) модель оценивает до 25 постов
        "grok_min_score": 6,       # Grok уже отобрал авторитетов и обсуждаемое (решение 24.12.2026)
        "score_hint": SOCIAL_SCORE_HINT,
        "symbol": "X",
        "name": "X",
        "author": "самые обсуждаемые посты по сводке AINews",
        "about": "Самые обсуждаемые посты об ИИ в X: их каждый день отбирает сводка AINews, текст — из самого X",
        "url": "https://www.latent.space/feed",
        "site": "https://x.com",
    },
    {
        "id": "bluesky",
        "kind": "social",
        "late": True,
        "radar": "bluesky",
        "paywall": False,
        "article_min": 80,
        "min_score": 7,
        "max_per_issue": 6,        # модель оценивает не больше шести постов за день, от автора — один
        "lookback_days": 2,
        "min_age_hours": 6,        # реакции успевают набраться
        "min_engagement": 30,      # лайки + 2 × репосты + 3 × цитаты
        "score_hint": SOCIAL_SCORE_HINT,
        "symbol": "Bs",
        "name": "Bluesky",
        "author": "исследователи и авторы, ушедшие из X",
        "about": "Посты об ИИ исследователей и известных авторов в Bluesky: туда ушли многие учёные",
        # начальный список; проверен 21.12.2026 через public.api.bsky.app (getProfile, посты за 21 день).
        # Многие учёные и почти все руководители лабораторий из Bluesky ушли обратно в X (Karpathy, LeCun,
        # Jack Clark — ни одного поста за год), они остаются в списке X_AUTHORITIES. Остальных сервер находит
        # сам: кого люди из списка репостят и цитируют (social.Social.bsky_discover).
        "accounts": [
            # пишут постоянно
            "emollick.bsky.social", "simonwillison.net", "natolambert.bsky.social", "timnitgebru.blacksky.app",
            "emilymbender.bsky.social", "caseynewton.bsky.social", "edzitron.com", "meredithmeredith.bsky.social",
            "timkellogg.me", "tedunderwood.com", "bcmerchant.bsky.social", "abeba.blacksky.app",
            "erictopol.bsky.social", "rodneyabrooks.bsky.social", "eugenevinitsky.bsky.social", "beenwrekt.bsky.social",
            "anildash.com", "rachelcoldicutt.bsky.social", "cfiesler.bsky.social", "lilianedwards.bsky.social",
            "markriedl.bsky.social", "ali-alkhatib.com", "cwarzel.bsky.social", "gergely.pragmaticengineer.com",
            "booch.com", "littmath.bsky.social", "thezvi.bsky.social", "j2bryson.bsky.social",
            "melaniemitchell.bsky.social", "zey.bsky.social",
            # пишут редко, но авторитетны
            "yoshuabengio.bsky.social", "jeffdean.bsky.social", "garymarcus.bsky.social", "randomwalker.bsky.social",
            "sayash.bsky.social", "mmitchell.bsky.social", "erikbryn.bsky.social", "howard.fm", "kyunghyuncho.bsky.social",
            "milesbrundage.bsky.social", "hlntnr.bsky.social", "swyx.io", "thomwolf.bsky.social", "karenhao.bsky.social",
            "kevinroose.com", "willknight.bsky.social", "rasbt.bsky.social", "teorth.bsky.social", "colah.bsky.social",
            "dacemoglumit.bsky.social", "katecrawford.bsky.social", "srushnlp.bsky.social", "mpshanahan.bsky.social",
        ],
        "discover_min_cites": 2,       # нового автора репостят или цитируют двое из списка за 14 дней
        "discover_min_followers": 5000,
        "discover_max": 40,            # авто-авторов не больше 40
        "url": "https://public.api.bsky.app",
        "site": "https://bsky.app",
    },
]

# Вкладка «Сводка» (вторая): раз в сутки сервер сам пишет сводку о новом у Google, Anthropic, OpenAI и xAI
# (просьба Валерия 07.12.2026, см. digest/brief.py). Это не лента: radar — чтобы её не читали как RSS.
BRIEF = [
    {
        "id": "brief",
        "kind": "brief",
        "late": True,
        "radar": "brief",
        "paywall": False,
        "symbol": "Св",
        "name": "Сводка дня",
        "author": "пишет ИИ по материалам за сутки",
        "about": "Что нового у Google, Anthropic, OpenAI и xAI: модели, возможности, приёмы работы — каждое утро",
        "url": "https://aidigestbot.netlify.app",
        "site": "https://aidigestbot.netlify.app",
    },
]

FEEDS = FEEDS + NEWS + SOCIAL + BRIEF
