import os
import hmac
import base64
import secrets
import time
import logging
from urllib.parse import urlencode
from datetime import timedelta

import requests
from flask import (
    Flask,
    Response,
    request,
    redirect,
    session,
    render_template_string,
    flash,
    url_for,
    get_flashed_messages
    jsonify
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

# Opsional: Instagram API with Instagram Login (OAuth)
INSTAGRAM_APP_ID = os.environ.get("INSTAGRAM_APP_ID", "").strip()
INSTAGRAM_APP_SECRET = os.environ.get("INSTAGRAM_APP_SECRET", "").strip()
INSTAGRAM_REDIRECT_URI = os.environ.get("INSTAGRAM_REDIRECT_URI", "").strip()
IG_OAUTH_AUTHORIZE = "https://www.instagram.com/oauth/authorize"
IG_OAUTH_TOKEN = "https://api.instagram.com/oauth/access_token"
IG_GRAPH_BASE = "https://graph.instagram.com"

logging.basicConfig(level=logging.INFO)


# ==================================================
# EMBEDDED UI ASSETS (SELF-CONTAINED FOR VERCEL)
# ==================================================

AVATAR_JPG = base64.b64decode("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")
REWARD_JPG = base64.b64decode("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")


@app.route("/assets/avatar.jpg")
def asset_avatar():
    return Response(
        AVATAR_JPG,
        mimetype="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"}
    )


@app.route("/assets/reward.jpg")
def asset_reward():
    return Response(
        REWARD_JPG,
        mimetype="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"}
    )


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
# HTML LAYOUT (TAILWIND MIDNIGHT INDIGO + MOBILE FIRST)
# ==================================================

