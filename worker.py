
import time
import requests
import os

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = (
    os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    or os.environ.get("SUPABASE_SECRET_KEY")
    or os.environ.get("SUPABASE_KEY", "")
)

WORKER_CONTROL_URL = f"{SUPABASE_URL}/rest/v1/worker_control"

def worker_headers():
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL atau Supabase key belum diatur.")

    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

def get_worker_control():
    response = requests.get(
        WORKER_CONTROL_URL,
        headers=worker_headers(),
        params={
            "id": "eq.1",
            "select": "is_running,target_tasks,delay_seconds,completed_tasks",
            "limit": "1",
        },
        timeout=15,
    )
    response.raise_for_status()

    rows = response.json()
    if not rows:
        raise RuntimeError("Baris kontrol id=1 tidak ditemukan.")

    row = rows[0]
    return {
        "is_running": bool(row["is_running"]),
        "target_tasks": max(0, int(row["target_tasks"])),
        "delay_seconds": max(1, int(row["delay_seconds"])),
        "completed_tasks": max(0, int(row["completed_tasks"])),
    }

def update_worker_control(**values):
    allowed = {
        "is_running",
        "completed_tasks",
    }
    payload = {k: v for k, v in values.items() if k in allowed}

    if not payload:
        return

    response = requests.patch(
        WORKER_CONTROL_URL,
        headers={**worker_headers(), "Prefer": "return=minimal"},
        params={"id": "eq.1"},
        json=payload,
        timeout=15,
    )
    response.raise_for_status()
