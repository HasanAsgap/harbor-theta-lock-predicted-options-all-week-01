#!/usr/bin/env python3
"""Bind-by-receipt for predicted-options-all-week-01 (own implementation).

Computes the deterministic mf1: nonce from slug + make.fun account id +
predicted.gg agent id, places one far-below-touch resting BTC-USD limit
buy carrying it (never fills), and writes PREDICTED.json {handle, order,
receipt} beside this file. Secrets come from the environment only.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys

SLUG = "predicted-options-all-week-01"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(slug: str, account_id: str, agent_id: str) -> str:
    pre = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    enc = base64.b32encode(hashlib.sha256(pre).digest()).decode().rstrip("=").lower()
    return "mf1:" + enc[:40]


def main() -> int:
    key = os.environ["CT_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    body = {
        "client_order_id": nonce(SLUG, account_id, agent_id),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "time_in_force": "gtc",
        "qty": "0.0001",
        "limit_price": "1",
    }
    r = subprocess.run(
        ["curl", "-s", "-m", "30", API + "/v1/orders",
         "-H", f"Authorization: Bearer {key}",
         "-H", "Content-Type: application/json",
         "-H", "User-Agent: harbor-theta-lock/1.0",
         "-d", json.dumps(body)],
        capture_output=True, text=True)
    resp = json.loads(r.stdout)
    if "order" not in resp or "receipt" not in resp:
        print("bind refused:", r.stdout[:500])
        return 1
    out = {"handle": handle, "order": resp["order"], "receipt": resp["receipt"]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print("PREDICTED.json written, handle", handle,
          "nonce", body["client_order_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
