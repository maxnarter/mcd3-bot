import requests, hashlib, json, pathlib, re, os, sys
from bs4 import BeautifulSoup

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
ADMIN_ID = os.environ["ADMIN_ID"]

# Зеленоград-Крюково = 80710, Ипподром = 9802
PAGES = {
    "В сторону Ипподрома (Раменского)": "https://www.tutu.ru/rasp.php?st1=80710&st2=9802",
    "В сторону Зеленограда (Крюково)": "https://www.tutu.ru/rasp.php?st1=9802&st2=80710",
}
SELECTOR = ".mhcs.kite-text-neutral-primary"
KEYWORDS = ("D3", "МЦД-3", "Ипподром", "Химки", "Останкино", "Ухтомская", "Люберцы", "Зеленоград-Крюково", "Ховрино", "Сходня", "Авиамоторная", "Митьково", "Электрозаводская", "Перово", "Быково", "Отдых", "Моссельмаш", "Грачёвская", "Грачевская")
MIN_LEN = 40
STATE = pathlib.Path("state.json")
HEADERS = {"User-Agent": "Mozilla/5.0"}

def tg(chat, text):
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={
            "chat_id": chat,
            "text": text,
            "link_preview_options": {"is_disabled": True},
        },
        timeout=20,
    )
    r.raise_for_status()

def banner_text(url):
    html = requests.get(url, headers=HEADERS, timeout=20).text
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for el in soup.select(SELECTOR):
        t = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        print("  кандидат:", t[:120])
        if len(t) >= MIN_LEN and any(k in t for k in KEYWORDS):
            found.append(t)
    return " | ".join(dict.fromkeys(found))

state = json.loads(STATE.read_text()) if STATE.exists() else {}
try:
    for name, url in PAGES.items():
        print(name)
        cur = banner_text(url)
        h = hashlib.md5(cur.encode()).hexdigest() if cur else ""
        if h != state.get(name, ""):
            if cur:
                tg(CHANNEL, f"⚠️ МЦД-3 · {name}\n\n{cur}\n\nИсточник: Tutu.ru\n{url}")
            elif state.get(name):
                tg(CHANNEL, f"✅ Предупреждение снято · {name}")
            state[name] = h
            STATE.write_text(json.dumps(state))
except Exception as e:
    tg(ADMIN_ID, f"Ошибка скрипта: {e}")
    sys.exit(1)
