
import os
import hmac
import secrets
import logging
from datetime import timedelta

import requests
from flask import (
    Flask,
    request,
    redirect,
    session,
    render_template_string,
    flash,
    url_for,
    get_flashed_messages
)
from cryptography.fernet import Fernet, InvalidToken
from markupsafe import Markup


# ==================================================
# FLASK APPLICATION
# ==================================================

app = Flask(__name__)


# ==================================================
# CONFIGURATION
# ==================================================

REQUIRED_ENV = [
    "FLASK_SECRET_KEY",
    "SUPABASE_URL",
    "TOKEN_ENCRYPTION_KEY"
]

missing = [
    key for key in REQUIRED_ENV
    if not os.getenv(key)
]

if missing:
    raise RuntimeError(
        "Environment Variables belum tersedia: "
        + ", ".join(missing)
    )

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")

SUPABASE_ANON_KEY = (
    os.environ.get("SUPABASE_ANON_KEY")
    or os.environ.get("SUPABASE_PUBLISHABLE_KEY")
)

if not SUPABASE_ANON_KEY:
    raise RuntimeError(
        "SUPABASE_ANON_KEY atau "
        "SUPABASE_PUBLISHABLE_KEY belum tersedia."
    )

TOKEN_ENCRYPTION_KEY = os.environ["TOKEN_ENCRYPTION_KEY"]

app.secret_key = os.environ["FLASK_SECRET_KEY"]

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7)
)

API_BASE = "https://api.pr.social/api/v1"

logging.basicConfig(level=logging.INFO)


# ==================================================
# ENCRYPTION
# ==================================================

def encryption_box():
    return Fernet(TOKEN_ENCRYPTION_KEY.encode())


def encrypt_token(token):
    return encryption_box().encrypt(
        token.encode()
    ).decode()


def decrypt_token(token):
    return encryption_box().decrypt(
        token.encode()
    ).decode()


# ==================================================
# HTML LAYOUT
# ==================================================

BASE = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>PR.SOCIAL Manager</title>

<style>
*{box-sizing:border-box}

body{
    margin:0;
    background:#0b1120;
    color:#e5e7eb;
    font-family:Arial,sans-serif;
}

header{
    padding:20px;
    background:#111c30;
    border-bottom:1px solid #263449;
}

header h2{
    margin:0;
    color:#60a5fa;
}

main{
    max-width:950px;
    margin:25px auto;
    padding:16px;
}

.card{
    background:#142033;
    padding:20px;
    border-radius:14px;
    margin-bottom:18px;
    border:1px solid #29384e;
}

input,button{
    width:100%;
    padding:13px;
    margin:7px 0;
    border-radius:8px;
    border:1px solid #394b64;
    font-size:15px;
}

input{
    background:#0b1120;
    color:white;
}

button{
    background:#2563eb;
    color:white;
    border:0;
    font-weight:bold;
    cursor:pointer;
}

button:hover{
    background:#1d4ed8;
}

a{
    color:#60a5fa;
}

table{
    width:100%;
    border-collapse:collapse;
}

th,td{
    text-align:left;
    padding:11px;
    border-bottom:1px solid #334155;
}

.small{
    color:#94a3b8;
    font-size:13px;
}

.success{
    color:#4ade80;
}

.error{
    color:#f87171;
}

.nav a{
    margin-right:15px;
}

.alert{
    padding:12px;
    background:#263449;
    border-radius:8px;
    margin:10px 0;
}

.table-wrap{
    overflow-x:auto;
}

@media(max-width:600px){
    table{font-size:12px}
    th,td{padding:7px}
}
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
        session["csrf_token"] = secrets.token_urlsafe(32)

    body = render_template_string(
        template,
        csrf_token=session["csrf_token"],
        **context
    )

    return render_template_string(
        BASE,
        body=Markup(body),
        messages=get_flashed_messages()
    )


# ==================================================
# CSRF PROTECTION
# ==================================================

