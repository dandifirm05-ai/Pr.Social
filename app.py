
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

# Catatan sementara selama proses aplikasi berjalan.
# Penyimpanan permanen memerlukan database eksternal.
activity_log = []
review_queue = []
lock = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat()


def log_activity(message):
    with lock:
        activity_log.insert(0, {
            "time": now(),
            "message": message
        })
        del activity_log[100:]


def api_get(endpoint, params=None):
    if not TOKEN:
        return {"error": "PR_SOCIAL_TOKEN belum diatur"}

    query = {"api_token": TOKEN}
    if params:
        query.update(params)

    try:
        response = requests.get(
            f"{API_BASE}/{endpoint}",
            params=query,
            timeout=API_TIMEOUT
        )
        response.raise_for_status()
        data = response.json()

        if not isinstance(data, dict):
            return {"error": "Format respons API tidak sesuai"}

        return data

    except requests.Timeout:
        return {"error": "Koneksi API timeout"}
    except requests.HTTPError as error:
        return {
            "error": f"API HTTP error: {error.response.status_code}"
        }
    except requests.RequestException as error:
        return {"error": f"Koneksi API gagal: {str(error)}"}
    except ValueError:
        return {"error": "Respons API bukan JSON valid"}


def get_dashboard_data():
    accounts_result = api_get("accounts", {
        "platform": "instagram",
        "status": "active",
        "page": 1,
        "limit": 100
    })

    services_result = api_get("services")

    errors = []

    if "error" in accounts_result:
        errors.append("Akun: " + accounts_result["error"])

    if "error" in services_result:
        errors.append("Layanan: " + services_result["error"])

    accounts = accounts_result.get("accounts", [])
    services = services_result.get("services", [])

    return {
        "accounts": accounts if isinstance(accounts, list) else [],
        "services": services if isinstance(services, list) else [],
        "account_total": accounts_result.get(
            "total", len(accounts)
        ),
        "service_total": len(services),
        "errors": errors,
        "updated_at": now()
    }


HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR.SOCIAL Manager V2</title>
<style>
* { box-sizing: border-box; }

body {
    margin: 0;
    padding: 18px;
    font-family: Arial, sans-serif;
    background: #10131c;
    color: #f5f6fa;
}