BASE = """<!DOCTYPE html>
<html lang="id" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
  <title>PR.SOCIAL Manager</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com/3.4.17"></script>
  <script src="https://unpkg.com/lucide@0.460.0/dist/umd/lucide.min.js"></script>
  <script>
    tailwind.config = {
      darkMode: 'class',
      theme: {
        extend: {
          fontFamily: { sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'] },
          colors: {
            midnight: {
              950: '#090b1a',
              900: '#0e1128',
              850: '#121633',
              800: '#161b3c',
              700: '#1f2550',
            },
          },
        },
      },
    };
  </script>
  <style>
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    html, body {
      margin: 0; padding: 0;
      background-color: #090b1a;
      color: #f8fafc;
      font-family: 'Inter', system-ui, -apple-system, sans-serif;
      overflow-x: hidden;
    }
    .app-bg {
      background:
        radial-gradient(ellipse 80% 50% at 80% -10%, rgba(124, 58, 237, 0.22), transparent 60%),
        radial-gradient(ellipse 60% 45% at 15% 15%, rgba(59, 130, 246, 0.14), transparent 55%),
        #090b1a;
    }
    .card-panel {
      background: linear-gradient(180deg, rgba(22, 27, 60, 0.92) 0%, rgba(16, 20, 46, 0.96) 100%);
      border: 1px solid rgba(139, 92, 246, 0.18);
      box-shadow: 0 12px 32px -14px rgba(0, 0, 0, 0.6);
    }
    .sidebar-panel {
      background: linear-gradient(180deg, #0d1026 0%, #0a0c1e 100%);
      border-right: 1px solid rgba(139, 92, 246, 0.15);
    }
    .kpi-blue { background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 48%, #3730a3 100%); box-shadow: 0 10px 26px -10px rgba(37, 99, 235, 0.65); }
    .kpi-green { background: linear-gradient(135deg, #10b981 0%, #059669 52%, #047857 100%); box-shadow: 0 10px 26px -10px rgba(16, 185, 129, 0.65); }
    .kpi-purple { background: linear-gradient(135deg, #8b5cf6 0%, #7c3aed 52%, #5b21b6 100%); box-shadow: 0 10px 26px -10px rgba(124, 58, 237, 0.65); }
    .kpi-gold { background: linear-gradient(135deg, #f59e0b 0%, #d97706 58%, #b45309 100%); box-shadow: 0 10px 26px -10px rgba(245, 158, 11, 0.6); }
    .btn-primary {
      background: linear-gradient(90deg, #7c3aed 0%, #6366f1 100%);
      box-shadow: 0 8px 22px -6px rgba(124, 58, 237, 0.7);
      transition: transform 0.12s ease, filter 0.15s ease;
    }
    .btn-primary:hover { filter: brightness(1.08); }
    .btn-primary:active { transform: scale(0.98); }
    .nav-active {
      background: linear-gradient(90deg, #7c3aed 0%, #6366f1 100%);
      box-shadow: 0 6px 18px -6px rgba(124, 58, 237, 0.75);
      color: #ffffff;
    }
    .promo-card {
      background: linear-gradient(160deg, #6d28d9 0%, #4c1d95 55%, #312e81 100%);
      border: 1px solid rgba(196, 181, 253, 0.25);
    }
    .ig-badge {
      background: radial-gradient(circle at 30% 107%, #fdf497 0%, #fdf497 5%, #fd5949 45%, #d6249f 60%, #285AEB 90%);
    }
    .ig-login-btn {
      background: linear-gradient(110deg, #833ab4, #c13584, #e1306c, #f77737);
      box-shadow: 0 10px 24px -8px rgba(193, 53, 132, 0.55);
      transition: transform 0.15s ease, filter 0.15s ease;
    }
    .ig-login-btn:hover { filter: brightness(1.08); transform: translateY(-1px); }
    .money-art {
      mix-blend-mode: lighten;
      filter: drop-shadow(0 8px 18px rgba(245, 158, 11, 0.25));
    }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(8px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .fade-up { animation: fadeUp 0.22s ease-out; }
    .pb-mob { padding-bottom: 5.75rem; }
    @media (min-width: 1024px) { .pb-mob { padding-bottom: 2rem; } }
    ::-webkit-scrollbar { width: 5px; height: 5px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: rgba(139, 92, 246, 0.3); border-radius: 999px; }
  </style>
</head>
<body class="app-bg min-h-screen text-slate-100">

{% if show_shell %}
  <!-- Mobile Drawer Overlay -->
  <div id="drawer-overlay" class="hidden fixed inset-0 z-50 bg-black/65 backdrop-blur-sm lg:hidden"></div>

  <!-- Slide-over Mobile Drawer -->
  <aside id="mobile-drawer" class="fixed top-0 left-0 bottom-0 z-[55] w-72 max-w-[82vw] sidebar-panel flex flex-col transform -translate-x-full transition-transform duration-200 ease-out lg:hidden">
    <div class="px-5 pt-5 pb-4 flex items-center justify-between border-b border-violet-500/15">
      <div class="flex items-center gap-2.5">
        <div class="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-violet-600/35">
          <svg viewBox="0 0 24 24" class="w-5 h-5 text-white" fill="currentColor">
            <rect x="3" y="12" width="4" height="9" rx="1.5" />
            <rect x="10" y="7" width="4" height="14" rx="1.5" />
            <rect x="17" y="3" width="4" height="18" rx="1.5" />
          </svg>
        </div>
        <div>
          <div class="text-sm font-extrabold leading-tight tracking-tight text-white">PR.SOCIAL</div>
          <div class="text-[11px] text-violet-300/80 font-medium leading-tight">Manager</div>
        </div>
      </div>
      <button id="drawer-close" type="button" class="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/10 transition-colors" aria-label="Tutup menu">
        <i data-lucide="x" class="w-5 h-5"></i>
      </button>
    </div>

    <div class="flex-1 flex flex-col overflow-y-auto px-3 py-4">
      <div class="flex flex-col items-center text-center pt-2 pb-4 mb-3 border-b border-violet-500/15">
        <div class="w-16 h-16 rounded-full p-0.5 bg-gradient-to-tr from-violet-500 to-blue-500 shadow-lg shadow-violet-600/30">
          <img src="{{ url_for('asset_avatar') }}" alt="Avatar" class="w-full h-full rounded-full object-cover" />
        </div>
        <div class="text-sm font-bold text-white mt-2.5 truncate max-w-full px-2">{{ user_short }}</div>
        <div class="flex items-center gap-1.5 text-[11px] text-emerald-400 font-medium mt-0.5">
          <span class="w-2 h-2 rounded-full bg-emerald-400"></span>
          <span>Online</span>
        </div>
      </div>

      <nav class="space-y-1 flex-1">
        <a href="{{ url_for('dashboard') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'dashboard' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="home" class="w-4 h-4 shrink-0"></i><span>Dashboard</span>
        </a>
        <a href="{{ url_for('instagram') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'instagram' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="instagram" class="w-4 h-4 shrink-0"></i><span>Akun Instagram</span>
        </a>
        <a href="{{ url_for('tasks') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'tasks' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="clipboard-list" class="w-4 h-4 shrink-0"></i><span>Tugas Saya</span>
        </a>
        <a href="{{ url_for('services') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'services' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="layers" class="w-4 h-4 shrink-0"></i><span>Layanan & Reward</span>
        </a>
        <a href="{{ url_for('connect') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'connect' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="plug-zap" class="w-4 h-4 shrink-0"></i><span>Hubungkan API</span>
        </a>
      </nav>

      <a href="{{ url_for('logout') }}" class="mt-4 w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl text-xs font-semibold text-slate-300 border border-white/15 hover:bg-rose-500/15 hover:border-rose-500/35 hover:text-rose-200 transition-colors">
        <i data-lucide="log-out" class="w-4 h-4"></i><span>Keluar</span>
      </a>

      <div class="promo-card rounded-2xl p-4 mt-4 text-center">
        <div class="text-2xl mb-1">🏆</div>
        <div class="text-xs font-extrabold text-white leading-snug">Kerja Hari Ini<br/>Dapatkan Reward!</div>
        <p class="text-[10px] text-violet-100/80 mt-1.5 leading-relaxed">Like & Follow mudah,<br/>Reward nyata dalam USD</p>
        <div class="text-2xl mt-2">🚀</div>
      </div>
    </div>
  </aside>

  <div class="min-h-screen flex">
    <!-- Desktop Sidebar -->
    <aside class="hidden lg:flex flex-col w-60 shrink-0 sidebar-panel sticky top-0 h-screen">
      <div class="px-5 py-5 flex items-center gap-3">
        <div class="w-10 h-10 rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-violet-600/35 shrink-0">
          <svg viewBox="0 0 24 24" class="w-5 h-5 text-white" fill="currentColor">
            <rect x="3" y="12" width="4" height="9" rx="1.5" />
            <rect x="10" y="7" width="4" height="14" rx="1.5" />
            <rect x="17" y="3" width="4" height="18" rx="1.5" />
          </svg>
        </div>
        <div>
          <div class="text-base font-extrabold leading-tight tracking-tight text-white">PR.SOCIAL</div>
          <div class="text-xs text-violet-300/80 font-medium leading-tight">Manager</div>
        </div>
      </div>

      <div class="flex-1 flex flex-col overflow-y-auto px-3 pb-4">
        <div class="flex flex-col items-center text-center pt-2 pb-4 mb-3 border-b border-violet-500/15">
          <div class="w-16 h-16 rounded-full p-0.5 bg-gradient-to-tr from-violet-500 to-blue-500 shadow-lg shadow-violet-600/30">
            <img src="{{ url_for('asset_avatar') }}" alt="Avatar" class="w-full h-full rounded-full object-cover" />
          </div>
          <div class="text-sm font-bold text-white mt-2.5 truncate max-w-full px-2">{{ user_short }}</div>
          <div class="flex items-center gap-1.5 text-[11px] text-emerald-400 font-medium mt-0.5">
            <span class="w-2 h-2 rounded-full bg-emerald-400"></span>
            <span>Online</span>
          </div>
        </div>

        <nav class="space-y-1 flex-1">
          <a href="{{ url_for('dashboard') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'dashboard' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
            <i data-lucide="home" class="w-4 h-4 shrink-0"></i><span>Dashboard</span>
          </a>
          <a href="{{ url_for('instagram') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'instagram' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
            <i data-lucide="instagram" class="w-4 h-4 shrink-0"></i><span>Akun Instagram</span>
          </a>
          <a href="{{ url_for('tasks') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'tasks' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
            <i data-lucide="clipboard-list" class="w-4 h-4 shrink-0"></i><span>Tugas Saya</span>
          </a>
          <a href="{{ url_for('services') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'services' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
            <i data-lucide="layers" class="w-4 h-4 shrink-0"></i><span>Layanan & Reward</span>
          </a>
          <a href="{{ url_for('connect') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'connect' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
            <i data-lucide="plug-zap" class="w-4 h-4 shrink-0"></i><span>Hubungkan API</span>
          </a>
        </nav>

        <a href="{{ url_for('logout') }}" class="mt-4 w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl text-xs font-semibold text-slate-300 border border-white/15 hover:bg-rose-500/15 hover:border-rose-500/35 hover:text-rose-200 transition-colors">
          <i data-lucide="log-out" class="w-4 h-4"></i><span>Keluar</span>
        </a>

        <div class="promo-card rounded-2xl p-4 mt-4 text-center">
          <div class="text-2xl mb-1">🏆</div>
          <div class="text-xs font-extrabold text-white leading-snug">Kerja Hari Ini<br/>Dapatkan Reward!</div>
          <p class="text-[10px] text-violet-100/80 mt-1.5 leading-relaxed">Like & Follow mudah,<br/>Reward nyata dalam USD</p>
          <div class="text-2xl mt-2">🚀</div>
        </div>
      </div>
    </aside>

    <!-- Main Column -->
    <div class="flex-1 flex flex-col min-w-0">
      <header class="sticky top-0 z-30 h-16 px-4 sm:px-6 flex items-center justify-between gap-3 bg-midnight-950/80 backdrop-blur-lg border-b border-violet-500/15">
        <div class="flex items-center gap-2.5 min-width-0">
          <button id="drawer-open" type="button" class="lg:hidden p-2 -ml-1 rounded-xl text-slate-300 hover:text-white hover:bg-white/10 transition-colors" aria-label="Buka menu">
            <i data-lucide="menu" class="w-5 h-5"></i>
          </button>
          <div class="flex items-center gap-2 lg:hidden">
            <div class="w-8 h-8 rounded-lg bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shrink-0">
              <svg viewBox="0 0 24 24" class="w-4 h-4 text-white" fill="currentColor">
                <rect x="3" y="12" width="4" height="9" rx="1.5" />
                <rect x="10" y="7" width="4" height="14" rx="1.5" />
                <rect x="17" y="3" width="4" height="18" rx="1.5" />
              </svg>
            </div>
            <div>
              <div class="text-sm font-extrabold leading-none text-white">PR.SOCIAL</div>
              <div class="text-[10px] text-violet-300/80 font-medium leading-tight">Manager</div>
            </div>
          </div>
          <div class="hidden lg:flex items-center gap-2 text-xs text-slate-400">
            <span class="px-2.5 py-1 rounded-full bg-violet-500/10 border border-violet-500/20 text-violet-300 font-medium">
              Dashboard Pemantauan Layanan
            </span>
          </div>
        </div>

        <a href="{{ url_for('connect') }}" class="flex items-center gap-2 pl-1.5 pr-2.5 sm:pr-3 py-1 rounded-full bg-midnight-800/90 border border-violet-500/25 hover:border-violet-400/50 transition-colors shrink-0">
          <img src="{{ url_for('asset_avatar') }}" alt="Avatar" class="w-7 h-7 rounded-full object-cover ring-1 ring-violet-400/40" />
          <span class="hidden sm:inline text-xs font-semibold text-white max-w-[140px] truncate">{{ user_short }}</span>
          <i data-lucide="chevron-down" class="w-3.5 h-3.5 text-slate-400 hidden sm:inline"></i>
        </a>
      </header>

      <main class="flex-1 px-4 sm:px-6 pt-5 sm:pt-6 pb-mob max-w-6xl w-full mx-auto space-y-5 fade-up">
        {% for message in messages %}
        <div class="rounded-2xl border border-violet-500/35 bg-violet-600/15 px-4 py-3 text-xs sm:text-sm font-medium text-violet-100 flex items-center gap-2.5">
          <i data-lucide="info" class="w-4 h-4 text-violet-300 shrink-0"></i>
          <span>{{ message }}</span>
        </div>
        {% endfor %}

        {{ body }}

        <footer class="pt-4 pb-2 border-t border-white/10 flex flex-col sm:flex-row items-center justify-between gap-2 text-[11px] text-slate-500">
          <div class="flex items-center gap-2">
            <span class="w-4 h-4 rounded bg-violet-600/30 text-violet-300 flex items-center justify-center font-bold text-[9px]">PR</span>
            <span>PR.SOCIAL Manager v1.0.0</span>
          </div>
          <div class="flex items-center gap-1.5">
            <span>Powered by PR.SOCIAL • Secure with Supabase</span>
            <i data-lucide="shield-check" class="w-3.5 h-3.5 text-emerald-400"></i>
          </div>
        </footer>
      </main>
    </div>
  </div>

  <!-- Mobile Bottom Navigation Dock -->
  <nav class="lg:hidden fixed bottom-0 inset-x-0 z-40 h-16 px-2 bg-midnight-950/92 backdrop-blur-xl border-t border-violet-500/20">
    <div class="grid grid-cols-5 h-full max-w-md mx-auto">
      <a href="{{ url_for('dashboard') }}" class="flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold {% if active == 'dashboard' %}text-violet-400{% else %}text-slate-400{% endif %}">
        <i data-lucide="home" class="w-5 h-5"></i><span>Dashboard</span>
      </a>
      <a href="{{ url_for('instagram') }}" class="flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold {% if active == 'instagram' %}text-violet-400{% else %}text-slate-400{% endif %}">
        <i data-lucide="instagram" class="w-5 h-5"></i><span>Akun</span>
      </a>
      <a href="{{ url_for('tasks') }}" class="flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold {% if active == 'tasks' %}text-violet-400{% else %}text-slate-400{% endif %}">
        <i data-lucide="clipboard-list" class="w-5 h-5"></i><span>Tugas</span>
      </a>
      <a href="{{ url_for('connect') }}" class="flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold {% if active == 'connect' %}text-violet-400{% else %}text-slate-400{% endif %}">
        <i data-lucide="plug-zap" class="w-5 h-5"></i><span>API</span>
      </a>
      <button id="dock-menu-btn" type="button" class="flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold text-slate-400">
        <i data-lucide="grid-2x2" class="w-5 h-5"></i><span>Menu</span>
      </button>
    </div>
  </nav>

{% else %}
  <!-- AUTH LAYOUT (LOGIN / REGISTER) -->
  <div class="min-h-screen flex items-center justify-center p-4">
    <div class="card-panel rounded-3xl max-w-sm w-full p-6 sm:p-7 fade-up">
      <div class="flex items-center gap-3 mb-6">
        <div class="w-11 h-11 rounded-2xl bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-violet-600/35">
          <svg viewBox="0 0 24 24" class="w-6 h-6 text-white" fill="currentColor">
            <rect x="3" y="12" width="4" height="9" rx="1.5" />
            <rect x="10" y="7" width="4" height="14" rx="1.5" />
            <rect x="17" y="3" width="4" height="18" rx="1.5" />
          </svg>
        </div>
        <div>
          <div class="text-lg font-extrabold text-white leading-tight">PR.SOCIAL</div>
          <div class="text-xs text-violet-300/80 font-medium">Manager Dashboard</div>
        </div>
      </div>

      {% for message in messages %}
      <div class="mb-4 rounded-xl border border-violet-500/35 bg-violet-600/15 px-3.5 py-2.5 text-xs font-medium text-violet-100">
        {{ message }}
      </div>
      {% endfor %}

      {{ body }}
    </div>
  </div>
{% endif %}

<script>
  if (typeof lucide !== 'undefined') lucide.createIcons();
  const drawer = document.getElementById('mobile-drawer');
  const overlay = document.getElementById('drawer-overlay');
  const openBtn = document.getElementById('drawer-open');
  const closeBtn = document.getElementById('drawer-close');
  const dockMenuBtn = document.getElementById('dock-menu-btn');
  function openDrawer() {
    if (!drawer || !overlay) return;
    overlay.classList.remove('hidden');
    drawer.classList.remove('-translate-x-full');
  }
  function closeDrawer() {
    if (!drawer || !overlay) return;
    overlay.classList.add('hidden');
    drawer.classList.add('-translate-x-full');
  }
  if (openBtn) openBtn.addEventListener('click', openDrawer);
  if (dockMenuBtn) dockMenuBtn.addEventListener('click', openDrawer);
  if (closeBtn) closeBtn.addEventListener('click', closeDrawer);
  if (overlay) overlay.addEventListener('click', closeDrawer);
</script>
</body>
</html>
"""


def page(template, active="", show_shell=True, **context):

    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    user = current_user() or {}
    email = user.get("email", "")
    user_short = email.split("@")[0] if "@" in email else (email or "Pengguna")

    body = render_template_string(
        template,
        csrf_token=session["csrf_token"],
        **context
    )

    return render_template_string(
        BASE,
        body=Markup(body),
        messages=get_flashed_messages(),
        active=active,
        show_shell=show_shell,
        user_email=email,
        user_short=user_short
    )


# ==================================================
# CSRF PROTECTION
# ==================================================

@app.before_request
def protect_posts():

    if request.method == "POST":
       if request.path == "/tasks/auto-execute":
            return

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


