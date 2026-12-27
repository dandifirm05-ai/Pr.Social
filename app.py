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
# HTML LAYOUT (MOBILE-FIRST NEON INDIGO UI)
# ==================================================

BASE = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>PR.SOCIAL Manager</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<script src="https://unpkg.com/lucide@0.460.0/dist/umd/lucide.min.js"></script>
<style>
  :root {
    --bg: #090b1a;
    --sidebar: #0d1026;
    --card: #141936;
    --card-deep: #0f132b;
    --border: rgba(139, 92, 246, 0.20);
    --text: #f8fafc;
    --muted: #94a3b8;
    --violet: #7c3aed;
    --indigo: #6366f1;
    --emerald: #10b981;
    --rose: #ef4444;
    --amber: #f59e0b;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body {
    margin: 0;
    padding: 0;
    background:
      radial-gradient(ellipse 80% 45% at 85% -5%, rgba(124, 58, 237, 0.24), transparent 60%),
      radial-gradient(ellipse 55% 40% at 10% 10%, rgba(59, 130, 246, 0.14), transparent 55%),
      var(--bg);
    color: var(--text);
    font-family: 'Inter', system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
  }
  a { color: #a78bfa; text-decoration: none; }
  a:hover { color: #c4b5fd; }

  /* ---------- AUTH SHELL ---------- */
  .auth-wrap {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 18px;
  }
  .auth-card {
    width: 100%;
    max-width: 420px;
    background: linear-gradient(180deg, rgba(22, 27, 60, 0.94), rgba(14, 17, 40, 0.98));
    border: 1px solid var(--border);
    border-radius: 24px;
    padding: 28px 24px;
    box-shadow: 0 24px 60px -20px rgba(0, 0, 0, 0.7);
  }
  .brand-row {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .brand-icon {
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #8b5cf6, #4f46e5);
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 8px 20px -6px rgba(124, 58, 237, 0.75);
    flex-shrink: 0;
  }
  .brand-title { font-size: 16px; font-weight: 800; color: #fff; line-height: 1.1; }
  .brand-sub { font-size: 11px; color: #c4b5fd; font-weight: 500; }

  /* ---------- APP SHELL ---------- */
  .app-shell { display: flex; min-height: 100vh; }
  .sidebar {
    display: none;
    width: 248px;
    flex-shrink: 0;
    background: linear-gradient(180deg, #0d1026 0%, #090b1a 100%);
    border-right: 1px solid rgba(139, 92, 246, 0.16);
    padding: 20px 14px;
    flex-direction: column;
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
  }
  @media (min-width: 1024px) {
    .sidebar { display: flex; }
  }
  .profile-box {
    text-align: center;
    padding: 18px 8px 16px;
    margin: 14px 0 12px;
    border-top: 1px solid rgba(255,255,255,0.06);
    border-bottom: 1px solid rgba(255,255,255,0.06);
  }
  .avatar-ring {
    width: 60px;
    height: 60px;
    margin: 0 auto 10px;
    border-radius: 50%;
    padding: 2px;
    background: linear-gradient(135deg, #8b5cf6, #3b82f6);
  }
  .avatar-inner {
    width: 100%;
    height: 100%;
    border-radius: 50%;
    background: #171c3d;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 18px;
    color: #fff;
  }
  .profile-name {
    font-size: 12px;
    font-weight: 700;
    color: #fff;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .profile-online {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11px;
    color: #34d399;
    margin-top: 4px;
    font-weight: 500;
  }
  .dot-green {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #10b981;
    box-shadow: 0 0 8px rgba(16,185,129,0.8);
  }
  .nav-list { display: flex; flex-direction: column; gap: 4px; flex: 1; }
  .nav-link {
    display: flex;
    align-items: center;
    gap: 11px;
    padding: 10px 13px;
    border-radius: 12px;
    font-size: 13px;
    font-weight: 600;
    color: #cbd5e1;
    transition: background .15s, color .15s;
  }
  .nav-link:hover { background: rgba(255,255,255,0.06); color: #fff; }
  .nav-link.active {
    background: linear-gradient(90deg, #7c3aed 0%, #6366f1 100%);
    color: #fff;
    box-shadow: 0 6px 18px -6px rgba(124, 58, 237, 0.8);
  }
  .nav-badge {
    margin-left: auto;
    background: rgba(255,255,255,0.12);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
  }
  .logout-side {
    margin-top: 14px;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 10px;
    border-radius: 12px;
    border: 1px solid rgba(255,255,255,0.12);
    color: #e2e8f0;
    font-size: 13px;
    font-weight: 600;
  }
  .logout-side:hover { background: rgba(239, 68, 68, 0.14); border-color: rgba(239,68,68,0.4); color: #fca5a5; }

  .promo-box {
    margin-top: 14px;
    padding: 16px 12px;
    border-radius: 16px;
    background: linear-gradient(155deg, #6d28d9 0%, #4c1d95 55%, #312e81 100%);
    border: 1px solid rgba(196, 181, 253, 0.25);
    text-align: center;
  }
  .promo-title { font-size: 12px; font-weight: 800; color: #fff; line-height: 1.35; }
  .promo-desc { font-size: 10px; color: #ede9fe; opacity: .85; margin-top: 5px; line-height: 1.4; }

  /* ---------- MAIN COLUMN ---------- */
  .main-col { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  .topbar {
    position: sticky;
    top: 0;
    z-index: 30;
    height: 62px;
    padding: 0 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    background: rgba(9, 11, 26, 0.84);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid rgba(139, 92, 246, 0.15);
  }
  @media (min-width: 1024px) {
    .topbar { padding: 0 28px; }
  }
  .topbar-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .hamburger {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    border-radius: 10px;
    border: 1px solid rgba(255,255,255,0.12);
    background: rgba(255,255,255,0.04);
    color: #fff;
    cursor: pointer;
    padding: 0;
    margin: 0;
  }
  @media (min-width: 1024px) {
    .hamburger { display: none; }
    .topbar-brand-mobile { display: none !important; }
  }
  .user-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 5px 12px 5px 5px;
    border-radius: 999px;
    background: rgba(22, 27, 60, 0.92);
    border: 1px solid rgba(139, 92, 246, 0.25);
    color: #fff;
    font-size: 12px;
    font-weight: 600;
    max-width: 210px;
  }
  .user-pill-dot {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: linear-gradient(135deg, #8b5cf6, #3b82f6);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 800;
    flex-shrink: 0;
  }
  .user-pill-text {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .content {
    width: 100%;
    max-width: 1060px;
    margin: 0 auto;
    padding: 20px 16px 96px;
  }
  @media (min-width: 1024px) {
    .content { padding: 26px 28px 36px; }
  }

  /* ---------- CARDS & UI ---------- */
  .card {
    background: linear-gradient(180deg, rgba(22, 27, 60, 0.92) 0%, rgba(16, 20, 46, 0.96) 100%);
    border: 1px solid var(--border);
    border-radius: 20px;
    padding: 18px;
    margin-bottom: 16px;
    box-shadow: 0 12px 30px -16px rgba(0, 0, 0, 0.65);
  }
  @media (min-width: 640px) {
    .card { padding: 22px; border-radius: 22px; }
  }
  .page-heading { margin: 0; font-size: 22px; font-weight: 800; letter-spacing: -0.02em; color: #fff; }
  .page-sub { margin: 5px 0 18px; font-size: 13px; color: var(--muted); }
  .card-title { margin: 0; font-size: 15px; font-weight: 700; color: #fff; display: flex; align-items: center; gap: 8px; }
  .small { color: var(--muted); font-size: 12px; line-height: 1.5; }

  /* KPI Grid (2x2 on mobile, 4 cols on desktop) */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 12px;
    margin-bottom: 16px;
  }
  @media (min-width: 1024px) {
    .kpi-grid { grid-template-columns: repeat(4, 1fr); gap: 14px; }
  }
  .kpi {
    border-radius: 18px;
    padding: 14px;
    display: flex;
    align-items: center;
    gap: 12px;
    color: #fff;
    min-width: 0;
    transition: transform .12s, filter .15s;
  }
  .kpi:hover { filter: brightness(1.06); transform: translateY(-1px); color: #fff; }
  .kpi-blue { background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 50%, #3730a3 100%); box-shadow: 0 10px 24px -10px rgba(37,99,235,0.65); }
  .kpi-green { background: linear-gradient(135deg, #10b981 0%, #059669 52%, #047857 100%); box-shadow: 0 10px 24px -10px rgba(16,185,129,0.65); }
  .kpi-purple { background: linear-gradient(135deg, #8b5cf6 0%, #7c3aed 52%, #5b21b6 100%); box-shadow: 0 10px 24px -10px rgba(124,58,237,0.65); }
  .kpi-gold { background: linear-gradient(135deg, #f59e0b 0%, #d97706 58%, #b45309 100%); box-shadow: 0 10px 24px -10px rgba(245,158,11,0.6); }
  .kpi-icon {
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: rgba(255,255,255,0.2);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .kpi-label { font-size: 11px; font-weight: 500; opacity: .92; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kpi-val { font-size: 20px; font-weight: 800; line-height: 1.15; margin-top: 2px; }
  .kpi-sub { font-size: 10px; opacity: .85; margin-top: 1px; }

  /* Two-column dashboard grid */
  .grid-2 {
    display: grid;
    grid-template-columns: 1fr;
    gap: 16px;
    margin-bottom: 16px;
  }
  @media (min-width: 1024px) {
    .grid-2 { grid-template-columns: 7fr 5fr; }
    .grid-2 .card { margin-bottom: 0; }
  }

  /* Forms & Buttons */
  label.field-label { display: block; font-size: 12px; font-weight: 600; color: #cbd5e1; margin: 10px 0 6px; }
  input[type="text"], input[type="email"], input[type="password"], select {
    width: 100%;
    padding: 12px 14px;
    border-radius: 12px;
    border: 1px solid rgba(139, 92, 246, 0.28);
    background: #0b0e21;
    color: #fff;
    font-size: 14px;
    font-family: inherit;
    outline: none;
    margin: 0 0 6px;
  }
  input:focus, select:focus {
    border-color: #8b5cf6;
    box-shadow: 0 0 0 3px rgba(139, 92, 246, 0.22);
  }
  button, .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    padding: 12px 16px;
    margin-top: 8px;
    border-radius: 12px;
    border: 0;
    background: linear-gradient(90deg, #7c3aed 0%, #6366f1 100%);
    color: #fff;
    font-size: 14px;
    font-weight: 700;
    font-family: inherit;
    cursor: pointer;
    box-shadow: 0 8px 20px -6px rgba(124, 58, 237, 0.7);
    transition: filter .15s, transform .1s;
    text-decoration: none;
  }
  button:hover, .btn:hover { filter: brightness(1.08); color: #fff; }
  button:active, .btn:active { transform: scale(0.98); }
  .btn-secondary {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.14);
    box-shadow: none;
    color: #e2e8f0;
  }
  .btn-danger {
    background: linear-gradient(90deg, #dc2626, #b91c1c);
    box-shadow: 0 8px 18px -6px rgba(220, 38, 38, 0.55);
  }
  .btn-sm { width: auto; padding: 8px 13px; font-size: 12px; margin-top: 0; border-radius: 10px; }

  .exec-row {
    display: grid;
    grid-template-columns: 1fr;
    gap: 10px;
    margin-top: 14px;
    align-items: end;
  }
  @media (min-width: 700px) {
    .exec-row { grid-template-columns: 1fr 1fr auto; }
    .exec-row .btn { width: auto; min-width: 180px; margin-top: 0; }
  }
  .exec-status-box {
    margin-top: 14px;
    padding: 14px;
    border-radius: 14px;
    background: rgba(9, 11, 26, 0.72);
    border: 1px solid rgba(139, 92, 246, 0.2);
  }

  /* Badges */
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    white-space: nowrap;
  }
  .pill-green { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }
  .pill-amber { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.3); }
  .pill-violet { background: rgba(139, 92, 246, 0.16); color: #c4b5fd; border: 1px solid rgba(139, 92, 246, 0.3); }

  /* Instagram rows */
  .ig-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 11px 12px;
    border-radius: 14px;
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.06);
    margin-top: 8px;
  }
  .ig-icon {
    width: 34px;
    height: 34px;
    border-radius: 10px;
    background: radial-gradient(circle at 30% 107%, #fdf497 0%, #fd5949 45%, #d6249f 60%, #285AEB 90%);
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    flex-shrink: 0;
  }
  .instagram-login {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    width: 100%;
    padding: 15px 18px;
    border-radius: 16px;
    background: linear-gradient(110deg, #833ab4, #c13584, #e1306c, #f77737);
    color: #fff;
    font-size: 14px;
    font-weight: 700;
    box-shadow: 0 10px 24px -8px rgba(193, 53, 132, 0.5);
    margin-bottom: 16px;
  }
  .instagram-login:hover { filter: brightness(1.08); color: #fff; }

  /* Alerts */
  .alert {
    padding: 12px 14px;
    border-radius: 14px;
    background: rgba(124, 58, 237, 0.16);
    border: 1px solid rgba(139, 92, 246, 0.35);
    color: #f5f3ff;
    font-size: 13px;
    font-weight: 500;
    margin-bottom: 14px;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  /* Table & responsive cards */
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th {
    text-align: left;
    color: var(--muted);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: .04em;
    padding: 10px 12px;
    border-bottom: 1px solid rgba(255,255,255,0.08);
  }
  td {
    padding: 12px;
    border-bottom: 1px solid rgba(255,255,255,0.05);
    color: #e2e8f0;
  }
  tr:last-child td { border-bottom: 0; }
  @media (max-width: 640px) {
    .srv-desktop { display: none; }
    .srv-mobile { display: flex !important; flex-direction: column; gap: 10px; }
  }
  .srv-mobile { display: none; }
  .srv-card {
    padding: 14px;
    border-radius: 14px;
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.07);
  }

  /* Empty state */
  .empty-box {
    text-align: center;
    padding: 26px 16px;
    border-radius: 16px;
    border: 1px dashed rgba(139, 92, 246, 0.3);
    background: rgba(9, 11, 26, 0.45);
  }

  /* Mobile Drawer */
  .drawer-overlay {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.65);
    backdrop-filter: blur(4px);
    z-index: 50;
  }
  .drawer-overlay.open { display: block; }
  .drawer {
    position: fixed;
    top: 0; left: 0; bottom: 0;
    width: 270px;
    max-width: 82vw;
    background: linear-gradient(180deg, #0d1026 0%, #090b1a 100%);
    border-right: 1px solid rgba(139, 92, 246, 0.22);
    padding: 18px 14px;
    z-index: 55;
    display: flex;
    flex-direction: column;
    overflow-y: auto;
    transform: translateX(-100%);
    transition: transform .22s ease-out;
  }
  .drawer.open { transform: translateX(0); }

  /* Mobile Bottom Nav Dock */
  .bottom-nav {
    position: fixed;
    bottom: 0; left: 0; right: 0;
    height: 66px;
    background: rgba(9, 11, 26, 0.94);
    backdrop-filter: blur(18px);
    border-top: 1px solid rgba(139, 92, 246, 0.22);
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    z-index: 40;
  }
  @media (min-width: 1024px) {
    .bottom-nav { display: none; }
  }
  .bnav-item {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    font-size: 10px;
    font-weight: 600;
    color: #94a3b8;
  }
  .bnav-item.active { color: #a78bfa; }

  .footer {
    margin-top: 16px;
    padding-top: 14px;
    border-top: 1px solid rgba(255,255,255,0.07);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 11px;
    color: #64748b;
  }
</style>
</head>
<body>

{% if show_shell %}
<div class="drawer-overlay" id="drawerOverlay"></div>
<aside class="drawer" id="mobileDrawer">
  <div style="display:flex;align-items:center;justify-content:space-between;">
    <div class="brand-row">
      <div class="brand-icon">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="white">
          <rect x="3" y="12" width="4" height="9" rx="1.5"/>
          <rect x="10" y="7" width="4" height="14" rx="1.5"/>
          <rect x="17" y="3" width="4" height="18" rx="1.5"/>
        </svg>
      </div>
      <div>
        <div class="brand-title">PR.SOCIAL</div>
        <div class="brand-sub">Manager</div>
      </div>
    </div>
    <button type="button" id="drawerClose" class="hamburger" style="display:flex;" aria-label="Tutup menu">
      <i data-lucide="x" style="width:18px;height:18px;"></i>
    </button>
  </div>

  <div class="profile-box">
    <div class="avatar-ring"><div class="avatar-inner">{{ user_initial }}</div></div>
    <div class="profile-name">{{ user_email }}</div>
    <div class="profile-online"><span class="dot-green"></span> Online</div>
  </div>

  <nav class="nav-list">
    <a href="{{ url_for('dashboard') }}" class="nav-link {% if active == 'dashboard' %}active{% endif %}">
      <i data-lucide="home" style="width:17px;height:17px;"></i> Dashboard
    </a>
    <a href="{{ url_for('instagram') }}" class="nav-link {% if active == 'instagram' %}active{% endif %}">
      <i data-lucide="instagram" style="width:17px;height:17px;"></i> Akun Instagram
    </a>
    <a href="{{ url_for('services') }}" class="nav-link {% if active == 'services' %}active{% endif %}">
      <i data-lucide="layers" style="width:17px;height:17px;"></i> Layanan & Reward
    </a>
    <a href="{{ url_for('connect') }}" class="nav-link {% if active == 'connect' %}active{% endif %}">
      <i data-lucide="plug-zap" style="width:17px;height:17px;"></i> Hubungkan API
    </a>
  </nav>

  <a href="{{ url_for('logout') }}" class="logout-side">
    <i data-lucide="log-out" style="width:16px;height:16px;"></i> Keluar
  </a>

  <div class="promo-box">
    <div style="font-size:22px;margin-bottom:4px;">🏆</div>
    <div class="promo-title">Kerja Hari Ini<br>Dapatkan Reward!</div>
    <div class="promo-desc">Pantau layanan nyata & reward dalam USD.</div>
  </div>
</aside>

<div class="app-shell">
  <aside class="sidebar">
    <div class="brand-row">
      <div class="brand-icon">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="white">
          <rect x="3" y="12" width="4" height="9" rx="1.5"/>
          <rect x="10" y="7" width="4" height="14" rx="1.5"/>
          <rect x="17" y="3" width="4" height="18" rx="1.5"/>
        </svg>
      </div>
      <div>
        <div class="brand-title">PR.SOCIAL</div>
        <div class="brand-sub">Manager</div>
      </div>
    </div>

    <div class="profile-box">
      <div class="avatar-ring"><div class="avatar-inner">{{ user_initial }}</div></div>
      <div class="profile-name">{{ user_email }}</div>
      <div class="profile-online"><span class="dot-green"></span> Online</div>
    </div>

    <nav class="nav-list">
      <a href="{{ url_for('dashboard') }}" class="nav-link {% if active == 'dashboard' %}active{% endif %}">
        <i data-lucide="home" style="width:17px;height:17px;"></i> Dashboard
      </a>
      <a href="{{ url_for('instagram') }}" class="nav-link {% if active == 'instagram' %}active{% endif %}">
        <i data-lucide="instagram" style="width:17px;height:17px;"></i> Akun Instagram
      </a>
      <a href="{{ url_for('services') }}" class="nav-link {% if active == 'services' %}active{% endif %}">
        <i data-lucide="layers" style="width:17px;height:17px;"></i> Layanan & Reward
      </a>
      <a href="{{ url_for('connect') }}" class="nav-link {% if active == 'connect' %}active{% endif %}">
        <i data-lucide="plug-zap" style="width:17px;height:17px;"></i> Hubungkan API
      </a>
    </nav>

    <a href="{{ url_for('logout') }}" class="logout-side">
      <i data-lucide="log-out" style="width:16px;height:16px;"></i> Keluar
    </a>

    <div class="promo-box">
      <div style="font-size:22px;margin-bottom:4px;">🏆</div>
      <div class="promo-title">Kerja Hari Ini<br>Dapatkan Reward!</div>
      <div class="promo-desc">Pantau layanan nyata & reward dalam USD.</div>
    </div>
  </aside>

  <div class="main-col">
    <header class="topbar">
      <div class="topbar-left">
        <button type="button" id="drawerOpen" class="hamburger" aria-label="Buka menu">
          <i data-lucide="menu" style="width:19px;height:19px;"></i>
        </button>
        <div class="brand-row topbar-brand-mobile">
          <div class="brand-icon" style="width:32px;height:32px;border-radius:9px;">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="white">
              <rect x="3" y="12" width="4" height="9" rx="1.5"/>
              <rect x="10" y="7" width="4" height="14" rx="1.5"/>
              <rect x="17" y="3" width="4" height="18" rx="1.5"/>
            </svg>
          </div>
          <div>
            <div class="brand-title" style="font-size:14px;">PR.SOCIAL</div>
            <div class="brand-sub" style="font-size:10px;">Manager</div>
          </div>
        </div>
      </div>

      <a href="{{ url_for('connect') }}" class="user-pill">
        <span class="user-pill-dot">{{ user_initial }}</span>
        <span class="user-pill-text">{{ user_short }}</span>
      </a>
    </header>

    <main class="content">
      {% for message in messages %}
      <div class="alert">
        <i data-lucide="info" style="width:16px;height:16px;color:#c4b5fd;flex-shrink:0;"></i>
        <span>{{ message }}</span>
      </div>
      {% endfor %}

      {{ body }}

      <div class="footer">
        <span>PR.SOCIAL Manager v1.0.0</span>
        <span style="display:inline-flex;align-items:center;gap:5px;">
          Powered by PR.SOCIAL • Secure with Supabase
          <i data-lucide="shield-check" style="width:14px;height:14px;color:#10b981;"></i>
        </span>
      </div>
    </main>
  </div>
</div>

<nav class="bottom-nav">
  <a href="{{ url_for('dashboard') }}" class="bnav-item {% if active == 'dashboard' %}active{% endif %}">
    <i data-lucide="home" style="width:19px;height:19px;"></i>
    <span>Dashboard</span>
  </a>
  <a href="{{ url_for('instagram') }}" class="bnav-item {% if active == 'instagram' %}active{% endif %}">
    <i data-lucide="instagram" style="width:19px;height:19px;"></i>
    <span>Akun</span>
  </a>
  <a href="{{ url_for('services') }}" class="bnav-item {% if active == 'services' %}active{% endif %}">
    <i data-lucide="layers" style="width:19px;height:19px;"></i>
    <span>Layanan</span>
  </a>
  <a href="{{ url_for('connect') }}" class="bnav-item {% if active == 'connect' %}active{% endif %}">
    <i data-lucide="plug-zap" style="width:19px;height:19px;"></i>
    <span>API</span>
  </a>
</nav>

{% else %}
<div class="auth-wrap">
  <div class="auth-card">
    <div class="brand-row" style="margin-bottom:22px;">
      <div class="brand-icon">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="white">
          <rect x="3" y="12" width="4" height="9" rx="1.5"/>
          <rect x="10" y="7" width="4" height="14" rx="1.5"/>
          <rect x="17" y="3" width="4" height="18" rx="1.5"/>
        </svg>
      </div>
      <div>
        <div class="brand-title">PR.SOCIAL Manager</div>
        <div class="brand-sub">Dashboard pemantauan layanan</div>
      </div>
    </div>

    {% for message in messages %}
    <div class="alert">
      <i data-lucide="info" style="width:16px;height:16px;color:#c4b5fd;flex-shrink:0;"></i>
      <span>{{ message }}</span>
    </div>
    {% endfor %}

    {{ body }}
  </div>
</div>
{% endif %}

<script>
  if (typeof lucide !== 'undefined') lucide.createIcons();
  const drawer = document.getElementById('mobileDrawer');
  const overlay = document.getElementById('drawerOverlay');
  const openBtn = document.getElementById('drawerOpen');
  const closeBtn = document.getElementById('drawerClose');
  function closeDrawer() {
    if (drawer) drawer.classList.remove('open');
    if (overlay) overlay.classList.remove('open');
  }
  if (openBtn) openBtn.addEventListener('click', () => {
    drawer.classList.add('open');
    overlay.classList.add('open');
  });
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
    user_short = email.split("@")[0] if "@" in email else (email or "Akun")
    user_initial = (user_short[:2] if user_short else "PR").upper()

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
        user_short=user_short,
        user_initial=user_initial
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
<h2 style="margin:0 0 4px;font-size:18px;font-weight:800;color:#fff;">Masuk</h2>
<p class="small" style="margin:0 0 18px;">Masuk ke dashboard akun PR.SOCIAL kamu.</p>

<form method="POST">
  <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
  <label class="field-label">Email</label>
  <input name="email" type="email" placeholder="nama@email.com" required>
  <label class="field-label">Password</label>
  <input name="password" type="password" placeholder="Masukkan password" required>
  <button type="submit" style="margin-top:14px;">Login Sekarang</button>
</form>

<p class="small" style="text-align:center;margin-top:16px;">
  Belum punya akun?
  <a href="{{ url_for('register') }}" style="font-weight:700;">Daftar di sini</a>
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
<h2 style="margin:0 0 4px;font-size:18px;font-weight:800;color:#fff;">Buat Akun</h2>
<p class="small" style="margin:0 0 18px;">Daftar untuk mulai mengelola layanan PR.SOCIAL.</p>

<form method="POST">
  <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
  <label class="field-label">Email</label>
  <input name="email" type="email" placeholder="nama@email.com" required>
  <label class="field-label">Password</label>
  <input name="password" type="password" placeholder="Minimal 6 karakter" minlength="6" required>
  <button type="submit" style="margin-top:14px;">Daftar</button>
</form>

<p class="small" style="text-align:center;margin-top:16px;">
  Sudah punya akun?
  <a href="{{ url_for('login') }}" style="font-weight:700;">Login</a>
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
<h1 class="page-heading">Selamat Datang, {{ short_name }}! 👋</h1>
<p class="page-sub">Kelola akun Instagram, pantau layanan, dan cek reward USD dari PR.SOCIAL.</p>

<!-- 4 Gradient KPI Cards -->
<div class="kpi-grid">
  <a href="{{ url_for('instagram') }}" class="kpi kpi-blue">
    <div class="kpi-icon"><i data-lucide="instagram" style="width:20px;height:20px;"></i></div>
    <div style="min-width:0;">
      <div class="kpi-label">Akun Instagram</div>
      <div class="kpi-val">{{ accounts|length }}</div>
      <div class="kpi-sub">Dari maks 10</div>
    </div>
  </a>

  <a href="{{ url_for('connect') }}" class="kpi kpi-green">
    <div class="kpi-icon"><i data-lucide="shield-check" style="width:20px;height:20px;"></i></div>
    <div style="min-width:0;">
      <div class="kpi-label">Koneksi API</div>
      <div class="kpi-val">{{ 'Aktif' if connected else 'Belum' }}</div>
      <div class="kpi-sub">{{ 'Token tersimpan' if connected else 'Perlu token' }}</div>
    </div>
  </a>

  <a href="{{ url_for('services') }}" class="kpi kpi-purple">
    <div class="kpi-icon"><i data-lucide="clock" style="width:20px;height:20px;"></i></div>
    <div style="min-width:0;">
      <div class="kpi-label">Tugas Selesai</div>
      <div class="kpi-val">—</div>
      <div class="kpi-sub">Belum tercatat</div>
    </div>
  </a>

  <a href="{{ url_for('services') }}" class="kpi kpi-gold">
    <div class="kpi-icon"><i data-lucide="star" style="width:20px;height:20px;"></i></div>
    <div style="min-width:0;">
      <div class="kpi-label">Total Reward</div>
      <div class="kpi-val">—</div>
      <div class="kpi-sub">USD nyata</div>
    </div>
  </a>
</div>

<!-- Koneksi & Akses Cepat Layanan -->
<div class="card">
  <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;">
    <div>
      <h2 class="card-title"><span>⚡</span> Koneksi & Layanan PR.SOCIAL</h2>
      <p class="small" style="margin:4px 0 0;">Periksa daftar layanan aktif beserta reward USD langsung dari API PR.SOCIAL.</p>
    </div>
    {% if connected %}
    <span class="pill pill-green"><span class="dot-green"></span> Token Tersimpan</span>
    {% else %}
    <span class="pill pill-amber">Token Belum Terhubung</span>
    {% endif %}
  </div>

  <div class="exec-status-box">
    {% if connected %}
    <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
      <div>
        <div style="font-size:13px;font-weight:700;color:#34d399;">● Token API berhasil tersimpan & terenkripsi</div>
        <div class="small" style="margin-top:3px;">Kamu bisa membuka katalog layanan untuk melihat reward USD terbaru.</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <a href="{{ url_for('services') }}" class="btn btn-sm">
          <i data-lucide="layers" style="width:15px;height:15px;"></i>
          Lihat Layanan & Reward
        </a>
        <a href="{{ url_for('connect') }}" class="btn btn-secondary btn-sm">
          Kelola Token
        </a>
      </div>
    </div>
    {% else %}
    <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
      <div>
        <div style="font-size:13px;font-weight:700;color:#fbbf24;">Belum ada token PR.SOCIAL yang tersimpan</div>
        <div class="small" style="margin-top:3px;">Hubungkan token API kamu terlebih dahulu untuk memuat daftar layanan.</div>
      </div>
      <a href="{{ url_for('connect') }}" class="btn btn-sm">
        <i data-lucide="plug-zap" style="width:15px;height:15px;"></i>
        Hubungkan Token Sekarang
      </a>
    </div>
    {% endif %}
  </div>
</div>

<!-- Middle Two Columns: Akun Instagram & Reward -->
<div class="grid-2">
  <div class="card">
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
      <h3 class="card-title"><i data-lucide="instagram" style="width:16px;height:16px;color:#a78bfa;"></i> Akun Instagram Anda</h3>
      <a href="{{ url_for('instagram') }}" style="font-size:12px;font-weight:600;">Lihat Semua →</a>
    </div>

    {% if accounts %}
      {% for account in accounts[:4] %}
      <div class="ig-row">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          <div class="ig-icon"><i data-lucide="instagram" style="width:16px;height:16px;"></i></div>
          <span style="font-size:13px;font-weight:700;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">@{{ account.instagram_username }}</span>
        </div>
        <span class="pill pill-green">Aktif</span>
      </div>
      {% endfor %}
    {% else %}
      <div class="empty-box" style="margin-top:10px;">
        <p class="small" style="margin:0 0 10px;">Belum ada akun Instagram yang ditambahkan.</p>
        <a href="{{ url_for('instagram') }}" class="btn btn-sm">+ Tambah Akun</a>
      </div>
    {% endif %}
  </div>

  <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:12px;">
    <div style="min-width:0;">
      <div class="card-title" style="margin-bottom:10px;">
        <span style="width:28px;height:28px;border-radius:8px;background:rgba(16,185,129,0.16);color:#34d399;display:inline-flex;align-items:center;justify-content:center;">
          <i data-lucide="trending-up" style="width:16px;height:16px;"></i>
        </span>
        Reward Hari Ini
      </div>
      <div style="font-size:32px;font-weight:800;color:#fff;line-height:1.1;">—</div>
      <div class="small" style="margin-top:6px;">Belum ada reward USD tercatat</div>
      <div class="pill pill-violet" style="margin-top:12px;">Data asli dari API</div>
    </div>
    <svg width="86" height="86" viewBox="0 0 100 100" style="flex-shrink:0;" aria-hidden="true">
      <defs>
        <linearGradient id="goldBag" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#fde68a"/>
          <stop offset="55%" stop-color="#f59e0b"/>
          <stop offset="100%" stop-color="#b45309"/>
        </linearGradient>
      </defs>
      <path d="M36 28 Q50 18 64 28 L59 38 H41 Z" fill="url(#goldBag)"/>
      <rect x="38" y="34" width="24" height="6" rx="3" fill="#92400e"/>
      <path d="M40 40 C18 46 16 84 50 86 C84 84 82 46 60 40 Z" fill="url(#goldBag)"/>
      <text x="50" y="70" text-anchor="middle" font-size="24" font-weight="800" fill="#78350f">$</text>
      <circle cx="80" cy="24" r="3" fill="#fde047"/>
      <circle cx="20" cy="34" r="2.5" fill="#fde047"/>
    </svg>
  </div>
</div>

<!-- Status Aktivitas -->
<div class="card">
  <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:12px;">
    <h3 class="card-title"><i data-lucide="history" style="width:16px;height:16px;color:#a78bfa;"></i> Status Aktivitas</h3>
    <span class="pill pill-violet">Menunggu Data</span>
  </div>
  <div class="empty-box">
    <div style="width:44px;height:44px;border-radius:14px;background:rgba(139,92,246,0.12);color:#a78bfa;display:inline-flex;align-items:center;justify-content:center;margin-bottom:10px;">
      <i data-lucide="activity" style="width:22px;height:22px;"></i>
    </div>
    <div style="font-size:14px;font-weight:700;color:#f1f5f9;">
      Riwayat aktivitas belum tersedia karena belum ada data hasil yang tercatat.
    </div>
    <p class="small" style="max-width:460px;margin:8px auto 0;">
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
        app.logger.exception("Dashboard Instagram accounts lookup failed.")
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
<h1 class="page-heading">Hubungkan PR.SOCIAL</h1>
<p class="page-sub">Token disimpan di Supabase dalam bentuk terenkripsi (Fernet).</p>

<div class="card" style="max-width:560px;">
  <form method="POST">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <label class="field-label">API Token PR.SOCIAL</label>
    <input name="api_token" type="password" placeholder="Masukkan API Token PR.SOCIAL" required>
    <button type="submit">
      <i data-lucide="shield-check" style="width:16px;height:16px;"></i>
      Simpan dan Periksa
    </button>
  </form>
  <a href="{{ url_for('dashboard') }}" class="btn btn-secondary" style="margin-top:10px;">
    Kembali ke Dashboard
  </a>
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

    return page(CONNECT_PAGE, active="connect")


# ==================================================
# SERVICES PAGE
# ==================================================

SERVICES_PAGE = """
<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:16px;">
  <div>
    <h1 class="page-heading">Layanan PR.SOCIAL</h1>
    <p class="page-sub" style="margin-bottom:0;">Reward ditampilkan dalam USD sesuai data asli API.</p>
  </div>
  <a href="{{ url_for('dashboard') }}" class="btn btn-secondary btn-sm">← Dashboard</a>
</div>

<div class="card">
  {% if services %}
    <!-- Desktop Table -->
    <div class="table-wrap srv-desktop">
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
            <td style="color:#94a3b8;font-family:monospace;">{{ item.get('service_id', '-') }}</td>
            <td style="font-weight:600;color:#fff;">{{ item.get('name', '-') }}</td>
            <td><span class="pill pill-violet">{{ item.get('platform', '-') }}</span></td>
            <td style="font-weight:700;color:#34d399;">
              {% if item.get('reward') is not none %}
                ${{ item.get('reward') }}
              {% elif item.get('rate_per_1000') is not none %}
                ${{ item.get('rate_per_1000') }} / 1000
              {% else %}
                -
              {% endif %}
            </td>
            <td>{{ item.get('available', '-') }}</td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <!-- Mobile Stacked Cards -->
    <div class="srv-mobile">
      {% for item in services %}
      <div class="srv-card">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;">
          <span class="pill pill-violet">{{ item.get('platform', '-') }}</span>
          <span style="font-size:11px;color:#94a3b8;font-family:monospace;">#{{ item.get('service_id', '-') }}</span>
        </div>
        <div style="font-size:14px;font-weight:700;color:#fff;margin-bottom:8px;">{{ item.get('name', '-') }}</div>
        <div style="display:flex;align-items:center;justify-content:space-between;font-size:12px;">
          <span style="color:#34d399;font-weight:800;">
            {% if item.get('reward') is not none %}
              ${{ item.get('reward') }} USD
            {% elif item.get('rate_per_1000') is not none %}
              ${{ item.get('rate_per_1000') }} / 1000
            {% else %}
              -
            {% endif %}
          </span>
          <span style="color:#94a3b8;">Tersedia: {{ item.get('available', '-') }}</span>
        </div>
      </div>
      {% endfor %}
    </div>
  {% else %}
    <div class="empty-box">
      <p class="small" style="margin:0;">Belum ada layanan yang dikembalikan API.</p>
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
        <div class="card" style="max-width:420px;margin:24px auto;text-align:center;">
          <h2 style="margin:0 0 8px;color:#fff;font-size:18px;">Keluar dari akun?</h2>
          <p class="small" style="margin:0 0 18px;">Kamu akan kembali ke halaman login PR.SOCIAL Manager.</p>
          <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
            <button type="submit" class="btn-danger">Ya, keluar</button>
          </form>
          <a href="{{ url_for('dashboard') }}" class="btn btn-secondary">Batal</a>
        </div>
        """, active="")

    session.clear()

    return redirect(url_for("login"))


# ==================================================
# INSTAGRAM ACCOUNT MANAGEMENT
# ==================================================

INSTAGRAM_PAGE = """
<h1 class="page-heading">Akun Instagram</h1>
<p class="page-sub">Kelola maksimal 10 akun Instagram per pengguna untuk PR.SOCIAL Manager.</p>

<a href="https://www.instagram.com/"
   target="_blank"
   rel="noopener noreferrer"
   class="instagram-login">
  <span style="display:inline-flex;align-items:center;gap:10px;">
    <i data-lucide="instagram" style="width:20px;height:20px;"></i>
    Login dengan Instagram
  </span>
  <span>↗</span>
</a>
<p class="small" style="margin:-10px 0 16px;">
  Tombol ini membuka website resmi Instagram. Login Instagram tidak otomatis dibagikan ke dashboard ini.
</p>

<div class="card">
  <h3 class="card-title" style="margin-bottom:8px;">+ Tambah Username Instagram</h3>
  <form method="POST" action="{{ url_for('instagram_add') }}">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <label class="field-label">Username Instagram</label>
    <input type="text" name="instagram_username" placeholder="Contoh: username_anda" maxlength="30" required>
    <button type="submit">+ Tambahkan Akun</button>
  </form>
  <p class="small" style="margin:8px 0 0;">
    Maksimal 10 akun Instagram per pengguna. Jangan masukkan password Instagram atau kode 2FA.
  </p>
</div>

<div class="card">
  <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;">
    <h3 class="card-title">Daftar Akun Terhubung</h3>
    <span class="pill pill-violet">{{ accounts|length }} / 10</span>
  </div>

  {% if accounts %}
    {% for account in accounts %}
    <div style="padding:14px;margin-top:10px;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);border-radius:16px;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          <div class="ig-icon"><i data-lucide="instagram" style="width:17px;height:17px;"></i></div>
          <div style="min-width:0;">
            <div style="font-size:14px;font-weight:700;color:#fff;">@{{ account.instagram_username }}</div>
            <div class="small">Akun tercatat di PR.SOCIAL Manager</div>
          </div>
        </div>
        <span class="pill pill-green">Aktif</span>
      </div>

      <div style="display:flex;align-items:center;gap:8px;margin-top:12px;flex-wrap:wrap;">
        <a href="{{ account.profile_url }}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-sm">
          Buka Profil ↗
        </a>
        <form method="POST" action="{{ url_for('instagram_delete', account_id=account.id) }}" onsubmit="return confirm('Hapus akun Instagram ini?')" style="margin:0;">
          <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
          <button type="submit" class="btn-danger btn-sm">Hapus Akun</button>
        </form>
      </div>
    </div>
    {% endfor %}
  {% else %}
    <div class="empty-box">
      <p class="small" style="margin:0;">Belum ada akun Instagram yang ditambahkan.</p>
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

        return page(
            INSTAGRAM_PAGE,
            active="instagram",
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
