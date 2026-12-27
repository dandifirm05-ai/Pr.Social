import os
import secrets
import logging
from datetime import timedelta

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import (
    Flask, request, redirect, session,
    render_template_string, flash, url_for, abort
)
from markupsafe import Markup

app = Flask(__name__)

# ==================================================
# CONFIGURATION
# ==================================================

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY", "")
PR_API = "https://api.pr.social/api/v1"

FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "")

if not FLASK_SECRET_KEY:
    raise RuntimeError("FLASK_SECRET_KEY belum diatur di Vercel.")

if not SUPABASE_URL or not SUPABASE_ANON_KEY:
    raise RuntimeError("Konfigurasi Supabase belum lengkap.")

app.secret_key = FLASK_SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12)
)

logging.basicConfig(level=logging.INFO)


# ==================================================
# ENCRYPTION
# ==================================================

def encryption_box():
    if not TOKEN_ENCRYPTION_KEY:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY belum diatur.")

    try:
        return Fernet(TOKEN_ENCRYPTION_KEY.encode())
    except Exception:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY tidak valid.")


# ==================================================
# CSRF PROTECTION
# ==================================================

def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.before_request
def protect_post_requests():
    if request.method == "POST":
        submitted = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")

        if not submitted or not expected:
            abort(400, "Form keamanan tidak valid.")

        if not secrets.compare_digest(submitted, expected):
            abort(400, "Token keamanan tidak cocok.")


# ==================================================
# PAGE RENDERING
# ==================================================

BASE_PAGE = """
<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR.SOCIAL Manager</title>
<style>
* { box-sizing: border-box; }
body {
    margin: 0;
    background: #10131b;
    color: #f5f5f5;
    font-family: Arial, sans-serif;
}
main {
    max-width: 950px;
    margin: 25px auto;
    padding: 16px;
}
.card {
    background: #1b2130;
    padding: 20px;
    border-radius: 14px;
    margin: 14px 0;
    overflow-wrap: anywhere;
}
input, button {
    width: 100%;
    padding: 13px;
    margin: 7px 0;
    border-radius: 8px;
    border: 0;
}
input {
    background: #30394b;
    color: white;
}
button {
    background: #25bd83;
    color: #07150f;
    font-weight: bold;
    cursor: pointer;
}
a { color: #75dcb7; }
.muted { color: #aeb8c8; font-size: 14px; }
.good { color: #53df9e; }
.bad { color: #ff7777; }
table {
    width: 100%;
    border-collapse: collapse;
}
td, th {
    text-align: left;
    padding: 10px;
    border-bottom: 1px solid #3b4352;
}
.table-wrap { overflow-x: auto; }
</style>
</head>
<body>
<main>
<h2>PR.SOCIAL Manager</h2>

{% for msg in get_flashed_messages() %}
<div class="card">{{ msg }}</div>
{% endfor %}

{{ body }}
</main>
</body>
</html>
"""


def render_page(template, **context):
    context["csrf_token"] = csrf_token()
    rendered_body = render_template_string(template, **context)

    return render_template_string(
        BASE_PAGE,
        body=Markup(rendered_body)
    )


# ==================================================
# SUPABASE AUTHENTICATION
# ==================================================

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


def read_json(response):
    try:
        return response.json()
    except ValueError:
        return {}


# ==================================================
# SUPABASE DATABASE
# ==================================================

def db_headers():
    access_token = session.get("access_token")

    if not access_token:
        raise RuntimeError("Sesi login tidak ditemukan.")

    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {access_token}",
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


# ==================================================
# LOGIN REQUIRED
# ==================================================

def login_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("access_token"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)

    return wrapper


# ==================================================
# HOME
# ==================================================