PR_ERROR_MESSAGES = {
    "api_token_invalid": "Token PR.SOCIAL tidak valid atau dinonaktifkan.",
    "service_unavailable": "API PR.SOCIAL sedang dalam pemeliharaan.",
    "flood": "Permintaan terlalu cepat atau sedang masa tunggu.",
    "empty": "Belum ada tugas tersedia untuk akun dan layanan ini.",
    "service_id_invalid": "ID layanan tidak valid atau sudah tidak aktif.",
    "account_identity_invalid": "Format username Instagram tidak valid.",
    "account_not_linked": "Akun belum terhubung ke API key PR.SOCIAL. Sinkronkan dulu di menu Akun Instagram.",
    "account_check_pending": "Akun masih dalam antrean pengecekan kualitas PR.SOCIAL.",
    "account_check_failed": "Akun gagal lolos pengecekan kualitas PR.SOCIAL.",
    "order_not_taken": "Tugas sudah kedaluwarsa (lewat 10 menit) atau sudah dilaporkan.",
    "completion_not_registered": "Tugas sudah ditutup/selesai sebelum laporan diterima.",
    "platform_invalid": "Platform tidak dikenal atau tidak aktif.",
    "platform_not_allowed": "API key kamu belum dibuka untuk platform ini.",
    "account_limit": "Akun Instagram mencapai batas jeda/jam/harian.",
    "account_paused": "Akun Instagram sedang diistirahatkan sementara oleh PR.SOCIAL.",
    "service_not_for_software": "Layanan ini tidak mendukung verifikasi otomatis (misalnya komentar/share).",
    "account_not_confirmed": "Akun Instagram belum terkonfirmasi. Kerjakan 1 tugas Like pertama terlebih dahulu.",
    "confirm_unavailable": "Saat ini tidak ada post konfirmasi yang tersedia. Coba ambil tugas Like biasa.",
    "server_error": "Server PR.SOCIAL mengalami gangguan sementara. Coba lagi sebentar."
}


def format_pr_error(data):
    code = str(data.get("error", "unknown_error"))
    base = PR_ERROR_MESSAGES.get(code, f"PR.SOCIAL error: {code}")
    retry = data.get("retry_after")
    if retry:
        return f"{base} (tunggu {retry} detik)"
    return base


def pr_api_request(method, path, token, params=None, json_body=None, timeout=30):
    if not token:
        raise ValueError("Token PR.SOCIAL belum diisi.")
    q = dict(params or {})
    q["api_token"] = token
    resp = requests.request(
        method,
        f"{API_BASE}{path}",
        params=q,
        json=json_body,
        timeout=timeout
    )
    if resp.status_code == 429:
        retry = resp.headers.get("Retry-After", "beberapa")
        raise ValueError(f"Terlalu banyak permintaan dari IP ini (HTTP 429). Tunggu {retry} detik.")
    resp.raise_for_status()
    try:
        data = resp.json()
    except ValueError:
        raise ValueError("Respons API PR.SOCIAL bukan JSON.")
    return data


def pr_add_instagram_account(token, username):
    return pr_api_request(
        "POST",
        "/accounts/add",
        token,
        json_body={
            "platform": "instagram",
            "usernames": [username]
        }
    )


def pr_get_instagram_confirm(token, usernames=None, request_post=False):
    params = {}
    if usernames:
        params["usernames"] = ",".join(usernames)
    if request_post:
        params["post"] = "1"
    return pr_api_request("GET", "/accounts/confirm", token, params=params)


# ==================================================
# LOGIN PAGE
# ==================================================
def execute_instagram_session(sessionid, target_url, service_name=""):
    """Mengeksekusi Follow atau Like nyata ke Instagram memakai sessionid"""
    if not sessionid:
        return "NO_SESSION", "Cookie sessionid belum diisi untuk akun ini."

    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; itel S23) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://instagram.com"
    })
    s.cookies.set("sessionid", sessionid, domain=".instagram.com")

    try:
        resp = s.get(target_url, timeout=8)
        if resp.status_code == 404 or "Page Not Found" in resp.text or "Sorry, this page" in resp.text:
            return "BROKEN", "Link target tidak ditemukan (404)."

        m_csrf = re.search(r'"csrf_token":"([^"]+)"', resp.text)
        csrf = s.cookies.get("csrftoken") or (m_csrf.group(1) if m_csrf else "")
        if not csrf:
            return "ERROR", "SessionID mati / gagal mengambil CSRF token."

        s.headers.update({"X-CSRFToken": csrf})
        is_like = ("/p/" in target_url) or ("/reel/" in target_url) or ("like" in service_name.lower())

        if is_like:
            m_mid = re.search(r'"media_id":"(\d+)"', resp.text) or re.search(r'instagram://media\?id=(\d+)', resp.text)
            if not m_mid:
                return "BROKEN", "Media ID postingan tidak ditemukan."
            act = s.post(f"www://instagram.com{m_mid.group(1)}/like/", timeout=8)
        else:
            m_uid = re.search(r'"profilePage_(\d+)"', resp.text) or re.search(r'"id":"(\d+)"', resp.text)
            if not m_uid:
                return "BROKEN", "User ID profil tidak ditemukan."
            act = s.post(f"www://instagram.com{m_uid.group(1)}/follow/", timeout=8)

        if act.status_code == 200 and '"status":"ok"' in act.text:
            return "OK", "Aksi Instagram berhasil dieksekusi."
        return "ERROR", f"Instagram menolak aksi (HTTP {act.status_code})."
    except Exception as err:
        return "ERROR", f"Gangguan koneksi IG: {str(err)}"LOGIN_PAGE = """
<h1 class="text-base font-bold text-white">Masuk ke Akun Kamu</h1>
<p class="text-xs text-slate-400 mt-1 mb-5">Kelola akun Instagram, pantau layanan, dan cek reward USD.</p>

<form method="POST" class="space-y-3.5">
  <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
  <div>
    <label for="login-email" class="block text-xs font-medium text-slate-300 mb-1">Email</label>
    <input id="login-email" name="email" type="email" required placeholder="nama@email.com"
      class="w-full px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
  </div>
  <div>
    <label for="login-password" class="block text-xs font-medium text-slate-300 mb-1">Password</label>
    <input id="login-password" name="password" type="password" required placeholder="••••••••"
      class="w-full px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
  </div>
  <button type="submit" class="w-full py-2.5 rounded-xl text-sm font-bold btn-primary text-white mt-1">
    Masuk Sekarang
  </button>
</form>

<p class="text-xs text-center text-slate-400 mt-5">
  Belum punya akun?
  <a href="{{ url_for('register') }}" class="text-violet-400 hover:text-violet-300 font-semibold">Daftar di sini</a>
</p>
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

    return page(LOGIN_PAGE, show_shell=False)


# ==================================================
# REGISTER PAGE
# ==================================================

REGISTER_PAGE = """
<h1 class="text-base font-bold text-white">Buat Akun Baru</h1>
<p class="text-xs text-slate-400 mt-1 mb-5">Daftar untuk mulai mengelola layanan PR.SOCIAL kamu.</p>

<form method="POST" class="space-y-3.5">
  <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
  <div>
    <label for="reg-email" class="block text-xs font-medium text-slate-300 mb-1">Email</label>
    <input id="reg-email" name="email" type="email" required placeholder="nama@email.com"
      class="w-full px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
  </div>
  <div>
    <label for="reg-password" class="block text-xs font-medium text-slate-300 mb-1">Password</label>
    <input id="reg-password" name="password" type="password" minlength="6" required placeholder="Minimal 6 karakter"
      class="w-full px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
  </div>
  <button type="submit" class="w-full py-2.5 rounded-xl text-sm font-bold btn-primary text-white mt-1">
    Daftar Sekarang
  </button>
</form>

<p class="text-xs text-center text-slate-400 mt-5">
  Sudah punya akun?
  <a href="{{ url_for('login') }}" class="text-violet-400 hover:text-violet-300 font-semibold">Login di sini</a>
</p>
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

    return page(REGISTER_PAGE, show_shell=False)


# ==================================================
# DASHBOARD
# ==================================================