@app.before_request
def protect_posts():

    if request.method == "POST":

        submitted = request.form.get(
            "csrf_token", ""
        )

        expected = session.get(
            "csrf_token", ""
        )

        if not expected or not hmac.compare_digest(
            submitted, expected
        ):
            return (
                "Permintaan tidak valid. Muat ulang halaman.",
                400
            )


# ==================================================
# SUPABASE HEADERS
# ==================================================

def supabase_headers(user_token=None):

    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": "Bearer " + (
            user_token or SUPABASE_ANON_KEY
        ),
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }


# ==================================================
# SUPABASE AUTH
# ==================================================

def auth_request(endpoint, payload):

    return requests.post(
        f"{SUPABASE_URL}/auth/v1/{endpoint}",
        headers=supabase_headers(),
        json=payload,
        timeout=25
    )


def refresh_session():

    refresh_token = session.get("refresh_token")

    if not refresh_token:
        return None

    response = auth_request(
        "token?grant_type=refresh_token",
        {
            "refresh_token": refresh_token
        }
    )

    if not response.ok:
        session.clear()
        return None

    data = response.json()

    if not data.get("access_token"):
        session.clear()
        return None

    session["access_token"] = data["access_token"]

    if data.get("refresh_token"):
        session["refresh_token"] = data["refresh_token"]

    return session["access_token"]


# ==================================================
# SUPABASE DATABASE
# ==================================================

def db_request(method, table, user_token=None, **kwargs):

    token = user_token or session.get("access_token")

    if not token:
        raise RuntimeError(
            "Sesi login tidak tersedia."
        )

    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=supabase_headers(token),
        timeout=25,
        **kwargs
    )

    if (
        response.status_code == 401
        and session.get("refresh_token")
    ):

        new_token = refresh_session()

        if new_token:

            response = requests.request(
                method,
                f"{SUPABASE_URL}/rest/v1/{table}",
                headers=supabase_headers(new_token),
                timeout=25,
                **kwargs
            )

    return response


def current_user():
    return session.get("user")


# ==================================================
# PR.SOCIAL TOKEN STORAGE
# ==================================================

def get_pr_token():

    user = current_user()

    if not user:
        return None

    response = db_request(
        "GET",
        "pr_social_connections",
        params={
            "select": "api_token_encrypted",
            "user_id": f"eq.{user['id']}",
            "limit": "1"
        }
    )

    if not response.ok:
        app.logger.error(
            "Supabase token lookup failed: HTTP %s | %s",
            response.status_code,
            response.text[:1000]
        )
        response.raise_for_status()

    rows = response.json()

    if not rows:
        return None

    try:
        return decrypt_token(
            rows[0]["api_token_encrypted"]
        )

    except (InvalidToken, ValueError, KeyError):
        app.logger.exception(
            "Stored token decryption failed."
        )
        return None


# ==================================================
# PR.SOCIAL API
# ==================================================

def get_services(token):

    if not token:
        raise ValueError(
            "Token PR.SOCIAL belum diisi."
        )

    response = requests.get(
        f"{API_BASE}/services",
        params={
            "api_token": token
        },
        timeout=30
    )

    response.raise_for_status()

    try:
        data = response.json()

    except ValueError:
        raise ValueError(
            "Respons API PR.SOCIAL bukan JSON."
        )

    if isinstance(data, dict) and data.get("error"):

        error_code = str(data["error"])

        error_messages = {
            "api_token_invalid":
                "Token PR.SOCIAL tidak valid atau dinonaktifkan.",

            "service_unavailable":
                "API PR.SOCIAL sedang dalam pemeliharaan.",

            "flood":
                "Batas permintaan API tercapai. Coba lagi nanti."
        }

        raise ValueError(
            error_messages.get(
                error_code,
                "PR.SOCIAL mengembalikan error: "
                + error_code
            )
        )

    if isinstance(data, dict):

        services = data.get("services")

        if isinstance(services, list):
            return services

    if isinstance(data, list):
        return data

    raise ValueError(
        "Format daftar layanan tidak sesuai."
    )


