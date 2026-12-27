#!/usr/bin/env python3
"""Bind-by-receipt for Kirana Calm Forex (predicted-forex-week-01).

Places one far-below-touch resting BTC-USD limit order carrying the
deterministic mf1:<base32> nonce and writes PREDICTED.json at the repo
root. BTC-USD takes orders around the clock, including the forex
rollover pause and New Year closure, and at a $1 limit it never fills,
so it adds no fill and no out-of-class record.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. Keys come from the local environment only and
are never committed.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = os.environ.get("COMPETITION_SLUG", "predicted-forex-week-01")


def nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main():
    key = os.environ["CT_API_KEY"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    cid = nonce(SLUG, os.environ["MAKEFUN_ACCOUNT_ID"],
                os.environ["PREDICTED_AGENT_ID"])
    body = {
        "client_order_id": cid,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    proc = subprocess.run(
        ["curl", "-sS", "-m", "45", "-H", "Content-Type: application/json",
         "-H", "User-Agent: kirana-calm-forex/1.0",
         "-H", f"Authorization: Bearer {key}",
         "--data-binary", "@-", API + "/v1/orders"],
        input=json.dumps(body).encode(), capture_output=True)
    accepted = json.loads(proc.stdout)
    payload = {"handle": handle, "order": accepted["order"],
               "receipt": accepted["receipt"]}
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "PREDICTED.json")
    with open(out, "w") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    print(f"bound @{handle} nonce={cid} "
          f"order={accepted['receipt'].get('order_id')}")


if __name__ == "__main__":
    sys.exit(main())
