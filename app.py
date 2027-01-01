import base64
import copy
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import (
    Flask,
    Response,
    flash,
    get_flashed_messages,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)
from markupsafe import Markup

# ==================================================
# FLASK APPLICATION & CONFIGURATION
# ==================================================

app = Flask(__name__)

# Short-lived, process-local cache for read-only PR.SOCIAL page data.
# Action routes deliberately bypass this cache so account checks remain fresh.
_PR_READ_CACHE = {}
_PR_READ_CACHE_LOCK = threading.Lock()
_PR_READ_CACHE_MAX = 256


def _pr_read_cache(token, namespace, parts=(), ttl=15, loader=None):
    token_key = hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()
    key = (namespace, token_key, tuple(parts))
    now = time.monotonic()
    with _PR_READ_CACHE_LOCK:
        entry = _PR_READ_CACHE.get(key)
        if entry and entry[0] > now:
            return copy.deepcopy(entry[1])
        expired = [cache_key for cache_key, value in _PR_READ_CACHE.items() if value[0] <= now]
        for cache_key in expired:
            _PR_READ_CACHE.pop(cache_key, None)
    value = loader()
    with _PR_READ_CACHE_LOCK:
        if len(_PR_READ_CACHE) >= _PR_READ_CACHE_MAX:
            _PR_READ_CACHE.pop(next(iter(_PR_READ_CACHE)))
        _PR_READ_CACHE[key] = (now + ttl, copy.deepcopy(value))
    return value

REQUIRED_ENV = [
    "FLASK_SECRET_KEY",
    "SUPABASE_URL",
    "TOKEN_ENCRYPTION_KEY",
]

missing = [key for key in REQUIRED_ENV if not os.getenv(key)]
if missing:
    raise RuntimeError(
        "Environment Variables belum tersedia: " + ", ".join(missing)
    )

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_ANON_KEY = (
    os.environ.get("SUPABASE_ANON_KEY")
    or os.environ.get("SUPABASE_PUBLISHABLE_KEY")
)
if not SUPABASE_ANON_KEY:
    raise RuntimeError(
        "SUPABASE_ANON_KEY atau SUPABASE_PUBLISHABLE_KEY belum tersedia."
    )