# ==================================================
# LOGIN PAGE
# ==================================================

LOGIN_PAGE = """
<div class="card">

<h2>Masuk</h2>

<form method="POST">

<input type="hidden"
name="csrf_token"
value="{{ csrf_token }}">

<input
name="email"
type="email"
placeholder="Email"
required>

<input
name="password"
type="password"
placeholder="Password"
required>

<button type="submit">Login</button>

</form>

<p>
Belum punya akun?
<a href="{{ url_for('register') }}">
Daftar di sini
</a>
</p>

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
                    "email": request.form.get(
                        "email", ""
                    ).strip(),

                    "password": request.form.get(
                        "password", ""
                    )
                }
            )

            if not response.ok:

                app.logger.warning(
                    "Login rejected: HTTP %s",
                    response.status_code
                )

                flash(
                    "Login gagal. Periksa email dan password."
                )

                return redirect(url_for("login"))

            data = response.json()

            if (
                not data.get("user")
                or not data.get("access_token")
            ):

                flash(
                    "Data login Supabase tidak lengkap."
                )

                return redirect(url_for("login"))

            session.clear()
            session.permanent = True

            session["user"] = data["user"]
            session["access_token"] = data["access_token"]
            session["refresh_token"] = data.get("refresh_token")

            return redirect(url_for("dashboard"))

        except requests.RequestException:

            app.logger.exception(
                "Login connection failed."
            )

            flash(
                "Tidak dapat menghubungi server login."
            )

            return redirect(url_for("login"))

        except ValueError:

            flash(
                "Respons login tidak dapat diproses."
            )

            return redirect(url_for("login"))

    return page(LOGIN_PAGE)


# ==================================================
# REGISTER PAGE
# ==================================================

REGISTER_PAGE = """
<div class="card">

<h2>Buat Akun</h2>

<form method="POST">

<input type="hidden"
name="csrf_token"
value="{{ csrf_token }}">

<input
name="email"
type="email"
placeholder="Email"
required>

<input
name="password"
type="password"
placeholder="Password minimal 6 karakter"
minlength="6"
required>

<button type="submit">Daftar</button>

</form>

<p>
Sudah punya akun?
<a href="{{ url_for('login') }}">Login</a>
</p>

</div>
"""


@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        try:

            response = auth_request(
                "signup",
                {
                    "email": request.form.get(
                        "email", ""
                    ).strip(),

                    "password": request.form.get(
                        "password", ""
                    )
                }
            )

            if not response.ok:

                app.logger.warning(
                    "Registration rejected: HTTP %s",
                    response.status_code
                )

                flash(
                    "Pendaftaran gagal. Periksa email atau coba lagi."
                )

                return redirect(url_for("register"))

            data = response.json()

            if (
                data.get("access_token")
                and data.get("user")
            ):

                session.clear()
                session.permanent = True

                session["user"] = data["user"]
                session["access_token"] = data["access_token"]
                session["refresh_token"] = data.get("refresh_token")

                return redirect(url_for("dashboard"))

            flash(
                "Pendaftaran berhasil. Periksa email untuk konfirmasi."
            )

            return redirect(url_for("login"))

        except requests.RequestException:

            app.logger.exception(
                "Registration connection failed."
            )

            flash(
                "Tidak dapat menghubungi server pendaftaran."
            )

            return redirect(url_for("register"))

        except ValueError:

            flash(
                "Respons pendaftaran tidak dapat diproses."
            )

            return redirect(url_for("register"))

    return page(REGISTER_PAGE)


# ==================================================
# DASHBOARD
# ==================================================

DASHBOARD_PAGE = """
<div class="card">

<h2>Halo, {{ email }}</h2>

<p class="small">
Dashboard akun PR.SOCIAL kamu.
</p>

