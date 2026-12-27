
import os
import requests

from flask import (
    Flask, request, redirect, session,
    render_template_string, flash, url_for
)
from cryptography.fernet import Fernet, InvalidToken
from markupsafe import Markup

app = Flask(__name__)

# ===== CONFIGURATION =====
app.secret_key = os.environ["FLASK_SECRET_KEY"]

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_ANON_KEY = os.environ["SUPABASE_ANON_KEY"]
TOKEN_ENCRYPTION_KEY = os.environ["TOKEN_ENCRYPTION_KEY"]

API_BASE = "https://api.pr.social/api/v1"

if not all([SUPABASE_URL, SUPABASE_ANON_KEY]):
    raise RuntimeError("Konfigurasi Supabase belum lengkap.")


def encryption_box():
    return Fernet(TOKEN_ENCRYPTION_KEY.encode())


def encrypt_token(token):
    return encryption_box().encrypt(token.encode()).decode()


def decrypt_token(token):
    return encryption_box().decrypt(token.encode()).decode()


# ===== HTML LAYOUT =====
BASE = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR.SOCIAL Manager</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0b1120;color:#e5e7eb;
font-family:Arial,sans-serif}
header{padding:20px;background:#111c30;
border-bottom:1px solid #263449}
header h2{margin:0;color:#60a5fa}
main{max-width:950px;margin:25px auto;padding:16px}
.card{background:#142033;padding:20px;border-radius:14px;
margin-bottom:18px;border:1px solid #29384e}
input,button{width:100%;padding:13px;margin:7px 0;
border-radius:8px;border:1px solid #394b64;font-size:15px}
input{background:#0b1120;color:white}
button{background:#2563eb;color:white;border:0;
font-weight:bold;cursor:pointer}
button:hover{background:#1d4ed8}
a{color:#60a5fa}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:11px;border-bottom:1px solid #334155}
.small{color:#94a3b8;font-size:13px}
.success{color:#4ade80}
.error{color:#f87171}
.nav a{margin-right:15px}
.alert{padding:12px;background:#263449;border-radius:8px;margin:10px 0}
@media(max-width:600px){table{font-size:12px}th,td{padding:7px}}
</style>
</head>
<body>
<header>
<h2>PR.SOCIAL Manager</h2>
<p class="small">Dashboard pemantauan layanan</p>
</header>
<main>
{% for message in messages %}
<div class="alert">{{ message }}</div>
{% endfor %}
{{ body }}
</main>
</body>
</html>
"""


def page(template, **context):
    if "csrf_token" not in session:
        import secrets
        session["csrf_token"] = secrets.token_urlsafe(32)

    body = render_template_string(
        template,
        csrf_token=session["csrf_token"],
        **context
    )

    return render_template_string(
        BASE,
        body=Markup(body),
        messages=list(session.pop("_flashes", []))
    )


@app.before_request
def protect_posts():
    if request.method == "POST":
        submitted = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")

        import hmac
        if not expected or not hmac.compare_digest(submitted, expected):
            return "Permintaan tidak valid. Muat ulang halaman.", 400


# ===== SUPABASE =====
def supabase_headers(user_token=None):
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": "Bearer " + (user_token or SUPABASE_ANON_KEY),
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }


def auth_request(endpoint, payload):
    return requests.post(
        f"{SUPABASE_URL}/auth/v1/{endpoint}",
        headers=supabase_headers(),
        json=payload,
        timeout=25
    )


def db_request(method, table, user_token, **kwargs):
    return requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=supabase_headers(user_token),
        timeout=25,
        **kwargs
    )


def current_user():
    return session.get("user")


def get_pr_token():
    user = current_user()
    access_token = session.get("access_token")

    if not user or not access_token:
        return None

    response = db_request(
        "GET",
        "pr_social_connections",
        access_token,
        params={
            "select": "api_token_encrypted",
            "user_id": f"eq.{user['id']}",
            "limit": "1"
        }
    )

    response.raise_for_status()
    rows = response.json()

    if not rows:
        return None

    try:
        return decrypt_token(rows[0]["api_token_encrypted"])
    except (InvalidToken, ValueError, KeyError):
        return None


# ===== PR.SOCIAL API =====
def get_services(token):
    response = requests.get(
        f"{API_BASE}/services",
        params={"api_token": token},
        timeout=30
    )
    response.raise_for_status()

    data = response.json()

    if isinstance(data, dict):
        return data.get("services", [])

    return []


# ===== LOGIN =====
LOGIN_PAGE = """
<div class="card">
<h2>Masuk</h2>
<form method="POST">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<input name="email" type="email" placeholder="Email" required>
<input name="password" type="password" placeholder="Password" required>
<button type="submit">Login</button>
</form>
<p>Belum punya akun? <a href="{{ url_for('register') }}">Daftar di sini</a></p>
</div>
"""


@app.route("/")
def home():
    if current_user():
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            response = auth_request(
                "token?grant_type=password",
                {
                    "email": request.form.get("email", "").strip(),
                    "password": request.form.get("password", "")
                }
            )

            if not response.ok:
                flash("Login gagal. Periksa email dan password.")
                return redirect(url_for("login"))

            data = response.json()

            session.clear()
            session["user"] = data["user"]
            session["access_token"] = data["access_token"]

            return redirect(url_for("dashboard"))

        except requests.RequestException:
            flash("Tidak dapat menghubungi server.")
            return redirect(url_for("login"))

    return page(LOGIN_PAGE)


# ===== REGISTER =====
REGISTER_PAGE = """
<div class="card">
<h2>Buat Akun</h2>
<form method="POST">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<input name="email" type="email" placeholder="Email" required>
<input name="password" type="password"
placeholder="Password minimal 6 karakter" minlength="6" required>
<button type="submit">Daftar</button>
</form>
<p>Sudah punya akun? <a href="{{ url_for('login') }}">Login</a></p>
</div>
"""


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        try:
            response = auth_request(
                "signup",
                {
                    "email": request.form.get("email", "").strip(),
                    "password": request.form.get("password", "")
                }
            )

            if not response.ok:
                flash("Pendaftaran gagal. Periksa email atau coba lagi.")
                return redirect(url_for("register"))

            data = response.json()

            if data.get("access_token") and data.get("user"):
                session.clear()
                session["user"] = data["user"]
                session["access_token"] = data["access_token"]
                return redirect(url_for("dashboard"))

            flash("Pendaftaran berhasil. Periksa email untuk konfirmasi.")
            return redirect(url_for("login"))

        except requests.RequestException:
            flash("Tidak dapat menghubungi server.")
            return redirect(url_for("register"))

    return page(REGISTER_PAGE)


# ===== DASHBOARD =====
DASHBOARD_PAGE = """
<div class="card">
<h2>Halo, {{ email }}</h2>
<p class="small">Dashboard akun PR.SOCIAL kamu.</p>
<div class="nav">
<a href="{{ url_for('dashboard') }}">Dashboard</a>
<a href="{{ url_for('connect') }}">Hubungkan API</a>
<a href="{{ url_for('logout') }}">Keluar</a>
</div>
</div>

<div class="card">
<h3>Koneksi PR.SOCIAL</h3>
{% if connected %}
<p class="success">● Token berhasil terhubung</p>
<p><a href="{{ url_for('services') }}">Lihat layanan dan reward USD</a></p>
{% else %}
<p>Belum ada token PR.SOCIAL yang tersimpan.</p>
<p><a href="{{ url_for('connect') }}">Hubungkan token sekarang</a></p>
{% endif %}
</div>

<div class="card">
<h3>Status aktivitas</h3>
<p>Riwayat tugas belum tersedia karena belum ada data hasil tugas yang tercatat.</p>
<p class="small">Dashboard tidak membuat angka keberhasilan atau reward palsu.</p>
</div>
"""


@app.route("/dashboard")
def dashboard():
    if not current_user():
        return redirect(url_for("login"))

    try:
        connected = get_pr_token() is not None
    except requests.RequestException:
        connected = False

    return page(
        DASHBOARD_PAGE,
        email=current_user().get("email", ""),
        connected=connected
    )


# ===== CONNECT TOKEN =====
CONNECT_PAGE = """
<div class="card">
<h2>Hubungkan PR.SOCIAL</h2>
<p class="small">Token disimpan dalam bentuk terenkripsi.</p>
<form method="POST">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<input name="api_token" type="password"
placeholder="Masukkan API Token PR.SOCIAL" required>
<button type="submit">Simpan dan Periksa</button>
</form>
<p><a href="{{ url_for('dashboard') }}">Kembali ke dashboard</a></p>
</div>
"""


@app.route("/connect", methods=["GET", "POST"])
def connect():
    if not current_user():
        return redirect(url_for("login"))

    if request.method == "POST":
        token = request.form.get("api_token", "").strip()

        if not token:
            flash("Token belum diisi.")
            return redirect(url_for("connect"))

        try:
            # Periksa token dengan membaca daftar layanan.
            services = get_services(token)

            if not isinstance(services, list):
                flash("Respons API PR.SOCIAL tidak sesuai.")
                return redirect(url_for("connect"))

            encrypted = encrypt_token(token)
            access_token = session["access_token"]
            user_id = current_user()["id"]

            existing = db_request(
                "GET",
                "pr_social_connections",
                access_token,
                params={
                    "select": "id",
                    "user_id": f"eq.{user_id}",
                    "limit": "1"
                }
            )
            existing.raise_for_status()
            rows = existing.json()

            if rows:
                saved = db_request(
                    "PATCH",
                    "pr_social_connections",
                    access_token,
                    params={"id": f"eq.{rows[0]['id']}"},
                    json={"api_token_encrypted": encrypted}
                )
            else:
                saved = db_request(
                    "POST",
                    "pr_social_connections",
                    access_token,
                    json={
                        "user_id": user_id,
                        "api_token_encrypted": encrypted
                    }
                )

            if not saved.ok:
                app.logger.error(
                    "Supabase save failed: HTTP %s",
                    saved.status_code
                )
                flash("Gagal menyimpan token. Periksa tabel dan kebijakan Supabase.")
                return redirect(url_for("connect"))

            flash("Token berhasil diperiksa dan disimpan!")
            return redirect(url_for("dashboard"))

        except requests.RequestException as error:
            app.logger.error("Connection request failed: %s", type(error).__name__)
            flash("Koneksi gagal. Periksa token dan koneksi server.")
            return redirect(url_for("connect"))

        except Exception as error:
            app.logger.error("Connection failed: %s", type(error).__name__)
            flash("Terjadi kesalahan saat menyimpan token.")
            return redirect(url_for("connect"))

    return page(CONNECT_PAGE)


# ===== SERVICES =====
SERVICES_PAGE = """
<div class="card">
<h2>Layanan PR.SOCIAL</h2>
<p class="small">Reward ditampilkan dalam USD sesuai respons API.</p>
<p><a href="{{ url_for('dashboard') }}">Kembali ke dashboard</a></p>
</div>

<div class="card">
{% if services %}
<table>
<thead>
<tr>
<th>Layanan</th>
<th>Platform</th>
<th>Aksi</th>
<th>Reward</th>
<th>Status</th>
</tr>
</thead>
<tbody>
{% for item in services %}
<tr>
<td>{{ item.get('name', '-') }}</td>
<td>{{ item.get('platform', '-') }}</td>
<td>{{ item.get('action', '-') }}</td>
<td>${{ "%.6f"|format(item.get('reward', 0)|float) }}</td>
<td>{{ "Tersedia" if item.get('available') else "Tidak tersedia" }}</td>
</tr>
{% endfor %}
</tbody>
</table>
{% else %}
<p>Belum ada layanan yang dikembalikan API.</p>
{% endif %}
</div>
"""


@app.route("/services")
def services():
    if not current_user():
        return redirect(url_for("login"))

    try:
        token = get_pr_token()

        if not token:
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))

        service_list = get_services(token)

        return page(SERVICES_PAGE, services=service_list)

    except requests.RequestException:
        flash("Gagal mengambil data layanan PR.SOCIAL.")
        return redirect(url_for("dashboard"))


# ===== LOGOUT =====
@app.route("/logout", methods=["GET", "POST"])
def logout():
    if request.method == "GET":
        return page("""
        <div class="card">
        <h3>Keluar dari akun?</h3>
        <form method="POST">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <button type="submit">Ya, keluar</button>
        </form>
        <a href="{{ url_for('dashboard') }}">Batal</a>
        </div>
        """)

    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
