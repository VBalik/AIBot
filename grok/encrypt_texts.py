"""Шифрует полные тексты длинных постов X для picks.json (запускается на Mac Валерия, см. CLAUDE.md, «Выборка Grok»).

Вход (stdin): JSON {"<номер поста>": "<дословный текст поста>", ...}.
Пароль дайджеста — в переменной AIBOT_DIGEST_PASSWORD (run.sh берёт его из связки ключей macOS:
security find-generic-password -s aibot-digest -w). Выход (stdout): {"iv", "ct"} — поле `texts` для picks.json.
Формат как у переводов (gzip → AES-256-GCM, ключ PBKDF2-SHA256), соль и число итераций — из открытого feed.json;
сервер расшифровывает тем же DIGEST_PASSWORD (social.picks_texts). Неверный пароль — ошибка, а не мусор.
Нужен пакет cryptography (pip install cryptography).
"""
import base64
import gzip
import json
import os
import sys
import urllib.request

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

FEED = "https://raw.githubusercontent.com/VBalik/AIBot/data/feed.json"
CHECK = b"ai-digest-ok"  # как build.CHECK_PLAINTEXT


def main() -> None:
    password = os.environ.get("AIBOT_DIGEST_PASSWORD", "")
    if not password:
        sys.exit("нет AIBOT_DIGEST_PASSWORD")
    texts = json.load(sys.stdin)
    meta = json.loads(urllib.request.urlopen(FEED, timeout=30).read())["crypto"]
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(meta["salt"]),
                     iterations=int(meta["iterations"])).derive(password.encode("utf-8"))
    check = meta["check"]
    try:
        ok = AESGCM(key).decrypt(base64.b64decode(check["iv"]), base64.b64decode(check["ct"]), None) == CHECK
    except Exception:  # noqa: BLE001
        ok = False
    if not ok:
        sys.exit("пароль не совпадает с паролем дайджеста")
    iv = os.urandom(12)
    data = gzip.compress(json.dumps(texts, ensure_ascii=False).encode("utf-8"), mtime=0)
    json.dump({"iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(AESGCM(key).encrypt(iv, data, None)).decode()},
              sys.stdout)


if __name__ == "__main__":
    main()