DASHBOARD_PAGE = """
<!-- Greeting -->
<div class="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
  <div>
    <h1 class="text-xl sm:text-2xl font-extrabold tracking-tight text-white">
      Selamat Datang, {{ short_name }}! 👋
    </h1>
    <p class="text-xs sm:text-sm text-slate-400 mt-1">
      Kelola akun, pantau layanan, dan cek reward nyata dari PR.SOCIAL.
    </p>
  </div>
  {% if connected %}
  <div class="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/25 px-3 py-1 rounded-full self-start sm:self-auto">
    <span class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
    <span>Token API Tersimpan</span>
  </div>
  {% else %}
  <a href="{{ url_for('connect') }}" class="inline-flex items-center gap-1.5 text-[11px] font-medium text-amber-300 bg-amber-500/10 border border-amber-500/25 px-3 py-1 rounded-full self-start sm:self-auto hover:bg-amber-500/20">
    <span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>
    <span>Hubungkan Token API →</span>
  </a>
  {% endif %}
</div>

<!-- 4 Gradient KPI Cards (2x2 on mobile, 4 cols on desktop) -->
<div class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
  <a href="{{ url_for('instagram') }}" class="kpi-blue rounded-2xl p-3.5 sm:p-4 text-left flex items-center gap-3 hover:brightness-105 transition-all">
    <div class="w-10 h-10 sm:w-12 sm:h-12 rounded-xl bg-white/15 backdrop-blur flex items-center justify-center shrink-0">
      <div class="w-7 h-7 sm:w-8 sm:h-8 rounded-lg ig-badge flex items-center justify-center text-white shadow">
        <i data-lucide="instagram" class="w-4 h-4"></i>
      </div>
    </div>
    <div class="min-w-0">
      <div class="text-[11px] sm:text-xs font-medium text-blue-100 truncate">Akun Instagram</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white leading-tight">{{ accounts|length }}</div>
      <div class="text-[10px] sm:text-[11px] text-blue-100/80">Maks 10 akun</div>
    </div>
  </a>

  <a href="{{ url_for('connect') }}" class="kpi-green rounded-2xl p-3.5 sm:p-4 text-left flex items-center gap-3 hover:brightness-105 transition-all">
    <div class="w-10 h-10 sm:w-12 sm:h-12 rounded-full bg-white/20 flex items-center justify-center shrink-0 text-white">
      <i data-lucide="check" class="w-5 h-5 sm:w-6 sm:h-6 stroke-[3]"></i>
    </div>
    <div class="min-width-0">
      <div class="text-[11px] sm:text-xs font-medium text-emerald-50 truncate">Koneksi API</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white leading-tight">{{ 'Aktif' if connected else 'Belum' }}</div>
      <div class="text-[10px] sm:text-[11px] text-emerald-50/90">{{ 'Terenkripsi' if connected else 'Perlu token' }}</div>
    </div>
  </a>

  <a href="{{ url_for('services') }}" class="kpi-purple rounded-2xl p-3.5 sm:p-4 text-left flex items-center gap-3 hover:brightness-105 transition-all">
    <div class="w-10 h-10 sm:w-12 sm:h-12 rounded-full bg-white/20 flex items-center justify-center shrink-0 text-white">
      <i data-lucide="clock" class="w-5 h-5 sm:w-6 sm:h-6"></i>
    </div>
    <div class="min-w-0">
      <div class="text-[11px] sm:text-xs font-medium text-violet-100 truncate">Tugas Pending</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white leading-tight">—</div>
      <div class="text-[10px] sm:text-[11px] text-violet-100/80">Belum tercatat</div>
    </div>
  </a>

  <a href="{{ url_for('services') }}" class="kpi-gold rounded-2xl p-3.5 sm:p-4 text-left flex items-center gap-3 hover:brightness-105 transition-all">
    <div class="w-10 h-10 sm:w-12 sm:h-12 rounded-full bg-white/20 flex items-center justify-center shrink-0 text-white">
      <i data-lucide="star" class="w-5 h-5 sm:w-6 sm:h-6 fill-white"></i>
    </div>
    <div class="min-w-0">
      <div class="text-[11px] sm:text-xs font-medium text-amber-50 truncate">Total Reward</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white leading-tight truncate">—</div>
      <div class="text-[10px] sm:text-[11px] text-amber-50/90 truncate">Data asli API</div>
    </div>
  </a>
</div>

<!-- HERO CARD: Eksekusi & Koneksi PR.SOCIAL -->
<div class="card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-6 space-y-4">
  <div class="flex items-start justify-between gap-3">
    <div>
      <h2 class="text-base sm:text-lg font-extrabold text-white flex items-center gap-2">
        <span>⚡</span>
        <span>Koneksi & Layanan PR.SOCIAL</span>
      </h2>
      <p class="text-xs text-slate-400 mt-1">Lihat katalog layanan Like, Follow, atau lainnya beserta reward USD langsung dari API PR.SOCIAL.</p>
    </div>
    {% if connected %}
    <span class="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 shrink-0">
      <span>Terhubung</span>
      <i data-lucide="check-circle-2" class="w-3.5 h-3.5"></i>
    </span>
    {% else %}
    <span class="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-semibold bg-amber-500/15 border border-amber-500/30 text-amber-300 shrink-0">
      <span>Perlu Token</span>
    </span>
    {% endif %}
  </div>

  <div class="rounded-2xl bg-midnight-950/75 border border-violet-500/20 p-4">
    {% if connected %}
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div class="space-y-1">
        <div class="text-sm font-bold text-emerald-400 flex items-center gap-2">
          <span class="w-2 h-2 rounded-full bg-emerald-400"></span>
          Token berhasil tersimpan &amp; terenkripsi
        </div>
        <p class="text-xs text-slate-400">Dashboard siap mengambil daftar layanan dan reward USD terbaru dari API PR.SOCIAL.</p>
      </div>
      <div class="flex flex-wrap gap-2 shrink-0">
        <a href="{{ url_for('tasks') }}" class="btn-primary px-4 py-2.5 rounded-xl text-xs sm:text-sm font-bold text-white inline-flex items-center gap-2">
          <i data-lucide="play" class="w-4 h-4 fill-white"></i>
          <span>Ambil Tugas Sekarang</span>
        </a>
        <a href="{{ url_for('services') }}" class="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold border border-white/15 text-slate-200 hover:bg-white/5 inline-flex items-center gap-2">
          <i data-lucide="layers" class="w-4 h-4"></i>
          <span>Layanan</span>
        </a>
        <a href="{{ url_for('connect') }}" class="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold border border-white/15 text-slate-200 hover:bg-white/5 inline-flex items-center gap-2">
          <i data-lucide="plug-zap" class="w-4 h-4"></i>
          <span>Ganti Token</span>
        </a>
      </div>
    </div>
    {% else %}
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div class="space-y-1">
        <div class="text-sm font-bold text-amber-300">Belum ada token PR.SOCIAL yang tersimpan</div>
        <p class="text-xs text-slate-400">Masukkan token API kamu agar dashboard bisa memeriksa dan menampilkan layanan PR.SOCIAL.</p>
      </div>
      <a href="{{ url_for('connect') }}" class="btn-primary px-5 py-2.5 rounded-xl text-xs sm:text-sm font-bold text-white inline-flex items-center justify-center gap-2 shrink-0">
        <i data-lucide="plug-zap" class="w-4 h-4"></i>
        <span>Hubungkan Token Sekarang</span>
      </a>
    </div>
    {% endif %}
  </div>
</div>

<!-- Middle Two-Column Row -->
<div class="grid grid-cols-1 lg:grid-cols-12 gap-4 sm:gap-5">
  <!-- Akun Instagram Anda (7 cols) -->
  <div class="lg:col-span-7 card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-5 flex flex-col">
    <div class="flex items-center justify-between mb-3.5">
      <h3 class="text-sm sm:text-base font-bold text-white">Akun Instagram Anda</h3>
      <a href="{{ url_for('instagram') }}" class="text-xs font-semibold text-violet-400 hover:text-violet-300 flex items-center gap-1">
        <span>Lihat Semua</span>
        <i data-lucide="arrow-right" class="w-3.5 h-3.5"></i>
      </a>
    </div>

    {% if accounts %}
    <div class="space-y-2.5 flex-1">
      {% for account in accounts[:4] %}
      <a href="{{ account.profile_url }}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl bg-white/[0.03] border border-white/5 hover:border-violet-500/30 transition-colors">
        <div class="flex items-center gap-3 min-w-0">
          <div class="w-8 h-8 rounded-lg ig-badge flex items-center justify-center text-white shrink-0">
            <i data-lucide="instagram" class="w-4 h-4"></i>
          </div>
          <span class="text-xs sm:text-sm font-semibold text-white truncate">@{{ account.instagram_username }}</span>
        </div>
        <span class="px-3 py-1 rounded-full text-[11px] font-bold shrink-0 bg-emerald-500/20 text-emerald-400">Aktif</span>
      </a>
      {% endfor %}
    </div>
    {% else %}
    <div class="flex-1 flex flex-col items-center justify-center text-center py-6 px-4 rounded-2xl border border-dashed border-violet-500/25 bg-midnight-950/40">
      <p class="text-xs text-slate-400 mb-3">Belum ada akun Instagram yang ditambahkan.</p>
      <a href="{{ url_for('instagram') }}" class="btn-primary px-4 py-2 rounded-xl text-xs font-bold text-white inline-flex items-center gap-1.5">
        <i data-lucide="plus" class="w-3.5 h-3.5"></i>
        <span>Tambah Akun</span>
      </a>
    </div>
    {% endif %}
  </div>

  <!-- Reward Hari Ini (5 cols) -->
  <div class="lg:col-span-5 card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-5 relative overflow-hidden flex items-center justify-between gap-2">
    <div class="relative z-10 min-w-0">
      <div class="flex items-center gap-2 text-xs sm:text-sm font-bold text-white mb-2">
        <span class="w-7 h-7 rounded-lg bg-emerald-500/15 text-emerald-400 flex items-center justify-center shrink-0">
          <i data-lucide="trending-up" class="w-4 h-4"></i>
        </span>
        <span>Reward Hari Ini</span>
      </div>
      <div class="text-3xl sm:text-4xl font-extrabold text-white tracking-tight">—</div>
      <div class="text-xs text-slate-400 mt-1">Belum ada reward USD tercatat</div>
      <div class="inline-flex items-center gap-1 mt-3.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-violet-500/15 text-violet-300 border border-violet-500/25">
        Menunggu data API
      </div>
    </div>
    <img src="{{ url_for('asset_reward') }}" alt="Ilustrasi Reward" class="w-28 h-28 sm:w-36 sm:h-36 object-contain shrink-0 money-art -mr-2" />
  </div>
</div>

<!-- Status Aktivitas -->
<div class="card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-5">
  <div class="flex items-center justify-between mb-3.5">
    <h3 class="text-sm sm:text-base font-bold text-white flex items-center gap-2">
      <i data-lucide="history" class="w-4 h-4 text-violet-400"></i>
      <span>Status Aktivitas</span>
    </h3>
    <span class="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-violet-500/15 text-violet-300 border border-violet-500/25">
      Menunggu Data
    </span>
  </div>
  <div class="flex flex-col items-center justify-center text-center py-9 px-4 rounded-2xl border border-dashed border-violet-500/25 bg-midnight-950/40">
    <div class="w-12 h-12 rounded-2xl bg-violet-500/15 text-violet-300 flex items-center justify-center mb-3">
      <i data-lucide="activity" class="w-6 h-6"></i>
    </div>
    <p class="text-xs sm:text-sm font-semibold text-slate-200 max-w-md">
      Riwayat aktivitas belum tersedia karena belum ada data hasil yang tercatat.
    </p>
    <p class="text-[11px] sm:text-xs text-slate-400 mt-1.5 max-w-md">
      Dashboard tidak membuat angka keberhasilan atau reward palsu.
    </p>
  </div>
</div>
"""


@app.route("/dashboard")
def dashboard():

    if not current_user():
        return redirect(url_for("login"))

    try:
        connected = get_pr_token() is not None
    except requests.RequestException:
        app.logger.exception("Dashboard connection check failed.")
        connected = False
    except RuntimeError:
        connected = False

    try:
        accounts = get_instagram_accounts()
    except (requests.RequestException, ValueError, RuntimeError):
        app.logger.exception("Dashboard Instagram lookup failed.")
        accounts = []

    email = current_user().get("email", "")
    short_name = email.split("@")[0] if "@" in email else (email or "Pengguna")

    return page(
        DASHBOARD_PAGE,
        active="dashboard",
        email=email,
        short_name=short_name,
        connected=connected,
        accounts=accounts
    )


# ==================================================
# CONNECT TOKEN PAGE
# ==================================================

CONNECT_PAGE = """
<div>
  <h1 class="text-xl sm:text-2xl font-extrabold text-white">Hubungkan PR.SOCIAL</h1>
  <p class="text-xs sm:text-sm text-slate-400 mt-1">Token disimpan di Supabase dalam bentuk terenkripsi (Fernet).</p>
</div>

<div class="card-panel rounded-2xl sm:rounded-3xl p-5 sm:p-6 max-w-xl">
  <form method="POST" class="space-y-4">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
    <div>
      <label for="api_token" class="block text-xs font-medium text-slate-300 mb-1.5">API Token PR.SOCIAL</label>
      <input id="api_token" name="api_token" type="password" placeholder="Masukkan API Token PR.SOCIAL" required
        class="w-full px-3.5 py-3 rounded-xl text-sm font-mono bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
    </div>
    <div class="flex flex-wrap gap-2.5 pt-1">
      <button type="submit" class="btn-primary px-5 py-2.5 rounded-xl text-xs sm:text-sm font-bold text-white inline-flex items-center justify-center gap-2 flex-1 sm:flex-none">
        <i data-lucide="shield-check" class="w-4 h-4"></i>
        <span>Simpan dan Periksa</span>
      </button>
      <a href="{{ url_for('dashboard') }}" class="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold border border-white/15 text-slate-300 hover:bg-white/5 inline-flex items-center justify-center">
        Kembali ke Dashboard
      </a>
    </div>
  </form>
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

        try:

            encrypted = encrypt_token(token)

        except Exception:

            app.logger.exception(
                "Token encryption failed."
            )

            flash("Gagal mengenkripsi token.")

            return redirect(url_for("connect"))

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

    return page(CONNECT_PAGE, active="connect")


# ==================================================
# SERVICES PAGE
# ==================================================

SERVICES_PAGE = """
<div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
  <div>
    <h1 class="text-xl sm:text-2xl font-extrabold text-white">Layanan PR.SOCIAL</h1>
    <p class="text-xs sm:text-sm text-slate-400 mt-1">Reward ditampilkan dalam USD sesuai data asli API.</p>
  </div>
  <a href="{{ url_for('dashboard') }}" class="px-4 py-2 rounded-xl text-xs font-semibold border border-white/15 text-slate-300 hover:bg-white/5 self-start sm:self-auto">
    ← Kembali ke Dashboard
  </a>