<div class="nav">
<a href="{{ url_for('dashboard') }}">Dashboard</a>
<a href="{{ url_for('instagram') }}">◎ Akun Instagram</a>
<a href="{{ url_for('connect') }}">Hubungkan API</a>
<a href="{{ url_for('logout') }}">Keluar</a>
</div>

</div>

<div class="card">

<h3>Koneksi PR.SOCIAL</h3>

{% if connected %}

<p class="success">
● Token berhasil tersimpan
</p>

<p>
<a href="{{ url_for('services') }}">
Lihat layanan dan reward USD
</a>
</p>

{% else %}

<p>
Belum ada token PR.SOCIAL yang tersimpan.
</p>

<p>
<a href="{{ url_for('connect') }}">
Hubungkan token sekarang
</a>
</p>

{% endif %}

</div>

<div class="card">

<h3>Status aktivitas</h3>

<p>
Riwayat aktivitas belum tersedia karena belum ada data hasil yang tercatat.
</p>

<p class="small">
Dashboard tidak membuat angka keberhasilan atau reward palsu.
</p>

</div>
"""


@app.route("/dashboard")
def dashboard():

    if not current_user():
        return redirect(url_for("login"))

    try:

        connected = get_pr_token() is not None

    except requests.RequestException:

        app.logger.exception(
            "Dashboard connection check failed."
        )

        connected = False

    except RuntimeError:

        connected = False

    return page(
        DASHBOARD_PAGE,
        email=current_user().get("email", ""),
        connected=connected
    )


# ==================================================
# CONNECT TOKEN PAGE
# ==================================================

CONNECT_PAGE = """
<div class="card">

<h2>Hubungkan PR.SOCIAL</h2>

<p class="small">
Token disimpan dalam bentuk terenkripsi.
</p>

<form method="POST">

<input type="hidden"
name="csrf_token"
value="{{ csrf_token }}">

<input
name="api_token"
type="password"
placeholder="Masukkan API Token PR.SOCIAL"
required>

<button type="submit">
Simpan dan Periksa
</button>

</form>

<p>
<a href="{{ url_for('dashboard') }}">
Kembali ke dashboard
</a>
</p>

