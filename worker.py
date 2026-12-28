import os
import re
import time
import random
import urllib.parse
import requests
from datetime import datetime, timezone
from cryptography.fernet import Fernet

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://supabase.co").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_KEY") or ""
FERNET_KEY = os.environ.get("TOKEN_ENCRYPTION_KEY") or os.environ.get("FERNET_KEY") or ""
API_BASE = os.environ.get("PR_API_BASE", "https://pr.social").rstrip("/")

if not SUPABASE_KEY or not FERNET_KEY:
    raise SystemExit("[ERROR] SUPABASE_SECRET_KEY atau TOKEN_ENCRYPTION_KEY belum terbaca. Jalankan: source ~/.bashrc")

cipher = Fernet(FERNET_KEY.encode() if isinstance(FERNET_KEY, str) else FERNET_KEY)

SB_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}

def decrypt_val(val):
    if not val:
        return ""
    try:
        return cipher.decrypt(val.encode()).decode()
    except Exception:
        return val

def sb_get(table, query=""):
    url = f"{SUPABASE_URL}/rest/v1/{table}?{query}" if query else f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.get(url, headers=SB_HEADERS, timeout=20)
    if r.status_code >= 400:
        return []
    return r.json()

def sb_insert(table, payload):
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    try:
        requests.post(url, headers=SB_HEADERS, json=payload, timeout=15)
    except Exception:
        pass

def find_pr_token():
    env_tok = os.environ.get("PR_API_TOKEN", "").strip()
    if env_tok:
        return env_tok
    for tbl in ["users", "app_settings", "settings", "profiles", "pr_tokens", "user_settings"]:
        rows = sb_get(tbl, "select=*&limit=5")
        for row in rows:
            for col in ["pr_api_token", "api_token", "token", "encrypted_token", "pr_token"]:
                if row.get(col):
                    dec = decrypt_val(str(row[col])).strip()
                    if dec.startswith("prsa_") or len(dec) > 15:
                        return dec
    return ""

def pr_request(method, path, token, params=None, json_body=None):
    q = dict(params or {})
    q["api_token"] = token
    headers = {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
    }
    r = requests.request(method, f"{API_BASE}{path}", params=q, json=json_body, headers=headers, timeout=25)
    return r.status_code, r.json() if "application/json" in r.headers.get("Content-Type", "") else r.text

def extract_ig_target(url):
    if not url:
        return None, None
    clean = urllib.parse.unquote(url.strip())
    m_post = re.search(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)", clean)
    if m_post:
        return "like", m_post.group(1)
    m_user = re.search(r"instagram\.com/([A-Za-z0-9._]+)/?(?:\?.*)?$", clean)
    if m_user and m_user.group(1).lower() not in {"p", "reel", "reels", "tv", "stories", "explore", "accounts"}:
        return "follow", m_user.group(1)
    return None, None

def shortcode_to_media_id(shortcode):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    media_id = 0
    for ch in shortcode:
        if ch in alphabet:
            media_id = media_id * 64 + alphabet.index(ch)
    return str(media_id)

def execute_ig_action(sessionid, target_url):
    sessionid = urllib.parse.unquote(sessionid.strip())
    action_type, identifier = extract_ig_target(target_url)
    if not action_type or not identifier:
        return False, f"Format URL tidak dikenali: {target_url}"

    sess = requests.Session()
    sess.cookies.set("sessionid", sessionid, domain=".instagram.com")
    base_headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-A042F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        "X-IG-App-ID": "936619743392459",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://instagram.com",
    }

    r_home = sess.get("https://instagram.com", headers=base_headers, timeout=20)
    csrf = sess.cookies.get("csrftoken") or ""
    if not csrf:
        m_csrf = re.search(r'"csrf_token":"([^"]+)"', r_home.text)
        csrf = m_csrf.group(1) if m_csrf else ""
    if not csrf:
        return False, "SessionID kedaluwarsa / gagal ambil csrftoken"

    base_headers["X-CSRFToken"] = csrf

    if action_type == "like":
        media_id = shortcode_to_media_id(identifier)
        r_like = sess.post(f"https://instagram.com{media_id}/like/", headers=base_headers, timeout=20)
        if r_like.status_code == 200 and '"status":"ok"' in r_like.text:
            return True, f"Berhasil Like ({identifier})"
        return False, f"Gagal Like ({r_like.status_code})"

    if action_type == "follow":
        r_prof = sess.get(f"https://instagram.com{identifier}", headers=base_headers, timeout=20)
        if r_prof.status_code != 200:
            return False, f"Profil @{identifier} tidak ditemukan ({r_prof.status_code})"
        try:
            uid = r_prof.json()["data"]["user"]["id"]
        except Exception:
            return False, f"Gagal baca ID profil @{identifier}"
        r_fol = sess.post(f"https://instagram.com{uid}/follow/", headers=base_headers, timeout=20)
        if r_fol.status_code == 200 and '"status":"ok"' in r_fol.text:
            return True, f"Berhasil Follow @{identifier}"
        return False, f"Gagal Follow @{identifier} ({r_fol.status_code})"

    return False, "Aksi tidak didukung"