</div>

<div class="card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-5">
  {% if services %}
    <!-- Desktop Table -->
    <div class="hidden md:block overflow-x-auto">
      <table class="w-full text-left text-xs">
        <thead>
          <tr class="border-b border-white/10 text-slate-400">
            <th class="pb-3 font-medium">ID</th>
            <th class="pb-3 font-medium">Layanan</th>
            <th class="pb-3 font-medium">Platform</th>
            <th class="pb-3 font-medium">Reward USD</th>
            <th class="pb-3 font-medium text-right">Tersedia</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-white/5">
          {% for item in services %}
          <tr class="hover:bg-white/[0.02] transition-colors">
            <td class="py-3 pr-3 font-mono text-slate-400">{{ item.get('service_id', '-') }}</td>
            <td class="py-3 pr-3 font-semibold text-white">{{ item.get('name', '-') }}</td>
            <td class="py-3 pr-3"><span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-violet-500/20 text-violet-300">{{ item.get('platform', '-') }}</span></td>
            <td class="py-3 pr-3 font-bold text-emerald-400">
              {% if item.get('reward') is not none %}
                ${{ item.get('reward') }}
              {% elif item.get('rate_per_1000') is not none %}
                ${{ item.get('rate_per_1000') }} / 1000
              {% else %}
                -
              {% endif %}
            </td>
            <td class="py-3 text-right text-slate-300">{{ item.get('available', '-') }}</td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <!-- Mobile Stacked Cards -->
    <div class="md:hidden space-y-2.5">
      {% for item in services %}
      <div class="p-3.5 rounded-xl bg-white/[0.03] border border-white/10 space-y-2">
        <div class="flex items-center justify-between gap-2">
          <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-violet-500/20 text-violet-300">{{ item.get('platform', '-') }}</span>
          <span class="text-[10px] font-mono text-slate-400">#{{ item.get('service_id', '-') }}</span>
        </div>
        <div class="text-sm font-bold text-white">{{ item.get('name', '-') }}</div>
        <div class="flex items-center justify-between text-xs pt-1 border-t border-white/5">
          <span class="font-extrabold text-emerald-400">
            {% if item.get('reward') is not none %}
              ${{ item.get('reward') }} USD
            {% elif item.get('rate_per_1000') is not none %}
              ${{ item.get('rate_per_1000') }} / 1000
            {% else %}
              -
            {% endif %}
          </span>
          <span class="text-slate-400">Tersedia: {{ item.get('available', '-') }}</span>
        </div>
      </div>
      {% endfor %}
    </div>
  {% else %}
    <div class="text-center py-8">
      <p class="text-xs text-slate-400">Belum ada layanan yang dikembalikan API.</p>
    </div>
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

            flash(
                "Hubungkan token PR.SOCIAL terlebih dahulu."
            )

            return redirect(url_for("connect"))

        service_list = get_services(token)

        return page(
            SERVICES_PAGE,
            active="services",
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
        <div class="card-panel rounded-3xl max-w-sm mx-auto p-6 text-center mt-8">
          <div class="w-12 h-12 rounded-2xl bg-rose-500/15 text-rose-400 flex items-center justify-center mx-auto mb-3">
            <i data-lucide="log-out" class="w-6 h-6"></i>
          </div>
          <h2 class="text-base font-bold text-white">Keluar dari akun?</h2>
          <p class="text-xs text-slate-400 mt-1 mb-5">Kamu akan kembali ke halaman login PR.SOCIAL Manager.</p>
          <form method="POST" class="space-y-2.5">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
            <button type="submit" class="w-full py-2.5 rounded-xl text-sm font-bold bg-rose-600 hover:bg-rose-500 text-white transition-colors">
              Ya, keluar
            </button>
          </form>
          <a href="{{ url_for('dashboard') }}" class="mt-2.5 w-full py-2.5 rounded-xl text-sm font-semibold border border-white/15 text-slate-300 hover:bg-white/5 inline-block">
            Batal
          </a>
        </div>
        """, active="")

    session.clear()

    return redirect(url_for("login"))


# ==================================================
# INSTAGRAM ACCOUNT MANAGEMENT
# ==================================================

INSTAGRAM_PAGE = """
<div>
  <h1 class="text-xl sm:text-2xl font-extrabold text-white">Akun Instagram</h1>
  <p class="text-xs sm:text-sm text-slate-400 mt-1">Kelola maksimal 10 akun Instagram per pengguna.</p>
</div>

<a href="{{ url_for('instagram_oauth_start') }}"
   class="ig-login-btn flex items-center justify-between gap-3 w-full px-5 py-4 rounded-2xl text-white text-sm font-bold">
  <span class="inline-flex items-center gap-3">
    <i data-lucide="instagram" class="w-5 h-5"></i>
    <span>Login dengan Instagram (OAuth Resmi)</span>
  </span>
  <span>→</span>
</a>
<p class="text-[11px] text-slate-400 -mt-3">
  {% if ig_oauth_ready %}
  Terhubung lewat Meta/Instagram OAuth resmi (akun Bisnis/Kreator). Password tidak pernah diminta oleh website ini.
  {% else %}
  OAuth belum aktif: tambahkan <code class="text-violet-300">INSTAGRAM_APP_ID</code>, <code class="text-violet-300">INSTAGRAM_APP_SECRET</code>, dan <code class="text-violet-300">INSTAGRAM_REDIRECT_URI</code> di Vercel.
  {% endif %}
</p>

<div class="card-panel rounded-2xl sm:rounded-3xl p-5">
  <h3 class="text-sm font-bold text-white mb-3">+ Tambah Username Instagram</h3>
  <form method="POST" action="{{ url_for('instagram_add') }}" class="flex flex-col sm:flex-row gap-2.5">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
    <input type="text" name="instagram_username" placeholder="Contoh: username_anda" maxlength="30" required
      class="flex-1 px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
      <input type="password" name="sessionid" placeholder="Cookie sessionid Instagram (untuk otomatis)"
      class="flex-1 px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
    <button type="submit" class="btn-primary px-5 py-2.5 rounded-xl text-xs sm:text-sm font-bold text-white shrink-0">
      + Tambahkan Akun
    </button>
  </form>
  <p class="text-[11px] text-slate-400 mt-2.5">
    Maksimal 10 akun Instagram per pengguna. Jangan masukkan password Instagram atau kode 2FA.
  </p>
</div>

<div class="card-panel rounded-2xl sm:rounded-3xl p-5 space-y-3">
  <div class="flex flex-wrap items-center justify-between gap-2">
    <div class="flex items-center gap-2">
      <h3 class="text-sm font-bold text-white">Daftar Akun Terhubung</h3>
      <span class="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-violet-500/20 text-violet-300">{{ accounts|length }} / 10</span>
    </div>
    {% if accounts %}
    <form method="POST" action="{{ url_for('instagram_sync') }}" class="m-0">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
      <button type="submit" class="px-3 py-1.5 rounded-xl text-[11px] font-semibold border border-violet-500/35 bg-violet-600/15 text-violet-200 hover:bg-violet-600/25 inline-flex items-center gap-1.5">
        <i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i>
        <span>Sinkron ke PR.SOCIAL</span>
      </button>
    </form>
    {% endif %}
  </div>

  {% if accounts %}
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {% for account in accounts %}
      <div class="p-4 rounded-2xl bg-white/[0.03] border border-white/10 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-3 min-w-0">
            <div class="w-10 h-10 rounded-xl ig-badge flex items-center justify-center text-white shrink-0">
              <i data-lucide="instagram" class="w-5 h-5"></i>
            </div>
            <div class="min-w-0">
              <div class="text-sm font-bold text-white truncate">@{{ account.instagram_username }}</div>
              <div class="text-[11px] text-slate-400">Tercatat di PR.SOCIAL Manager</div>
            </div>
          </div>
          {% set cstate = confirm_map.get(account.instagram_username|lower, {}).get('state', '') %}
          {% if cstate == 'confirmed' %}
            <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/20 text-emerald-400 shrink-0">Terkonfirmasi</span>
          {% elif cstate == 'checking' %}
            <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-sky-500/20 text-sky-300 shrink-0">Dicek</span>
          {% elif cstate == 'waiting' %}
            <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-300 shrink-0">Menunggu Like</span>
          {% elif cstate == 'failed' %}
            <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-500/20 text-rose-300 shrink-0">Ulangi Like</span>
          {% else %}
            <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-slate-500/20 text-slate-300 shrink-0">Belum Konfirmasi</span>
          {% endif %}
        </div>

        <div class="flex items-center gap-2 pt-2 border-t border-white/5">
          <a href="{{ account.profile_url }}" target="_blank" rel="noopener noreferrer" class="flex-1 text-center py-2 rounded-xl text-xs font-semibold border border-white/15 text-slate-200 hover:bg-white/5">
            Buka Profil ↗
          </a>
          <form method="POST" action="{{ url_for('instagram_delete', account_id=account.id) }}" onsubmit="return confirm('Hapus akun Instagram ini?')" class="shrink-0">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
            <button type="submit" class="px-3.5 py-2 rounded-xl text-xs font-bold bg-rose-600/20 hover:bg-rose-600/35 text-rose-300 border border-rose-500/30 transition-colors">
              Hapus
            </button>
          </form>
        </div>
      </div>
      {% endfor %}
    </div>
  {% else %}
    <div class="text-center py-8 rounded-2xl border border-dashed border-violet-500/25 bg-midnight-950/40">
      <p class="text-xs text-slate-400">Belum ada akun Instagram yang ditambahkan.</p>
    </div>
  {% endif %}
</div>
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

        ig_oauth_ready = bool(
            INSTAGRAM_APP_ID and INSTAGRAM_APP_SECRET
        )
        confirm_map = {}
        try:
            pr_token = get_pr_token()
            if pr_token and accounts:
                names = [a["instagram_username"] for a in accounts if a.get("instagram_username")]
                cdata = pr_get_instagram_confirm(pr_token, usernames=names)
                if isinstance(cdata, dict) and not cdata.get("error"):
                    items = cdata.get("accounts") or cdata.get("confirm") or []
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict) and it.get("username"):
                                confirm_map[it["username"].lower()] = it
        except (requests.RequestException, ValueError, RuntimeError):
            pass

        return page(
            INSTAGRAM_PAGE,
            active="instagram",
            accounts=accounts,
            ig_oauth_ready=ig_oauth_ready,
            confirm_map=confirm_map
        )

    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else 0
        detail = ""
        if error.response is not None:
            try:
                body = error.response.json()
                detail = body.get("message") or body.get("error") or body.get("details") or ""
            except ValueError:
                detail = error.response.text[:140]
        app.logger.error("Instagram lookup HTTP %s: %s", status, detail)
        flash(f"Gagal membaca daftar akun Instagram (HTTP {status}{': ' + str(detail)[:120] if detail else ''}).")

    except requests.RequestException as error:

        app.logger.exception(
            "Instagram account page database error."
        )

        flash(
            f"Gagal menghubungi Supabase untuk daftar akun Instagram ({type(error).__name__})."
        )

    except ValueError as error:
        flash(str(error))

    return redirect(url_for("dashboard"))