</div>
"""


@app.route("/connect", methods=["GET", "POST"])
def connect():

    if not current_user():
        return redirect(url_for("login"))

    if request.method == "POST":

        token = request.form.get(
            "api_token", ""
        ).strip()

        if not token:

            flash("Token belum diisi.")

            return redirect(url_for("connect"))

        # Periksa token ke PR.SOCIAL
        try:

            get_services(token)

        except ValueError as error:

            flash(str(error))

            return redirect(url_for("connect"))

        except requests.Timeout:

            flash("Koneksi PR.SOCIAL timeout.")

            return redirect(url_for("connect"))

        except requests.ConnectionError:

            flash(
                "Server tidak dapat terhubung ke PR.SOCIAL."
            )

            return redirect(url_for("connect"))

        except requests.HTTPError as error:

            status = (
                error.response.status_code
                if error.response is not None
                else 0
            )

            flash(
                f"PR.SOCIAL mengembalikan HTTP {status}."
            )

            return redirect(url_for("connect"))

        except requests.RequestException:

            app.logger.exception(
                "PR.SOCIAL request failed."
            )

            flash(
                "Gangguan koneksi API PR.SOCIAL."
            )

            return redirect(url_for("connect"))

        # Enkripsi token
        try:

            encrypted = encrypt_token(token)

        except Exception:

            app.logger.exception(
                "Token encryption failed."
            )

            flash("Gagal mengenkripsi token.")

            return redirect(url_for("connect"))

        # Simpan token ke Supabase
        try:

            user_id = current_user()["id"]

            existing = db_request(
                "GET",
                "pr_social_connections",
                params={
                    "select": "id",
                    "user_id": f"eq.{user_id}",
                    "limit": "1"
                }
            )

            if not existing.ok:

                app.logger.error(
                    "Supabase lookup failed: HTTP %s | Response: %s",
                    existing.status_code,
                    existing.text[:1000]
                )

                flash(
                    f"Gagal membaca koneksi Supabase "
                    f"(HTTP {existing.status_code}). "
                    "Periksa Vercel Logs."
                )

                return redirect(url_for("connect"))

            rows = existing.json()

            if not isinstance(rows, list):

                app.logger.error(
                    "Unexpected Supabase lookup response."
                )

                flash(
                    "Format respons Supabase tidak sesuai."
                )

                return redirect(url_for("connect"))

            if rows:

                saved = db_request(
                    "PATCH",
                    "pr_social_connections",
                    params={
                        "id": f"eq.{rows[0]['id']}"
                    },
                    json={
                        "api_token_encrypted": encrypted
                    }
                )

            else:

                saved = db_request(
                    "POST",
                    "pr_social_connections",
                    json={
                        "user_id": user_id,
                        "api_token_encrypted": encrypted
                    }
                )

            if not saved.ok:

                app.logger.error(
                    "Supabase save failed: HTTP %s | Response: %s",
                    saved.status_code,
                    saved.text[:1000]
                )

                flash(
                    f"Gagal menyimpan token ke Supabase "
                    f"(HTTP {saved.status_code})."
                )

                return redirect(url_for("connect"))

            flash(
                "Token berhasil diperiksa dan disimpan!"
            )

            return redirect(url_for("dashboard"))

        except requests.Timeout:

            flash("Koneksi Supabase timeout.")

        except requests.RequestException:

            app.logger.exception(
                "Supabase save connection failed."
            )

            flash(
                "Server gagal berkomunikasi dengan Supabase."
            )

        except Exception as error:

            app.logger.exception(
                "Token storage failed: %s",
                type(error).__name__
            )

            flash(
                "Terjadi kesalahan saat menyimpan token."
            )

        return redirect(url_for("connect"))

    return page(CONNECT_PAGE)


# ==================================================
# SERVICES PAGE
# ==================================================

SERVICES_PAGE = """
<div class="card">

<h2>Layanan PR.SOCIAL</h2>

<p class="small">
Reward ditampilkan dalam USD sesuai data API.
</p>

<p>
<a href="{{ url_for('dashboard') }}">
Kembali ke dashboard
</a>
</p>

</div>

<div class="card">

<div class="table-wrap">

{% if services %}

<table>

<thead>
<tr>
<th>ID</th>
<th>Layanan</th>
<th>Platform</th>
<th>Reward USD</th>
<th>Tersedia</th>
</tr>
</thead>

<tbody>

{% for item in services %}

<tr>

<td>
{{ item.get('service_id', '-') }}
</td>

<td>
{{ item.get('name', '-') }}
</td>

<td>
{{ item.get('platform', '-') }}
</td>

<td>

{% if item.get('reward') is not none %}

${{ item.get('reward') }}

{% elif item.get('rate_per_1000') is not none %}

${{ item.get('rate_per_1000') }} / 1000

{% else %}

-

{% endif %}

</td>

<td>
{{ item.get('available', '-') }}
</td>

</tr>

{% endfor %}

</tbody>
</table>

{% else %}

<p>
Belum ada layanan yang dikembalikan API.
</p>

{% endif %}