TOKEN_ENCRYPTION_KEY = os.environ["TOKEN_ENCRYPTION_KEY"]
app.secret_key = os.environ["FLASK_SECRET_KEY"]

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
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
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.route("/assets/reward.jpg")
def asset_reward():
    return Response(
        REWARD_JPG,
        mimetype="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


# ==================================================
# ENCRYPTION
# ==================================================

def encryption_box():
    return Fernet(TOKEN_ENCRYPTION_KEY.encode())


def encrypt_token(token):
    return encryption_box().encrypt(token.encode()).decode()


def decrypt_token(token):
    return encryption_box().decrypt(token.encode()).decode()


# ==================================================
# HTML LAYOUT (TAILWIND MIDNIGHT INDIGO + MOBILE FIRST)
# ==================================================

BASE = """<!DOCTYPE html>
<html lang="id" class="dark">
<head>
  <script async src="https://www.googletagmanager.com/gtm.js?id=AW-773791544"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
  </script>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PR.SOCIAL Manager</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lucide@latest"></script>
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

    /* PR.SOCIAL UI refresh — original CSS, no third-party runtime dependency */
    :root {
      --ui-glass: rgba(20, 25, 54, .68);
      --ui-border: rgba(167, 139, 250, .22);
      --ui-shadow: 0 18px 48px -24px rgba(0, 0, 0, .78);
    }
    .card-panel {
      background: linear-gradient(145deg, rgba(28, 34, 72, .78), rgba(13, 17, 39, .88));
      border-color: var(--ui-border);
      box-shadow: var(--ui-shadow), inset 0 1px 0 rgba(255,255,255,.045);
      backdrop-filter: blur(16px);
      -webkit-backdrop-filter: blur(16px);
      transition: border-color .22s ease, box-shadow .22s ease, transform .22s ease;
    }
    .card-panel:hover {
      border-color: rgba(167, 139, 250, .34);
      box-shadow: 0 22px 54px -26px rgba(76, 29, 149, .48), inset 0 1px 0 rgba(255,255,255,.06);
    }
    .sidebar-panel {
      background: linear-gradient(180deg, rgba(13, 16, 38, .96), rgba(8, 10, 27, .98));
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
    }
    .kpi-blue, .kpi-green, .kpi-purple, .kpi-gold {
      position: relative;
      isolation: isolate;
      overflow: hidden;
      border: 1px solid rgba(255,255,255,.12);
      transition: transform .2s ease, filter .2s ease, box-shadow .2s ease;
    }
    .kpi-blue::after, .kpi-green::after, .kpi-purple::after, .kpi-gold::after {
      content: "";
      position: absolute;
      inset: 0;
      z-index: -1;
      pointer-events: none;
      background: linear-gradient(120deg, rgba(255,255,255,.15), transparent 42%);
      opacity: .7;
    }
    .kpi-blue:hover, .kpi-green:hover, .kpi-purple:hover, .kpi-gold:hover {
      transform: translateY(-3px);
      filter: saturate(1.08) brightness(1.04);
    }
    .btn-primary, button[type="submit"], #btnToggleAuto {
      transition: transform .18s ease, filter .18s ease, box-shadow .18s ease;
    }
    .btn-primary:hover, button[type="submit"]:hover, #btnToggleAuto:hover {
      filter: brightness(1.09);
      box-shadow: 0 12px 28px -10px rgba(124, 58, 237, .65);
    }
    a, button, select, input { -webkit-tap-highlight-color: transparent; }
    input:focus-visible, select:focus-visible, button:focus-visible, a:focus-visible {
      outline: 2px solid rgba(167, 139, 250, .9);
      outline-offset: 3px;
    }
    .nav-active { box-shadow: 0 8px 22px -8px rgba(124, 58, 237, .72); }
    .fade-up { animation: uiEnter .34s cubic-bezier(.2,.75,.25,1) both; }
    @keyframes uiEnter {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        scroll-behavior: auto !important;
        animation-duration: .01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: .01ms !important;
      }
    }
    @media (max-width: 640px) {
      .card-panel { backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px); }
      .kpi-blue:hover, .kpi-green:hover, .kpi-purple:hover, .kpi-gold:hover { transform: none; }
    }


    /* PR.SOCIAL Premium Dark Glassmorphism — visual-only layer */
    :root {
      color-scheme: dark;
      --pr-bg: #111827;
      --pr-surface: #1E293B;
      --pr-blue: #4F8CFF;
      --pr-cyan: #70D6E8;
      --pr-white: #F1F5F9;
      --pr-muted: #A7B4C7;
      --pr-glass: rgba(30, 41, 59, .64);
      --pr-glass-strong: rgba(17, 24, 39, .82);
      --pr-glass-border: rgba(180, 205, 238, .16);
      --pr-glass-highlight: rgba(255, 255, 255, .11);
      --pr-glass-shadow: 0 18px 55px rgba(2, 8, 23, .34);
    }
    html, body, .app-bg {
      background-color: var(--pr-bg) !important;
      color: var(--pr-white) !important;
    }
    body {
      background-image:
        radial-gradient(ellipse 72% 48% at 82% -8%, rgba(79,140,255,.22), transparent 68%),
        radial-gradient(ellipse 55% 42% at 4% 28%, rgba(112,214,232,.10), transparent 72%),
        linear-gradient(145deg, #111827 0%, #101b2d 52%, #111827 100%) !important;
      background-attachment: fixed !important;
    }
    .app-bg {
      background: transparent !important;
      min-height: 100vh;
    }
    .card-panel, .promo-card {
      background: linear-gradient(145deg, rgba(255,255,255,.085), rgba(30,41,59,.58) 42%, rgba(15,23,42,.72)) !important;
      color: var(--pr-white) !important;
      border: 1px solid var(--pr-glass-border) !important;
      box-shadow: var(--pr-glass-shadow), inset 0 1px 0 var(--pr-glass-highlight) !important;
      -webkit-backdrop-filter: blur(22px) saturate(145%) !important;
      backdrop-filter: blur(22px) saturate(145%) !important;
    }
    .card-panel { transition: border-color .25s ease, box-shadow .25s ease, transform .25s ease !important; }
    .card-panel:hover {
      border-color: rgba(112,214,232,.34) !important;
      box-shadow: 0 22px 62px rgba(2,8,23,.42), inset 0 1px 0 rgba(255,255,255,.15) !important;
    }
    .sidebar-panel {
      background: linear-gradient(180deg, rgba(20,32,52,.94), rgba(12,20,35,.97)) !important;
      border-color: rgba(112,214,232,.18) !important;
      -webkit-backdrop-filter: blur(24px) saturate(150%) !important;
      backdrop-filter: blur(24px) saturate(150%) !important;
      box-shadow: 12px 0 42px rgba(2,8,23,.24), inset -1px 0 0 rgba(255,255,255,.05) !important;
    }
    header, footer {
      background-color: rgba(17,24,39,.76) !important;
      border-color: var(--pr-glass-border) !important;
      -webkit-backdrop-filter: blur(20px) saturate(150%) !important;
      backdrop-filter: blur(20px) saturate(150%) !important;
    }
    .kpi-blue, .kpi-green, .kpi-purple, .kpi-gold {
      border: 1px solid rgba(255,255,255,.16) !important;
      box-shadow: 0 12px 30px rgba(2,8,23,.22), inset 0 1px 0 rgba(255,255,255,.2) !important;
      -webkit-backdrop-filter: blur(14px) saturate(140%) !important;
      backdrop-filter: blur(14px) saturate(140%) !important;
    }
    .kpi-blue { background: linear-gradient(135deg, #4F8CFF, #3569C8) !important; color: #fff !important; }
    .kpi-green { background: linear-gradient(135deg, #70D6E8, #3BAFC7) !important; color: #102333 !important; }
    .kpi-purple { background: linear-gradient(135deg, #668FEA, #5269C9) !important; color: #fff !important; }
    .kpi-gold { background: linear-gradient(135deg, #E6EDF8, #BFCDE0) !important; color: #18263A !important; }
    .btn-primary, .nav-active, button[type="submit"], #btnToggleAuto {
      background: linear-gradient(135deg, #5B96FF, #3976E5) !important;
      background-image: linear-gradient(135deg, #5B96FF, #3976E5) !important;
      color: #fff !important;
      border: 1px solid rgba(190,220,255,.28) !important;
      box-shadow: 0 8px 24px rgba(48,112,224,.28), inset 0 1px 0 rgba(255,255,255,.25) !important;
    }
    .btn-primary:hover, button[type="submit"]:hover, #btnToggleAuto:hover {
      filter: brightness(1.1) !important;
      box-shadow: 0 12px 30px rgba(48,112,224,.38), inset 0 1px 0 rgba(255,255,255,.3) !important;
    }
    .ig-badge, .ig-login-btn {
      background: linear-gradient(135deg, #70D6E8, #399DB8) !important;
      color: #102333 !important;
      border: 1px solid rgba(255,255,255,.2) !important;
      box-shadow: 0 8px 22px rgba(57,157,184,.24), inset 0 1px 0 rgba(255,255,255,.28) !important;
    }
    input, select, textarea {
      background: rgba(15,23,42,.72) !important;
      color: var(--pr-white) !important;
      border-color: rgba(180,205,238,.2) !important;
      box-shadow: inset 0 1px 3px rgba(2,8,23,.18) !important;
    }
    input::placeholder, textarea::placeholder { color: #8796AB !important; }
    input:focus, select:focus, textarea:focus {
      border-color: rgba(112,214,232,.62) !important;
      box-shadow: 0 0 0 3px rgba(112,214,232,.12) !important;
    }
    .text-white { color: var(--pr-white) !important; }
    [class*="text-slate-"], [class*="text-gray-"], [class*="text-zinc-"] { color: var(--pr-muted) !important; }
    [class*="text-violet-"], [class*="text-indigo-"], [class*="text-blue-"] { color: #8DB5FF !important; }
    [class*="border-violet-"], [class*="border-indigo-"], [class*="border-blue-"] { border-color: rgba(79,140,255,.24) !important; }
    [class*="bg-midnight-"], [class*="bg-black"], [class*="bg-slate-"], [class*="bg-gray-"], [class*="bg-zinc-"] {
      background-color: rgba(17,24,39,.72) !important;
      background-image: none !important;
    }
    [class*="bg-violet-"], [class*="bg-indigo-"], [class*="bg-blue-"] {
      background-color: #3569C8 !important;
      background-image: none !important;
    }
    [class*="bg-emerald-"], [class*="bg-green-"], [class*="bg-lime-"] {
      background-color: rgba(52,160,130,.2) !important;
      background-image: none !important;
    }
    [class*="bg-rose-"], [class*="bg-red-"], [class*="bg-amber-"], [class*="bg-yellow-"] {
      background-color: rgba(220,90,100,.18) !important;
      background-image: none !important;
    }
    .card-panel [class*="text-slate-"], .card-panel [class*="text-gray-"], .card-panel [class*="text-zinc-"],
    .promo-card [class*="text-"] { color: var(--pr-white) !important; }
    .card-panel [class*="text-blue-"], .card-panel [class*="text-indigo-"], .card-panel [class*="text-violet-"] { color: #9ABEFF !important; }
    .promo-card { border-radius: 1rem; }
    ::-webkit-scrollbar-thumb { background: linear-gradient(180deg, #70D6E8, #4F8CFF) !important; border-radius: 999px; }
    input:focus-visible, select:focus-visible, button:focus-visible, a:focus-visible {
      outline: 2px solid rgba(112,214,232,.9) !important;
      outline-offset: 3px;
    }
    @media (max-width: 640px) {
      .card-panel, .promo-card {
        -webkit-backdrop-filter: blur(16px) saturate(135%) !important;
        backdrop-filter: blur(16px) saturate(135%) !important;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .card-panel, .btn-primary, button[type="submit"] { transition: none !important; }
    }

  </style>
</head>
<body class="app-bg min-h-screen text-slate-100">

{% if show_shell %}
  <div id="drawer-overlay" class="hidden fixed inset-0 z-50 bg-black/65 backdrop-blur-sm lg:hidden"></div>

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
          <i data-lucide="clipboard-list" class="w-4 h-4 shrink-0"></i><span>Tugas Manual</span>
        </a>
        <a href="{{ url_for('follow_automatic') }}" class="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-all {% if active == 'follow-auto' %}nav-active{% else %}text-slate-300 hover:bg-white/5 hover:text-white{% endif %}">
          <i data-lucide="users" class="w-4 h-4 shrink-0"></i><span>Follow Otomatis</span>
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
        <p class="text-[11px] text-violet-200/85 mt-1">Like &amp; Follow mudah, Reward nyata dalam USD 🚀</p>
      </div>
    </div>
  </aside>

  <div class="min-h-screen flex">
    <main class="flex-1 min-w-0 pb-mob">
      <header class="sticky top-0 z-30 bg-midnight-950/85 backdrop-blur border-b border-violet-500/15 px-4 py-3 flex items-center justify-between">
        <div class="flex items-center gap-3">
          <button id="drawer-open" type="button" class="lg:hidden p-2 rounded-xl bg-white/5 text-slate-200 hover:bg-white/10" aria-label="Buka menu">
            <i data-lucide="menu" class="w-5 h-5"></i>
          </button>
          <div>
            <div class="text-sm font-extrabold text-white">PR.SOCIAL Manager</div>
            <div class="text-[11px] text-slate-400">Dashboard Pemantauan Layanan</div>
          </div>
        </div>
        <div class="text-xs font-semibold text-violet-300">{{ user_short }}</div>
      </header>

      <div class="p-4 lg:p-6 space-y-4">
        {% for message in messages %}
          <div class="rounded-xl bg-violet-500/15 border border-violet-400/30 px-4 py-2.5 text-xs text-violet-100">{{ message }}</div>
        {% endfor %}
        {{ body }}
      </div>

      <footer class="px-4 py-4 text-center text-[11px] text-slate-400 border-t border-white/5">
        <span class="font-bold text-slate-200">PR</span> • PR.SOCIAL Manager v1.0.0 — Powered by PR.SOCIAL • Secure with Supabase
      </footer>

      <nav class="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-midnight-950/95 backdrop-blur border-t border-violet-500/15 grid grid-cols-5 text-[11px]">
        <a href="{{ url_for('dashboard') }}" class="py-2.5 flex flex-col items-center gap-0.5 {% if active == 'dashboard' %}text-violet-300 font-semibold{% else %}text-slate-400{% endif %}">
          <i data-lucide="home" class="w-4 h-4"></i><span>Dashboard</span>
        </a>
        <a href="{{ url_for('instagram') }}" class="py-2.5 flex flex-col items-center gap-0.5 {% if active == 'instagram' %}text-violet-300 font-semibold{% else %}text-slate-400{% endif %}">
          <i data-lucide="instagram" class="w-4 h-4"></i><span>Akun</span>
        </a>
        <a href="{{ url_for('tasks') }}" class="py-2.5 flex flex-col items-center gap-0.5 {% if active == 'tasks' %}text-violet-300 font-semibold{% else %}text-slate-400{% endif %}">
          <i data-lucide="clipboard-list" class="w-4 h-4"></i><span>Manual</span>
        </a>
        <a href="{{ url_for('follow_automatic') }}" class="py-2.5 flex flex-col items-center gap-0.5 {% if active == 'follow-auto' %}text-violet-300 font-semibold{% else %}text-slate-400{% endif %}">
          <i data-lucide="users" class="w-4 h-4"></i><span>Follow</span>
        </a>
        <a href="{{ url_for('connect') }}" class="py-2.5 flex flex-col items-center gap-0.5 {% if active == 'connect' %}text-violet-300 font-semibold{% else %}text-slate-400{% endif %}">
          <i data-lucide="plug-zap" class="w-4 h-4"></i><span>API</span>
        </a>
        <button id="dock-menu-btn" type="button" class="py-2.5 flex flex-col items-center gap-0.5 text-slate-400">
          <i data-lucide="menu" class="w-4 h-4"></i><span>Menu</span>
        </button>
      </nav>
    </main>
  </div>
{% else %}
  <main class="min-h-screen p-4 lg:p-6">
    <div class="text-sm font-extrabold text-white mb-3">PR.SOCIAL Manager Dashboard</div>
    {% for message in messages %}
      <div class="rounded-xl bg-violet-500/15 border border-violet-400/30 px-4 py-2.5 text-xs text-violet-100 mb-3">{{ message }}</div>
    {% endfor %}
    {{ body }}
  </main>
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

    body = render_template_string(template, csrf_token=session["csrf_token"], **context)
    return render_template_string(
        BASE,
        body=Markup(body),
        messages=get_flashed_messages(),
        active=active,
        show_shell=show_shell,
        user_email=email,
        user_short=user_short,
    )


# ==================================================
# CSRF PROTECTION
# ==================================================

@app.before_request
def protect_posts():
    if request.method == "POST":
        if request.path in ("/tasks/auto-execute", "/tasks/worker-toggle", "/tasks/worker-status"):
            return
        submitted = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not hmac.compare_digest(submitted, expected):
            return ("Permintaan tidak valid. Muat ulang halaman.", 400)


# ==================================================
# SUPABASE HEADERS, AUTH & DB
# ==================================================

def supabase_headers(user_token=None):
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": "Bearer " + (user_token or SUPABASE_ANON_KEY),
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def auth_request(endpoint, payload):
    return requests.post(
        f"{SUPABASE_URL}/auth/v1/{endpoint}",
        headers=supabase_headers(),
        json=payload,
        timeout=25,
    )


def refresh_session():
    refresh_token = session.get("refresh_token")
    if not refresh_token:
        return None

    response = auth_request("token?grant_type=refresh_token", {"refresh_token": refresh_token})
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


def db_request(method, table, user_token=None, **kwargs):
    token = user_token or session.get("access_token")
    if not token:
        raise RuntimeError("Sesi login tidak tersedia.")

    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=supabase_headers(token),
        timeout=25,
        **kwargs,
    )
    if response.status_code == 401 and session.get("refresh_token"):
        new_token = refresh_session()
        if new_token:
            response = requests.request(
                method,
                f"{SUPABASE_URL}/rest/v1/{table}",
                headers=supabase_headers(new_token),
                timeout=25,
                **kwargs,
            )
    return response


def current_user():
    return session.get("user")


# ==================================================
# PR.SOCIAL TOKEN & API HELPERS
# ==================================================

PR_ERROR_MESSAGES = {
    "api_token_invalid": "Token PR.SOCIAL tidak valid atau dinonaktifkan.",
    "service_unavailable": "API PR.SOCIAL sedang dalam pemeliharaan.",
    "flood": "Permintaan terlalu cepat atau sedang masa tunggu.",
    "empty": "Belum ada tugas tersedia untuk akun dan layanan ini.",
    "service_id_invalid": "ID layanan tidak valid atau sudah tidak aktif.",
    "account_identity_invalid": "Username Instagram tidak valid. Gunakan username saja (tanpa URL), 1–30 karakter: huruf, angka, titik, atau underscore.",
    "account_not_linked": "Akun belum terhubung ke API key PR.SOCIAL. Sinkronkan dulu di menu Akun Instagram.",
    "account_check_pending": "Akun masih dalam antrean pengecekan kualitas PR.SOCIAL. Jangan minta tugas sampai pemeriksaan selesai.",
    "account_check_failed": "Akun gagal lolos pemeriksaan kualitas PR.SOCIAL dan tidak boleh mengambil tugas.",
    "order_not_taken": "Assignment sudah tidak dimiliki akun ini (kedaluwarsa 10 menit, sudah dilaporkan/dilepas, atau diambil dengan key lain). Hapus tugas lokal dan jangan kirim ulang laporannya.",
    "completion_not_registered": "Tugas sudah ditutup/selesai sebelum laporan diterima. Sinkronkan status lalu ambil tugas baru.",
    "platform_invalid": "Platform tidak dikenal atau tidak aktif.",
    "platform_not_allowed": "API key belum diizinkan untuk platform ini. Hentikan percobaan sampai PR.SOCIAL membuka aksesnya.",
    "account_limit": "Akun Instagram mencapai batas pace/jam/harian. Masukkan akun ke cooldown sesuai retry_after.",
    "account_paused": "Akun Instagram sedang diistirahatkan PR.SOCIAL. Masukkan akun ke cooldown sesuai retry_after.",
    "service_not_for_software": "Layanan ini tidak mendukung pengerjaan oleh software.",
    "account_not_confirmed": "Akun belum terkonfirmasi. Untuk status none/failed, hanya ambil tugas Like pertama; jangan ambil Follow. Jika waiting/checking, tunggu retry_after atau selesaikan post konfirmasi.",
    "confirm_unavailable": "Tidak ada post konfirmasi yang tersedia. Coba lagi nanti atau ambil tugas Like pertama jika tersedia.",
    "reports_required": "Bot mengirim /report tanpa item laporan. Jangan panggil /report jika daftar reports kosong.",
    "invalid_item": "Salah satu item /report tidak memiliki order_id numerik atau account_identity valid. Validasi setiap item sebelum mengirim.",
    "server_error": "Server PR.SOCIAL mengalami gangguan sementara. Coba lagi dengan jeda 30–60 detik.",

}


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
            "limit": "1",
        },
    )
    if not response.ok:
        response.raise_for_status()
    rows = response.json()
    if not rows:
        return None
    try:
        return decrypt_token(rows[0]["api_token_encrypted"])
    except (InvalidToken, ValueError, KeyError):
        return None


def format_pr_error(data):
    code = str(data.get("error", "unknown_error")).strip().lower()
    base = PR_ERROR_MESSAGES.get(code, f"PR.SOCIAL error: {code}")
    retry = data.get("retry_after")
    if retry is not None:
        try:
            retry_seconds = max(0, int(retry))
        except (TypeError, ValueError):
            retry_seconds = 0
        if retry_seconds:
            return f"{base} (coba lagi setelah {retry_seconds} detik)"
    return base


def normalize_instagram_username(value):
    """Return a canonical Instagram username or None for an invalid identity."""
    username = str(value or "").strip()
    if username.startswith("@"):
        username = username[1:]
    username = username.lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._]{0,29}", username):
        return None
    return username


def instagram_confirmation_block_reason(item, action):
    """Apply PR.SOCIAL's documented confirmation state machine before taking work."""
    if not isinstance(item, dict):
        return "status konfirmasi tidak tersedia; akun ditahan demi keamanan"
    state = str(item.get("state", "")).strip().lower()
    action = str(action or "").strip().lower()
    try:
        retry_after = max(0, int(item.get("retry_after") or 0))
    except (TypeError, ValueError):
        retry_after = 0

    if state == "confirmed":
        return None
    if state == "none":
        return None if action == "like" else "belum terkonfirmasi; hanya tugas Like pertama yang diizinkan"
    if state == "failed":
        if action != "like":
            return "konfirmasi Like sebelumnya gagal; Follow belum diizinkan"
        wait = retry_after or 60
        return f"Like ujian sebelumnya belum terlihat; coba Like pertama lagi setelah {wait} detik"
    if state == "waiting":
        until = item.get("until")
        post_url = item.get("post_url")
        detail = f" Like post konfirmasi PR.SOCIAL: {post_url}." if post_url else ""
        if until:
            detail += f" Batas waktu: {until}."
        return "PR.SOCIAL sedang menunggu Like pada post konfirmasi; jangan ambil order lain." + detail
    if state == "checking":
        wait = retry_after or 60
        return f"Like pertama sedang diperiksa; coba lagi setelah {wait} detik"
    return "status konfirmasi tidak dikenal; akun ditahan dan tidak mengambil tugas"


def pr_api_request(method, path, token, params=None, json_body=None, timeout=30):
    if not token:
        raise ValueError("Token PR.SOCIAL belum diisi.")
    q = dict(params or {})
    q["api_token"] = token
    headers = {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        "Referer": "https://pr.social",
    }
    resp = requests.request(
        method,
        f"{API_BASE}{path}",
        params=q,
        json=json_body,
        headers=headers,
        timeout=timeout,
    )
    if resp.status_code == 429:
        retry = resp.headers.get("Retry-After", "beberapa")
        raise ValueError(f"Terlalu banyak permintaan dari IP ini (HTTP 429). Tunggu {retry} detik.")
    if resp.status_code >= 400:
        snippet = resp.text.strip().replace("\n", " ")[:120]
        raise ValueError(f"Server PR.SOCIAL menolak (HTTP {resp.status_code}): {snippet}")
    try:
        return resp.json()
    except ValueError:
        snippet = resp.text.strip().replace("\n", " ")[:120]
        raise ValueError(f"Respons bukan JSON (HTTP {resp.status_code}): {snippet}")


def get_services(token, use_cache=False):
    if use_cache:
        return _pr_read_cache(token, "services", ttl=15, loader=lambda: get_services(token))
    data = pr_api_request("GET", "/services", token)
    if isinstance(data, dict) and data.get("error"):
        raise ValueError(format_pr_error(data))
    if isinstance(data, dict) and isinstance(data.get("services"), list):
        return data["services"]
    if isinstance(data, list):
        return data
    raise ValueError("Format daftar layanan tidak sesuai.")


def get_pr_account_health(token, usernames, use_cache=False):
    """Fetch authoritative Worker API account verdicts and current action limits."""
    names = sorted({
        str(name).strip().lstrip("@").lower()
        for name in (usernames or [])
        if str(name).strip()
    })
    if not names:
        return {}, {}, set()
    if use_cache:
        return _pr_read_cache(
            token, "account_health", tuple(names), ttl=10,
            loader=lambda: get_pr_account_health(token, names),
        )

    account_data = pr_api_request(
        "GET", "/accounts", token,
        params={"platform": "instagram", "page": 1, "limit": 500},
    )
    if isinstance(account_data, dict) and account_data.get("error"):
        raise ValueError(format_pr_error(account_data))
    account_rows = account_data.get("accounts", []) if isinstance(account_data, dict) else []
    if not isinstance(account_rows, list):
        raise ValueError("Format daftar akun PR.SOCIAL tidak sesuai.")
    account_map = {
        str(item.get("username", "")).strip().lower(): item
        for item in account_rows
        if isinstance(item, dict) and item.get("username")
    }

    limit_data = pr_api_request(
        "GET", "/accounts/limits", token,
        params={"usernames": ",".join(names)},
    )
    if isinstance(limit_data, dict) and limit_data.get("error"):
        raise ValueError(format_pr_error(limit_data))
    limit_rows = limit_data.get("accounts", []) if isinstance(limit_data, dict) else []
    if not isinstance(limit_rows, list):
        raise ValueError("Format batas akun PR.SOCIAL tidak sesuai.")
    limit_map = {
        str(item.get("username", "")).strip().lower(): item
        for item in limit_rows
        if isinstance(item, dict) and item.get("username")
    }
    not_linked = set()
    for source in (account_data, limit_data):
        if isinstance(source, dict) and isinstance(source.get("not_linked"), list):
            not_linked.update(str(name).strip().lower() for name in source["not_linked"])
    return account_map, limit_map, not_linked


def get_pr_account_block_reason(username, action, account_map, limit_map, not_linked):
    """Return a reason when PR.SOCIAL says this account must not take this action."""
    key = str(username or "").strip().lstrip("@").lower()
    if key in not_linked or key not in account_map:
        return "belum terhubung ke Worker API PR.SOCIAL"

    account = account_map[key]
    if str(account.get("status", "active")).lower() != "active":
        return f"status akun: {account.get('status')}"
    if str(account.get("check_status", "")).lower() == "failed":
        reason = account.get("check_reason")
        return f"gagal pemeriksaan kualitas{': ' + str(reason) if reason else ''}"

    action_key = str(action or "").strip().lower()
    if action_key not in {"like", "follow"}:
        return None
    action_limits = limit_map.get(key, {}).get(action_key)
    if not isinstance(action_limits, dict):
        return None
    try:
        wait_seconds = max(0, int(action_limits.get("wait") or 0))
    except (TypeError, ValueError):
        wait_seconds = 0
    # The API defines wait=0 as available now. The limit field describes
    # which ceiling applies; it is not itself proof that the account is blocked.
    if wait_seconds > 0:
        limit_kind = str(action_limits.get("limit") or "").lower()
        detail = f" ({limit_kind})" if limit_kind else ""
        return f"limit {action_key} aktif{detail}, tunggu {wait_seconds} detik"
    return None


def is_valid_instagram_target_url(value):
    """Validate URL shape only; this cannot confirm that the target still exists."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme == "https"
            and host in {"instagram.com", "www.instagram.com"}
            and bool(parsed.path.strip("/"))
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def get_explicit_target_privacy(task):
    """Read privacy only when PR.SOCIAL explicitly returns an unambiguous field."""
    if not isinstance(task, dict):
        return "UNKNOWN"
    containers = [task]
    for key in ("target", "profile", "account", "instagram"):
        value = task.get(key)
        if isinstance(value, dict):
            containers.append(value)
    for item in containers:
        for key in ("is_private", "private"):
            if key in item and isinstance(item[key], bool):
                return "PRIVATE" if item[key] else "PUBLIC"
        for key in ("privacy_status", "privacy", "account_privacy"):
            value = item.get(key)
            if isinstance(value, str):
                normalized = value.strip().lower()
                if normalized in {"private", "is_private"}:
                    return "PRIVATE"
                if normalized in {"public", "is_public"}:
                    return "PUBLIC"
    return "UNKNOWN"


def remember_target_privacy(target_url, status):
    """Cache explicit PR.SOCIAL privacy metadata; never cache ambiguous failures as private."""
    if status not in {"PUBLIC", "PRIVATE"} or not target_url:
        return
    cache = session.get("target_privacy_cache", {})
    if not isinstance(cache, dict):
        cache = {}
    cache[target_url.strip()] = {"status": status, "checked_at": int(time.time()), "source": "pr.social"}
    session["target_privacy_cache"] = dict(list(cache.items())[-500:])


def pr_add_instagram_account(token, username):
    return pr_api_request(
        "POST",
        "/accounts/add",
        token,
        json_body={"platform": "instagram", "usernames": [username]},
    )


def pr_get_instagram_confirm(token, usernames=None, request_post=False, use_cache=False):
    names = tuple(sorted(str(name).strip().lstrip("@").lower() for name in (usernames or []) if str(name).strip()))
    if use_cache and not request_post:
        return _pr_read_cache(
            token, "instagram_confirm", names, ttl=10,
            loader=lambda: pr_get_instagram_confirm(token, usernames=list(names)),
        )
    params = {}
    if usernames:
        params["usernames"] = ",".join(usernames)
    if request_post:
        params["post"] = "1"
    return pr_api_request("GET", "/accounts/confirm", token, params=params)


def execute_instagram_session(sessionid, target_url, service_name=""):
    """Mengeksekusi Follow atau Like ke Instagram memakai cookie sessionid."""
    from urllib.parse import unquote
    sessionid = unquote((sessionid or "").strip())
    if not sessionid:
        return "NO_SESSION", "Cookie sessionid belum diisi untuk akun ini."

    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; itel S23) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        "X-IG-App-ID": "936619743392459",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://instagram.com",
    })
    s.cookies.set("sessionid", sessionid, domain=".instagram.com")

    try:
        resp = s.get(target_url, timeout=10)
        if resp.status_code == 404 or "Page Not Found" in resp.text or "Sorry, this page" in resp.text:
            return "BROKEN", "Link target tidak ditemukan (404)."

        m_csrf = re.search(r'"csrf_token":"([^"]+)"', resp.text)
        csrf = s.cookies.get("csrftoken") or (m_csrf.group(1) if m_csrf else "")
        if not csrf:
            return "ERROR", "SessionID mati / gagal mengambil CSRF token."

        s.headers.update({
            "X-CSRFToken": csrf,
            "Content-Type": "application/x-www-form-urlencoded",
        })
        is_like = ("/p/" in target_url) or ("/reel/" in target_url) or ("like" in service_name.lower())

        if is_like:
            m_mid = re.search(r'"media_id":"(\d+)"', resp.text) or re.search(r"instagram://media\?id=(\d+)", resp.text)
            if not m_mid:
                return "BROKEN", "Media ID postingan tidak ditemukan."
            act = s.post("https://instagram.com" + m_mid.group(1) + "/like/", timeout=10)
        else:
            m_uid = re.search(r'"profilePage_(\d+)"', resp.text) or re.search(r'"id":"(\d+)"', resp.text)
            if not m_uid:
                return "BROKEN", "User ID profil tidak ditemukan."
            act = s.post("https://instagram.com" + m_uid.group(1) + "/", timeout=10)

        if act.status_code == 200 and '"status":"ok"' in act.text:
            return "OK", "Aksi Instagram berhasil dieksekusi."
        return "ERROR", f"Instagram menolak aksi (HTTP {act.status_code})."
    except Exception as err:
        return "ERROR", f"Gangguan koneksi IG: {str(err)}"


# ==================================================
# LOGIN PAGE
# ==================================================

LOGIN_PAGE = """
<div class="max-w-md mx-auto card-panel rounded-2xl p-6 fade-up">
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
                    "password": request.form.get("password", ""),
                },
            )
            if not response.ok:
                flash("Login gagal. Periksa email dan password.")
                return redirect(url_for("login"))

            data = response.json()
            if not data.get("user") or not data.get("access_token"):
                flash("Data login Supabase tidak lengkap.")
                return redirect(url_for("login"))

            session.clear()
            session.permanent = True
            session["user"] = data["user"]
            session["access_token"] = data["access_token"]
            session["refresh_token"] = data.get("refresh_token")
            return redirect(url_for("dashboard"))

        except requests.RequestException:
            flash("Tidak dapat menghubungi server login.")
            return redirect(url_for("login"))
        except ValueError:
            flash("Respons login tidak dapat diproses.")
            return redirect(url_for("login"))

    return page(LOGIN_PAGE, show_shell=False)