@app.route("/instagram/add", methods=["POST"])
def instagram()add :

    if not current_user():
        return redirect(url_for("login"))

    username = request.form.get(
        "instagram_username", ""
    ).strip().lstrip("@")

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

        duplicate = any(
            item.get("instagram_username", "").lower()
            == username.lower()
            for item in accounts
        )

        if duplicate:
            flash("Akun Instagram tersebut sudah ditambahkan.")
            return redirect(url_for("instagram"))

        if len(accounts) >= 10:
            flash("Maksimal 10 akun Instagram per pengguna.")
            return redirect(url_for("instagram"))

        profile_url = (
            "https://www.instagram.com/" + username + "/"
        )

        raw_sid = request.form.get("sessionid", "").strip()
        enc_sid = encrypt_token(raw_sid) if raw_sid else None

        saved = db_request(
            "POST",
            "instagram_accounts",
            json={
                "user_id": user_id,
                "instagram_username": username,
                "profile_url": profile_url,
                "sessionid_encrypted": enc_sid
            }
        )

        if not saved.ok:
            app.logger.error(
                "Instagram account save failed: HTTP %s | %s",
                saved.status_code,
                saved.text[:500]
            )
            saved.raise_for_status()

        sync_note = ""
        try:
            pr_token = get_pr_token()
            if pr_token:
                res = pr_add_instagram_account(pr_token, username)
                if res.get("error"):
                    sync_note = f" (Sinkron PR.SOCIAL: {format_pr_error(res)})"
                elif res.get("taken"):
                    sync_note = " (Catatan: username sudah terpakai di API key lain di PR.SOCIAL)"
                elif res.get("on_site"):
                    sync_note = " (Catatan: username sudah tertaut ke profil situs PR.SOCIAL)"
                else:
                    sync_note = " & tersinkron ke PR.SOCIAL!"
        except (requests.RequestException, ValueError, RuntimeError):
            sync_note = " (Belum tersinkron ke PR.SOCIAL)"

        flash("Username Instagram berhasil ditambahkan" + sync_note)

    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else 0
        detail = ""
        if error.response is not None:
            try:
                body = error.response.json()
                detail = body.get("message") or body.get("error") or ""
            except ValueError:
                detail = error.response.text[:120]
        app.logger.error("Instagram save HTTP %s: %s", status, detail)
        flash(f"Gagal menyimpan akun ke Supabase (HTTP {status}{': ' + str(detail)[:120] if detail else ''}).")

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
# INSTAGRAM SYNC TO PR.SOCIAL (/accounts/add)
# ==================================================

@app.route("/instagram/sync", methods=["POST"])
def instagram_sync():
    if not current_user():
        return redirect(url_for("login"))

    try:
        token = get_pr_token()
        if not token:
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))

        accounts = get_instagram_accounts()
        names = [a["instagram_username"] for a in accounts if a.get("instagram_username")]
        if not names:
            flash("Belum ada username Instagram untuk disinkronkan.")
            return redirect(url_for("instagram"))

        res = pr_api_request(
            "POST",
            "/accounts/add",
            token,
            json_body={"platform": "instagram", "usernames": names}
        )
        if res.get("error"):
            flash(format_pr_error(res))
        else:
            added = res.get("added", 0)
            already = res.get("already_yours", 0)
            taken = len(res.get("taken") or [])
            on_site = len(res.get("on_site") or [])
            parts = [f"Ditambahkan: {added}", f"Sudah ada: {already}"]
            if taken:
                parts.append(f"Dipakai operator lain: {taken}")
            if on_site:
                parts.append(f"Tertaut di situs: {on_site}")
            flash("Sinkron PR.SOCIAL selesai — " + ", ".join(parts) + ".")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("instagram"))


# ==================================================
# TASKS WORKFLOW (MULTI-ACCOUNT SUPPORT)
# ==================================================

TASKS_PAGE = """
<div class="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
  <div>
    <h1 class="text-xl sm:text-2xl font-extrabold text-white">⚡ Tugas PR.SOCIAL</h1>
    <p class="text-xs sm:text-sm text-slate-400 mt-1">
      Mendukung <strong>banyak akun sekaligus</strong> (1 tugas aktif per akun IG, batas 10 menit tiap tugas).
    </p>
  </div>
  <a href="{{ url_for('services') }}" class="text-xs font-semibold text-violet-400 hover:text-violet-300 self-start sm:self-auto">
    Lihat Semua Layanan →
  </a>
</div>

{% if active_orders %}
<!-- Active Assignments List (1 card per Instagram account) -->
<div class="space-y-3">
  <div class="flex items-center justify-between">
    <h2 class="text-sm font-bold text-white flex items-center gap-2">
      <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
      <span>Tugas Aktif ({{ active_orders|length }} Akun)</span>
    </h2>
  </div>

  {% for order in active_orders %}
  <div class="card-panel rounded-2xl sm:rounded-3xl p-4 sm:p-5 border border-violet-500/40 space-y-3.5">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-2 min-w-0">
        <span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-400 shrink-0">@{{ order.account }}</span>
        <span class="text-xs font-mono text-slate-400 truncate">Order #{{ order.id }}</span>
      </div>
      <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-amber-500/15 border border-amber-500/30 text-amber-300 shrink-0">
        <i data-lucide="clock" class="w-3.5 h-3.5"></i>
        <span class="ttl-timer" data-expires="{{ order.expires_at }}">10:00</span>
      </div>
    </div>

    <div class="grid grid-cols-2 gap-3 p-3 rounded-xl bg-midnight-950/75 border border-white/10 text-xs">
      <div class="min-w-0">
        <div class="text-slate-400 text-[10px]">Layanan</div>
        <div class="font-bold text-white truncate mt-0.5">{{ order.service_name }}</div>
      </div>
      <div>
        <div class="text-slate-400 text-[10px]">Reward USD</div>
        <div class="font-extrabold text-emerald-400 mt-0.5">
          {% if order.reward is not none %}${{ order.reward }}{% else %}-{% endif %}
        </div>
      </div>
    </div>

    {% if order.url %}
    <div class="p-2.5 rounded-xl bg-midnight-950/70 border border-white/10 space-y-1">
      <div class="text-[10px] font-medium uppercase tracking-wider text-slate-400">Tautan Target Asli</div>
      <div class="text-[11px] font-mono text-violet-200 break-all">{{ order.url }}</div>
    </div>
    <a href="{{ order.url }}" target="_blank" rel="noopener noreferrer"
       class="ig-login-btn flex items-center justify-between gap-3 w-full px-4 py-3 rounded-2xl text-white text-sm font-bold">
      <span class="inline-flex items-center gap-2.5 truncate">
        <i data-lucide="instagram" class="w-5 h-5 shrink-0"></i>
        <span class="truncate">Buka di Instagram (@{{ order.account }})</span>
      </span>
      <span>↗</span>
    </a>
    {% endif %}

    <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
      <form method="POST" action="{{ url_for('task_check') }}" class="m-0">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
        <input type="hidden" name="account_identity" value="{{ order.account }}" />
        <button type="submit" class="btn-primary w-full py-2.5 rounded-xl text-xs font-bold text-white flex items-center justify-center gap-1.5">
          <i data-lucide="check-circle-2" class="w-4 h-4"></i>
          <span>Selesai (/check)</span>
        </button>
      </form>
      <form method="POST" action="{{ url_for('task_ignore') }}" class="m-0">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
        <input type="hidden" name="account_identity" value="{{ order.account }}" />
        <button type="submit" class="w-full py-2.5 rounded-xl text-xs font-semibold border border-white/15 text-slate-200 hover:bg-white/5 flex items-center justify-center gap-1.5">
          <i data-lucide="skip-forward" class="w-4 h-4"></i>
          <span>Lewati (/ignore)</span>
        </button>
      </form>
      <form method="POST" action="{{ url_for('task_cancel') }}" class="m-0">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
        <input type="hidden" name="account_identity" value="{{ order.account }}" />
        <button type="submit" class="w-full py-2.5 rounded-xl text-xs font-semibold bg-rose-600/20 hover:bg-rose-600/35 text-rose-300 border border-rose-500/30 flex items-center justify-center gap-1.5">
          <i data-lucide="link-2-off" class="w-4 h-4"></i>
          <span>Link Rusak (/cancel)</span>
        </button>
      </form>
    </div>
  </div>
  {% endfor %}
</div>
<script>
  (function() {
    function tickAll() {
      const now = Math.floor(Date.now() / 1000);
      document.querySelectorAll('.ttl-timer').forEach((el) => {
        const expires = parseInt(el.dataset.expires || '0', 10);
        const left = Math.max(0, expires - now);
        const m = String(Math.floor(left / 60)).padStart(2, '0');
        const s = String(left % 60).padStart(2, '0');
        el.textContent = left > 0 ? (m + ':' + s) : 'Kedaluwarsa';
      });
    }
    tickAll();
    setInterval(tickAll, 1000);
  })();
</script>
{% endif %}
<!-- Panel Otomatisasi Web -->
<div class="card-panel rounded-2xl sm:rounded-3xl p-5 border border-emerald-500/30 space-y-3">
  <div class="flex items-center justify-between gap-2">
    <h2 class="text-base font-bold text-white flex items-center gap-2">
      <span>🤖</span>
      <span>Eksekusi Otomatis di Web</span>
    </h2>
    <span id="autoBadge" class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-700 text-slate-300">Berhenti</span>
  </div>
  <p class="text-xs text-slate-400">
    Menjalankan <code class="text-violet-300">/getOrder</code> → aksi Instagram (<code class="text-violet-300">sessionid</code>) → <code class="text-violet-300">/check</code> (atau <code class="text-violet-300">/cancel</code> jika link rusak) tiap 15 detik selama tab terbuka.
  </p>
  <button id="btnToggleAuto" type="button" onclick="toggleWebAuto()"
    class="w-full py-3 px-5 rounded-xl text-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors">
    ▶ Mulai Eksekusi Otomatis
  </button>
  <div id="autoStatusMsg" class="text-xs text-cyan-300 bg-midnight-950/75 border border-white/10 rounded-xl px-3 py-2">
    Status: Siap dijalankan.
  </div>
</div>

<script>
  let webAutoTimer = null;
  let webAutoBusy = false;

  function toggleWebAuto() {
    const btn = document.getElementById('btnToggleAuto');
    const badge = document.getElementById('autoBadge');
    const msg = document.getElementById('autoStatusMsg');

    if (webAutoTimer) {
      clearInterval(webAutoTimer);
      webAutoTimer = null;
      btn.textContent = '▶ Mulai Eksekusi Otomatis';
      btn.className = 'w-full py-3 px-5 rounded-xl text-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors';
      badge.textContent = 'Berhenti';
      badge.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-700 text-slate-300';
      msg.textContent = 'Status: Dihentikan.';
    } else {
      btn.textContent = '⏹ Hentikan Otomatisasi';
      btn.className = 'w-full py-3 px-5 rounded-xl text-sm font-bold bg-rose-600 hover:bg-rose-500 text-white transition-colors';
      badge.textContent = 'Aktif';
      badge.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300';
      runWebAutoStep();
      webAutoTimer = setInterval(runWebAutoStep, 15000);
    }
  }

  async function runWebAutoStep() {
    if (webAutoBusy) return;
    webAutoBusy = true;
    const msg = document.getElementById('autoStatusMsg');
    const serviceId = document.getElementById('task-service')?.value || '';
    const accountId = document.getElementById('task-account')?.value || '__ALL__';
    msg.textContent = 'Status: Memproses 1 siklus tugas...';

    try {
      const res = await fetch('/tasks/auto-execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ service_id: serviceId, account_identity: accountId })
      });
      const data = await res.json();
      msg.textContent = 'Status: ' + (data.message || 'Selesai memeriksa.');
      if (data.reload) {
        setTimeout(() => location.reload(), 1200);
      }
    } catch (e) {
      msg.textContent = 'Status: Gangguan jaringan, mencoba lagi...';
    } finally {
      webAutoBusy = false;
    }
  }
</script>
<!-- Take New Order Form (Single or All Accounts) -->
<div class="card-panel rounded-2xl sm:rounded-3xl p-5 sm:p-6 space-y-4">
  <h2 class="text-base font-bold text-white flex items-center gap-2">
    <i data-lucide="download" class="w-4 h-4 text-violet-400"></i>
    <span>Ambil Tugas Baru</span>
  </h2>

  {% if not accounts %}
  <div class="p-4 rounded-2xl border border-dashed border-violet-500/30 bg-midnight-950/50 text-center">
    <p class="text-xs text-slate-300 mb-3">Tambahkan minimal 1 akun Instagram terlebih dahulu sebelum mengambil tugas.</p>
    <a href="{{ url_for('instagram') }}" class="btn-primary px-4 py-2 rounded-xl text-xs font-bold text-white inline-flex items-center gap-1.5">
      <i data-lucide="plus" class="w-3.5 h-3.5"></i>
      <span>Tambah Akun Instagram</span>
    </a>
  </div>
  {% elif not ig_services %}
  <div class="p-4 rounded-2xl border border-dashed border-amber-500/30 bg-midnight-950/50 text-center">
    <p class="text-xs text-amber-200">Belum ada layanan Instagram yang tersedia dari API PR.SOCIAL saat ini.</p>
  </div>
  {% else %}
  <form method="POST" action="{{ url_for('task_take') }}" class="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
    <div>
      <label for="task-account" class="block text-xs font-medium text-slate-300 mb-1.5">Pilih Akun Instagram</label>
      <select id="task-account" name="account_identity" required
        class="w-full px-3.5 py-3 rounded-xl text-sm font-semibold bg-midnight-950 border border-violet-500/25 text-white focus:outline-none focus:ring-2 focus:ring-violet-500">
        <option value="__ALL__">🚀 Semua Akun Bebas ({{ accounts|length }} akun)</option>
        {% for account in accounts %}
        {% set is_busy = account.instagram_username|lower in busy_accounts %}
        <option value="{{ account.instagram_username }}">
          @{{ account.instagram_username }}{% if is_busy %} (Sedang ada tugas){% endif %}
        </option>
        {% endfor %}
      </select>
    </div>

    <div>
      <label for="task-service" class="block text-xs font-medium text-slate-300 mb-1.5">Layanan</label>
      <select id="task-service" name="service_id" required
        class="w-full px-3.5 py-3 rounded-xl text-sm font-semibold bg-midnight-950 border border-violet-500/25 text-white focus:outline-none focus:ring-2 focus:ring-violet-500">
        {% for srv in ig_services %}
        <option value="{{ srv.get('service_id') }}">
          {{ srv.get('name', 'Layanan') }} — ${{ srv.get('reward', '-') }} (Stok: {{ srv.get('available', 0) }})
        </option>
        {% endfor %}
      </select>
    </div>

    <button type="submit" class="btn-primary w-full py-3 px-5 rounded-xl text-sm font-bold text-white flex items-center justify-center gap-2">
      <i data-lucide="play" class="w-4 h-4 fill-white"></i>
      <span>Ambil Tugas</span>
    </button>
  </form>
  {% endif %}
</div>

<!-- Real Session Log -->
<div class="card-panel rounded-2xl sm:rounded-3xl p-5">
  <div class="flex items-center justify-between mb-3">
    <h3 class="text-sm font-bold text-white flex items-center gap-2">
      <i data-lucide="history" class="w-4 h-4 text-violet-400"></i>
      <span>Log Sesi Ini (Respons Asli API)</span>
    </h3>
    <span class="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-violet-500/15 text-violet-300">{{ task_log|length }} catatan</span>
  </div>
  {% if task_log %}
    <div class="space-y-2">
      {% for item in task_log %}
      <div class="p-3 rounded-xl bg-white/[0.03] border border-white/10 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div class="min-w-0">
          <div class="font-bold text-white">Order #{{ item.order_id }} · @{{ item.account }}</div>
          <div class="text-slate-400 text-[11px]">{{ item.message }}</div>
        </div>
        <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-violet-500/20 text-violet-300">{{ item.status }}</span>
      </div>
      {% endfor %}
    </div>
  {% else %}
    <p class="text-xs text-slate-400 text-center py-4">Belum ada tugas yang dilaporkan pada sesi ini.</p>
  {% endif %}
</div>
"""


