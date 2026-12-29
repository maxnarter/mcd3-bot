import requests, json, pathlib, os, sys, html

BOT_TOKEN = os.environ["BOT_TOKEN"]
VK_TOKEN = os.environ["VK_TOKEN"]
TARGET = os.environ["VK_CHANNEL"]
ADMIN_ID = os.environ["ADMIN_ID"]

DOMAIN = "m_okt"
STATE = pathlib.Path("vk_state.json")
TG = f"https://api.telegram.org/bot{BOT_TOKEN}"


def safe(e):
    return str(e).replace(BOT_TOKEN, "***").replace(VK_TOKEN, "***")


def tg(method, payload):
    r = requests.post(f"{TG}/{method}", json=payload, timeout=20)
    r.raise_for_status()
    return r.json()["result"]


def notify_admin(text):
    try:
        tg("sendMessage", {"chat_id": ADMIN_ID, "text": text})
    except Exception:
        pass


def vk_posts():
    r = requests.post("https://api.vk.com/method/wall.get", data={
        "domain": DOMAIN, "count": 10, "filter": "owner",
        "access_token": VK_TOKEN, "v": "5.199",
    }, timeout=20)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        e = data["error"]
        raise RuntimeError(f"VK {e.get('error_code')}: {e.get('error_msg')}")
    return data["response"]["items"]


def post_text(item):
    text = (item.get("text") or "").strip()
    if not text and item.get("copy_history"):
        orig = (item["copy_history"][0].get("text") or "").strip()
        text = ("Репост: " + orig) if orig else ""
    return text


def photo_url(item):
    sources = [item] + item.get("copy_history", [])
    for src in sources:
        for a in src.get("attachments", []):
            if a.get("type") == "photo":
                sizes = a["photo"]["sizes"]
                best = max(sizes, key=lambda s: s.get("width", 0) * s.get("height", 0))
                return best["url"]
    return None


def publish(item):
    link = f"https://vk.com/wall{item['owner_id']}_{item['id']}"
    tail = f'\n\n<a href="{link}">Открыть во ВКонтакте</a>'
    text = post_text(item)
    photo = photo_url(item)

    if photo:
        raw = text[:900] + ("…" if len(text) > 900 else "")
        try:
            tg("sendPhoto", {
                "chat_id": TARGET, "photo": photo,
                "caption": html.escape(raw, quote=False) + tail,
                "parse_mode": "HTML",
            })
            return
        except Exception as e:
            print("не удалось отправить фото:", safe(e))

    raw = text[:3800] + ("…" if len(text) > 3800 else "")
    body = html.escape(raw, quote=False) if raw else "Новая запись"
    tg("sendMessage", {
        "chat_id": TARGET, "text": body + tail, "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    })


state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}

try:
    items = vk_posts()
    ids = [i["id"] for i in items]
    last = state.get("last_id")

    if last is None:
        if ids:
            state["last_id"] = max(ids)
            notify_admin(f"Мониторинг {DOMAIN} запущен. Последняя запись: {max(ids)}")
    else:
        new = sorted((i for i in items if i["id"] > last), key=lambda i: i["id"])
        for it in new:
            publish(it)
            state["last_id"] = it["id"]
            STATE.write_text(json.dumps(state), encoding="utf-8")

    state["fails"] = 0
    STATE.write_text(json.dumps(state), encoding="utf-8")
except Exception as e:
    state["fails"] = state.get("fails", 0) + 1
    STATE.write_text(json.dumps(state), encoding="utf-8")
    print("ошибка:", safe(e))
    if state["fails"] in (3, 36):
        notify_admin(f"VK-бот: ошибка {state['fails']} раз подряд: {safe(e)}")
    sys.exit(0)