def log_task(username, order_id, status, message):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] @{username} | Order #{order_id} | {status}: {message}", flush=True)
    sb_insert("task_logs", {
        "instagram_username": username,
        "order_id": str(order_id),
        "status": status,
        "message": message,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

def run_worker():
    print("=== PR.SOCIAL TERMUX WORKER AKTIF (24 JAM) ===", flush=True)
    while True:
        try:
            token = find_pr_token()
            if not token:
                print("[WAIT] Token PR.SOCIAL belum ditemukan di Supabase. Cek kembali dalam 20 detik...", flush=True)
                time.sleep(20)
                continue

            code_srv, data_srv = pr_request("GET", "/services", token)
            services = data_srv.get("services", data_srv) if isinstance(data_srv, dict) else data_srv
            if not isinstance(services, list):
                print(f"[WARN] Gagal ambil layanan ({code_srv}): {str(data_srv)[:100]}", flush=True)
                time.sleep(20)
                continue

            ig_services = [
                s for s in services
                if "instagram" in str(s.get("name", "") + s.get("platform", "")).lower()
                and int(s.get("available", 1) or 0) > 0
            ]

            accounts = sb_get("instagram_accounts", "select=*&limit=10")
            if not accounts:
                print("[WAIT] Belum ada akun Instagram di Supabase. Menunggu 20 detik...", flush=True)
                time.sleep(20)
                continue

            for acc in accounts[:10]:
                uname = acc.get("instagram_username") or acc.get("username") or "unknown"
                raw_sess = acc.get("encrypted_sessionid") or acc.get("sessionid") or acc.get("cookie") or ""
                sessionid = decrypt_val(raw_sess)
                if not sessionid:
                    continue

                if not ig_services:
                    print("[INFO] Stok tugas Instagram di PR.SOCIAL sedang kosong.", flush=True)
                    break

                srv = random.choice(ig_services)
                srv_id = srv.get("service_id") or srv.get("id")

                code_ord, ord_data = pr_request("GET", "/getOrder", token, params={"service_id": srv_id, "account": uname})
                if not isinstance(ord_data, dict) or ord_data.get("error") or not (ord_data.get("url") or ord_data.get("link")):
                    continue

                order_id = ord_data.get("order_id") or ord_data.get("id") or "-"
                target_url = ord_data.get("url") or ord_data.get("link")

                ok, ig_msg = execute_ig_action(sessionid, target_url)
                if not ok:
                    pr_request("GET", "/cancel", token, params={"order_id": order_id, "account": uname})
                    log_task(uname, order_id, "CANCEL", f"{ig_msg} | URL: {target_url}")
                    time.sleep(random.uniform(5, 9))
                    continue

                time.sleep(3)
                code_chk, chk_data = pr_request("GET", "/check", token, params={"order_id": order_id, "account": uname})
                if isinstance(chk_data, dict) and not chk_data.get("error"):
                    log_task(uname, order_id, "SUCCESS", f"{ig_msg} -> Terverifikasi!")
                else:
                    log_task(uname, order_id, "CHECK_ERR", f"{ig_msg} -> {chk_data}")

                time.sleep(random.uniform(12, 20))

        except Exception as e:
            print(f"[ERR] Siklus error: {e}", flush=True)

        time.sleep(15)

if __name__ == "__main__":
    run_worker()