def get_active_orders_map():
    orders = session.get("active_orders")
    if not isinstance(orders, dict):
        orders = {}
    # Prune expired assignments (600s TTL)
    now = int(time.time())
    cleaned = {
        k: v for k, v in orders.items()
        if isinstance(v, dict) and now < int(v.get("expires_at", 0))
    }
    if len(cleaned) != len(orders):
        session["active_orders"] = cleaned
    return cleaned


def set_active_order(account, order_dict):
    orders = get_active_orders_map()
    orders[account.lower()] = order_dict
    session["active_orders"] = orders


def pop_active_order(account):
    orders = get_active_orders_map()
    removed = orders.pop((account or "").lower(), None)
    session["active_orders"] = orders
    return removed


def append_task_log(order_id, account, status, message):
    logs = session.get("task_log", [])
    logs.insert(0, {
        "order_id": order_id,
        "account": account,
        "status": status,
        "message": message
    })
    session["task_log"] = logs[:20]


@app.route("/tasks")
def tasks():
    if not current_user():
        return redirect(url_for("login"))

    try:
        token = get_pr_token()
        if not token:
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))
    except (requests.RequestException, RuntimeError):
        flash("Gagal memeriksa token PR.SOCIAL.")
        return redirect(url_for("dashboard"))

    try:
        accounts = get_instagram_accounts()
    except (requests.RequestException, ValueError, RuntimeError):
        accounts = []

    ig_services = []
    try:
        all_services = get_services(token)
        ig_services = [
            s for s in all_services
            if isinstance(s, dict) and str(s.get("platform", "")).lower() == "instagram"
        ]
        if not ig_services:
            ig_services = [s for s in all_services if isinstance(s, dict)]
    except (requests.RequestException, ValueError):
        flash("Gagal memuat daftar layanan dari PR.SOCIAL.")

    orders_map = get_active_orders_map()
    active_orders = list(orders_map.values())

    return page(
        TASKS_PAGE,
        active="tasks",
        accounts=accounts,
        ig_services=ig_services,
        active_orders=active_orders,
        busy_accounts=set(orders_map.keys()),
        task_log=session.get("task_log", [])
    )


@app.route("/tasks/take", methods=["POST"])
def task_take():
    if not current_user():
        return redirect(url_for("login"))

    target_account = request.form.get("account_identity", "").strip().lstrip("@")
    service_id = request.form.get("service_id", "").strip()

    if not target_account or not service_id.isdigit():
        flash("Pilih akun Instagram dan layanan yang valid.")
        return redirect(url_for("tasks"))

    try:
        token = get_pr_token()
        if not token:
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))

        if target_account == "__ALL__":
            accounts = get_instagram_accounts()
            orders_map = get_active_orders_map()
            free_names = [
                a["instagram_username"]
                for a in accounts
                if a.get("instagram_username") and a["instagram_username"].lower() not in orders_map
            ]
            if not free_names:
                flash("Semua akun Instagram kamu saat ini sudah memegang tugas aktif.")
                return redirect(url_for("tasks"))

            got = 0
            errors = []
            for uname in free_names:
                data = pr_api_request(
                    "GET",
                    "/getOrder",
                    token,
                    params={
                        "service_id": service_id,
                        "account_identity": uname
                    }
                )
                if data.get("error"):
                    errors.append(f"@{uname}: {format_pr_error(data)}")
                    continue
                task = data.get("response") or data.get("order") or data
                order_id = task.get("id") or task.get("order_id")
                if not order_id:
                    continue
                set_active_order(uname, {
                    "id": order_id,
                    "service_id": service_id,
                    "service_name": task.get("service_name") or f"Service #{service_id}",
                    "account": uname,
                    "url": task.get("url") or task.get("link") or "",
                    "reward": task.get("reward"),
                    "expires_at": int(time.time()) + 600
                })
                got += 1

            msg = f"Berhasil mengambil {got} tugas untuk akun bebas."
            if errors:
                msg += " Catatan: " + " | ".join(errors[:2])
            flash(msg)
            return redirect(url_for("tasks"))

        # Single account take (keeps other accounts' active tasks intact!)
        data = pr_api_request(
            "GET",
            "/getOrder",
            token,
            params={
                "service_id": service_id,
                "account_identity": target_account
            }
        )
        if data.get("error"):
            flash(f"@{target_account}: {format_pr_error(data)}")
            return redirect(url_for("tasks"))

        task = data.get("response") or data.get("order") or data
        order_id = task.get("id") or task.get("order_id")
        if not order_id:
            flash("Tidak ada order yang dikembalikan PR.SOCIAL.")
            return redirect(url_for("tasks"))

        set_active_order(target_account, {
            "id": order_id,
            "service_id": service_id,
            "service_name": task.get("service_name") or f"Service #{service_id}",
            "account": target_account,
            "url": task.get("url") or task.get("link") or "",
            "reward": task.get("reward"),
            "expires_at": int(time.time()) + 600
        })
        flash(f"Tugas #{order_id} untuk @{target_account} berhasil diambil!")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("tasks"))