@app.route("/")
def home():
    if session.get("access_token"):
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# ==================================================
# REGISTER
# ==================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if len(password) < 8:
            flash("Password minimal 8 karakter.")
            return redirect(url_for("register"))

        try:
            response = supabase_auth("signup", {
                "email": email,
                "password": password
            })

            data = read_json(response)

            if not response.ok:
                flash(
                    data.get("msg")
                    or data.get("message")
                    or data.get("error_description")
                    or "Pendaftaran gagal."
                )
                return redirect(url_for("register"))

            if data.get("access_token") and data.get("user"):
                session.clear()
                session["access_token"] = data["access_token"]
                session["user_id"] = data["user"]["id"]
                session.permanent = True
                return redirect(url_for("dashboard"))

            flash(
                "Pendaftaran berhasil. Periksa email untuk konfirmasi, "
                "kemudian login."
            )
            return redirect(url_for("login"))

        except requests.RequestException:
            flash("Tidak dapat menghubungi Supabase.")

    template = """
    <div class="card">
    <h3>Buat akun</h3>
    <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <input name="email" type="email" placeholder="Email" required>
    <input name="password" type="password"
        placeholder="Password minimal 8 karakter"
        minlength="8" required>
    <button type="submit">Daftar</button>
    </form>
    <p class="muted">Sudah punya akun?
    <a href="/login">Login</a></p>
    </div>
    """

    return render_page(template)


# ==================================================
# LOGIN
# ==================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            response = supabase_auth(
                "token?grant_type=password",
                {
                    "email": request.form.get("email", "").strip(),
                    "password": request.form.get("password", "")
                }
            )

            data = read_json(response)

            if response.ok and data.get("access_token"):
                session.clear()
                session["access_token"] = data["access_token"]
                session["user_id"] = data["user"]["id"]
                session.permanent = True

                return redirect(url_for("dashboard"))

            flash(
                data.get("msg")
                or data.get("message")
                or "Email atau password salah."
            )

        except requests.RequestException:
            flash("Tidak dapat menghubungi Supabase.")

    template = """
    <div class="card">
    <h3>Login</h3>
    <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <input name="email" type="email" placeholder="Email" required>
    <input name="password" type="password" placeholder="Password" required>
    <button type="submit">Masuk</button>
    </form>
    <p class="muted">Belum punya akun?
    <a href="/register">Daftar</a></p>
    </div>
    """

    return render_page(template)


# ==================================================
# LOGOUT
# ==================================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


# ==================================================
# PR.SOCIAL API
# ==================================================

def pr_get(path, token, params=None):
    response = requests.get(
        f"{PR_API}/{path}",
        params={
            **(params or {}),
            "api_token": token
        },
        timeout=25
    )

    response.raise_for_status()
    return read_json(response)


# ==================================================
# GET SAVED PR.SOCIAL TOKEN
# ==================================================