# ==================================================
# REGISTER PAGE
# ==================================================

REGISTER_PAGE = """
<div class="max-w-md mx-auto card-panel rounded-2xl p-6 fade-up">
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
                    "password": request.form.get("password", ""),
                },
            )
            if not response.ok:
                flash("Pendaftaran gagal. Periksa email atau coba lagi.")
                return redirect(url_for("register"))

            data = response.json()
            if data.get("access_token") and data.get("user"):
                session.clear()
                session.permanent = True
                session["user"] = data["user"]
                session["access_token"] = data["access_token"]
                session["refresh_token"] = data.get("refresh_token")
                return redirect(url_for("dashboard"))

            flash("Pendaftaran berhasil. Periksa email untuk konfirmasi.")
            return redirect(url_for("login"))

        except requests.RequestException:
            flash("Tidak dapat menghubungi server pendaftaran.")
            return redirect(url_for("register"))
        except ValueError:
            flash("Respons pendaftaran tidak dapat diproses.")
            return redirect(url_for("register"))

    return page(REGISTER_PAGE, show_shell=False)


# ==================================================
# DASHBOARD
# ==================================================

DASHBOARD_PAGE = """
<div class="space-y-5 fade-up">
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

  <div class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
    <div class="kpi-green rounded-2xl p-3.5 sm:p-4">
      <div class="text-[11px] sm:text-xs font-medium text-emerald-50">Jumlah Penghasilan</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white mt-1">$ {{ total_reward }} USD</div>
      <div class="text-[10px] sm:text-[11px] text-emerald-50/90">Reward terverifikasi</div>
    </div>
    <div class="kpi-blue rounded-2xl p-3.5 sm:p-4">
      <div class="text-[11px] sm:text-xs font-medium text-blue-100">Tugas Selesai</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white mt-1">{{ success_count }}</div>
      <div class="text-[10px] sm:text-[11px] text-blue-100/80">Tugas terverifikasi</div>
    </div>
    <div class="kpi-purple rounded-2xl p-3.5 sm:p-4">
      <div class="text-[11px] sm:text-xs font-medium text-violet-100">Tugas On Check</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white mt-1">{{ checking_count }}</div>
      <div class="text-[10px] sm:text-[11px] text-violet-100/80">Menunggu pemeriksaan</div>
    </div>
    <div class="kpi-gold rounded-2xl p-3.5 sm:p-4">
      <div class="text-[11px] sm:text-xs font-medium text-amber-50">Penghasilan Pending</div>
      <div class="text-xl sm:text-2xl font-extrabold text-white mt-1">$ {{ reward_on_check }} USD</div>
      <div class="text-[10px] sm:text-[11px] text-amber-50/90">Belum masuk penghasilan</div>
    </div>
  </div>
  <div class="card-panel rounded-2xl p-4 sm:p-5 space-y-4">
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
      <div>
        <h2 class="text-sm sm:text-base font-bold text-white">⚡ Koneksi &amp; Layanan PR.SOCIAL</h2>
        <p class="text-xs text-slate-400 mt-0.5">
          Lihat katalog layanan Like, Follow, atau lainnya beserta reward USD langsung dari API PR.SOCIAL.
        </p>
      </div>
      {% if connected %}
      <span class="inline-flex items-center px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 self-start sm:self-auto">
        Terhubung
      </span>
      {% else %}
      <span class="inline-flex items-center px-3 py-1 rounded-full text-[11px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 self-start sm:self-auto">
        Perlu Token
      </span>
      {% endif %}
    </div>

    {% if connected %}
    <div class="rounded-xl bg-white/5 border border-white/10 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div>
        <div class="text-xs sm:text-sm font-bold text-white">Token berhasil tersimpan &amp; terenkripsi</div>
        <p class="text-[11px] sm:text-xs text-slate-400 mt-0.5">
          Dashboard siap mengambil daftar layanan dan reward USD terbaru dari API PR.SOCIAL.
        </p>
      </div>
      <div class="flex flex-wrap gap-2 shrink-0">
        <a href="{{ url_for('tasks') }}" class="px-3.5 py-2 rounded-xl text-xs font-bold btn-primary text-white">Ambil Tugas Sekarang</a>
        <a href="{{ url_for('services') }}" class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-white/10 text-slate-200 hover:bg-white/15">Layanan</a>
        <a href="{{ url_for('connect') }}" class="px-3.5 py-2 rounded-xl text-xs font-semibold border border-white/15 text-slate-300 hover:bg-white/10">Ganti Token</a>
      </div>
    </div>
    {% else %}
    <div class="rounded-xl bg-amber-500/10 border border-amber-500/25 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div>
        <div class="text-xs sm:text-sm font-bold text-amber-200">Belum ada token PR.SOCIAL yang tersimpan</div>
        <p class="text-[11px] sm:text-xs text-slate-300 mt-0.5">
          Masukkan token API kamu agar dashboard bisa memeriksa dan menampilkan layanan PR.SOCIAL.
        </p>
      </div>
      <a href="{{ url_for('connect') }}" class="px-4 py-2 rounded-xl text-xs font-bold btn-primary text-white shrink-0 text-center">
        Hubungkan Token Sekarang
      </a>
    </div>
    {% endif %}
  </div>

  <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
    <div class="lg:col-span-2 card-panel rounded-2xl p-4 sm:p-5 space-y-3">
      <div class="flex items-center justify-between">
        <h2 class="text-sm font-bold text-white">Akun Instagram Anda</h2>
        <a href="{{ url_for('instagram') }}" class="text-xs font-semibold text-violet-400 hover:text-violet-300">Lihat Semua</a>
      </div>

      {% if accounts %}
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {% for account in accounts[:4] %}
        <div class="flex items-center justify-between rounded-xl bg-white/5 border border-white/10 px-3.5 py-2.5">
          <div class="flex items-center gap-2.5 min-w-0">
            <div class="w-8 h-8 rounded-lg ig-badge flex items-center justify-center text-white shrink-0">
              <i data-lucide="instagram" class="w-4 h-4"></i>
            </div>
            <span class="text-xs font-semibold text-white truncate">@{{ account.instagram_username }}</span>
          </div>
          <span class="text-[10px] font-semibold text-emerald-400 bg-emerald-500/10 border border-emerald-500/25 px-2 py-0.5 rounded-full">Aktif</span>
        </div>
        {% endfor %}
      </div>
      {% else %}
      <div class="rounded-xl bg-white/5 border border-white/10 p-4 text-center space-y-2">
        <p class="text-xs text-slate-400">Belum ada akun Instagram yang ditambahkan.</p>
        <a href="{{ url_for('instagram') }}" class="inline-block px-3.5 py-2 rounded-xl text-xs font-bold btn-primary text-white">Tambah Akun</a>
      </div>
      {% endif %}
    </div>

     <div class="card-panel rounded-2xl p-4 sm:p-5 space-y-3">
   <div class="flex items-center justify-between">
     <h2 class="text-sm font-bold text-white">Reward Hari Ini</h2>
     <span class="text-[10px] font-semibold text-emerald-300 bg-emerald-500/10 border border-emerald-500/25 px-2 py-0.5 rounded-full">{{ success_count }} Sukses</span>
   </div>
   <div class="text-2xl font-extrabold text-emerald-400">${{ total_reward }} USD</div>
   <p class="text-xs text-slate-400">Dari {{ success_count }} tugas terverifikasi di Termux.</p>
 </div>

  </div>

    <div class="card-panel rounded-2xl p-4 sm:p-5 space-y-3">
    <div class="flex items-center justify-between">
      <h2 class="text-sm font-bold text-white">Status Aktivitas (Worker Termux)</h2>
      <span class="text-[10px] font-semibold {% if recent_logs %}text-emerald-300 bg-emerald-500/15 border border-emerald-500/30{% else %}text-slate-300 bg-white/10{% endif %} px-2.5 py-0.5 rounded-full">
        {{ recent_logs|length ~ ' Log Terbaru' if recent_logs else 'Menunggu Data' }}
      </span>
    </div>

    {% if recent_logs %}
      <div class="space-y-2">
        {% for log in recent_logs %}
        <div class="flex items-center justify-between gap-3 rounded-xl bg-white/[0.03] border border-white/10 px-3.5 py-2.5 text-xs">
          <div class="min-w-0">
            <div class="font-semibold text-white">
              Order #{{ log.order_id or log.task_id or '-' }} · @{{ log.account_name or log.instagram_username or '-' }}
            </div>
            <div class="text-slate-400 truncate">{{ log.message or '-' }}</div>
          </div>
          <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold shrink-0 {% if log.status == 'SUCCESS' %}bg-emerald-500/20 text-emerald-300{% elif log.status == 'CANCEL' %}bg-rose-500/20 text-rose-300{% else %}bg-violet-500/20 text-violet-300{% endif %}">
            {{ log.status or 'INFO' }}
          </span>
        </div>
        {% endfor %}
      </div>
    {% else %}
      <p class="text-xs text-slate-400 leading-relaxed">
        Riwayat aktivitas belum tersedia karena belum ada data hasil yang tercatat.
        Dashboard tidak membuat angka keberhasilan atau reward palsu.
      </p>
    {% endif %}
  </div>