</div>
</div>
"""


@app.route("/services")
def services():

    if not current_user():
        return redirect(url_for("login"))

    try:

        token = get_pr_token()

        if not token:

            flash(
                "Hubungkan token PR.SOCIAL terlebih dahulu."
            )

            return redirect(url_for("connect"))

        service_list = get_services(token)

        return page(
            SERVICES_PAGE,
            services=service_list
        )

    except requests.Timeout:

        flash("Koneksi PR.SOCIAL timeout.")

    except requests.HTTPError:

        flash(
            "PR.SOCIAL menolak permintaan daftar layanan."
        )

    except requests.RequestException:

        app.logger.exception(
            "Services request failed."
        )

        flash(
            "Gagal menghubungi server PR.SOCIAL."
        )

    except ValueError as error:

        flash(str(error))

    except RuntimeError:

        flash(
            "Sesi login tidak tersedia. Silakan login kembali."
        )

    return redirect(url_for("dashboard"))


# ==================================================
# LOGOUT
# ==================================================

@app.route("/logout", methods=["GET", "POST"])
def logout():

    if request.method == "GET":

        return page("""
        <div class="card">

        <h3>Keluar dari akun?</h3>

        <form method="POST">

        <input type="hidden"
        name="csrf_token"
        value="{{ csrf_token }}">

        <button type="submit">
        Ya, keluar
        </button>

        </form>

        <a href="{{ url_for('dashboard') }}">
        Batal
        </a>

        </div>
        """)

    session.clear()

    return redirect(url_for("login"))


# ==================================================
# INSTAGRAM ACCOUNT MANAGEMENT
# ==================================================

INSTAGRAM_PAGE = """
<div class="card">
    <h2>◎ Akun Instagram Saya</h2>
    <p class="small">
        Kelola akun Instagram yang kamu gunakan di PR.SOCIAL Manager.
    </p>

    <a href="https://www.instagram.com/"
       target="_blank"
       rel="noopener noreferrer"
       class="instagram-login">
       <span style="font-size:23px">◎</span>
       Login dengan Instagram
       <span style="margin-left:auto">↗</span>
    </a>

    <p class="small">
        Tombol ini membuka website resmi Instagram.
        Login Instagram tidak otomatis dibagikan ke dashboard ini.
    </p>
</div>

<div class="card">
    <h3>Tambah Username Instagram</h3>

    <form method="POST"
          action="{{ url_for('instagram_add') }}">

        <input type="hidden"
               name="csrf_token"
               value="{{ csrf_token }}">

        <input
            type="text"
            name="instagram_username"
            placeholder="Contoh: username_anda"
            maxlength="30"
            required>

        <button type="submit">
            + Tambahkan Akun
        </button>
    </form>

    <p class="small">
        Maksimal 10 akun Instagram per pengguna.
        Jangan masukkan password Instagram atau kode 2FA.
    </p>
</div>

<div class="card">
    <h3>Daftar Akun Terhubung</h3>

    <p class="small">
        {{ accounts|length }} dari 10 akun digunakan.
    </p>

    {% if accounts %}

        {% for account in accounts %}

        <div style="
            padding:15px;
            margin:12px 0;
            background:#1b2a40;
            border-radius:12px;
        ">

            <b>◎ @{{ account.instagram_username }}</b>

            <p class="small">
                Akun tercatat di PR.SOCIAL Manager
            </p>

            <a href="{{ account.profile_url }}"
               target="_blank"
               rel="noopener noreferrer">
                Buka Profil Instagram ↗
            </a>

            <form method="POST"
                  action="{{ url_for(
                    'instagram_delete',
                    account_id=account.id
                  ) }}"
                  onsubmit="return confirm(
                    'Hapus akun Instagram ini?'
                  )">

                <input type="hidden"
                       name="csrf_token"
                       value="{{ csrf_token }}">

                <button type="submit"
                        style="background:#991b1b">
                    Hapus Akun
                </button>
            </form>

        </div>

        {% endfor %}

    {% else %}

        <p class="small">
            Belum ada akun Instagram yang ditambahkan.
        </p>

    {% endif %}
</div>

