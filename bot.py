import requests, hashlib, json, pathlib, re, os, sys, html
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
KEYWORDS = ("D3", "МЦД-3", "Ипподром", "Зеленоград", "Крюково", "Химк", "Раменское", "Быково", "нет движения", "Люберцы", "Отдых", "Ховрино", "Останкино", "Внимание!")
EXCLUDE = ("в связи с проведением ремонтных работ по модернизации инфраструктуры октябрьской жд")  # слова-исключения строчными, например ("ремонтн",)
MIN_LEN = 40
STATE = pathlib.Path("state.json")
HEADERS = {"User-Agent": "Mozilla/5.0"}
API = f"https://api.telegram.org/bot{TOKEN}"
FOOTER = '\n\nИсточник: <a href="https://www.tutu.ru/rasp.php?st1=80710&amp;st2=9802">Tutu.ru</a>'


def api(method, payload):
    r = requests.post(f"{API}/{method}", json=payload, timeout=20)
    r.raise_for_status()
    return r.json()["result"]


def send(text):
    return api("sendMessage", {
        "chat_id": CHANNEL, "text": text + FOOTER, "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    })["message_id"]


def edit(msg_id, text):
    api("editMessageText", {
        "chat_id": CHANNEL, "message_id": msg_id, "text": text + FOOTER,
        "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
    })


def notify_admin(text):
    try:
        api("sendMessage", {"chat_id": ADMIN_ID, "text": text})
    except Exception:
        pass


def banner_texts(url):
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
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
    texts, failed, where = [], False, []
    for name, url in PAGES.items():
        print(name)
        try:
            found = banner_texts(url)
        except Exception as e:
            print("  ошибка загрузки:", e)
            failed = True
            continue
        if found:
            where.append(name)
        for t in found:
            if t not in texts:
                texts.append(t)
    return "\n\n".join(texts), failed, where


def header(where):
    if len(where) == 1:
        return f"⚠️ МЦД-3 • {where[0]}"
    return "⚠️ МЦД-3"


def fresh():
    return {"hash": "", "msg_id": None, "text": "", "n": 0, "miss": 0}


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
st = state.get("d3")
if not isinstance(st, dict):
    st = fresh()

try:
    cur, failed, where = all_banners()
    if not cur and failed:
        raise RuntimeError("не удалось загрузить страницу Tutu")

    h = hashlib.md5(cur.encode()).hexdigest() if cur else ""

    if cur:
        st["miss"] = 0
        if h != st["hash"]:
            esc = html.escape(cur, quote=False)
            first = f"{header(where)}\n\n{esc}"
            if st["msg_id"] is None:
                text, n = first, 0
                st["msg_id"] = send(text)
            else:
                n = st["n"] + 1
                label = "Обновление" if n == 1 else f"Обновление {n}"
                text = st["text"] + f"\n\n<b>{label}:</b> {esc}"
                try:
                    edit(st["msg_id"], text)
                except Exception:
                    text, n = first, 0
                    st["msg_id"] = send(text)
            st.update(hash=h, text=text, n=n)
    elif st["msg_id"] is not None:
        st["miss"] += 1
        if st["miss"] >= 2:
            text = st["text"] + "\n\n✅ <b>Предупреждение снято</b>"
            try:
                edit(st["msg_id"], text)
            except Exception:
                send("✅ Предупреждение снято")
            st = fresh()

    state["d3"] = st
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
except Exception as e:
    notify_admin(f"Ошибка скрипта: {e}")
    sys.exit(1)