</div>
"""



@app.route("/dashboard")
def dashboard():
    if not current_user():
        return redirect(url_for("login"))

    try:
        connected = get_pr_token() is not None
    except (requests.RequestException, RuntimeError):
        connected = False

    try:
        accounts = get_instagram_accounts()
    except (requests.RequestException, ValueError, RuntimeError):
        accounts = []

    recent_logs = []
    success_count = 0
    checking_count = 0
    total_reward = 0.0
    reward_on_check = 0.0
    completed_statuses = {"SUCCESS", "SELESAI", "COMPLETED", "DONE"}
    checking_statuses = {
        "REPORTED", "PENDING", "CHECKING", "ON CHECK", "ON_CHECK",
        "PROCESSING", "IN REVIEW", "WAITING", "QUEUED",
    }
    # Read durable task history first; merge the browser session as a short-term fallback.
    all_logs = []
    try:
        log_resp = db_request(
            "GET",
            "task_logs",
            params={
                "select": "id,task_id,account_name,instagram_username,order_id,status,message,created_at,executed_at",
                "user_id": f"eq.{current_user()['id']}",
                "order": "created_at.desc",
                "limit": "5000",
            },
        )
        if log_resp.ok and isinstance(log_resp.json(), list):
            all_logs = log_resp.json()
    except (requests.RequestException, ValueError, RuntimeError):
        all_logs = []

    session_logs = session.get("task_log", [])
    if isinstance(session_logs, list):
        all_logs = session_logs + all_logs
    recent_logs = all_logs[:15]

    # A batch order can be assigned to several accounts, so deduplicate by pair.
    latest_by_order_account = {}
    for lg in all_logs:
        if not isinstance(lg, dict):
            continue
        order_key = str(lg.get("order_id") or lg.get("task_id") or "").strip()
        account_key = str(lg.get("account_name") or lg.get("instagram_username") or lg.get("account") or lg.get("account_identity") or "").strip().lower()
        if not order_key:
            continue
        pair_key = (order_key, account_key)
        if pair_key not in latest_by_order_account:
            latest_by_order_account[pair_key] = lg

    for lg in latest_by_order_account.values():
        status = str(lg.get("status", "")).strip().upper().replace("-", " ").replace("_", " ")
        msg = str(lg.get("message", ""))
        m_rew = re.search(r"\$([0-9]+(?:\.[0-9]+)?)", msg)
        reward = float(m_rew.group(1)) if m_rew else 0.0
        if status in completed_statuses:
            success_count += 1
            total_reward += reward
        elif status in checking_statuses:
            checking_count += 1
            reward_on_check += reward

    email = current_user().get("email", "")
    short_name = email.split("@")[0] if "@" in email else (email or "Pengguna")

    return page(
        DASHBOARD_PAGE,
        active="dashboard",
        email=email,
        short_name=short_name,
        connected=connected,
        accounts=accounts,
        recent_logs=recent_logs,
        success_count=success_count,
        checking_count=checking_count,
        total_reward=f"{total_reward:.5f}",
        reward_on_check=f"{reward_on_check:.5f}",
    )




# ==================================================
# CONNECT TOKEN PAGE
# ==================================================

CONNECT_PAGE = """
<div class="max-w-lg mx-auto card-panel rounded-2xl p-5 sm:p-6 space-y-4 fade-up">
  <div>
    <h1 class="text-base sm:text-lg font-bold text-white">Hubungkan PR.SOCIAL</h1>
    <p class="text-xs text-slate-400 mt-1">Token disimpan di Supabase dalam bentuk terenkripsi (Fernet).</p>
  </div>

  <form method="POST" class="space-y-3.5">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
    <div>
      <label for="api-token" class="block text-xs font-medium text-slate-300 mb-1">API Token PR.SOCIAL</label>
      <input id="api-token" name="api_token" type="password" required placeholder="Masukkan API Token..."
        class="w-full px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
    </div>
    <div class="flex flex-col sm:flex-row gap-2">
      <button type="submit" class="flex-1 py-2.5 px-4 rounded-xl text-xs sm:text-sm font-bold btn-primary text-white">
        Simpan dan Periksa
      </button>
      <a href="{{ url_for('dashboard') }}" class="py-2.5 px-4 rounded-xl text-xs sm:text-sm font-semibold text-center bg-white/10 text-slate-200 hover:bg-white/15">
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
        token = request.form.get("api_token", "").strip()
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
            flash("Server tidak dapat terhubung ke PR.SOCIAL.")
            return redirect(url_for("connect"))
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else 0
            flash(f"PR.SOCIAL mengembalikan HTTP {status}.")
            return redirect(url_for("connect"))
        except requests.RequestException:
            flash("Gangguan koneksi API PR.SOCIAL.")
            return redirect(url_for("connect"))

        try:
            encrypted = encrypt_token(token)
        except Exception:
            flash("Gagal mengenkripsi token.")
            return redirect(url_for("connect"))

        try:
            user_id = current_user()["id"]
            existing = db_request(
                "GET",
                "pr_social_connections",
                params={"select": "id", "user_id": f"eq.{user_id}", "limit": "1"},
            )
            if not existing.ok:
                flash(f"Gagal membaca koneksi Supabase (HTTP {existing.status_code}).")
                return redirect(url_for("connect"))

            rows = existing.json()
            if rows:
                saved = db_request(
                    "PATCH",
                    "pr_social_connections",
                    params={"id": f"eq.{rows[0]['id']}"},
                    json={"api_token_encrypted": encrypted},
                )
            else:
                saved = db_request(
                    "POST",
                    "pr_social_connections",
                    json={"user_id": user_id, "api_token_encrypted": encrypted},
                )

            if not saved.ok:
                flash(f"Gagal menyimpan token ke Supabase (HTTP {saved.status_code}).")
                return redirect(url_for("connect"))

            flash("Token berhasil diperiksa dan disimpan!")
            return redirect(url_for("dashboard"))
        except requests.RequestException:
            flash("Server gagal berkomunikasi dengan Supabase.")
        except Exception:
            flash("Terjadi kesalahan saat menyimpan token.")
        return redirect(url_for("connect"))

    return page(CONNECT_PAGE, active="connect")


# ==================================================
# SERVICES PAGE
# ==================================================

SERVICES_PAGE = """
<div class="space-y-4 fade-up">
  <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
    <div>
      <h1 class="text-lg sm:text-xl font-extrabold text-white">Layanan PR.SOCIAL</h1>
      <p class="text-xs text-slate-400">Reward ditampilkan dalam USD sesuai data asli API.</p>
    </div>
    <a href="{{ url_for('dashboard') }}" class="text-xs font-semibold text-violet-400 hover:text-violet-300">
      ← Kembali ke Dashboard
    </a>
  </div>

  {% if services %}
    <div class="hidden md:block card-panel rounded-2xl overflow-hidden">
      <table class="w-full text-left text-xs">
        <thead class="bg-white/5 text-slate-300">
          <tr>
            <th class="px-4 py-3 font-semibold">ID</th>
            <th class="px-4 py-3 font-semibold">Layanan</th>
            <th class="px-4 py-3 font-semibold">Platform</th>
            <th class="px-4 py-3 font-semibold">Reward USD</th>
            <th class="px-4 py-3 font-semibold">Tersedia</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-white/5">
          {% for item in services %}
          <tr class="hover:bg-white/5">
            <td class="px-4 py-3 text-slate-400">#{{ item.get('service_id', '-') }}</td>
            <td class="px-4 py-3 font-semibold text-white">{{ item.get('name', '-') }}</td>
            <td class="px-4 py-3 text-slate-300">{{ item.get('platform', '-') }}</td>
            <td class="px-4 py-3 font-bold text-emerald-400">
              {% if item.get('reward') is not none %}${{ item.get('reward') }}
              {% elif item.get('rate_per_1000') is not none %}${{ item.get('rate_per_1000') }} / 1000
              {% else %}-{% endif %}
            </td>
            <td class="px-4 py-3 text-slate-300">{{ item.get('available', '-') }}</td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="grid grid-cols-1 gap-3 md:hidden">
      {% for item in services %}
      <div class="card-panel rounded-2xl p-4 space-y-2">
        <div class="flex items-center justify-between text-[11px] text-slate-400">
          <span class="font-semibold text-violet-300">{{ item.get('platform', '-') }}</span>
          <span>#{{ item.get('service_id', '-') }}</span>
        </div>
        <div class="text-sm font-bold text-white">{{ item.get('name', '-') }}</div>
        <div class="flex items-center justify-between pt-1">
          <span class="text-xs font-extrabold text-emerald-400">
            {% if item.get('reward') is not none %}${{ item.get('reward') }} USD
            {% elif item.get('rate_per_1000') is not none %}${{ item.get('rate_per_1000') }} / 1000
            {% else %}-{% endif %}
          </span>
          <span class="text-[11px] text-slate-400">Tersedia: {{ item.get('available', '-') }}</span>
        </div>
      </div>
      {% endfor %}
    </div>
  {% else %}
    <div class="card-panel rounded-2xl p-6 text-center text-xs text-slate-400">
      Belum ada layanan yang dikembalikan API.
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
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))
        service_list = get_services(token)
        return page(SERVICES_PAGE, active="services", services=service_list)
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))
        return redirect(url_for("dashboard"))


# ==================================================
# LOGOUT
# ==================================================

LOGOUT_PAGE = """
<div class="max-w-sm mx-auto card-panel rounded-2xl p-6 text-center space-y-4 fade-up">
  <div>
    <h1 class="text-base font-bold text-white">Keluar dari akun?</h1>
    <p class="text-xs text-slate-400 mt-1">Kamu akan kembali ke halaman login PR.SOCIAL Manager.</p>
  </div>
  <form method="POST" class="flex flex-col sm:flex-row gap-2 justify-center">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
    <button type="submit" class="px-4 py-2.5 rounded-xl text-xs font-bold bg-rose-600 hover:bg-rose-500 text-white">
      Ya, keluar
    </button>
    <a href="{{ url_for('dashboard') }}" class="px-4 py-2.5 rounded-xl text-xs font-semibold bg-white/10 text-slate-200 hover:bg-white/15">
      Batal
    </a>
  </form>
