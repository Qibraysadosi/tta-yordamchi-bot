"""Serverda haqiqiy ma'lumot bilan tezkor tekshiruv — faqat o'qish (GET), hech narsa o'zgarmaydi.

Konteyner ichida Mini App API manzillarini egasi nomidan chaqiradi (imzo bot tokeni bilan shu yerning o'zida
hisoblanadi — token ekranga chiqmaydi) va har manzil uchun holat kodi, vaqt, hajm va SONLARNI chiqaradi: ism, telefon,
matn yoki maxfiy qiymat chiqmaydi. Sekin (2 soniyadan uzoq) va xato javoblar belgilanadi.

Serverda (bot papkasida), fayl data/ ichiga qo'yilgan bo'lsa:
    docker compose exec -T claude-bot python - < data/server_smoke.py"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PORT = os.environ.get("WEBAPP_PORT", "8091")
BASE = f"http://127.0.0.1:{PORT}"
SLOW_MS = 2000
problems: list[str] = []


def sign(uid: int) -> str:
    fields = {"auth_date": str(int(time.time())), "query_id": "smoke",
              "user": json.dumps({"id": uid, "first_name": "Smoke"}, separators=(",", ":"))}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", os.environ["TELEGRAM_BOT_TOKEN"].encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(fields)


def fetch(url: str, auth: str | None = None) -> tuple[int, int, bytes]:
    request = urllib.request.Request(url, headers={"Authorization": "tma " + auth} if auth else {})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            body, status = response.read(), response.status
    except urllib.error.HTTPError as exc:
        body, status = exc.read(), exc.code
    except Exception as exc:  # noqa: BLE001 — tarmoq xatosi ham natija
        body, status = type(exc).__name__.encode(), 0
    return status, int((time.perf_counter() - started) * 1000), body


def shape(data) -> str:
    """Yuqori darajadagi kalitlar: ro'yxat / lug'at — uzunligi, son va mantiqiy qiymat — o'zi, matn — faqat uzunligi."""
    if not isinstance(data, dict):
        return type(data).__name__
    parts = []
    for key, value in data.items():
        if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
            parts.append(f"{key}:{value}")
        elif isinstance(value, (list, dict)):
            parts.append(f"{key}[{len(value)}]")
        else:
            parts.append(f"{key}~{len(str(value))}")
    return " ".join(parts)


def nums(data) -> str:
    """Lug'atdagi sonlar (masalan, natijalar bo'yicha sanoq)."""
    if not isinstance(data, dict):
        return "-"
    return " ".join(f"{k}:{v}" for k, v in data.items() if isinstance(v, (int, float, bool)))


def call(path: str, auth: str, summary=shape, expect: int = 200):
    status, ms, body = fetch(BASE + path, auth)
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    flag = ""
    if status != expect:
        flag = "  <-- XATO"
        problems.append(f"{path}: {status}")
    elif ms > SLOW_MS:
        flag = "  <-- SEKIN"
        problems.append(f"{path}: {ms} ms")
    if status == expect and data is not None:
        try:
            text = summary(data)
        except Exception as exc:  # noqa: BLE001 — kutilmagan shakl
            text = f"shakl kutilmagan: {type(exc).__name__}: {exc}"
            problems.append(f"{path}: {text}")
    elif isinstance(data, dict):
        text = f"error:{data.get('error')} message:{str(data.get('message'))[:120]}"
    else:
        text = f"body~{len(body)}"
    print(f"{status} {ms:>5}ms {len(body) // 1024:>4}KB {path} | {text}{flag}"[:230], flush=True)
    return data if status == 200 else None


def leads_summary(data: dict) -> str:
    items = data["items"]
    keys = {"id", "when", "name", "phones", "course", "district", "status", "label", "by", "comment", "voucher"}
    missing = sorted(keys - set(items[0])) if items else []
    marked = sum(1 for item in items if item["status"])
    return (f"mode:{data['mode']} day:{data['day']} live:{data['live']} items:{len(items)} total:{data['total']} "
            f"marked:{marked} counts({nums(data['counts'])}) statuses:{len(data['statuses'])} "
            f"callbacks({nums(data['callbacks'])}) backlog({nums(data.get('backlog'))}) reach({nums(data.get('reach'))}) "
            f"missing:{missing}")


def card_summary(data: dict) -> str:
    kinds: dict[str, int] = {}
    for row in data["history"]:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    return (f"status:{bool(data['status'])} history:{len(data['history'])} {kinds} followups:{len(data['followups'])} "
            f"text~{len(data['text'])} link:{bool(data['link'])} tel:{len(data.get('tel') or [])} "
            f"phones:{len(data['phones'])} voucher:{bool(data['voucher'])} mine:{bool(data.get('mine'))}")


def queue_summary(data: dict) -> str:
    return (f"view:{data.get('view')} total:{data['total']} active:{data.get('active')} stale:{data.get('stale')} "
            f"items:{len(data['items'])} enabled:{data['enabled']} counts({nums(data['counts'])}) "
            f"week({nums(data['week'])}) by_person:{len(data['by_person'])} reach({nums(data.get('reach'))})")


def vouchers_summary(data: dict) -> str:
    summary = data["summary"]
    periods = " ".join(f"{p['key']}:{p['sent']}/weak{p['weak']}/ch{len(p['changes'])}" for p in summary["periods"])
    return (f"period:{data['period']} total:{data['total']} shown:{data['shown']} people:{len(data['people'])} "
            f"senders:{len(data['by_sender'])} courses:{len(data['by_course'])} lead_linked:{(data['from_leads'] or {}).get('count')} "
            f"connected:{summary['connected']} all:{summary['total']} pending:{summary['pending']} | {periods}")


