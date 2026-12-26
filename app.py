
import os
import requests
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)

API_BASE = "https://api.pr.social/api/v1"
TOKEN = os.getenv(PR_SOCIAL_TOKEN=prsa_bb25f8c4e17f67d63e23fb128a6c89d879926ee48eadea41)

HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PR.SOCIAL Manager</title>
<style>
body{margin:0;background:#10131b;color:#fff;font-family:Arial}
header{padding:22px;background:#1b2231}
main{padding:18px;max-width:850px;margin:auto}
.card{background:#1b2231;padding:18px;border-radius:14px;margin:12px 0}
h1{font-size:22px}
.value{font-size:27px;font-weight:bold;margin-top:8px}
small{color:#9da9bd}
button{padding:12px;background:#6579f5;color:white;border:0;border-radius:8px;width:100%}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
</style>
</head>
<body>
<header>
<h1>PR.SOCIAL Manager</h1>
<small>Instagram Management Dashboard</small>
</header>
<main>
<div class="card">
<small>API Status</small>
<div class="value" id="status">Memuat...</div>
</div>
<div class="card">
<small>Instagram Accounts</small>
<div class="value" id="accounts">- / 50</div>
</div>
<div class="card">
<h3>Informasi API</h3>
<pre id="details">Memuat...</pre>
</div>
<button onclick="loadData()">Refresh Dashboard</button>
</main>
<script>
async function loadData(){
 try{
  const r=await fetch('/api/dashboard');
  const d=await r.json();
  document.getElementById('status').textContent=
   d.error ? 'Periksa API' : 'Terhubung';
  document.getElementById('accounts').textContent=
   d.account_total+' / 50';
  document.getElementById('details').textContent=
   JSON.stringify(d,null,2);
 }catch(e){
  document.getElementById('status').textContent='Offline';
  document.getElementById('details').textContent=e.message;
 }
}
loadData();
</script>
</body>
</html>
"""

def api_get(endpoint):
    if not TOKEN:
        return {"error": "API token belum dipasang"}

    try:
        r = requests.get(
            f"{API_BASE}/{endpoint}",
            params={"api_token": TOKEN},
            timeout=20
        )
        return r.json()
    except Exception as e:
        return {"error": str(e)}

@app.route("/")
def home():
    return render_template_string(HTML)

@app.route("/api/dashboard")
def dashboard():
    accounts = api_get("accounts?platform=instagram&status=active&page=1&limit=100")

    if accounts.get("error"):
        return jsonify({
            "error": accounts["error"],
            "account_total": 0
        })

    account_list = accounts.get("accounts", [])

    return jsonify({
        "account_total": len(account_list),
        "capacity": 50,
        "accounts": account_list
    })

@app.route("/health")
def health():
    return jsonify({"status": "online"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