@app.route("/tasks/check", methods=["POST"])
def task_check():
    if not current_user():
        return redirect(url_for("login"))

    account = request.form.get("account_identity", "").strip().lstrip("@")
    active_order = get_active_orders_map().get(account.lower())
    if not active_order:
        flash("Tidak ada tugas aktif untuk akun tersebut.")
        return redirect(url_for("tasks"))

    try:
        token = get_pr_token()
        data = pr_api_request(
            "GET",
            "/check",
            token,
            params={
                "order_id": active_order["id"],
                "account_identity": active_order["account"]
            }
        )
        if data.get("error"):
            msg = format_pr_error(data)
            append_task_log(active_order["id"], active_order["account"], "error", msg)
            flash(msg)
        else:
            status = data.get("status") or "reported"
            reward = data.get("reward")
            msg = f"Status: {status}" + (f" · Reward: ${reward}" if reward is not None else "")
            append_task_log(active_order["id"], active_order["account"], status, msg)
            pop_active_order(active_order["account"])
            flash(f"Laporan tugas #{active_order['id']} (@{active_order['account']}) terkirim ({msg}).")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("tasks"))


@app.route("/tasks/ignore", methods=["POST"])
def task_ignore():
    if not current_user():
        return redirect(url_for("login"))

    account = request.form.get("account_identity", "").strip().lstrip("@")
    active_order = get_active_orders_map().get(account.lower())
    if not active_order:
        flash("Tidak ada tugas aktif untuk akun tersebut.")
        return redirect(url_for("tasks"))

    try:
        token = get_pr_token()
        data = pr_api_request(
            "GET",
            "/ignore",
            token,
            params={
                "order_id": active_order["id"],
                "account_identity": active_order["account"]
            }
        )
        if data.get("error"):
            flash(format_pr_error(data))
        else:
            append_task_log(active_order["id"], active_order["account"], "dilewati", "Tugas dilepas agar akun bebas.")
            pop_active_order(active_order["account"])
            flash(f"Tugas #{active_order['id']} (@{active_order['account']}) dilewati.")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("tasks"))


@app.route("/tasks/cancel", methods=["POST"])
def task_cancel():
    if not current_user():
        return redirect(url_for("login"))

    account = request.form.get("account_identity", "").strip().lstrip("@")
    active_order = get_active_orders_map().get(account.lower())
    if not active_order:
        flash("Tidak ada tugas aktif untuk akun tersebut.")
        return redirect(url_for("tasks"))

    try:
        token = get_pr_token()
        data = pr_api_request(
            "GET",
            "/cancel",
            token,
            params={
                "order_id": active_order["id"],
                "account_identity": active_order["account"]
            }
        )
        if data.get("error"):
            flash(format_pr_error(data))
        else:
            append_task_log(active_order["id"], active_order["account"], "link rusak", "Dilaporkan via /cancel.")
            pop_active_order(active_order["account"])
            flash(f"Tugas #{active_order['id']} (@{active_order['account']}) dilaporkan sebagai link rusak (/cancel).")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("tasks"))
@app.route("/tasks/auto-execute", methods=["POST"])
def task_auto_execute():
    if not current_user():
        return jsonify({"message": "Sesi login berakhir."}), 401

    body = request.get_json(silent=True) or {}
    service_id = str(body.get("service_id", "")).strip()
    target_account = str(body.get("account_identity", "__ALL__")).strip().lstrip("@")

    try:
        token = get_pr_token()
        if not token:
            return jsonify({"message": "Token PR.SOCIAL belum dihubungkan."})

        resp = db_request(
            "GET",
            "instagram_accounts",
            params={
                "select": "id,instagram_username,sessionid_encrypted",
                "user_id": f"eq.{current_user()['id']}",
                "limit": "10"
            }
        )
        accounts = resp.json() if resp.ok else []
        if target_account != "__ALL__":
            accounts = [a for a in accounts if a.get("instagram_username", "").lower() == target_account.lower()]

        for acc in accounts:
            uname = acc.get("instagram_username")
            enc_sid = acc.get("sessionid_encrypted")
            if not enc_sid:
                continue

            try:
                sid = decrypt_token(enc_sid)
            except Exception:
                continue

            order_data = pr_api_request(
                "GET",
                "/getOrder",
                token,
                params={"service_id": service_id, "account_identity": uname}
            )
            if order_data.get("error"):
                continue

            task = order_data.get("response") or order_data.get("order") or order_data
            order_id = task.get("id") or task.get("order_id")
            target_url = task.get("url") or task.get("link") or ""
            srv_name = task.get("service_name") or ""

            if not order_id or not target_url:
                continue

            ig_status, ig_msg = execute_instagram_session(sid, target_url, srv_name)

            if ig_status == "OK":
                chk = pr_api_request("GET", "/check", token, params={"order_id": order_id, "account_identity": uname})
                if chk.get("error"):
                    err_m = format_pr_error(chk)
                    append_task_log(order_id, uname, "gagal check", err_m)
                    return jsonify({"message": f"Order #{order_id} (@{uname}): {err_m}", "reload": True})
                reward = chk.get("reward")
                ok_m = f"Terverifikasi (/check)" + (f" · +${reward}" if reward is not None else "")
                append_task_log(order_id, uname, "selesai", ok_m)
                return jsonify({"message": f"Order #{order_id} (@{uname}) {ok_m}", "reload": True})

            elif ig_status == "BROKEN":
                pr_api_request("GET", "/cancel", token, params={"order_id": order_id, "account_identity": uname})
                append_task_log(order_id, uname, "link rusak", "Dilaporkan via /cancel.")
                return jsonify({"message": f"Order #{order_id} (@{uname}): link rusak (/cancel).", "reload": True})

            else:
                pr_api_request("GET", "/ignore", token, params={"order_id": order_id, "account_identity": uname})
                append_task_log(order_id, uname, "error ig", ig_msg)
                return jsonify({"message": f"Order #{order_id} (@{uname}): {ig_msg}", "reload": True})

        return jsonify({"message": "Menunggu antrean tugas baru atau pastikan sessionid sudah diisi."})
    except Exception as e:
        return jsonify({"message": f"Error: {str(e)}"}

# ==================================================
# INSTAGRAM OAUTH (API WITH INSTAGRAM LOGIN)
# ==================================================

def ig_redirect_uri():
    if INSTAGRAM_REDIRECT_URI:
        return INSTAGRAM_REDIRECT_URI
    return url_for("instagram_oauth_callback", _external=True, _scheme="https")


def save_instagram_username(user_id, raw_username):
    username = (raw_username or "").strip().lstrip("@")
    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_."
    )
    if (
        not username
        or len(username) > 30
        or any(c not in allowed for c in username)
        or username.startswith(".")
        or username.endswith(".")
        or ".." in username
    ):
        return False, "Username Instagram dari OAuth tidak valid."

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
    if any(
        item.get("instagram_username", "").lower() == username.lower()
        for item in accounts
    ):
        return True, f"Akun @{username} sudah terhubung sebelumnya."

    if len(accounts) >= 10:
        return False, "Maksimal 10 akun Instagram per pengguna."

    saved = db_request(
        "POST",
        "instagram_accounts",
        json={
            "user_id": user_id,
            "instagram_username": username,
            "profile_url": f"https://www.instagram.com/{username}/"
        }
    )
    if not saved.ok:
        saved.raise_for_status()

    return True, f"Akun @{username} berhasil dihubungkan via Instagram OAuth!"


@app.route("/auth/instagram")
def instagram_oauth_start():
    if not current_user():
        return redirect(url_for("login"))

    if not INSTAGRAM_APP_ID or not INSTAGRAM_APP_SECRET:
        flash(
            "Instagram OAuth belum dikonfigurasi. "
            "Tambahkan INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET, dan "
            "INSTAGRAM_REDIRECT_URI di Environment Variables Vercel."
        )
        return redirect(url_for("instagram"))

    state = secrets.token_urlsafe(24)
    session["ig_oauth_state"] = state

    params = {
        "client_id": INSTAGRAM_APP_ID,
        "redirect_uri": ig_redirect_uri(),
        "response_type": "code",
        "scope": "instagram_business_basic",
        "state": state
    }
    return redirect(f"{IG_OAUTH_AUTHORIZE}?{urlencode(params)}")


@app.route("/auth/instagram/callback")
def instagram_oauth_callback():
    if not current_user():
        return redirect(url_for("login"))

    error = request.args.get("error")
    if error:
        desc = request.args.get("error_description") or error
        flash(f"Login Instagram dibatalkan atau gagal: {desc}")
        return redirect(url_for("instagram"))

    returned_state = request.args.get("state", "")
    expected_state = session.pop("ig_oauth_state", "")
    if not expected_state or not hmac.compare_digest(returned_state, expected_state):
        flash("Validasi keamanan OAuth (state) gagal. Silakan coba lagi.")
        return redirect(url_for("instagram"))

    code = request.args.get("code", "").strip()
    if code.endswith("#_"):
        code = code[:-2]
    if not code:
        flash("Kode otorisasi Instagram tidak ditemukan.")
        return redirect(url_for("instagram"))

    try:
        # 1. Tukar authorization code menjadi short-lived access token
        tok_resp = requests.post(
            IG_OAUTH_TOKEN,
            data={
                "client_id": INSTAGRAM_APP_ID,
                "client_secret": INSTAGRAM_APP_SECRET,
                "grant_type": "authorization_code",
                "redirect_uri": ig_redirect_uri(),
                "code": code
            },
            timeout=25
        )
        if not tok_resp.ok:
            app.logger.error(
                "IG token exchange failed: HTTP %s | %s",
                tok_resp.status_code,
                tok_resp.text[:500]
            )
            flash("Gagal menukar kode otorisasi Instagram.")
            return redirect(url_for("instagram"))

        tok_data = tok_resp.json()
        access_token = tok_data.get("access_token")
        if not access_token:
            flash("Token akses Instagram tidak tersedia.")
            return redirect(url_for("instagram"))

        # 2. (Opsional) Tukar ke long-lived token (60 hari)
        try:
            ll_resp = requests.get(
                f"{IG_GRAPH_BASE}/access_token",
                params={
                    "grant_type": "ig_exchange_token",
                    "client_secret": INSTAGRAM_APP_SECRET,
                    "access_token": access_token
                },
                timeout=20
            )
            if ll_resp.ok:
                access_token = ll_resp.json().get("access_token", access_token)
        except requests.RequestException:
            pass

        # 3. Ambil username profil asli dari Instagram Graph API
        me_resp = requests.get(
            f"{IG_GRAPH_BASE}/me",
            params={
                "fields": "id,username",
                "access_token": access_token
            },
            timeout=20
        )
        if not me_resp.ok:
            app.logger.error(
                "IG /me failed: HTTP %s | %s",
                me_resp.status_code,
                me_resp.text[:500]
            )
            flash("Gagal mengambil profil Instagram.")
            return redirect(url_for("instagram"))

        username = me_resp.json().get("username", "")
        ok, msg = save_instagram_username(current_user()["id"], username)
        flash(msg)

    except requests.RequestException:
        app.logger.exception("Instagram OAuth request error.")
        flash("Terjadi gangguan koneksi ke server Instagram/Supabase.")

    return redirect(url_for("instagram"))


# ==================================================
# APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
