import requests, hashlib, json, pathlib, re, os, sys, html, time
from bs4 import BeautifulSoup

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
ADMIN_ID = os.environ["ADMIN_ID"]

# Зеленоград-Крюково = 80710, Ипподром = 9802
PAGES = {
    "В сторону Раменского (Ипподрома)": "https://www.tutu.ru/rasp.php?st1=80710&st2=9802",
    "В сторону Зеленограда (Крюково)": "https://www.tutu.ru/rasp.php?st1=9802&st2=80710",
}
SELECTOR = ".mhcs.kite-text-neutral-primary"
KEYWORDS = ("d3", "мцд", "задерж", "опозд", "медленн", "сокращ", "отмен",
            "внимание", "нет движения", "сбо", "раменск", "мцд-3", "транзит")
EXCLUDE = ("модернизац", "ремонтн")  # слова-исключения строчными, например ("ремонтн",)
MIN_LEN = 40
LONG_LEN = 440  # длиннее этого текст сворачивается в цитату
STATE = pathlib.Path("state.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "ru-RU,ru;q=0.9",
}
API = f"https://api.telegram.org/bot{TOKEN}"
FOOTER = '\n\nИсточник: <a href="https://www.tutu.ru/rasp.php?st1=80710&amp;st2=9802">Tutu.ru</a>'


class LoadError(Exception):
    pass


def safe(e):
    # убирает токен из текста ошибки (в адресе запроса он виден)
    return str(e).replace(TOKEN, "***")


def api(method, payload):
    r = requests.post(f"{API}/{method}", json=payload, timeout=20)
    r.raise_for_status()
    return r.json()["result"]


def send(text):
    return api("sendMessage", {
        "chat_id": CHANNEL, "text": text + FOOTER, "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    })["message_id"]


def reply(msg_id, text, footer=True):
    api("sendMessage", {
        "chat_id": CHANNEL,
        "text": text + (FOOTER if footer else ""),
        "parse_mode": "HTML",
        "reply_parameters": {"message_id": msg_id, "allow_sending_without_reply": True},
        "link_preview_options": {"is_disabled": True},
    })


def notify_admin(text):
    try:
        api("sendMessage", {"chat_id": ADMIN_ID, "text": text})
    except Exception:
        pass


def fmt(text, prefix):
    esc = html.escape(text, quote=False)
    if len(text) > LONG_LEN:
        return f"{prefix}\n<blockquote expandable>{esc}</blockquote>"
    return f"{prefix} {esc}"


def sentences(text):
    parts = re.split(r'(?<=[.!?…])\s+(?=[А-ЯЁA-Z«"“(\d])', text.strip())
    return [p.strip() for p in parts if p.strip()]


def strip_attention(s):
    new = re.sub(r"(?i)^внимание\s*[!:.]*\s*", "", s).strip()
    if new != s and new:
        new = new[0].upper() + new[1:]
    return new


def update_body(old, new):
    old_s = {strip_attention(s) for s in sentences(old)}
    new_s = [strip_attention(s) for s in sentences(new)]
    new_s = [s for s in new_s if s]
    changed = [s for s in new_s if s not in old_s]
    return " ".join(changed or new_s) or new


def fetch(url):
    last = None
    for i in range(2):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(10, 25))
            r.raise_for_status()
            return r.text
        except Exception as e:
            last = e
            print("  попытка", i + 1, "не удалась:", e)
            time.sleep(3)
    raise last


def banner_texts(url):
    soup = BeautifulSoup(fetch(url), "html.parser")
    found = []
    for el in soup.select(SELECTOR):
        t = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        print("  кандидат:", t[:120])
        low = t.lower()
        if (len(t) >= MIN_LEN
                and any(k in low for k in KEYWORDS)
                and not any(x in low for x in EXCLUDE)):
            found.append(t)
    return found


def all_banners():
    texts, errors = [], []
    for name, url in PAGES.items():
        print(name)
        try:
            found = banner_texts(url)
        except Exception as e:
            print("  ошибка загрузки:", e)
            errors.append(f"{name}: {e}")
            continue
        for t in found:
            if t not in texts:
                texts.append(t)
    return "\n\n".join(texts), errors


def fresh():
    return {"hash": "", "raw": "", "msg_id": None, "miss": 0, "n": 0}


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
st = state.get("d3")
if not isinstance(st, dict):
    st = fresh()

try:
    cur, errors = all_banners()
    if not cur and errors:
        raise LoadError("; ".join(errors))
    state["fails"] = 0

    # «Внимание!» при сравнении плашек не учитывается
    norm = " ".join(strip_attention(s) for s in sentences(cur))
    h = hashlib.md5(norm.encode()).hexdigest() if cur else ""

    if cur:
        st["miss"] = 0
        if h != st.get("hash", ""):
            if st.get("msg_id") is None:
                st["msg_id"] = send(fmt(cur, "🕐"))
                st["n"] = 0
            else:
                n = st.get("n", 0) + 1
                label = "Обновление" if n == 1 else f"Обновление {n}"
                body = update_body(st.get("raw", ""), cur)
                reply(st["msg_id"], fmt(body, f"☝🏻 <b>{label}:</b>"))
                st["n"] = n
            st["hash"] = h
            st["raw"] = cur
    elif st.get("msg_id") is not None:
        st["miss"] = st.get("miss", 0) + 1
        if st["miss"] >= 2:
            reply(st["msg_id"], "✅ Предупреждение снято", footer=False)
            st = fresh()

    state["d3"] = st
    save(state)
except LoadError as e:
    state["fails"] = state.get("fails", 0) + 1
    save(state)
    if state["fails"] in (3, 36):
        notify_admin(f"Tutu не открывается {state['fails']} проверок подряд: {safe(e)}")
except Exception as e:
    notify_admin(f"Ошибка скрипта: {safe(e)}")
    sys.exit(1)
