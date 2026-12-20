import requests, json, pathlib, os, sys, re, time
from urllib.parse import urljoin
from bs4 import BeautifulSoup, NavigableString, Tag, Comment
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = os.environ["ADMIN_ID"]
# если секрет NEWS_CHANNEL не задан, уведомления придут вам в личку
TARGET = os.environ.get("NEWS_CHANNEL") or ADMIN_ID

URL = "https://mtppk.ru/passengers/stoimost"
BASE = "https://mtppk.ru"
PATTERN = re.compile(r"Узнать\b.{0,60}?\bс\s+(\d{2}\.\d{2}\.\d{4})", re.I)
SECTIONS = (
    ("6000-е", "6000-е (пригородные)"),
    ("7000-е", "7000-е «Ласточка»"),
)
STATE = pathlib.Path("mtppk_tariff_state.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "ru-RU,ru;q=0.9",
}
TG = f"https://api.telegram.org/bot{BOT_TOKEN}"


def tg(chat, text):
    r = requests.post(f"{TG}/sendMessage", json={
        "chat_id": chat, "text": text,
        "link_preview_options": {"is_disabled": True},
    }, timeout=20)
    r.raise_for_status()


def notify_admin(text):
    try:
        tg(ADMIN_ID, text)
    except Exception:
        pass


def fetch(url):
    last = None
    for i in range(2):
        try:
            r = requests.get(url, headers=HEADERS, timeout=(10, 25), verify=False)
            r.raise_for_status()
            return r.text
        except Exception as e:
            last = e
            print("попытка", i + 1, "не удалась:", e)
            time.sleep(3)
    raise last


def parse(page):
    soup = BeautifulSoup(page, "html.parser")
    section, prev = None, ""
    found = {}
    for node in soup.descendants:
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString):
            if node.parent is not None and node.parent.name in ("script", "style"):
                continue
            s = re.sub(r"\s+", " ", str(node)).strip()
            if not s:
                continue
            for marker, name in SECTIONS:
                if marker in s:
                    section = name
                    break
            else:
                if not PATTERN.search(s):
                    prev = s
        elif isinstance(node, Tag) and node.name == "a":
            text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
            m = PATTERN.search(text)
            if not m:
                continue
            href = (node.get("href") or "").strip()
            link = ""
            if href and not href.startswith(("#", "javascript")):
                link = urljoin(BASE, href)
            e = {"section": section or "прочее", "label": prev,
                 "text": m.group(0), "date": m.group(1), "link": link}
            found[key(e)] = e
    return list(found.values())


def key(e):
    return f"{e['section']}|{e['label']}|{e['date']}|{e['link']}"


def message(e):
    mark = "🔔 " if int(e["date"][-4:]) >= 2027 else ""
    lines = [
        f"{mark}МТППК: на странице тарифов появилось обновление",
        f"{e['section']} · {e['label']}",
        e["text"],
        e["link"] if e["link"] else "(ссылку на файл определить не удалось)",
        URL,
    ]
    return "\n".join(lines)


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save():
    state["items"] = state.get("items", [])[-300:]
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


try:
    entries = parse(fetch(URL))
    for e in entries:
        print(e["section"], "|", e["label"], "|", e["text"], "|", e["link"])
    if not entries:
        raise RuntimeError("на странице не найдено ни одной строки «Узнать … с ДД.ММ.ГГГГ»")

    known = state.get("items")
    if known is None:
        state["items"] = [key(e) for e in entries]
        lines = [f"{e['section']} · {e['label']}: с {e['date']}" for e in entries]
        notify_admin("Слежу за тарифами МТППК. Сейчас на странице:\n" + "\n".join(lines))
    else:
        for e in entries:
            if key(e) not in known:
                tg(TARGET, message(e))
                known.append(key(e))
        state["items"] = known
    state["fails"] = 0
    save()
except Exception as e:
    state["fails"] = state.get("fails", 0) + 1
    save()
    print("ошибка:", e)
    if state["fails"] in (3, 36):
        notify_admin(f"Слежение за тарифами МТППК: ошибка {state['fails']} раз подряд: {e}")
sys.exit(0)
