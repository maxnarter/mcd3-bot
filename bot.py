import requests, hashlib, json, pathlib, re, os, sys, html, time
from bs4 import BeautifulSoup

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL"]
ADMIN_ID = os.environ["ADMIN_ID"]

PAGES = {
    "В сторону Раменского (Ипподрома)": "https://www.tutu.ru/rasp.php?st1=80710&st2=9802",
    "В сторону Зеленограда (Крюково)": "https://www.tutu.ru/rasp.php?st1=9802&st2=80710",
}
SELECTOR = ".mhcs.kite-text-neutral-primary"
KEYWORDS = ("d3", "мцд", "задерж", "опозд", "медленн", "сокращ", "отмен",
            "внимание", "нет движения", "сбо", "раменск", "мцд-3", "транзит")
EXCLUDE = ("модернизац", "ремонтн")
MIN_LEN = 40
LONG_LEN = 440
PARAGRAPH_PER_SENTENCE = False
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


def fmt(text, prefix, layout=True):
    text = text.replace("—", "–")
    head, rest = split_headline(text) if layout else (text, "")
    esc_head = html.escape(head, quote=False)
    if not rest:
        if len(text) > LONG_LEN:
            return f"{prefix}\n<blockquote expandable>{esc_head}</blockquote>"
        return f"{prefix} {esc_head}"
    esc_rest = html.escape(rest, quote=False)
    if len(text) > LONG_LEN:
        return f"{prefix} {esc_head}\n\n<blockquote expandable>{esc_rest}</blockquote>"
    return f"{prefix} {esc_head}\n\n{esc_rest}"


_ABBR = re.compile(r"(?<![\w.])(о\.п|ж\.д|ст|пл|т\.д|т\.п|т\.е|т\.к)\.", re.I)


def sentences(text):
    protected = _ABBR.sub(lambda m: m.group(1) + "\uE000", text.strip())
    parts = re.split(r'(?<=[.!?…])\s+(?=[А-ЯЁA-Z«"“(\d])', protected)
    return [p.replace("\uE000", ".").strip() for p in parts if p.strip()]


def strip_attention(s):
    new = re.sub(r"(?i)^внимание\s*[!:.]*\s*", "", s).strip()
    if new != s and new:
        new = new[0].upper() + new[1:]
    return new
    
    
def has_attention(text):
    return any(re.match(r"(?i)внимание\b", s) for s in sentences(text))


def split_headline(text):
    sents = sentences(text)
    if not sents:
        return text.strip(), ""
    first, i = sents[0], 1
    if strip_attention(first) == "" and len(sents) > 1:
        first, i = f"{first} {sents[1]}", 2
    if first.endswith(".") and not first.endswith(".."):
        first = first[:-1].rstrip()
    sep = "\n\n" if PARAGRAPH_PER_SENTENCE else " "
    return first, sep.join(sents[i:])


def update_body(old, new):
    old_s = {strip_attention(s) for s in sentences(old)}
    new_s = [strip_attention(s) for s in sentences(new)]
    new_s = [s for s in new_s if s]
    changed = [s for s in new_s if s not in old_s]
    return " ".join(changed or new_s) or new


def norm_hash(text):
    norm = " ".join(strip_attention(s) for s in sentences(text))
    return hashlib.md5(norm.encode()).hexdigest()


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


def page_texts():
    """{название страницы: текст плашек на ней ('' если нет, None если не загрузилась)}"""
    texts, errors = {}, []
    for name, url in PAGES.items():
        print(name)
        try:
            found = banner_texts(url)
        except Exception as e:
            print("  ошибка загрузки:", safe(e))
            errors.append(f"{name}: {safe(e)}")
            texts[name] = None
            continue
        texts[name] = "\n\n".join(dict.fromkeys(found))
    return texts, errors


def fresh():
    return {"hash": "", "raw": "", "msg_id": None, "miss": 0, "n": 0}


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
threads = state.setdefault("threads", {})
for _name in PAGES:
    if not isinstance(threads.get(_name), dict):
        threads[_name] = fresh()


def thread_n(msg_id):
    return max((t.get("n", 0) for t in threads.values() if t.get("msg_id") == msg_id), default=0)


def set_n(msg_id, n):
    for t in threads.values():
        if t.get("msg_id") == msg_id:
            t["n"] = n


def find_twin(name, h, same_msg=None):
    for other, t in threads.items():
        if other == name or t.get("msg_id") is None:
            continue
        if same_msg is not None and t["msg_id"] != same_msg:
            continue
        if t.get("hash") == h:
            return t
    return None


def process(name, cur, texts):
    st = threads[name]
    if cur:
        st["miss"] = 0
        h = norm_hash(cur)
        if h == st.get("hash"):
            return
        if st.get("msg_id") is None:
            twin = find_twin(name, h)
            if twin:
                st["msg_id"] = twin["msg_id"]
                st["n"] = thread_n(twin["msg_id"])
            else:
                st["msg_id"] = send(fmt(cur, "❗️🕐" if has_attention(cur) else "🕐"))
                st["n"] = 0
        else:
            mid = st["msg_id"]
            if find_twin(name, h, same_msg=mid):
                st["n"] = thread_n(mid)
            else:
                n = thread_n(mid) + 1
                label = "Обновление" if n == 1 else f"Обновление {n}"
                body = update_body(st.get("raw", ""), cur)
                reply(mid, fmt(body, f"☝🏻 <b>{label}:</b>"))
                set_n(mid, n)
        st["hash"] = h
        st["raw"] = cur
    elif st.get("msg_id") is not None:
        st["miss"] = st.get("miss", 0) + 1
        if st["miss"] >= 2:
            mid = st["msg_id"]
            others = [o for o, t in threads.items()
                      if o != name and t.get("msg_id") == mid]
            if any(texts.get(o) != "" for o in others):
                threads[name] = fresh()
            else:
                reply(mid, "✅ Предупреждение снято", footer=False)
                for t_name in [name] + others:
                    threads[t_name] = fresh()


try:
    texts, errors = page_texts()
    if all(v is None for v in texts.values()):
        raise LoadError("; ".join(errors))
    state["fails"] = 0

    for name, cur in texts.items():
        if cur is None:
            continue
        process(name, cur, texts)
        save(state)
    save(state)
except LoadError as e:
    state["fails"] = state.get("fails", 0) + 1
    save(state)
    if state["fails"] in (3, 36):
        notify_admin(f"Tutu не открывается {state['fails']} проверок подряд: {safe(e)}")
except Exception as e:
    notify_admin(f"Ошибка скрипта: {safe(e)}")
    sys.exit(1)