</div>
"""


@app.route("/logout", methods=["GET", "POST"])
def logout():
    if request.method == "GET":
        return page(LOGOUT_PAGE, active="")
    session.clear()
    return redirect(url_for("login"))


# ==================================================
# INSTAGRAM ACCOUNT MANAGEMENT
# ==================================================

INSTAGRAM_PAGE = """
<div class="space-y-4 fade-up">
  <div>
    <h1 class="text-xl sm:text-2xl font-extrabold text-white">Akun Instagram</h1>
    <p class="text-xs sm:text-sm text-slate-400 mt-1">Kelola maksimal 10 akun Instagram per pengguna.</p>
  </div>

  <a href="https://www.instagram.com/accounts/login/" target="_blank" rel="noopener noreferrer"
     class="ig-login-btn flex items-center justify-between gap-3 w-full px-5 py-4 rounded-2xl text-white text-sm font-bold">
    <span class="inline-flex items-center gap-3">
      <i data-lucide="instagram" class="w-5 h-5"></i>
      <span>Login Instagram</span>
    </span>
    <span>↗</span>
  </a>
  <p class="text-[11px] text-slate-400 -mt-2">Login dilakukan langsung di situs Instagram. Website PR.SOCIAL tidak meminta password atau cookie Instagram.</p>

  <div class="card-panel rounded-2xl sm:rounded-3xl p-5">
    <h3 class="text-sm font-bold text-white mb-3">+ Tambahkan Username Instagram</h3>
    <form method="POST" action="{{ url_for('instagram_add') }}" class="flex flex-col sm:flex-row gap-2.5">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
      <input type="text" name="instagram_username" placeholder="Contoh: username_anda" maxlength="30" required
        class="flex-1 px-3.5 py-2.5 rounded-xl text-sm bg-midnight-950 border border-violet-500/25 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-violet-500" />
      <button type="submit" class="btn-primary px-5 py-2.5 rounded-xl text-xs sm:text-sm font-bold text-white shrink-0">
        + Tambahkan Akun
      </button>
    </form>
    <p class="text-[11px] text-slate-400 mt-2.5">Maksimal 10 username per pengguna. Penambahan username tidak berarti akun sudah terautentikasi untuk eksekusi otomatis.</p>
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
                {% set api_account = pr_account_map.get(account.instagram_username|lower, {}) %}
                {% set api_limits = pr_limit_map.get(account.instagram_username|lower, {}) %}
                <div class="text-[11px] text-slate-400">
                  Worker API: {{ api_account.get('check_status', 'belum tersinkron') }} ·
                  Like tunggu {{ api_limits.get('like', {}).get('wait', '-') }} dtk ·
                  Follow tunggu {{ api_limits.get('follow', {}).get('wait', '-') }} dtk
                </div>
                {% if api_account.get('check_status') == 'failed' %}
                  <div class="text-[10px] text-rose-300">Gagal cek: {{ api_account.get('check_reason') or 'alasan tidak tersedia' }}</div>
                {% endif %}
                {% set confirm_info = confirm_map.get(account.instagram_username|lower, {}) %}
                {% if confirm_info.get('state') == 'waiting' %}
                  <div class="text-[10px] text-amber-300">Konfirmasi: Like postingan PR.SOCIAL sebelum {{ confirm_info.get('until') or 'batas waktu' }}</div>
                  {% if confirm_info.get('post_url') %}
                    <a class="text-[10px] text-sky-300 underline break-all" href="{{ confirm_info.get('post_url') }}" target="_blank" rel="noopener noreferrer">Buka postingan konfirmasi</a>
                  {% endif %}
                {% elif confirm_info.get('state') == 'checking' %}
                  <div class="text-[10px] text-sky-300">Pemeriksaan Like pertama · cek ulang {{ confirm_info.get('retry_after', 60) }} detik lagi</div>
                {% elif confirm_info.get('state') == 'failed' %}
                  <div class="text-[10px] text-rose-300">Like pertama belum terdeteksi · coba lagi {{ confirm_info.get('retry_after', 0) }} detik lagi</div>
                {% elif confirm_info.get('state') == 'none' %}
                  <div class="text-[10px] text-amber-300">Perlu Like pertama untuk konfirmasi akun</div>
                {% endif %}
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
            "select": "id,instagram_username,profile_url,sessionid_encrypted,created_at",
            "user_id": f"eq.{user['id']}",
            "order": "created_at.desc",
            "limit": "10",
        },
    )
    if not response.ok:
        response.raise_for_status()

    data = response.json()
    if not isinstance(data, list):
        raise ValueError("Format data akun Instagram tidak sesuai.")
    return data


@app.route("/instagram")
def instagram():
    if not current_user():
        return redirect(url_for("login"))

    try:
        accounts = get_instagram_accounts()
        ig_oauth_ready = bool(INSTAGRAM_APP_ID and INSTAGRAM_APP_SECRET)
        confirm_map = {}
        pr_account_map = {}
        pr_limit_map = {}
        try:
            pr_token = get_pr_token()
            if pr_token and accounts:
                names = [a["instagram_username"] for a in accounts if a.get("instagram_username")]
                cdata = pr_get_instagram_confirm(pr_token, usernames=names, use_cache=True)
                if isinstance(cdata, dict) and not cdata.get("error"):
                    items = cdata.get("accounts") or cdata.get("confirm") or []
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict) and it.get("username"):
                                confirm_map[it["username"].lower()] = it
                pr_account_map, pr_limit_map, _ = get_pr_account_health(pr_token, names, use_cache=True)
        except (requests.RequestException, ValueError, RuntimeError):
            flash("Status pemeriksaan atau limit Worker API PR.SOCIAL belum dapat dimuat.")

        return page(
            INSTAGRAM_PAGE,
            active="instagram",
            accounts=accounts,
            ig_oauth_ready=ig_oauth_ready,
            confirm_map=confirm_map,
            pr_account_map=pr_account_map,
            pr_limit_map=pr_limit_map,
        )
    except (requests.RequestException, ValueError) as error:
        flash(str(error))

    return redirect(url_for("dashboard"))


@app.route("/instagram/add", methods=["POST"])
def instagram_add():
    if not current_user():
        return redirect(url_for("login"))

    username = request.form.get("instagram_username", "").strip().lstrip("@")
    raw_sid = request.form.get("sessionid", "").strip()

    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_."
    if (
        not username
        or len(username) > 30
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
                "limit": "10",
            },
        )
        if not existing.ok:
            existing.raise_for_status()

        accounts = existing.json()
        existing_match = next(
            (item for item in accounts if item.get("instagram_username", "").lower() == username.lower()),
            None,
        )

        enc_sid = encrypt_token(raw_sid) if raw_sid else None
        profile_url = f"https://www.instagram.com/{username}/"

        if existing_match:
            if enc_sid:
                db_request(
                    "PATCH",
                    "instagram_accounts",
                    params={"id": f"eq.{existing_match['id']}"},
                    json={"sessionid_encrypted": enc_sid},
                )
                flash(f"Cookie sessionid untuk @{username} berhasil diperbarui!")
            else:
                flash("Akun Instagram tersebut sudah ditambahkan.")
            return redirect(url_for("instagram"))

        if len(accounts) >= 10:
            flash("Maksimal 10 akun Instagram per pengguna.")
            return redirect(url_for("instagram"))

        saved = db_request(
            "POST",
            "instagram_accounts",
            json={
                "user_id": user_id,
                "instagram_username": username,
                "profile_url": profile_url,
                "sessionid_encrypted": enc_sid,
            },
        )
        if not saved.ok:
            saved.raise_for_status()

        sync_note = ""
        try:
            pr_token = get_pr_token()
            if pr_token:
                res = pr_add_instagram_account(pr_token, username)
                if res.get("error"):
                    sync_note = f" (Sinkron PR.SOCIAL: {format_pr_error(res)})"
                else:
                    sync_note = " & tersinkron ke PR.SOCIAL!"
        except (requests.RequestException, ValueError, RuntimeError):
            sync_note = " (Belum tersinkron ke PR.SOCIAL)"

        flash("Username Instagram berhasil ditambahkan" + sync_note)
    except (requests.RequestException, Exception) as error:
        flash(f"Gagal menyimpan akun ke Supabase: {str(error)}")

    return redirect(url_for("instagram"))


@app.route("/instagram/delete/<account_id>", methods=["POST"])
def instagram_delete(account_id):
    if not current_user():
        return redirect(url_for("login"))

    user_id = current_user()["id"]
    try:
        deleted = db_request(
            "DELETE",
            "instagram_accounts",
            params={"id": f"eq.{account_id}", "user_id": f"eq.{user_id}"},
        )
        if not deleted.ok:
            deleted.raise_for_status()
        flash("Akun Instagram berhasil dihapus.")
    except requests.RequestException:
        flash("Gagal menghapus akun Instagram.")
    return redirect(url_for("instagram"))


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
            json_body={"platform": "instagram", "usernames": names},
        )
        if res.get("error"):
            flash(format_pr_error(res))
        else:
            added = res.get("added", 0)
            already = res.get("already_yours", 0)
            flash(f"Sinkron PR.SOCIAL selesai — Ditambahkan: {added}, Sudah ada: {already}.")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("instagram"))



FOLLOW_AUTOMATIC_PAGE = """
<div class="space-y-4 fade-up">
  <div>
    <h1 class="text-xl font-extrabold text-white">Follow Otomatis</h1>
    <p class="text-xs text-slate-400 mt-1">Daftar akun yang sudah dikonfirmasi oleh Worker API PR.SOCIAL.</p>
  </div>
  <div class="rounded-2xl border border-emerald-500/25 bg-emerald-500/10 p-4 text-xs text-emerald-200">
    Akun hanya masuk ke daftar ini jika status konfirmasi resmi bernilai <b>confirmed</b>. Pengaturan jeda disimpan di perangkat ini. Eksekusi Follow tetap melalui mekanisme resmi PR.SOCIAL.
  </div>
  <div class="card-panel rounded-2xl p-4 space-y-3">
    <div class="flex items-center justify-between">
      <h2 class="text-sm font-bold text-white">Akun terverifikasi</h2>
      <span class="text-xs text-emerald-300">{{ verified_accounts|length }} akun</span>
    </div>
    {% if verified_accounts %}
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {% for account in verified_accounts %}
        <div class="rounded-xl border border-white/10 bg-white/[0.03] p-3 space-y-2">
          <div class="flex items-center justify-between gap-2">
            <b class="text-sm text-white">@{{ account.instagram_username }}</b>
            <span class="text-[10px] text-emerald-300">Terkonfirmasi</span>
          </div>
          <label class="block text-[11px] text-slate-400" for="delay-{{ loop.index }}">Jeda akun</label>
          <select id="delay-{{ loop.index }}" data-account="{{ account.instagram_username|lower }}" class="account-delay w-full rounded-lg bg-midnight-950 border border-violet-500/25 p-2 text-xs text-white">
            <option value="15">15 detik</option><option value="30">30 detik</option><option value="60">60 detik</option><option value="120">2 menit</option><option value="300">5 menit</option>
          </select>
          <a href="{{ account.profile_url }}" target="_blank" rel="noopener noreferrer" class="text-xs text-sky-300 underline">Buka profil</a>
        </div>
      {% endfor %}
      </div>
    {% else %}
      <p class="text-xs text-slate-400 py-5 text-center">Belum ada akun berstatus confirmed. Selesaikan proses Like pertama di Tugas Manual terlebih dahulu.</p>
    {% endif %}
  </div>
  <div class="text-[11px] text-slate-500">Jeda per akun hanya preferensi tampilan lokal; belum mengubah worker atau menjalankan interaksi Instagram.</div>
</div>
<script>
(function(){
  document.querySelectorAll('.account-delay').forEach(function(el){
    var key='prsocial_follow_delay_'+el.dataset.account;
    var saved=localStorage.getItem(key);
    if(saved && Array.from(el.options).some(function(o){return o.value===saved;})) el.value=saved;
    el.addEventListener('change',function(){localStorage.setItem(key,el.value);});
  });
})();
</script>
"""


@app.route("/follow-otomatis")
def follow_automatic():
    if not current_user():
        return redirect(url_for("login"))
    verified_accounts = []
    try:
        token = get_pr_token()
        accounts = get_instagram_accounts()
        if token and accounts:
            names = [a["instagram_username"] for a in accounts if a.get("instagram_username")]
            data = pr_get_instagram_confirm(token, usernames=names)
            rows = (data.get("accounts") or data.get("confirm") or []) if isinstance(data, dict) else []
            confirmed = {str(x.get("username", "")).lower() for x in rows if isinstance(x, dict) and x.get("username") and x.get("state") == "confirmed"}
            verified_accounts = [a for a in accounts if a.get("instagram_username", "").lower() in confirmed]
    except (requests.RequestException, ValueError, RuntimeError):
        flash("Gagal memuat status konfirmasi Worker API. Daftar akun tidak ditampilkan agar status tidak salah.")
    return page(FOLLOW_AUTOMATIC_PAGE, active="follow-auto", verified_accounts=verified_accounts)




# ==================================================
# TASKS WORKFLOW (MULTI-ACCOUNT + WEB AUTO-LOOP)
# ==================================================

