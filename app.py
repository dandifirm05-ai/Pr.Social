
import os
import hashlib
import base64
from functools import wraps

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import (
    Flask, request, redirect, session,
    render_template_string, flash, url_for
)

app = Flask(__name__)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "")
PR_API = "https://api.pr.social/api/v1"

app.secret_key = SUPABASE_SECRET_KEY or os.getenv("FLASK_SECRET_KEY", "change-this-before-production")

def encryption_box():
    if not SUPABASE_SECRET_KEY:
        raise RuntimeError("SUPABASE_SECRET_KEY belum diatur")
    digest = hashlib.sha256(SUPABASE_SECRET_KEY.encode()).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)

def supabase_auth(path, payload):
    return requests.post(
        f"{SUPABASE_URL}/auth/v1/{path}",
        headers={
            "apikey": SUPABASE_ANON_KEY,
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=25
    )

def db_headers():
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {session.get('access_token', '')}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }

def db_request(method, table, **kwargs):
    return requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=db_headers(),
        timeout=25,
        **kwargs
    )

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("access_token"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

PAGE = """
<!doctype html>
<html lang="id">
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR.SOCIAL Manager</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#10131b;color:#f5f5f5;font-family:Arial,sans-serif}
main{max-width:900px;margin:30px auto;padding:16px}
.card{background:#1b2130;padding:20px;border-radius:14px;margin:14px 0}
input,button{width:100%;padding:13px;margin:7px 0;border-radius:8px;border:0}
input{background:#30394b;color:white}
button{background:#25bd83;color:#07150f;font-weight:bold}
a{color:#75dcb7}
.muted{color:#aeb8c8;font-size:14px}
.good{color:#53df9e}.bad{color:#ff7777}
table{width:100%;border-collapse:collapse}
td,th{text-align:left;padding:10px;border-bottom:1px solid #3b4352}
small{color:#aeb8c8}
</style>
</head>
<body><main>
<h2>PR.SOCIAL Manager</h2>
{% for msg in get_flashed_messages() %}
<div class="card">{{ msg }}</div>
{% endfor %}
{{ content|safe }}
</main></body></html>
"""

@app.route("/")
def home():
    if session.get("access_token"):
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Password minimal 8 karakter.")
        else:
            try:
                r = supabase_auth("signup", {
                    "email": email, "password": password
                })
                data = r.json()
                if r.ok:
                    if data.get("access_token"):
                        session["access_token"] = data["access_token"]
                        session["user_id"] = data["user"]["id"]
                        db_request("POST", "profiles", json={
                            "id": data["user"]["id"]
                        })
                        return redirect(url_for("dashboard"))
                    flash("Pendaftaran berhasil. Periksa email untuk konfirmasi, lalu login.")
                    return redirect(url_for("login"))
                flash(data.get("msg") or data.get("message") or data.get("error_description") or "Pendaftaran gagal.")
            except Exception:
                flash("Tidak dapat menghubungi layanan login. Periksa konfigurasi.")
    content = """
    <div class="card"><h3>Buat akun</h3>
    <form method="post">
    <input name="email" type="email" placeholder="Email" required>
    <input name="password" type="password" placeholder="Password minimal 8 karakter" required>
    <button>Daftar</button></form>
    <p class="muted">Sudah punya akun? <a href="/login">Login</a></p></div>
    """
    return render_template_string(PAGE, content=content)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            r = supabase_auth("token?grant_type=password", {
                "email": request.form.get("email", "").strip(),
                "password": request.form.get("password", "")
            })
            data = r.json()
            if r.ok and data.get("access_token"):
                session.clear()
                session["access_token"] = data["access_token"]
                session["user_id"] = data["user"]["id"]
                return redirect(url_for("dashboard"))
            flash(data.get("msg") or data.get("message") or "Email atau password salah.")
        except Exception:
            flash("Tidak dapat menghubungi layanan login.")
    content = """
    <div class="card"><h3>Login</h3>
    <form method="post">
    <input name="email" type="email" placeholder="Email" required>
    <input name="password" type="password" placeholder="Password" required>
    <button>Masuk</button></form>
    <p class="muted">Belum punya akun? <a href="/register">Daftar</a></p></div>
    """
    return render_template_string(PAGE, content=content)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/connect", methods=["POST"])
@login_required
def connect():
    token = request.form.get("api_token", "").strip()
    if not token:
        flash("Masukkan API token PR.SOCIAL.")
        return redirect(url_for("dashboard"))
    try:
        encrypted = encryption_box().encrypt(token.encode()).decode()
        existing = db_request(
            "GET", "pr_social_connections",
            params={"select": "id", "user_id": f"eq.{session['user_id']}", "limit": "1"}
        )
        existing.raise_for_status()
        rows = existing.json()
        if rows:
            result = db_request(
                "PATCH", "pr_social_connections",
                params={"id": f"eq.{rows[0]['id']}"},
                json={"api_token_encrypted": encrypted}
            )
        else:
            result = db_request(
                "POST", "pr_social_connections",
                json={
                    "user_id": session["user_id"],
                    "api_token_encrypted": encrypted
                }
            )
        result.raise_for_status()
        flash("Token PR.SOCIAL tersimpan dengan enkripsi.")
    except Exception:
        flash("Gagal menyimpan token. Periksa koneksi database dan tabel.")
    return redirect(url_for("dashboard"))

def get_pr_token():
    result = db_request(
        "GET", "pr_social_connections",
        params={
            "select": "api_token_encrypted",
            "user_id": f"eq.{session['user_id']}",
            "limit": "1"
        }
    )
    result.raise_for_status()
    rows = result.json()
    if not rows:
        return None
    encrypted = rows[0]["api_token_encrypted"]
    return encryption_box().decrypt(encrypted.encode()).decode()

def pr_get(path, token, params=None):
    response = requests.get(
        f"{PR_API}/{path}",
        params={**(params or {}), "api_token": token},
        timeout=25
    )
    response.raise_for_status()
    return response.json()

@app.route("/dashboard")
@login_required
def dashboard():
    accounts = []
    services = []
    api_message = "Hubungkan API token PR.SOCIAL untuk melihat data."
    try:
        token = get_pr_token()
        if token:
            account_data = pr_get("accounts", token, {
                "platform": "instagram", "status": "active",
                "page": 1, "limit": 100
            })
            service_data = pr_get("services", token)
            accounts = account_data.get("accounts", [])
            services = service_data.get("services", [])
            api_message = "Data berhasil diperbarui dari PR.SOCIAL."
    except Exception as e:
    print("CONNECT ERROR:", repr(e))
    if hasattr(e, "response") and e.response is not None:
        print("SUPABASE RESPONSE:", e.response.status_code, e.response.text[:1000])
    flash("Gagal menyimpan token. Periksa Vercel Logs.")
    account_rows = "".join(
        f"<tr><td>{a.get('username', a.get('account', 'Instagram'))}</td>"
        f"<td>{a.get('status', '-')}</td></tr>"
        for a in accounts
    ) or "<tr><td colspan='2'>Belum ada akun yang ditampilkan.</td></tr>"

    service_rows = "".join(
        f"<tr><td>{s.get('name', '-')}</td>"
        f"<td>{s.get('action', '-')}</td>"
        f"<td>${float(s.get('reward') or 0):.6f}</td>"
        f"<td>{s.get('available', '-')}</td></tr>"
        for s in services
    ) or "<tr><td colspan='4'>Belum ada layanan.</td></tr>"

    content = f"""
    <div class="card">
      <p class="good">{api_message}</p>
      <form method="post" action="/connect">
        <label>API Token PR.SOCIAL milikmu</label>
        <input name="api_token" type="password" placeholder="Masukkan token pribadi" required>
        <button>Simpan / Perbarui Token</button>
      </form>
      <small>Token dienkripsi sebelum disimpan dan tidak ditampilkan kembali.</small>
    </div>
    <div class="card"><h3>Akun Instagram</h3>
      <table><tr><th>Akun</th><th>Status</th></tr>{account_rows}</table>
    </div>
    <div class="card"><h3>Layanan PR.SOCIAL</h3>
      <table><tr><th>Layanan</th><th>Aksi</th><th>Reward</th><th>Tersedia</th></tr>{service_rows}</table>
      <small>Reward mengikuti data layanan API dan ditampilkan dalam USD.</small>
    </div>
    <div class="card">
      <h3>Riwayat tugas</h3>
      <p class="muted">Belum ada riwayat tugas yang tercatat. Dashboard tidak mengarang status atau reward.</p>
    </div>
    <div class="card"><a href="/logout">Keluar</a></div>
    """
    return render_template_string(PAGE, content=content)

@app.route("/health")
def health():
    return {"status": "ok"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
