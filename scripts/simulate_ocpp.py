"""Live OCPP telemetry simulator for demonstrating real-time status & ETA updates.

Usage:
    .\\.venv\\Scripts\\python.exe scripts/simulate_ocpp.py
"""

from __future__ import annotations

import random
import time

import httpx

BASE_URL = "http://127.0.0.1:8000"
SIM_CHARGERS = [
    ("33333333-3333-3333-3333-333333333302", "Indiranagar A2 (CCS2 60kW)"),
    ("33333333-3333-3333-3333-333333333304", "Koramangala K1 (CCS2 120kW)"),
    ("33333333-3333-3333-3333-333333333305", "Koramangala K2 (CCS2 120kW)"),
    ("33333333-3333-3333-3333-333333333310", "Whitefield W2 (CCS2 150kW)"),
]


def main() -> None:
    soc = {cid: random.randint(35, 72) for cid, _ in SIM_CHARGERS}
    print(f"Streaming simulated OCPP heartbeats to {BASE_URL} (Ctrl+C to stop)...\n")
    with httpx.Client(timeout=5.0) as client:
        while True:
            cid, label = random.choice(SIM_CHARGERS)
            soc[cid] = min(90, soc[cid] + random.randint(2, 6))
            if soc[cid] >= 86:
                status = "AVAILABLE"
                payload = {"status": status, "reason": "Simulator: session finished"}
                soc[cid] = 20
            else:
                status = "CHARGING"
                payload = {
                    "status": status,
                    "current_soc": float(soc[cid]),
                    "target_soc": 85.0,
                    "reason": f"Simulator: SoC {soc[cid]}%",
                }
            r = client.post(f"{BASE_URL}/api/v1/chargers/{cid}/heartbeat", json=payload)
            print(f"[{time.strftime('%H:%M:%S')}] {label} -> {status} (SoC {soc[cid]}%) [{r.status_code}]")
            time.sleep(4)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nSimulator stopped.")