TASKS_PAGE = """
<div class="space-y-4 fade-up">
  <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
    <div>
      <h1 class="text-lg sm:text-xl font-extrabold text-white">⚡ Tugas PR.SOCIAL</h1>
      <p class="text-xs text-slate-400">Mendukung banyak akun sekaligus (1 tugas aktif per akun IG, batas 10 menit tiap tugas).</p>
    </div>
    <div class="flex items-center gap-3">
      <a href="{{ url_for('tasks') }}" class="text-xs font-semibold text-sky-400 hover:text-sky-300">↻ Perbarui layanan</a>
      <a href="{{ url_for('services') }}" class="text-xs font-semibold text-violet-400 hover:text-violet-300">Lihat Semua Layanan →</a>
    </div>
  </div>

  <div class="grid grid-cols-3 gap-2">
    <div class="card-panel rounded-xl p-3">
      <div class="text-[10px] text-slate-400">Total akun</div>
      <div class="text-xl font-extrabold text-white">{{ total_ig_accounts }}</div>
    </div>
    <div class="card-panel rounded-xl p-3">
      <div class="text-[10px] text-slate-400">Terkonfirmasi</div>
      <div class="text-xl font-extrabold text-emerald-400">{{ confirmed_ig_accounts if confirm_status_available else '—' }}</div>
    </div>
    <div class="card-panel rounded-xl p-3">
      <div class="text-[10px] text-slate-400">Belum terkonfirmasi</div>
      <div class="text-xl font-extrabold text-amber-300">{{ unconfirmed_ig_accounts if confirm_status_available else '—' }}</div>
    </div>
  </div>
  {% if not confirm_status_available and total_ig_accounts %}
    <p class="text-[11px] text-amber-300">Status konfirmasi belum berhasil dibaca dari Worker API. Angka tidak ditebak dan pengambilan tugas ditahan.</p>
  {% endif %}

  {% if active_orders %}
  <div class="card-panel rounded-2xl p-5 space-y-3">
    <h2 class="text-sm font-bold text-white">Tugas Aktif ({{ active_orders|length }} Akun)</h2>
    <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
      {% for order in active_orders %}
      <div class="rounded-2xl bg-white/[0.03] border border-white/10 p-4 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <div>
            <div class="text-sm font-bold text-white">@{{ order.account }}</div>
            <div class="text-[11px] text-slate-400">Order #{{ order.id }}</div>
          </div>
          <span class="ttl-timer px-2.5 py-1 rounded-full text-xs font-mono font-bold bg-amber-500/15 text-amber-300 border border-amber-500/30" data-expires="{{ order.expires_at }}">
            10:00
          </span>
        </div>

        <div class="grid grid-cols-2 gap-2 text-xs">
          <div class="rounded-xl bg-midnight-950/60 p-2.5">
            <div class="text-[10px] text-slate-400">Layanan</div>
            <div class="font-semibold text-white truncate">{{ order.service_name }}</div>
          </div>
          <div class="rounded-xl bg-midnight-950/60 p-2.5">
            <div class="text-[10px] text-slate-400">Reward USD</div>
            <div class="font-bold text-emerald-400">
              {% if order.reward is not none %}${{ order.reward }}{% else %}-{% endif %}
            </div>
          </div>
        </div>

        {% if order.url %}
        <div class="rounded-xl bg-midnight-950/60 p-2.5 space-y-1.5">
          <div class="text-[10px] text-slate-400">Tautan Target Asli</div>
          <div class="text-[11px] text-violet-300 break-all">{{ order.url }}</div>
          {% if order.url_valid %}
          <a href="{{ order.url }}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-xs font-semibold text-sky-400 hover:text-sky-300">
            <span>Buka di Instagram (@{{ order.account }})</span>
            <span>↗</span>
          </a>
          {% else %}
          <div class="text-[11px] text-amber-300">Format tautan tidak valid atau bukan domain Instagram. Periksa target sebelum melanjutkan.</div>
          {% endif %}
        </div>
        {% endif %}

        <div class="grid grid-cols-3 gap-2 pt-1">
          <form method="POST" action="{{ url_for('task_check') }}" class="m-0">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
            <input type="hidden" name="account_identity" value="{{ order.account }}" />
            <button type="submit" class="w-full py-2 rounded-xl text-xs font-bold bg-emerald-600 hover:bg-emerald-500 text-white">
              Selesai (/check)
            </button>
          </form>
          <form method="POST" action="{{ url_for('task_ignore') }}" class="m-0">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
            <input type="hidden" name="account_identity" value="{{ order.account }}" />
            <button type="submit" class="w-full py-2 rounded-xl text-xs font-semibold bg-white/10 hover:bg-white/15 text-slate-200">
              Lewati (/ignore)
            </button>
          </form>
          <form method="POST" action="{{ url_for('task_cancel') }}" class="m-0">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
            <input type="hidden" name="account_identity" value="{{ order.account }}" />
            <button type="submit" class="w-full py-2 rounded-xl text-xs font-semibold bg-rose-600/20 hover:bg-rose-600/35 text-rose-300 border border-rose-500/30">
              Link Rusak (/cancel)
            </button>
          </form>
        </div>
      </div>
      {% endfor %}
    </div>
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

    <div class="card-panel rounded-2xl p-5 space-y-3.5">
    <div class="flex items-center justify-between gap-2">
      <div class="text-sm font-bold text-white">🤖 Kontrol Otomatis Worker Termux</div>
      <span id="autoBadge" class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-700 text-slate-300">Berhenti</span>
    </div>
    <p class="text-xs text-slate-400">
      Atur target jumlah tugas. Worker di Termux akan otomatis berhenti setelah mencapai target tersebut.
    </p>

    <div>
      <label for="workerTargetSelect" class="block text-xs text-slate-300 mb-1">Target Berhenti Otomatis</label>
      <select id="workerTargetSelect" class="w-full px-3.5 py-2.5 rounded-xl text-xs bg-midnight-950 border border-violet-500/25 text-white">
        <option value="10">Berhenti setelah 10 Tugas</option>
        <option value="50">Berhenti setelah 50 Tugas</option>
        <option value="100">Berhenti setelah 100 Tugas</option>
        <option value="0">Tanpa Batas (24 Jam)</option>
      </select>
    </div>

    <div>
      <label for="workerDelaySelect" class="block text-xs text-slate-300 mb-1">Jeda Antar Siklus</label>
      <select id="workerDelaySelect" class="w-full px-3.5 py-2.5 rounded-xl text-xs bg-midnight-950 border border-violet-500/25 text-white">
        <option value="5">5 detik</option>
        <option value="15" selected>15 detik</option>
        <option value="30">30 detik</option>
        <option value="60">60 detik</option>
      </select>
    </div>

    <div id="progressBox" class="hidden space-y-1.5">
      <div class="flex items-center justify-between text-[11px]">
        <span class="text-violet-300 font-semibold">Progres Eksekusi Termux</span>
        <span id="progressText" class="text-white font-bold">0 / 10 Tugas (0%)</span>
      </div>
      <div class="w-full h-2.5 rounded-full bg-midnight-950 border border-violet-500/25 overflow-hidden">
        <div id="progressBar" class="h-full bg-gradient-to-r from-violet-500 via-indigo-500 to-emerald-400 transition-all duration-500" style="width: 0%"></div>
      </div>
    </div>

    <button id="btnToggleAuto" type="button" onclick="toggleWebAuto()"
      class="w-full py-3 px-5 rounded-xl text-sm font-bold bg-emerald-700 hover:bg-emerald-800 text-white transition-colors">
      ▶ Jalankan Worker Termux
    </button>
    <div id="autoStatusMsg" class="text-xs text-slate-300">Status: Siap dijalankan.</div>
  </div>

  <script>
    let workerState = false;
    let pollTimer = null;
    let workerSettingsTouched = false;

    document.getElementById('workerTargetSelect').addEventListener('change', () => {
      workerSettingsTouched = true;
    });
    document.getElementById('workerDelaySelect').addEventListener('change', () => {
      workerSettingsTouched = true;
    });

    function updateWorkerUI(isRunning, done, limit) {
      const btn = document.getElementById('btnToggleAuto');
      const badge = document.getElementById('autoBadge');
      const progBox = document.getElementById('progressBox');
      const progBar = document.getElementById('progressBar');
      const progText = document.getElementById('progressText');

      workerState = isRunning;
      if (isRunning) {
        btn.textContent = '⏹ Hentikan Worker Termux';
        btn.className = 'w-full py-3 px-5 rounded-xl text-sm font-bold bg-rose-700 hover:bg-rose-800 text-white transition-colors';
        badge.textContent = 'Termux Berjalan';
        badge.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300 animate-pulse';
        progBox.classList.remove('hidden');

        if (limit > 0) {
          const pct = Math.min(100, Math.round((done / limit) * 100));
          progBar.style.width = pct + '%';
          progText.textContent = done + ' / ' + limit + ' Tugas (' + pct + '%)';
     } else {
       progBar.style.width = done > 0 ? '65%' : '20%';
       progBar.classList.add('animate-pulse');
       progText.textContent = done + ' Tugas Selesai (Mode Tanpa Batas)';
      }
      } else {
        btn.textContent = '▶ Jalankan Worker Termux';
        btn.className = 'w-full py-3 px-5 rounded-xl text-sm font-bold bg-emerald-700 hover:bg-emerald-800 text-white transition-colors';
        badge.textContent = 'Berhenti';
        badge.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-700 text-slate-300';
        if (done > 0 && limit > 0 && done >= limit) {
          progBox.classList.remove('hidden');
          progBar.style.width = '100%';
          progText.textContent = done + ' / ' + limit + ' Tugas (100% Target Tercapai!)';
        }
      }
    }

    async function toggleWebAuto() {
      const msg = document.getElementById('autoStatusMsg');
      const limitVal = parseInt(document.getElementById('workerTargetSelect').value || '10', 10);
      const nextState = !workerState;

      msg.textContent = 'Status: Menyinkronkan perintah ke Termux...';
      try {
        const res = await fetch('/tasks/worker-toggle', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            active: nextState,
            target_tasks: limitVal,
            delay_seconds: parseInt(document.getElementById('workerDelaySelect').value || '15', 10)
          }),
        });
        const data = await res.json();
        if (!data.ok) {
          msg.textContent = 'Status: ' + (data.message || 'Gagal.');
          return;
        }
        updateWorkerUI(data.active, data.tasks_done || 0, data.target_limit || limitVal);
        msg.textContent = 'Status: ' + data.message;
      } catch (e) {
        msg.textContent = 'Status: Gangguan koneksi jaringan.';
      }
    }

    async function syncWorkerStatus() {
      try {
        const res = await fetch('/tasks/worker-status');
        const data = await res.json();
          if (data.ok) {
       // Status dipolling setiap 5 detik. Jangan timpa pilihan pengguna
       // yang sedang diubah; nilai dari server hanya dipakai saat awal.
       if (!workerSettingsTouched) {
         const target = String(data.target_limit);
         const delay = String(data.delay_seconds || 15);
         if ([...document.getElementById('workerTargetSelect').options].some(o => o.value === target)) {
           document.getElementById('workerTargetSelect').value = target;
         }
         if ([...document.getElementById('workerDelaySelect').options].some(o => o.value === delay)) {
           document.getElementById('workerDelaySelect').value = delay;
         }
       }
       updateWorkerUI(data.active, data.tasks_done, data.target_limit);
          if (!data.active && data.target_limit > 0 && data.tasks_done >= data.target_limit) {
            document.getElementById('autoStatusMsg').textContent = 'Status: Selesai! Target ' + data.target_limit + ' tugas tercapai.';
          }
        }
      } catch (e) {}
    }

    syncWorkerStatus();
    pollTimer = setInterval(() => {
      if (!document.hidden) syncWorkerStatus();
    }, 15000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) syncWorkerStatus();
    });
  </script>

  <div class="card-panel rounded-2xl p-5 space-y-3">
    <h2 class="text-sm font-bold text-white">Ambil Tugas Baru</h2>
    {% if not accounts %}
      <div class="rounded-xl bg-white/5 p-4 text-center space-y-2">
        <p class="text-xs text-slate-400">Tambahkan minimal 1 akun Instagram terlebih dahulu sebelum mengambil tugas.</p>
        <a href="{{ url_for('instagram') }}" class="inline-block px-4 py-2 rounded-xl text-xs font-bold btn-primary text-white">
          Tambah Akun Instagram
        </a>
      </div>
    {% elif not ig_services %}
      <p class="text-xs text-slate-400">Belum ada layanan Instagram yang tersedia dari API PR.SOCIAL saat ini.</p>
    {% else %}
      <form method="POST" action="{{ url_for('task_take') }}" class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}" />
        <div>
          <label for="task-account" class="block text-xs text-slate-300 mb-1">Pilih Akun Instagram</label>
          <select id="task-account" name="account_identity" class="w-full px-3.5 py-2.5 rounded-xl text-xs bg-midnight-950 border border-violet-500/25 text-white">
            <option value="ALL">🚀 Semua Akun Bebas ({{ accounts|length }} akun)</option>
            {% for account in accounts %}
              {% set is_busy = account.instagram_username|lower in busy_accounts %}
              {% set is_cooling = account.instagram_username|lower in account_cooldowns %}
              <option value="{{ account.instagram_username }}" {% if is_busy or is_cooling %}disabled{% endif %}>
                @{{ account.instagram_username }}{% if is_busy %} (Sedang ada tugas){% elif is_cooling %} (Cooldown){% endif %}
              </option>
            {% endfor %}
          </select>
        </div>
        <div>
          <label for="task-service" class="block text-xs text-slate-300 mb-1">Layanan</label>
          <select id="task-service" name="service_id" class="w-full px-3.5 py-2.5 rounded-xl text-xs bg-midnight-950 border border-violet-500/25 text-white">
            {% for srv in ig_services %}
              <option value="{{ srv.get('service_id', '') }}">
                {{ srv.get('name', 'Layanan') }} — ${{ srv.get('reward', '-') }} (Stok: {{ srv.get('available', 0) }})
              </option>
            {% endfor %}
          </select>
        </div>
        <div class="flex items-end">
          <button type="submit" class="w-full py-2.5 px-4 rounded-xl text-xs sm:text-sm font-bold btn-primary text-white">
            Ambil Tugas
          </button>
        </div>
      </form>
      <div class="mt-4 border-t border-white/10 pt-4 space-y-3">
        <div>
          <h3 class="text-xs font-bold text-white">Deteksi limit otomatis</h3>
          <p class="text-[11px] text-slate-400 mt-1">Akun otomatis masuk ruang tunggu saat PR.SOCIAL mengembalikan status account_limit atau account_paused. Akun akan dipilih kembali setelah masa tunggu berakhir.</p>
        </div>
        {% for account in accounts %}
          {% set expiry = account_cooldowns.get(account.instagram_username|lower) %}
          {% if expiry %}
            <div class="rounded-xl bg-amber-400/10 border border-amber-400/20 px-3 py-2">
              <span class="text-xs text-amber-200">@{{ account.instagram_username }} · otomatis dijeda sampai {{ expiry|int }}</span>
            </div>
          {% endif %}
        {% endfor %}
      </div>
    {% endif %}
  </div>

  <div class="card-panel rounded-2xl p-5 space-y-3">
    <div class="flex items-center justify-between gap-3">
      <div class="min-w-0">
        <h2 class="text-sm font-bold text-white">Log Sesi Ini (Respons Asli API)</h2>
        <p class="text-[10px] text-slate-400 mt-1">Log menghitung kejadian/order, bukan jumlah akun belum terkonfirmasi.</p>
      </div>
      <div class="text-right shrink-0">
        <div class="text-[11px] font-semibold text-slate-200">{{ task_log|length }} catatan</div>
        <div class="text-[10px] text-slate-400">{{ task_log|map(attribute='account')|unique|list|length }} akun unik</div>
      </div>
    </div>
    {% if task_log %}
      <div class="space-y-2">
        {% for item in task_log %}
        <div class="flex items-center justify-between gap-3 rounded-xl bg-white/[0.03] border border-white/10 px-3.5 py-2.5 text-xs">
          <div class="min-w-0">
            <div class="font-semibold text-white">Order #{{ item.order_id }} · @{{ item.account }}</div>
            <div class="text-slate-400 truncate">{{ item.message }}</div>
          </div>
          <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-violet-500/20 text-violet-300 shrink-0">{{ item.status }}</span>
        </div>
        {% endfor %}
      </div>
    {% else %}
      <p class="text-xs text-slate-400">Belum ada tugas yang dilaporkan pada sesi ini.</p>
    {% endif %}
  </div>
</div>
"""


def get_account_cooldowns():
    """Return unexpired, user-session account cooldowns keyed by lowercase username."""
    cooldowns = session.get("account_cooldowns")
    if not isinstance(cooldowns, dict):
        cooldowns = {}
    now = int(time.time())
    cleaned = {
        str(k).lower(): int(v)
        for k, v in cooldowns.items()
        if str(k).strip() and str(v).isdigit() and int(v) > now
    }
    if cleaned != cooldowns:
        session["account_cooldowns"] = cleaned
    return cleaned

