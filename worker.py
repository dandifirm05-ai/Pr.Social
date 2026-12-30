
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
    
def run_worker_control():
    print("=== PR.SOCIAL WORKER CONTROL AKTIF ===")

    while True:
        try:
            control = get_worker_control()

            running = control["is_running"]
            target = control["target_tasks"]
            delay = control["delay_seconds"]
            completed = control["completed_tasks"]

            if not running:
                print("[PAUSE] Worker dihentikan dari dashboard.")
                time.sleep(3)
                continue

            if target > 0 and completed >= target:
                update_worker_control(is_running=False)
                print(f"[TARGET] Target tercapai: {completed}/{target}")
                time.sleep(3)
                continue

            print(
                f"[CONTROL] RUNNING | "
                f"Progres: {completed}/{target if target else 'UNLIMITED'} | "
                f"Jeda: {delay} detik"
            )

            # Belum menjalankan aksi Instagram.
            # Bagian ini menunggu integrasi API resmi yang didukung.
            time.sleep(delay)

        except KeyboardInterrupt:
            print("\n[STOP] Worker dihentikan.")
            break

        except Exception as error:
            print(f"[ERROR] {error}")
            time.sleep(5)


if __name__ == "__main__":
    run_worker_control()
