import os
import threading
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

API_BASE = "https://api.pr.social/api/v1"
TOKEN = os.getenv("PR_SOCIAL_TOKEN", "")
API_TIMEOUT = 30

TASK_SERVICES = {
    "follow": {
        "name": "Follow",
        "service_id": 1,
        "requested_count": 200
    },
    "like": {
        "name": "Like",
        "service_id": 2,
        "requested_count": 200
    }
}

activity_log = []
log_lock = threading.Lock()


def log_activity(message):
    with log_lock:
        activity_log.insert(0, {
            "time": datetime.now(timezone.utc).isoformat(),
            "message": message
        })
        del activity_log[100:]


def api_get(endpoint, params=None):
    if not TOKEN:
        return {"error": "PR_SOCIAL_TOKEN belum diatur"}

    request_params = {"api_token": TOKEN}
    if params:
        request_params.update(params)

    try:
        response = requests.get(
            f"{API_BASE}/{endpoint}",
            params=request_params,
            timeout=API_TIMEOUT
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        return {"error": str(error)}
    except ValueError:
        return {"error": "Respons API bukan JSON valid"}


HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR.SOCIAL Manager</title>
<style>
* { box-sizing: border-box; }
body {
    margin: 0;
    padding: 20px;
    font-family: Arial, sans-serif;
    background: #10131c;
    color: white;
}
h1 { color: #8b9cff; }
.card {
    background: #1c2230;
    border: 1px solid #30394b;
    padding: 18px;
    border-radius: 12px;
    margin-bottom: 16px;
}
.stats {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 12px;
}
.stat {
    background: #252d40;
    padding: 15px;
    border-radius: 10px;
}
.number {
    font-size: 28px;
    font-weight: bold;
}
.small { color: #aab2c5; font-size: 13px; }
.item {
    padding: 12px 0;
    border-bottom: 1px solid #343b4c;
}
button {
    background: #6678ff;
    color: white;
    border: 0;
    padding: 12px 15px;
    border-radius: 8px;
    cursor: pointer;
    margin: 4px 0;
}
button.secondary { background: #3c465d; }
button:disabled { opacity: .5; }
.status { color: #aab2c5; margin-top: 10px; }
@media (max-width: 450px) {
    body { padding: 12px; }
}
</style>
</head>
<body>

<h1>PR.SOCIAL Manager</h1>
<p class="small">Instagram Account & Services Dashboard</p>

<div class="card">
    <h3>Ringkasan</h3>
    <div class="stats">
        <div class="stat">
            <div class="small">Akun aktif</div>
            <div class="number" id="account-count">-</div>
        </div>
        <div class="stat">
            <div class="small">Layanan terbuka</div>
            <div class="number" id="service-count">-</div>
        </div>
    </div>
    <p class="small">Kapasitas dashboard: 50 akun</p>
</div>

<div class="card">
    <h3>Akun Instagram</h3>
    <div id="accounts">Memuat...</div>
</div>

<div class="card">
    <h3>Layanan PR.SOCIAL</h3>
    <div id="services">Memuat...</div>
</div>

<div class="card">
    <h3>Task Manager</h3>
    <p class="small">
        Pemeriksaan konfigurasi saja. Belum ada order yang dialokasikan.
    </p>

    <div class="item">
        <b>Follow</b>
        <p class="small">Service ID: 1 | Permintaan: 200</p>
        <button onclick="previewTask('follow')">
            Periksa Follow
        </button>
    </div>

    <div class="item">
        <b>Like</b>
        <p class="small">Service ID: 2 | Permintaan: 200</p>
        <button onclick="previewTask('like')">
            Periksa Like
        </button>
    </div>

    <div id="task-result" class="status"></div>
</div>

<div class="card">
    <h3>Aktivitas</h3>
    <div id="activity">Belum ada aktivitas.</div>
</div>

<button onclick="loadDashboard()">Refresh Dashboard</button>

<script>
function escapeHtml(value) {
    return String(value ?? "-").replace(/[&<>"']/g, c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[c]);
}

async function loadDashboard() {
    const accountBox = document.getElementById("accounts");
    const serviceBox = document.getElementById("services");

    accountBox.innerText = "Memuat akun...";
    serviceBox.innerText = "Memuat layanan...";

    try {
        const response = await fetch("/api/dashboard");
        const data = await response.json();

        if (!response.ok || data.error) {
            throw new Error(data.error || "Gagal mengambil data");
        }

        document.getElementById("account-count").innerText =
            data.account_total;

        document.getElementById("service-count").innerText =
            data.service_total;

        accountBox.innerHTML = data.accounts.length
            ? data.accounts.map(a =>
                `<div class="item">
                    ${escapeHtml(a.username || a.name || "Akun Instagram")}
                </div>`
            ).join("")
            : "Tidak ada akun aktif.";

        serviceBox.innerHTML = data.services.length
            ? data.services.map(s =>
                `<div class="item">
                    <b>${escapeHtml(s.name || s.service || "Layanan")}</b>
                    <div class="small">
                        ID: ${escapeHtml(s.id ?? s.service_id ?? "-")}
                    </div>
                </div>`
            ).join("")
            : "Tidak ada layanan terbuka.";

    } catch (error) {
        accountBox.innerText = error.message;
        serviceBox.innerText = error.message;
    }

    loadActivity();
}

async function previewTask(type) {
    const box = document.getElementById("task-result");
    box.innerText = "Memeriksa konfigurasi...";

    try {
        const response = await fetch("/api/task-preview/" + type);
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Pemeriksaan gagal");
        }

        box.innerText =
            data.task +
            " | Service ID: " + data.service_id +
            " | Jumlah: " + data.requested_count +
            " | " + data.execution +
            " | Order dialokasikan: " + data.order_allocated;

        loadActivity();
    } catch (error) {
        box.innerText = error.message;
    }
}

async function loadActivity() {
    try {
        const response = await fetch("/api/activity");
        const data = await response.json();

        document.getElementById("activity").innerHTML =
            data.activities.length
            ? data.activities.map(a =>
                `<div class="item">${escapeHtml(a.message)}</div>`
            ).join("")
            : "Belum ada aktivitas.";
    } catch (error) {
        document.getElementById("activity").innerText = error.message;
    }
}

loadDashboard();
</script>

</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/api/dashboard")
def dashboard():
    accounts_result = api_get("accounts", {
        "platform": "instagram",
        "status": "active",
        "page": 1,
        "limit": 100
    })

    services_result = api_get("services")

    if "error" in accounts_result:
        return jsonify({
            "error": "Gagal mengambil akun: " +
                     accounts_result["error"]
        }), 502

    if "error" in services_result:
        return jsonify({
            "error": "Gagal mengambil layanan: " +
                     services_result["error"]
        }), 502

    accounts = accounts_result.get("accounts", [])
    services = services_result.get("services", [])

    return jsonify({
        "account_total": accounts_result.get(
            "total", len(accounts)
        ),
        "accounts": accounts,
        "service_total": len(services),
        "services": services
    })


@app.route("/api/task-config")
def task_config():
    return jsonify({
        "status": "manual_review",
        "services": TASK_SERVICES
    })


@app.route("/api/task-preview/<task_type>")
def task_preview(task_type):
    task = TASK_SERVICES.get(task_type)

    if not task:
        return jsonify({
            "error": "Jenis tugas tidak dikenal"
        }), 404

    log_activity(
        "Pemeriksaan konfigurasi " + task["name"]
    )

    return jsonify({
        "task": task["name"],
        "service_id": task["service_id"],
        "requested_count": task["requested_count"],
        "execution": "requires_manual_review",
        "order_allocated": False
    })


@app.route("/api/activity")
def get_activity():
    with log_lock:
        return jsonify({
            "activities": list(activity_log)
        })


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