def get_pr_token():
    result = db_request(
        "GET",
        "pr_social_connections",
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

    try:
        return encryption_box().decrypt(
            encrypted.encode()
        ).decode()
    except InvalidToken:
        raise RuntimeError(
            "Token lama tidak dapat didekripsi. "
            "Periksa kunci enkripsi."
        )


# ==================================================
# CONNECT PR.SOCIAL
# ==================================================

@app.route("/connect", methods=["POST"])
@login_required
def connect():
    token = request.form.get("api_token", "").strip()

    if not token:
        flash("Masukkan API Token PR.SOCIAL.")
        return redirect(url_for("dashboard"))

    try:
        # Verify token with the real PR.SOCIAL API first.
        service_data = pr_get("services", token)

        if not isinstance(service_data.get("services"), list):
            flash("Respons API PR.SOCIAL tidak sesuai.")
            return redirect(url_for("dashboard"))

        # Encrypt token before database storage.
        encrypted = encryption_box().encrypt(
            token.encode()
        ).decode()

        existing = db_request(
            "GET",
            "pr_social_connections",
            params={
                "select": "id",
                "user_id": f"eq.{session['user_id']}",
                "limit": "1"
            }
        )

        existing.raise_for_status()
        rows = existing.json()

        if rows:
            result = db_request(
                "PATCH",
                "pr_social_connections",
                params={
                    "id": f"eq.{rows[0]['id']}",
                    "user_id": f"eq.{session['user_id']}"
                },
                json={
                    "api_token_encrypted": encrypted
                }
            )
        else:
            result = db_request(
                "POST",
                "pr_social_connections",
                json={
                    "user_id": session["user_id"],
                    "api_token_encrypted": encrypted
                }
            )

        result.raise_for_status()

        flash("Token PR.SOCIAL berhasil diverifikasi dan disimpan.")

    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 0

        logging.error("CONNECT HTTP ERROR: %s", status)

        if status in (401, 403):
            flash("Token PR.SOCIAL ditolak atau tidak memiliki izin.")
        else:
            flash("Permintaan gagal. Periksa Vercel Function Logs.")

    except requests.RequestException:
        logging.error("CONNECT NETWORK ERROR")
        flash("Koneksi ke layanan gagal. Coba lagi.")

    except Exception as e:
        # Do not log tokens, passwords or secret values.
        logging.error("CONNECT ERROR TYPE: %s", type(e).__name__)
        flash("Gagal menyimpan token. Periksa konfigurasi dan database.")

    return redirect(url_for("dashboard"))


# ==================================================
# DASHBOARD
# ==================================================

@app.route("/dashboard")
@login_required
def dashboard():
    services = []
    connected = False
    api_message = "Hubungkan API Token PR.SOCIAL untuk memulai."

    try:
        token = get_pr_token()

        if token:
            connected = True

            service_data = pr_get("services", token)
            services = service_data.get("services", [])

            api_message = "Data layanan berhasil diambil dari PR.SOCIAL."

    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 0
        logging.error("DASHBOARD API HTTP ERROR: %s", status)
        api_message = "Gagal mengambil data API. Periksa token dan koneksi."

    except Exception as e:
        logging.error("DASHBOARD ERROR TYPE: %s", type(e).__name__)
        api_message = "Data belum tersedia. Periksa konfigurasi."

    template = """
    <div class="card">
        <h3>Dashboard</h3>
        <p class="good">{{ api_message }}</p>

        <p class="muted">
        Status koneksi:
        {% if connected %}
            <span class="good">Terhubung</span>
        {% else %}
            <span class="bad">Belum terhubung</span>
        {% endif %}
        </p>

        <form method="post" action="/connect">
            <input type="hidden" name="csrf_token"
                value="{{ csrf_token }}">
            <label>API Token PR.SOCIAL milikmu</label>
            <input name="api_token" type="password"
                placeholder="Masukkan token pribadi" required>
            <button type="submit">Simpan / Perbarui Token</button>
        </form>

        <small class="muted">
        Token diverifikasi melalui API dan dienkripsi sebelum disimpan.
        </small>
    </div>

    <div class="card">
        <h3>Layanan PR.SOCIAL</h3>

        {% if services %}
        <div class="table-wrap">
        <table>
            <tr>
                <th>Layanan</th>
                <th>Platform</th>
                <th>Aksi</th>
                <th>Reward USD</th>
                <th>Tersedia</th>
            </tr>

            {% for service in services %}
            <tr>
                <td>{{ service.get("name", "-") }}</td>
                <td>{{ service.get("platform", "-") }}</td>
                <td>{{ service.get("action", "-") }}</td>
                <td>
                    ${{ "%.6f"|format(
                        (service.get("reward") or 0)|float
                    ) }}
                </td>
                <td>{{ service.get("available", "-") }}</td>
            </tr>
            {% endfor %}
        </table>
        </div>

        {% else %}
        <p class="muted">Belum ada data layanan.</p>
        {% endif %}
    </div>

    <div class="card">
        <h3>Riwayat Tugas</h3>
        <p class="muted">
        Belum ada riwayat tugas yang terverifikasi.
        Dashboard tidak membuat status atau reward palsu.
        </p>
    </div>

    <div class="card">
        <h3>Instagram</h3>
        <p class="muted">
        Integrasi daftar akun Instagram akan ditambahkan
        setelah endpoint akun resmi PR.SOCIAL dipastikan.
        </p>
    </div>

    <div class="card">
        <form method="post" action="/logout">
            <input type="hidden" name="csrf_token"
                value="{{ csrf_token }}">
            <button type="submit">Keluar</button>
        </form>
    </div>
    """

    return render_page(
        template,
        services=services,
        connected=connected,
        api_message=api_message
    )


# ==================================================
# HEALTH CHECK
# ==================================================

@app.route("/health")
def health():
    return {
        "status": "ok",
        "application": "PR.SOCIAL Manager"
    }


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