def apply_automatic_account_cooldown(account, api_error):
    """Pause an account only for explicit PR.SOCIAL account-limit responses."""
    if not account or not isinstance(api_error, dict):
        return None
    error_code = str(api_error.get("error", "")).strip().lower()
    if error_code not in {"account_limit", "account_paused"}:
        return None

    try:
        retry_after = int(api_error.get("retry_after") or 0)
    except (TypeError, ValueError):
        retry_after = 0

    # Prefer PR.SOCIAL's retry_after (seconds); use a conservative 24h
    # fallback when the API does not provide a usable duration.
    cooldown_seconds = retry_after if retry_after > 0 else 24 * 3600
    cooldown_seconds = min(cooldown_seconds, 7 * 24 * 3600)
    cooldown_until = int(time.time()) + cooldown_seconds

    cooldowns = get_account_cooldowns()
    cooldowns[str(account).strip().lower()] = cooldown_until
    session["account_cooldowns"] = cooldowns
    return cooldown_seconds


def get_active_orders_map():
    orders = session.get("active_orders")
    if not isinstance(orders, dict):
        orders = {}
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
    log_entry = {
        "order_id": order_id,
        "account": account,
        "status": status,
        "message": message,
    }
    logs = session.get("task_log", [])
    logs.insert(0, log_entry)
    session["task_log"] = logs[:20]

    # Persist activity so dashboard totals survive session expiry and deployments.
    user = current_user() or {}
    if user.get("id"):
        try:
            response = db_request(
                "POST",
                "task_logs",
                json={
                    "user_id": user["id"],
                    "order_id": order_id,
                    "account_name": account,
                    "instagram_username": account,
                    "status": status,
                    "message": message,
                },
            )
            if not response.ok:
                app.logger.warning("Gagal menyimpan task log ke database: %s", response.text[:300])
        except (requests.RequestException, RuntimeError, ValueError) as error:
            app.logger.warning("Gagal menyimpan task log: %s", error)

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
        all_services = get_services(token, use_cache=True)
        ig_services = [
            s for s in all_services
            if isinstance(s, dict)
            and str(s.get("platform", "")).lower() == "instagram"
            and str(s.get("action", "")).lower() == "like"
        ]
    except (requests.RequestException, ValueError):
        flash("Gagal memuat daftar layanan dari PR.SOCIAL.")

    confirm_map = {}
    confirm_status_available = False
    try:
        names = [a["instagram_username"] for a in accounts if a.get("instagram_username")]
        if names:
            cdata = pr_get_instagram_confirm(token, usernames=names, use_cache=True)
            if isinstance(cdata, dict) and not cdata.get("error"):
                items = cdata.get("accounts") or cdata.get("confirm") or []
                if isinstance(items, list):
                    confirm_map = {
                        str(it.get("username", "")).strip().lower(): it
                        for it in items if isinstance(it, dict) and it.get("username")
                    }
                    confirm_status_available = True
    except (requests.RequestException, ValueError, RuntimeError):
        confirm_map = {}
    if not confirm_status_available and accounts:
        flash("Status konfirmasi Worker API gagal dimuat; angka konfirmasi ditandai belum tersedia dan pengambilan tugas ditahan.")

    total_ig_accounts = len([a for a in accounts if a.get("instagram_username")])
    confirmed_ig_accounts = sum(
        1 for a in accounts
        if a.get("instagram_username")
        and confirm_map.get(a["instagram_username"].strip().lower(), {}).get("state") == "confirmed"
    ) if confirm_status_available else 0
    unconfirmed_ig_accounts = max(0, total_ig_accounts - confirmed_ig_accounts) if confirm_status_available else 0
    accounts = [
        a for a in accounts
        if not confirm_status_available
        or confirm_map.get(a.get("instagram_username", "").strip().lower(), {}).get("state") != "confirmed"
    ]
    orders_map = get_active_orders_map()
    cooldowns = get_account_cooldowns()
    return page(
        TASKS_PAGE,
        active="tasks",
        accounts=accounts,
        ig_services=ig_services,
        active_orders=list(orders_map.values()),
        busy_accounts=set(orders_map.keys()),
        account_cooldowns=cooldowns,
        confirm_map=confirm_map,
        confirm_status_available=confirm_status_available,
        total_ig_accounts=total_ig_accounts,
        confirmed_ig_accounts=confirmed_ig_accounts,
        unconfirmed_ig_accounts=unconfirmed_ig_accounts,
        task_log=session.get("task_log", []),
    )