<style>
.instagram-login {
    display:flex;
    align-items:center;
    gap:12px;
    width:100%;
    padding:16px 18px;
    margin:15px 0;
    border-radius:13px;
    background:linear-gradient(
        110deg,#833ab4,#c13584,#e1306c,#f77737
    );
    color:white;
    font-size:15px;
    font-weight:bold;
    text-decoration:none;
    box-shadow:0 7px 22px rgba(193,53,132,.25);
    transition:transform .2s,filter .2s;
}
.instagram-login:hover {
    transform:translateY(-2px);
    filter:brightness(1.12);
}
</style>
"""


def get_instagram_accounts():

    user = current_user()

    if not user:
        return []

    response = db_request(
        "GET",
        "instagram_accounts",
        params={
            "select": "id,instagram_username,profile_url,created_at",
            "user_id": f"eq.{user['id']}",
            "order": "created_at.desc",
            "limit": "10"
        }
    )

    if not response.ok:
        app.logger.error(
            "Instagram account lookup failed: HTTP %s | %s",
            response.status_code,
            response.text[:500]
        )
        response.raise_for_status()

    data = response.json()

    if not isinstance(data, list):
        raise ValueError(
            "Format data akun Instagram tidak sesuai."
        )

    return data


@app.route("/instagram")
def instagram():

    if not current_user():
        return redirect(url_for("login"))

    try:
        accounts = get_instagram_accounts()

        return page(
            INSTAGRAM_PAGE,
            accounts=accounts
        )

    except requests.RequestException:

        app.logger.exception(
            "Instagram account page database error."
        )

        flash(
            "Gagal membaca daftar akun Instagram."
        )

    except ValueError as error:
        flash(str(error))

    return redirect(url_for("dashboard"))


@app.route("/instagram/add", methods=["POST"])
def instagram_add():

    if not current_user():
        return redirect(url_for("login"))

    username = request.form.get(
        "instagram_username", ""
    ).strip().lstrip("@")

    # Validasi username
    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_."
    )

    if (
        not username
        or len(username) > 30
        or len(username) < 1
        or any(char not in allowed for char in username)
        or username.startswith(".")
        or username.endswith(".")
        or ".." in username
    ):
        flash("Username Instagram tidak valid.")
        return redirect(url_for("instagram"))

    user_id = current_user()["id"]

    try:

        # Ambil daftar akun milik pengguna ini saja
        existing = db_request(
            "GET",
            "instagram_accounts",
            params={
                "select": "id,instagram_username",
                "user_id": f"eq.{user_id}",
                "limit": "10"
            }
        )

        if not existing.ok:
            existing.raise_for_status()

        accounts = existing.json()

        # Cegah username ganda
        duplicate = any(
            item.get("instagram_username", "").lower()
            == username.lower()
            for item in accounts
        )

        if duplicate:
            flash("Akun Instagram tersebut sudah ditambahkan.")
            return redirect(url_for("instagram"))

        # Maksimal 10 akun per pengguna
        if len(accounts) >= 10:
            flash("Maksimal 10 akun Instagram per pengguna.")
            return redirect(url_for("instagram"))

        profile_url = (
            "https://www.instagram.com/" + username + "/"
        )

        saved = db_request(
            "POST",
            "instagram_accounts",
            json={
                "user_id": user_id,
                "instagram_username": username,
                "profile_url": profile_url
            }
        )

        if not saved.ok:
            app.logger.error(
                "Instagram account save failed: HTTP %s | %s",
                saved.status_code,
                saved.text[:500]
            )
            saved.raise_for_status()

        flash(
            "Username Instagram berhasil ditambahkan!"
        )

    except requests.RequestException:

        app.logger.exception(
            "Instagram account save request failed."
        )

        flash(
            "Gagal menyimpan akun ke Supabase."
        )

    return redirect(url_for("instagram"))


@app.route(
    "/instagram/delete/<account_id>",
    methods=["POST"]
)
def instagram_delete(account_id):

    if not current_user():
        return redirect(url_for("login"))

    user_id = current_user()["id"]

    try:

        deleted = db_request(
            "DELETE",
            "instagram_accounts",
            params={
                "id": f"eq.{account_id}",
                "user_id": f"eq.{user_id}"
            }
        )

        if not deleted.ok:
            deleted.raise_for_status()

        flash("Akun Instagram berhasil dihapus.")

    except requests.RequestException:

        app.logger.exception(
            "Instagram account deletion failed."
        )

        flash(
            "Gagal menghapus akun Instagram."
        )

    return redirect(url_for("instagram"))



# ==================================================
# APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
