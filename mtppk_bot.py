import requests, json, pathlib, os, sys, html, re, time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = os.environ["ADMIN_ID"]
# если секрет NEWS_CHANNEL не задан, уведомления придут вам в личку
TARGET = os.environ.get("NEWS_CHANNEL") or ADMIN_ID

# (адрес страницы со списком, значок в уведомлении)
SOURCES = (
    ("https://mtppk.ru/news", "🆕 <b>МТ ППК:</b>"),
    ("https://mtppk.ru/news/index.php?section=200", "📆 <b>МТ ППК:</b>"),
)
BASE = "https://mtppk.ru"
SKIP = ("рассказали о безопасности", "провели урок безопасности", "расскажем о путешествующих", "зацепинг", "это очень опасно", "калязин", "углич", "ржев", "савёлово", "сонково", "удомля", "земцы", "жарковский", "селигер")  # строчными; оставьте здесь свои фразы
# сколько самых свежих материалов отправить при подключении нового источника
SEND_LATEST_ON_INIT = 1
LINK_RE = re.compile(r"^(https://mtppk\.ru)?/news/[^/?#]+/?$")
STATE = pathlib.Path("mtppk_state.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "ru-RU,ru;q=0.9",
}
TG = f"https://api.telegram.org/bot{BOT_TOKEN}"


def tg(chat, text, html_mode=False):
    payload = {"chat_id": chat, "text": text,
               "link_preview_options": {"is_disabled": True}}
    if html_mode:
        payload["parse_mode"] = "HTML"
    r = requests.post(f"{TG}/sendMessage", json=payload, timeout=20)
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


def news_items(url):
    soup = BeautifulSoup(fetch(url), "html.parser")
    order, best = [], {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not LINK_RE.match(href):
            continue
        link = urljoin(BASE, href)
        if link not in order:
            order.append(link)
        attr = re.sub(r"\s+", " ", a.get("title") or "").strip()
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        if attr:
            cand = (2, attr)
        elif text:
            cand = (1, text)
        else:
            continue
        cur = best.get(link)
        if (cur is None or cand[0] > cur[0]
                or (cand[0] == cur[0] and len(cand[1]) > len(cur[1]))):
            best[link] = cand
    return [(link, best[link][1]) for link in order if link in best]


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
known = state.setdefault("seen", [])
had_known = bool(known)
if "inited" not in state:
    # старый файл состояния: первый источник уже отслеживался
    state["inited"] = [SOURCES[0][0]] if had_known else []
inited = state["inited"]


def save():
    state["seen"] = known[-500:]
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


try:
    to_send, errors, total = [], [], 0
    for url, icon in SOURCES:
        try:
            items = news_items(url)
        except Exception as e:
            print("ошибка загрузки", url, ":", e)
            errors.append(f"{url}: {e}")
            continue
        print(url)
        for l, t in items[:10]:
            print("  ", l, "|", t)
        total += len(items)
        if url not in inited:
            # источник подключён впервые: старое запоминаем молча
            fresh_items = [(l, t) for l, t in items if l not in known]
            n_latest = SEND_LATEST_ON_INIT if had_known else 0
            for l, t in fresh_items[:n_latest]:
                to_send.append((l, t, icon))
            for l, t in fresh_items[n_latest:]:
                known.append(l)
            inited.append(url)
        else:
            for l, t in items:
                if l not in known and all(l != x[0] for x in to_send):
                    to_send.append((l, t, icon))

    if total == 0:
        raise RuntimeError("ни одной новости не найдено: " + "; ".join(errors))

    if not had_known:
        save()
        notify_admin(f"Мониторинг mtppk.ru запущен. Запомнил материалов: {len(known)}")
    else:
        for link, title, icon in reversed(to_send):
            if any(s in title.lower() for s in SKIP):
                print("пропущено:", title)
                known.append(link)
                save()
                continue
            tg(TARGET,
               f'{icon} <b>{html.escape(title, quote=False)}</b>\n\n<a href="{link}">Читать на сайте</a>',
               html_mode=True)
            known.append(link)
            save()
    state["fails"] = 0
    save()
except Exception as e:
    state["fails"] = state.get("fails", 0) + 1
    save()
    print("ошибка:", e)
    if state["fails"] in (3, 36):
        notify_admin(f"МТППК-бот: ошибка {state['fails']} раз подряд: {e}")
sys.exit(0)