h1 { color: #91a0ff; margin-bottom: 5px; }
h2 { font-size: 19px; }
p { line-height: 1.5; }

.small {
    color: #aab2c5;
    font-size: 13px;
}

.card {
    background: #1c2230;
    border: 1px solid #30394b;
    padding: 17px;
    border-radius: 13px;
    margin: 15px 0;
}

.stats {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
}

.stat {
    background: #252e40;
    border-radius: 10px;
    padding: 14px;
}

.number {
    font-size: 27px;
    font-weight: bold;
    margin-top: 7px;
}

button {
    background: #6678ff;
    color: white;
    border: 0;
    padding: 12px 15px;
    border-radius: 8px;
    cursor: pointer;
    margin: 5px 3px 5px 0;
}

button.secondary { background: #46516a; }

input, textarea {
    width: 100%;
    padding: 12px;
    margin: 7px 0;
    border-radius: 8px;
    border: 1px solid #46516a;
    background: #111827;
    color: white;
}

.item {
    padding: 12px 0;
    border-bottom: 1px solid #343b4c;
    overflow-wrap: anywhere;
}

.status {
    padding: 10px;
    border-radius: 8px;
    background: #252e40;
    margin-top: 10px;
    overflow-wrap: anywhere;
}

.tag {
    display: inline-block;
    background: #303b59;
    padding: 5px 8px;
    border-radius: 6px;
    font-size: 12px;
}

.error { color: #ff9a9a; }
.good { color: #8ee6b0; }

@media (max-width: 450px) {
    body { padding: 12px; }
}
</style>
</head>

<body>

<h1>PR.SOCIAL Manager</h1>
<p class="small">Dashboard V2 · Account & Service Monitor</p>

<div class="card">
    <h2>Ringkasan Sistem</h2>
    <div class="stats">
        <div class="stat">
            <div class="small">Akun aktif</div>
            <div class="number" id="account-count">-</div>
        </div>
        <div class="stat">
            <div class="small">Layanan terbuka</div>
            <div class="number" id="service-count">-</div>
        </div>
        <div class="stat">
            <div class="small">Antrean review</div>
            <div class="number" id="review-count">-</div>
        </div>
        <div class="stat">
            <div class="small">Status API</div>
            <div class="number" id="api-status">-</div>
        </div>
    </div>
    <p class="small" id="updated">Belum diperbarui</p>
    <button onclick="refreshAll()">Refresh Dashboard</button>
</div>

<div class="card">
    <h2>Akun Instagram</h2>
    <div id="accounts">Memuat akun...</div>
</div>

<div class="card">
    <h2>Layanan PR.SOCIAL</h2>
    <div id="services">Memuat layanan...</div>
</div>

<div class="card">
    <h2>Task Manager</h2>
    <p class="small">
        Pemeriksaan dan pencatatan review saja.
        Tidak mengambil atau menjalankan order.
    </p>

    <div class="item">
        <b>Follow</b>
        <p class="small">Service ID: 1 · Batas konfigurasi: 200</p>
        <button onclick="checkTask('follow')">Periksa Follow</button>
    </div>

    <div class="item">
        <b>Like</b>
        <p class="small">Service ID: 2 · Batas konfigurasi: 200</p>
        <button onclick="checkTask('like')">Periksa Like</button>
    </div>

    <div id="task-result" class="status">
        Belum ada pemeriksaan.
    </div>
</div>

<div class="card">
    <h2>Catat Review Manual</h2>
    <p class="small">
        Membuat catatan internal. Tidak mengirim permintaan order
        ke PR.SOCIAL.
    </p>

    <label>Jenis tugas</label>
    <select id="review-type">
        <option value="follow">Follow</option>
        <option value="like">Like</option>
    </select>

    <label>Catatan pemeriksaan</label>
    <textarea id="review-note" rows="3"
        placeholder="Tulis catatan pemeriksaan..."></textarea>

    <button onclick="createReview()">Simpan Catatan Review</button>
    <div id="review-result" class="status"></div>
</div>

<div class="card">
    <h2>Antrean Review</h2>
    <div id="review-queue">Memuat...</div>
</div>

<div class="card">
    <h2>Riwayat Aktivitas</h2>
    <div id="activity">Memuat...</div>
</div>

<script>
function el(id) {
    return document.getElementById(id);
}

function escapeHtml(value) {
    return String(value ?? "-").replace(/[&<>"']/g, c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[c]);
}

async function api(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Permintaan gagal");
    }

    return data;
}

async function refreshAll() {
    el("accounts").innerText = "Memuat akun...";
    el("services").innerText = "Memuat layanan...";

    try {
        const data = await api("/api/dashboard");

        el("account-count").innerText = data.account_total;
        el("service-count").innerText = data.service_total;

        el("accounts").innerHTML = data.accounts.length
            ? data.accounts.map(a =>
                `<div class="item">
                    <b>${escapeHtml(
                        a.username || a.name || "Akun Instagram"
                    )}</b>
                </div>`
            ).join("")
            : "Tidak ada akun aktif.";

        el("services").innerHTML = data.services.length
            ? data.services.map(s =>
                `<div class="item">
                    <b>${escapeHtml(
                        s.name || s.service || "Layanan"
                    )}</b>
                    <div class="small">
                        ID: ${escapeHtml(
                            s.id ?? s.service_id ?? "-"
                        )}
                    </div>
                </div>`
            ).join("")
            : "Tidak ada layanan terbuka.";

        if (data.errors.length) {
            el("api-status").innerText = "Sebagian";
            el("api-status").className = "number error";
            el("services").innerHTML +=
                `<p class="error">${data.errors.map(escapeHtml).join("<br>")}</p>`;
        } else {
            el("api-status").innerText = "OK";
            el("api-status").className = "number good";
        }

        el("updated").innerText =
            "Pembaruan: " + new Date(data.updated_at).toLocaleString();

    } catch (error) {
        el("api-status").innerText = "Error";
        el("api-status").className = "number error";
        el("accounts").innerText = error.message;
        el("services").innerText = error.message;
    }

    await loadReviews();
    await loadActivity();
}

async function checkTask(type) {
    el("task-result").innerText = "Memeriksa konfigurasi...";

    try {
        const data = await api("/api/task-preview/" + type);

        el("task-result").innerText =
            data.task +
            " | Service ID: " + data.service_id +
            " | Jumlah: " + data.requested_count +
            " | Order dialokasikan: " + data.order_allocated;

        await loadActivity();
    } catch (error) {
        el("task-result").innerText = error.message;
    }
}

async function createReview() {
    const type = el("review-type").value;
    const note = el("review-note").value;

    el("review-result").innerText = "Menyimpan...";

    try {
        const data = await api("/api/reviews", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                task_type: type,
                note: note
            })
        });

        el("review-result").innerText =
            "Catatan review berhasil disimpan. ID: " + data.id;

        el("review-note").value = "";

        await loadReviews();
        await loadActivity();
    } catch (error) {
        el("review-result").innerText = error.message;
    }
}

async function loadReviews() {
    try {
        const data = await api("/api/reviews");

        el("review-count").innerText = data.reviews.length;

        el("review-queue").innerHTML = data.reviews.length
            ? data.reviews.map(r =>
                `<div class="item">
                    <b>${escapeHtml(r.task_name)}</b>
                    <div class="small">
                        ID: ${escapeHtml(r.id)} ·
                        ${escapeHtml(r.status)}
                    </div>
                    <p>${escapeHtml(r.note || "Tanpa catatan")}</p>
                    <button class="secondary"
                        onclick="closeReview('${escapeHtml(r.id)}')">
                        Tandai Selesai Ditinjau
                    </button>
                </div>`
            ).join("")
            : "Belum ada catatan review.";
    } catch (error) {
        el("review-queue").innerText = error.message;
    }
}

async function closeReview(id) {
    try {
        await api("/api/reviews/" + encodeURIComponent(id) + "/close", {
            method: "POST"
        });

        await loadReviews();
        await loadActivity();
    } catch (error) {
        alert(error.message);
    }
}

async function loadActivity() {
    try {
        const data = await api("/api/activity");

        el("activity").innerHTML = data.activities.length
            ? data.activities.map(a =>
                `<div class="item">
                    ${escapeHtml(a.message)}
                    <div class="small">
                        ${escapeHtml(a.time)}
                    </div>
                </div>`
            ).join("")
            : "Belum ada aktivitas.";
    } catch (error) {
        el("activity").innerText = error.message;
    }
}

refreshAll();
</script>

</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/api/dashboard")
def dashboard():
    data = get_dashboard_data()

    if data["errors"] and not data["accounts"] and not data["services"]:
        return jsonify({
            "error": "Tidak dapat mengambil data API",
            "details": data["errors"]
        }), 502

    log_activity("Dashboard diperbarui")

    return jsonify(data)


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
        return jsonify({"error": "Jenis tugas tidak dikenal"}), 404

    log_activity("Konfigurasi " + task["name"] + " diperiksa")

    return jsonify({
        "task": task["name"],
        "service_id": task["service_id"],
        "requested_count": task["requested_count"],
        "execution": "manual_review_only",
        "order_allocated": False
    })


@app.route("/api/reviews", methods=["GET"])
def get_reviews():
    with lock:
        return jsonify({
            "reviews": list(review_queue)
        })


@app.route("/api/reviews", methods=["POST"])
def create_review():
    data = request.get_json(silent=True) or {}

    task_type = data.get("task_type")
    note = str(data.get("note", "")).strip()

    task = TASK_SERVICES.get(task_type)

    if not task:
        return jsonify({"error": "Jenis tugas tidak valid"}), 400

    if len(note) > 1000:
        return jsonify({"error": "Catatan maksimal 1000 karakter"}), 400

    review_id = str(int(datetime.now(timezone.utc).timestamp() * 1000))

    record = {
        "id": review_id,
        "task_type": task_type,
        "task_name": task["name"],
        "service_id": task["service_id"],
        "status": "menunggu_review",
        "note": note,
        "created_at": now()
    }

    with lock:
        review_queue.insert(0, record)
        del review_queue[100:]

    log_activity("Catatan review dibuat: " + task["name"])

    return jsonify({
        "success": True,
        "id": review_id,
        "message": "Catatan review disimpan"
    })


@app.route("/api/reviews/<review_id>/close", methods=["POST"])
def close_review(review_id):
    with lock:
        for review in review_queue:
            if review["id"] == review_id:
                review["status"] = "selesai_ditinjau"
                log_activity(
                    "Review ditandai selesai: " + review["task_name"]
                )
                return jsonify({"success": True})

    return jsonify({"error": "Catatan tidak ditemukan"}), 404


@app.route("/api/activity")
def get_activity():
    with lock:
        return jsonify({
            "activities": list(activity_log)
        })


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "application": "PR.SOCIAL Manager V2"
    })


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
