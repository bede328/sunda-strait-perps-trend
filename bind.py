"""Bind helper: place the resting BTC-USD limit that ties this repo to the
predicted.gg agent, and write PREDICTED.json at the repo root.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE.
The $1 limit never fills, so the bind adds no fill and no out-of-class risk.
"""
import base64
import hashlib
import json
import os
import urllib.request
from pathlib import Path

SLUG = "predicted-perps-week-01"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> None:
    key = os.environ["CT_API_KEY"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    payload = {
        "client_order_id": nonce(os.environ["MAKEFUN_ACCOUNT_ID"],
                                 os.environ["PREDICTED_AGENT_ID"]),
        "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
        "type": "limit", "qty": "0.0001", "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        f"{API}/v1/orders", data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json",
                 "User-Agent": "sunda-strait-perps-trend/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode())
    out = {"handle": handle, "order": body["order"], "receipt": body["receipt"]}
    Path("PREDICTED.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"bound @{handle} nonce={payload['client_order_id']}")


if __name__ == "__main__":
    main()