def ads_summary(data: dict) -> str:
    if not data.get("connected") or data.get("error"):
        return f"connected:{data.get('connected')} alerts:{data.get('alerts')} error:{str(data.get('error'))[:100]}"
    periods = " ".join(f"{p['key']}:meta{p['meta_leads']}/our{p['our_leads']}/main{p['main_result']}" for p in data["periods"])
    return (f"connected:True alerts:{data['alerts']} active:{(data['account'] or {}).get('active')} campaigns:{len(data['campaigns'])} "
            f"problems:{len(data['problems'])} tz_note:{bool(data.get('tz_note'))} | {periods}")


def segments_summary(data: dict) -> str:
    if data.get("error"):
        return f"error:{str(data['error'])[:120]}"
    return f"days:{data['days']} groups: " + " ".join(f"{g['kind']}:{len(g['items'])}+{g['more']}" for g in data["groups"])


def more_summary(data: dict) -> str:
    return (f"role:{data['role']} operators:{data['operators']} callbacks({nums(data['callbacks'])}) "
            f"vouchers({nums(data['vouchers'])}) ads({nums(data.get('ads'))}) advice({nums(data.get('advice'))}) "
            f"journal({nums(data.get('journal'))}) since:{data.get('since')} today:{data.get('today')}")


def main() -> int:
    owner = int(os.environ["OWNER_IDS"].replace(" ", "").split(",")[0])
    auth = sign(owner)
    status, ms, body = fetch(BASE + "/health")
    print(f"{status} {ms:>5}ms health | {body[:80].decode(errors='replace')}")
    status, ms, body = fetch(BASE + "/")
    version = json.loads(fetch(BASE + "/health")[2]).get("version", "?")
    scripts = [name for name in ("app.js", "report.js", "leads.js", "admin.js", "instagram.js", "app.css", "icons.js")
               if f"{name}?v={version}".encode() in body]
    print(f"{status} {ms:>5}ms index | v{version} skriptlar: {' '.join(scripts)}")
    for name in ("leads.js", "report.js", "app.js", "app.css"):
        status, ms, body = fetch(f"{BASE}/static/{name}")
        print(f"{status} {ms:>5}ms static/{name} | {len(body) // 1024}KB")
        if status != 200:
            problems.append(f"static/{name}: {status}")
    public = (os.environ.get("WEBAPP_URL") or "").rstrip("/")
    if public:
        status, ms, body = fetch(public + "/health")
        print(f"{status} {ms:>5}ms ochiq manzil /health | {body[:80].decode(errors='replace')}")
        if status != 200:
            problems.append(f"ochiq manzil: {status}")

    me = call("/api/me", auth, lambda d: f"access:{d.get('access')} | {shape(d)}")
    call("/api/report/overview", auth, lambda d: f"role:{d.get('role')} day:{d.get('day')} live:{d.get('live')} "
         f"leads({nums(d.get('leads'))}) | {shape(d)}")
    leads = call("/api/report/leads", auth, leads_summary)
    call("/api/report/leads?status=unmarked", auth, leads_summary)
    if leads:
        call(f"/api/report/leads?day={leads['prev']}", auth, leads_summary)
        for emoji in [s["emoji"] for s in leads["statuses"]][:2]:
            call("/api/report/leads?status=" + urllib.parse.quote(emoji), auth, leads_summary)
        for item in leads["items"][:2] + leads["items"][-1:]:
            call(f"/api/report/leads/{item['id']}", auth, card_summary)
    for query in ("ova", "901", "a"):
        call("/api/report/leads?q=" + query, auth, leads_summary)
    call("/api/report/leads?scope=backlog", auth, leads_summary)
    call("/api/report/leads/999999999", auth, expect=404)
    call("/api/report/leads?day=xato", auth, expect=400)
    call("/api/report/callbacks", auth, queue_summary)
    call("/api/report/callbacks?view=stale", auth, queue_summary)
    for period in ("today", "this_week", "this_month", "last_month"):
        call("/api/report/vouchers?period=" + period, auth, vouchers_summary)
    call("/api/report/vouchers?status=approved", auth, vouchers_summary)
    call("/api/report/vouchers?q=ova", auth, vouchers_summary)
    call("/api/report/ads", auth, ads_summary)
    call("/api/report/ads/segments?days=7", auth, segments_summary)
    call("/api/report/ads/segments?days=30", auth, segments_summary)
    call("/api/report/more", auth, more_summary)
    call("/api/report/people", auth)
    call("/api/report/settings", auth)
    call("/api/report/tasks", auth)
    call("/api/report/archive", auth)
    call("/api/stats", auth)
    call("/api/conversations", auth)
    call("/api/files", auth)
    call("/api/admin", auth, lambda d: f"server({nums(d.get('server'))}) | {shape(d)}")
    call("/api/admin/server", auth)
    call("/api/admin/logs", auth)
    call("/api/admin/env", auth)
    call("/api/admin/ai", auth)
    if me and (me.get("access") or {}).get("instagram"):
        for path in ("/api/ig/overview", "/api/ig/chats", "/api/ig/questions", "/api/ig/leads",
                     # v1.25: «Bot» ekrani (matnlarning faqat uzunligi chiqadi)
                     "/api/ig/bot", "/api/ig/suggestions", "/api/ig/teach", "/api/ig/knowledge", "/api/ig/coach",
                     "/api/ig/test", "/api/ig/settings", "/api/ig/logs"):
            call(path, auth)
    else:
        print("--- Instagram bo'limi yopiq (ulanmagan)")
    print("XULOSA:", "hammasi joyida" if not problems else f"{len(problems)} ta e'tibor: " + "; ".join(problems)[:600])
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