@app.route("/tasks/take", methods=["POST"])
def task_take():
    if not current_user():
        return redirect(url_for("login"))

    target_account = request.form.get("account_identity", "").strip()
    if target_account.upper() != "ALL":
        normalized_target = normalize_instagram_username(target_account)
        if not normalized_target:
            flash("Username Instagram tidak valid. Masukkan username saja tanpa URL atau spasi.")
            return redirect(url_for("tasks"))
        target_account = normalized_target
    service_id = request.form.get("service_id", "").strip()
    if not target_account or not service_id.isdigit():
        flash("Pilih akun Instagram dan layanan yang valid.")
        return redirect(url_for("tasks"))

    try:
        token = get_pr_token()
        if not token:
            flash("Hubungkan token PR.SOCIAL terlebih dahulu.")
            return redirect(url_for("connect"))

        services = get_services(token)
        selected_service = next(
            (item for item in services if str(item.get("service_id", "")) == service_id),
            None,
        )
        if not selected_service:
            flash("Layanan tidak ditemukan atau sudah tidak aktif di Worker API PR.SOCIAL.")
            return redirect(url_for("tasks"))
        if str(selected_service.get("platform", "")).lower() != "instagram":
            flash("Layanan ini bukan layanan Instagram. Pilih layanan Instagram untuk akun yang terhubung.")
            return redirect(url_for("tasks"))
        service_action = str(selected_service.get("action", "")).lower()
        if service_action != "like":
            flash("Tugas Manual hanya menerima layanan Like untuk proses konfirmasi akun.")
            return redirect(url_for("tasks"))

        local_accounts = get_instagram_accounts()
        local_names = [
            item["instagram_username"]
            for item in local_accounts
            if item.get("instagram_username")
        ]
        confirm_data = pr_get_instagram_confirm(token, usernames=local_names if target_account == "ALL" else [target_account])
        if not isinstance(confirm_data, dict) or confirm_data.get("error"):
            flash("Gagal membaca status konfirmasi PR.SOCIAL. Tidak ada tugas yang diambil; coba lagi setelah API normal.")
            return redirect(url_for("tasks"))
        confirm_rows = confirm_data.get("accounts") or []
        if not isinstance(confirm_rows, list):
            flash("Format status konfirmasi PR.SOCIAL tidak valid. Tidak ada tugas yang diambil.")
            return redirect(url_for("tasks"))
        confirm_map = {
            str(x.get("username", "")).strip().lower(): x
            for x in confirm_rows if isinstance(x, dict) and x.get("username")
        }
        if target_account != "ALL":
            confirm_item = confirm_map.get(target_account.lower())
            reason = instagram_confirmation_block_reason(confirm_item, service_action)
            if reason:
                flash(f"@{target_account}: {reason}.")
                return redirect(url_for("follow_automatic") if confirm_item and confirm_item.get("state") == "confirmed" else url_for("tasks"))
        account_map, limit_map, not_linked = get_pr_account_health(token, local_names)
        cooldowns = get_account_cooldowns()
        if target_account != "ALL":
            block_reason = get_pr_account_block_reason(
                target_account, service_action, account_map, limit_map, not_linked
            )
            if block_reason:
                flash(f"@{target_account} tidak diikutkan: {block_reason}.")
                return redirect(url_for("tasks"))

        if target_account != "ALL" and target_account.lower() in cooldowns:
            remaining = max(1, int((cooldowns[target_account.lower()] - time.time() + 59) // 60))
            flash(f"@{target_account} sedang cooldown. Coba lagi dalam sekitar {remaining} menit.")
            return redirect(url_for("tasks"))

        if target_account == "ALL":
            orders_map = get_active_orders_map()
            free_names = []
            skipped_health = []
            for item in local_accounts:
                uname = item.get("instagram_username", "")
                if not uname or uname.lower() in orders_map or uname.lower() in cooldowns:
                    continue
                block_reason = get_pr_account_block_reason(
                    uname, service_action, account_map, limit_map, not_linked
                )
                if block_reason:
                    skipped_health.append(f"@{uname}: {block_reason}")
                    continue
                confirm_item = confirm_map.get(uname.lower())
                confirm_reason = instagram_confirmation_block_reason(confirm_item, service_action)
                if confirm_reason:
                    skipped_health.append(f"@{uname}: {confirm_reason}")
                    continue
                free_names.append(uname)
            if not free_names:
                detail = (" Catatan: " + " | ".join(skipped_health[:3])) if skipped_health else ""
                flash("Tidak ada akun yang memenuhi syarat untuk layanan ini (aktif, tidak limit, dan lolos pemeriksaan Worker API)." + detail)
                return redirect(url_for("tasks"))

            got = 0
            errors = []
            for uname in free_names:
                data = pr_api_request(
                    "GET",
                    "/getOrder",
                    token,
                    params={"service_id": service_id, "account_identity": uname},
                )
                if data.get("error"):
                    cooldown_seconds = apply_automatic_account_cooldown(uname, data)
                    if cooldown_seconds is not None:
                        errors.append(
                            f"@{uname}: terkena limit dan masuk ruang tunggu "
                            f"({max(1, (cooldown_seconds + 59) // 60)} menit)."
                        )
                    else:
                        errors.append(f"@{uname}: {format_pr_error(data)}")
                    continue
                task = data.get("response") or data.get("order") or data
                order_id = task.get("id") or task.get("order_id")
                if not order_id:
                    continue
                target_url = task.get("url") or task.get("link") or ""
                privacy_status = get_explicit_target_privacy(task)
                remember_target_privacy(target_url, privacy_status)
                if privacy_status == "PRIVATE":
                    released = pr_api_request(
                        "GET", "/ignore", token,
                        params={"order_id": order_id, "account_identity": uname},
                    )
                    if released.get("error"):
                        errors.append(f"@{uname}: target privat terdeteksi, tetapi tugas gagal dilepas: {format_pr_error(released)}")
                    else:
                        errors.append(f"@{uname}: tugas target privat dilepas otomatis.")
                    continue
                set_active_order(uname, {
                    "id": order_id,
                    "service_id": service_id,
                    "service_name": task.get("service_name") or f"Service #{service_id}",
                    "account": uname,
                    "url": task.get("url") or task.get("link") or "",
                    "url_valid": is_valid_instagram_target_url(task.get("url") or task.get("link") or ""),
                    "reward": task.get("reward"),
                    "expires_at": int(time.time()) + 600,
                })
                got += 1

            msg = f"Berhasil mengambil {got} tugas untuk akun bebas yang lolos pemeriksaan Worker API."
            if skipped_health:
                errors.extend(skipped_health[:3])
            if errors:
                msg += " Catatan: " + " | ".join(errors[:2])
            flash(msg)
            return redirect(url_for("tasks"))

        data = pr_api_request(
            "GET",
            "/getOrder",
            token,
            params={"service_id": service_id, "account_identity": target_account},
        )
        if data.get("error"):
            cooldown_seconds = apply_automatic_account_cooldown(target_account, data)
            if cooldown_seconds is not None:
                flash(
                    f"@{target_account} terkena limit PR.SOCIAL dan masuk ruang tunggu "
                    f"selama sekitar {max(1, (cooldown_seconds + 59) // 60)} menit. "
                    "Akun tidak akan dipakai mengambil tugas sampai cooldown berakhir."
                )
            else:
                flash(f"@{target_account}: {format_pr_error(data)}")
            return redirect(url_for("tasks"))

        task = data.get("response") or data.get("order") or data
        order_id = task.get("id") or task.get("order_id")
        if not order_id:
            flash("Tidak ada order yang dikembalikan PR.SOCIAL.")
            return redirect(url_for("tasks"))

        target_url = task.get("url") or task.get("link") or ""
        privacy_status = get_explicit_target_privacy(task)
        remember_target_privacy(target_url, privacy_status)
        if privacy_status == "PRIVATE":
            released = pr_api_request(
                "GET", "/ignore", token,
                params={"order_id": order_id, "account_identity": target_account},
            )
            if released.get("error"):
                flash(f"Target privat terdeteksi, tetapi tugas gagal dilepas: {format_pr_error(released)}")
            else:
                flash("Target privat terdeteksi dari metadata PR.SOCIAL. Tugas dilepas otomatis.")
            return redirect(url_for("tasks"))

        set_active_order(target_account, {
            "id": order_id,
            "service_id": service_id,
            "service_name": task.get("service_name") or f"Service #{service_id}",
            "account": target_account,
            "url": task.get("url") or task.get("link") or "",
            "url_valid": is_valid_instagram_target_url(task.get("url") or task.get("link") or ""),
            "reward": task.get("reward"),
            "expires_at": int(time.time()) + 600,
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
            params={"order_id": active_order["id"], "account_identity": active_order["account"]},
        )
        if data.get("error"):
            msg = format_pr_error(data)
            append_task_log(active_order["id"], active_order["account"], "error", msg)
            flash(msg)
        else:
            status = data.get("status") or "reported"
            reward = data.get("reward")
            if reward is None:
                reward = active_order.get("reward")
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
            params={"order_id": active_order["id"], "account_identity": active_order["account"]},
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
            params={"order_id": active_order["id"], "account_identity": active_order["account"]},
        )
        if data.get("error"):
            error_code = str(data.get("error", "")).strip()
            if error_code == "order_not_taken":
                # PR.SOCIAL says this order has expired (10-minute limit) or was
                # already reported. It is no longer cancellable, so clear only
                # the stale local session entry; do not claim the cancel succeeded.
                pop_active_order(active_order["account"])
                append_task_log(
                    active_order["id"],
                    active_order["account"],
                    "kedaluwarsa",
                    "Dibersihkan dari daftar aktif lokal: PR.SOCIAL menyatakan tugas sudah kedaluwarsa atau sudah dilaporkan. Status server tidak diubah.",
                )
                flash(
                    f"Tugas #{active_order['id']} (@{active_order['account']}) sudah kedaluwarsa "
                    "atau pernah dilaporkan di PR.SOCIAL. Entri aktif lokal dibersihkan; status server tidak diubah."
                )
            else:
                flash(format_pr_error(data))
        else:
            append_task_log(active_order["id"], active_order["account"], "link rusak", "Dilaporkan via /cancel.")
            pop_active_order(active_order["account"])
            flash(f"Tugas #{active_order['id']} (@{active_order['account']}) dilaporkan sebagai link rusak (/cancel).")
    except (requests.RequestException, ValueError, RuntimeError) as error:
        flash(str(error))

    return redirect(url_for("tasks"))

@app.route("/tasks/worker-toggle", methods=["POST"])
def task_worker_toggle():
    if not current_user():
        return jsonify({"ok": False, "message": "Sesi login berakhir."}), 401

    body = request.get_json(silent=True) or {}
    try:
        target_state = bool(body.get("active", False))
        target_tasks = int(body.get("target_tasks", body.get("target_limit", 10)))
        delay_seconds = int(body.get("delay_seconds", 15))
        if target_tasks < 0 or target_tasks > 10000:
            raise ValueError("Target tugas harus antara 0 dan 10000.")
        if delay_seconds < 1 or delay_seconds > 3600:
            raise ValueError("Jeda harus antara 1 dan 3600 detik.")

        # worker_control adalah satu baris kontrol global yang dipakai worker a-Shell.
        check = db_request(
            "GET", "worker_control",
            params={"select": "is_running,target_tasks,delay_seconds,completed_tasks", "limit": "2"},
        )
        if not check.ok:
            return jsonify({"ok": False, "message": f"Gagal membaca worker_control (HTTP {check.status_code}). Periksa izin tabel/RLS."}), 400
        rows = check.json()
        if len(rows) > 1:
            return jsonify({"ok": False, "message": "worker_control berisi lebih dari satu baris. Sisakan satu baris kontrol global."}), 400

        previous_done = int(rows[0].get("completed_tasks") or 0) if rows else 0
        payload = {
            "is_running": target_state,
            "target_tasks": target_tasks,
            "delay_seconds": delay_seconds,
            "completed_tasks": 0 if target_state else previous_done,
        }
        if rows:
            # PostgREST mewajibkan filter WHERE untuk setiap PATCH.
            # worker_control dipastikan hanya memiliki satu baris kontrol global.
            current = rows[0]
            row_filter = {
                "is_running": f"eq.{str(bool(current.get('is_running', False))).lower()}",
                "target_tasks": f"eq.{int(current.get('target_tasks') or 0)}",
                "delay_seconds": f"eq.{int(current.get('delay_seconds') or 0)}",
                "completed_tasks": f"eq.{int(current.get('completed_tasks') or 0)}",
            }
            saved = db_request("PATCH", "worker_control", params=row_filter, json=payload)
        else:
            saved = db_request("POST", "worker_control", json=payload)
        if not saved.ok:
            return jsonify({"ok": False, "message": f"Gagal menyimpan worker_control (HTTP {saved.status_code}): {saved.text[:250]}"}), 400

        return jsonify({
            "ok": True,
            "active": target_state,
            "target_limit": target_tasks,
            "tasks_done": 0 if target_state else previous_done,
            "delay_seconds": delay_seconds,
            "message": "Perintah START dikirim ke Supabase." if target_state else "Perintah STOP dikirim ke Supabase.",
        })
    except (requests.RequestException, ValueError, RuntimeError) as error:
        return jsonify({"ok": False, "message": str(error)}), 500


@app.route("/tasks/worker-status", methods=["GET"])
def task_worker_status():
    if not current_user():
        return jsonify({"ok": False, "message": "Sesi login berakhir."}), 401

    try:
        resp = db_request(
            "GET", "worker_control",
            params={
                "select": "is_running,target_tasks,delay_seconds,completed_tasks,updated_at",
                "limit": "1",
            },
        )
        if not resp.ok:
            return jsonify({"ok": False, "message": f"Gagal membaca worker_control (HTTP {resp.status_code})."}), 400
        rows = resp.json()
        row = rows[0] if rows else {}
        return jsonify({
            "ok": True,
            "active": bool(row.get("is_running", False)),
            "target_limit": int(row.get("target_tasks") or 0),
            "tasks_done": int(row.get("completed_tasks") or 0),
            "delay_seconds": int(row.get("delay_seconds") or 15),
            "updated_at": row.get("updated_at"),
        })
    except (requests.RequestException, ValueError, RuntimeError) as error:
        return jsonify({"ok": False, "message": str(error)}), 500


@app.route("/tasks/auto-execute", methods=["POST"])
def task_auto_execute():
    if not current_user():
        return jsonify({"message": "Sesi login berakhir."}), 401

    body = request.get_json(silent=True) or {}
    service_id = str(body.get("service_id", "")).strip()
    target_account = str(body.get("account_identity", "ALL")).strip()
    target_account = target_account.lstrip("@")

    try:
        token = get_pr_token()
        if not token:
            return jsonify({"message": "Token PR.SOCIAL belum dihubungkan."}), 400
        if not service_id.isdigit():
            return jsonify({"message": "Pilih layanan PR.SOCIAL yang valid."}), 400

        services = get_services(token)
        selected_service = next(
            (item for item in services if str(item.get("service_id", "")) == service_id),
            None,
        )
        if not selected_service or str(selected_service.get("platform", "")).lower() != "instagram":
            return jsonify({"message": "Layanan Instagram tidak ditemukan atau tidak aktif."}), 400
        service_action = str(selected_service.get("action", "")).strip().lower()
        if service_action not in {"like", "follow"}:
            return jsonify({"message": "Bot hanya menjalankan layanan Like/Follow yang didukung."}), 400

        resp = db_request(
            "GET",
            "instagram_accounts",
            params={
                "select": "id,instagram_username,sessionid_encrypted",
                "user_id": f"eq.{current_user()['id']}",
                "limit": "10",
            },
        )
        if not resp.ok:
            return jsonify({"message": "Gagal membaca akun Instagram tersimpan."}), 400
        accounts = resp.json() or []
        if target_account.upper() != "ALL":
            target_normalized = normalize_instagram_username(target_account)
            if not target_normalized:
                return jsonify({"message": "Username Instagram tidak valid."}), 400
            accounts = [
                a for a in accounts
                if normalize_instagram_username(a.get("instagram_username")) == target_normalized
            ]

        valid_names = [
            normalize_instagram_username(a.get("instagram_username"))
            for a in accounts
        ]
        valid_names = [name for name in valid_names if name]
        if not valid_names:
            return jsonify({"message": "Tidak ada akun dengan username Instagram valid."})

        # Fail closed: do not execute any Instagram action if confirmation state cannot be read.
        confirm_data = pr_get_instagram_confirm(token, usernames=valid_names)
        if not isinstance(confirm_data, dict) or confirm_data.get("error"):
            return jsonify({"message": "Gagal membaca status konfirmasi PR.SOCIAL. Bot dihentikan agar akun yang belum terkonfirmasi tidak menjalankan tugas."}), 503
        confirm_rows = confirm_data.get("accounts") or []
        if not isinstance(confirm_rows, list):
            return jsonify({"message": "Format status konfirmasi PR.SOCIAL tidak valid. Bot dihentikan."}), 503
        confirm_map = {
            str(item.get("username", "")).strip().lower(): item
            for item in confirm_rows
            if isinstance(item, dict) and item.get("username")
        }
        cooldowns = get_account_cooldowns()
        skipped = []

        for acc in accounts:
            raw_name = acc.get("instagram_username")
            uname = normalize_instagram_username(raw_name)
            if not uname:
                skipped.append(f"identitas @{raw_name or '?'} tidak valid")
                continue

            confirm_item = confirm_map.get(uname)
            confirm_reason = instagram_confirmation_block_reason(confirm_item, service_action)
            if confirm_reason:
                skipped.append(f"@{uname}: {confirm_reason}")
                continue

            if uname in cooldowns:
                remaining = max(1, int((cooldowns[uname] - time.time() + 59) // 60))
                skipped.append(f"@{uname}: cooldown {remaining} menit")
                continue

            enc_sid = acc.get("sessionid_encrypted")
            if not enc_sid:
                skipped.append(f"@{uname}: sessionid belum tersedia")
                continue
            try:
                sid = decrypt_token(enc_sid)
            except Exception:
                skipped.append(f"@{uname}: sessionid tidak dapat dibaca")
                continue

            order_data = pr_api_request(
                "GET",
                "/getOrder",
                token,
                params={"service_id": service_id, "account_identity": uname},
            )
            if order_data.get("error"):
                error_code = str(order_data.get("error", "")).strip().lower()
                cooldown_seconds = apply_automatic_account_cooldown(uname, order_data)
                if cooldown_seconds is not None:
                    skipped.append(f"@{uname}: cooldown {max(1, (cooldown_seconds + 59) // 60)} menit")
                elif error_code == "account_not_confirmed":
                    skipped.append(f"@{uname}: belum terkonfirmasi; hanya Like pertama yang diizinkan")
                elif error_code == "flood":
                    skipped.append(f"PR.SOCIAL flood; tunggu {order_data.get('retry_after', 60)} detik")
                    break
                else:
                    skipped.append(f"@{uname}: {format_pr_error(order_data)}")
                continue

            task = order_data.get("response") or order_data.get("order") or order_data
            order_id = task.get("id") or task.get("order_id")
            target_url = task.get("url") or task.get("link") or ""
            srv_name = task.get("service_name") or ""
            if not order_id or not target_url:
                skipped.append(f"@{uname}: respons tugas tidak lengkap")
                continue

            ig_status, ig_msg = execute_instagram_session(sid, target_url, srv_name)
            if ig_status == "OK":
                chk = pr_api_request(
                    "GET",
                    "/check",
                    token,
                    params={"order_id": order_id, "account_identity": uname},
                )
                if chk.get("error"):
                    error_code = str(chk.get("error", "")).strip().lower()
                    if error_code == "order_not_taken":
                        append_task_log(order_id, uname, "kedaluwarsa", format_pr_error(chk))
                    else:
                        append_task_log(order_id, uname, "gagal check", format_pr_error(chk))
                    return jsonify({"message": f"Order #{order_id} (@{uname}): {format_pr_error(chk)}", "reload": True})
                reward = chk.get("reward")
                if reward is None:
                    reward = task.get("reward")
                check_status = str(chk.get("status") or "completed").strip().lower()
                if check_status in {"on_check", "pending", "checking", "reported", "queued", "processing"}:
                    log_status = "on_check"
                    ok_m = "Menunggu pemeriksaan PR.SOCIAL" + (f" · Pending: ${reward}" if reward is not None else "")
                else:
                    log_status = "selesai"
                    ok_m = "Terverifikasi (/check)" + (f" · +${reward}" if reward is not None else "")
                append_task_log(order_id, uname, log_status, ok_m)
                return jsonify({"message": f"Order #{order_id} (@{uname}) {ok_m}", "reload": True})
            if ig_status == "BROKEN":
                pr_api_request("GET", "/cancel", token, params={"order_id": order_id, "account_identity": uname})
                append_task_log(order_id, uname, "link rusak", "Dilaporkan via /cancel.")
                return jsonify({"message": f"Order #{order_id} (@{uname}): link rusak (/cancel).", "reload": True})

            pr_api_request("GET", "/ignore", token, params={"order_id": order_id, "account_identity": uname})
            append_task_log(order_id, uname, "error ig", ig_msg)
            return jsonify({"message": f"Order #{order_id} (@{uname}): {ig_msg}", "reload": True})

        message = "Tidak ada tugas yang dijalankan. " + ("; ".join(skipped[:4]) if skipped else "Menunggu antrean tugas.")
        return jsonify({"message": message})
    except Exception as e:
        return jsonify({"message": f"Error: {str(e)}"}), 500


# ==================================================
# INSTAGRAM SESSIONID LOGIN (AUTO-DETECT USERNAME)
# ==================================================

def verify_and_get_ig_username(raw_sessionid):
    from urllib.parse import unquote
    sessionid = unquote((raw_sessionid or "").strip())
    if not sessionid or len(sessionid) < 20:
        return False, "Format sessionid tidak valid atau terlalu pendek."

    sess = requests.Session()
    sess.cookies.set("sessionid", sessionid, domain=".instagram.com")
    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        "X-IG-App-ID": "936619743392459",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://instagram.com",
    }
    try:
        r = sess.get("https://instagram.com", headers=headers, timeout=20)
        if r.status_code == 200 and "application/json" in r.headers.get("Content-Type", ""):
            data = r.json()
            username = (data.get("form_data") or {}).get("username", "").strip()
            if username:
                return True, username
        return False, "Username tidak terbaca otomatis (IP Vercel dibatasi IG). Silakan isi username secara manual."
    except Exception as e:
        return False, f"Gagal terhubung ke Instagram: {e}"


def save_instagram_session(user_id, raw_sessionid, manual_username=""):
    from urllib.parse import unquote
    sessionid = unquote((raw_sessionid or "").strip())
    if not sessionid:
        return False, "SessionID Instagram wajib diisi."

    username = (manual_username or "").strip().lstrip("@")
    if not username:
        ok, res = verify_and_get_ig_username(sessionid)
        if not ok:
            return False, res
        username = res

    existing = db_request(
        "GET",
        "instagram_accounts",
        params={"select": "id,instagram_username", "user_id": f"eq.{user_id}", "limit": "10"},
    )
    if not existing.ok:
        existing.raise_for_status()

    accounts = existing.json()
    encrypted_sess = encrypt_token(sessionid) if "encrypt_token" in globals() else sessionid

    for item in accounts:
        if item.get("instagram_username", "").lower() == username.lower():
            upd = db_request(
                "PATCH",
                "instagram_accounts",
                params={"id": f"eq.{item['id']}"},
                json={"encrypted_sessionid": encrypted_sess},
            )
            if not upd.ok:
                upd.raise_for_status()
            return True, f"SessionID untuk @{username} berhasil diperbarui!"

    if len(accounts) >= 10:
        return False, "Maksimal 10 akun Instagram per pengguna."

    saved = db_request(
        "POST",
        "instagram_accounts",
        json={
            "user_id": user_id,
            "instagram_username": username,
            "profile_url": f"https://instagram.com{username}/",
            "encrypted_sessionid": encrypted_sess,
        },
    )
    if not saved.ok:
        saved.raise_for_status()
    return True, f"Akun @{username} berhasil dihubungkan!"


@app.route("/auth/instagram", methods=["GET", "POST"])
def instagram_oauth_start():
    if not current_user():
        return redirect(url_for("login"))
    # Ini hanya tautan ke halaman login Instagram, bukan OAuth atau penautan sesi.
    return redirect("https://www.instagram.com/accounts/login/")



# ==================================================
# APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
    )