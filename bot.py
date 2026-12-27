#!/usr/bin/env python3
"""Kirana Calm Forex — live forex bot for predicted-forex-week-01.

Runs on the entrant's own machine against https://api.predicted.gg (paper).
Scoring is annualized MPPM(gamma=10) over five forex trading-day splits
(each ending 17:00 New York), which penalizes variance about five times
harder than it rewards mean return, so this desk trades diversified,
trend-confirmed, and far below the venue's leverage:

- Universe: EUR-USD, GBP-USD, AUD-USD, USD-CAD on Kraken
  (``<BASE>-<QUOTE>.KRAKEN``, ``asset_class="fx"`` on every race order);
  long and short. No other class is ever ordered, so out-of-class fills
  stay at zero. The only crypto order in this repo is the far-below-touch
  resting bind limit in bind.py, which never fills.
- Signal: EMA(12) vs EMA(48) on Kraken public 1h candles, confirmed by
  the 24h return sign and tanh-scaled by trend strength. A dead zone
  around zero keeps the desk flat instead of paying spread to churn in
  the thin year-end sessions.
- Sizing: at most 25% of equity per pair and 70% gross, scaled down
  when 48h realized volatility rises above its calm FX baseline. One
  order adds at most 2.5% of equity, far under the venue's 25% cap;
  market orders may fill only partly near the touch, so the desk tops
  a position up over several 10-minute cycles.
- Calendar guards: no orders in the daily 16:55-17:15 New York rollover
  pause, none while the market is shut for New Year (2026-12-31 17:00
  New York to 2027-01-03 17:00), a flatten before that close so no
  position carries the weekend gap, and a final flatten on
  2027-01-04T20:30Z, before the 22:00Z deadline.
- Risk guards: no new adds once equity is 0.35% below the $100k start;
  full flatten at -0.7%. One liquidation would score the floor, and at
  70% maximum gross on major pairs that is not a reachable state.
- Tagging: every race order carries ``client_order_id = mf1.<commit8>.<n>``
  with a persistent counter in a state file outside the repo, so
  restarts never reuse an id.

Environment: CT_API_KEY (agent key, never committed), RACE_COMMIT8
(first 8 hex chars of the submitted commit). Optional:
PREDICTED_API_URL, STATE_PATH, POLL_SEC, ONCE=1 for a single cycle.
"""
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
STATE_PATH = os.environ.get(
    "STATE_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot-state.json"))
POLL_SEC = max(120, int(os.environ.get("POLL_SEC", "600")))
# symbol, Kraken pair, USD value of one unit at price p
PAIRS = ["EUR-USD", "GBP-USD", "AUD-USD", "USD-CAD"]
MAX_PER_PAIR = 0.25
MAX_GROSS = 0.70
MAX_ORDER_FRAC = 0.025
REBALANCE_MIN_USD = 250.0
START_EQUITY = 100_000.0
NO_ADD_DD = 0.0035
FLATTEN_DD = 0.007
# All UTC. New York is EST (UTC-5) for the whole race.
NEW_YEAR_FLATTEN = datetime(2026, 12, 31, 20, 30, tzinfo=timezone.utc)
NEW_YEAR_REOPEN = datetime(2027, 1, 3, 22, 20, tzinfo=timezone.utc)
FINAL_FLATTEN = datetime(2027, 1, 4, 20, 30, tzinfo=timezone.utc)
END_AT = datetime(2027, 1, 4, 22, 30, tzinfo=timezone.utc)


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url, payload=None, headers=None):
    """curl transport: predicted.gg truncates large chunked responses
    to Python's HTTP stack, and answers 403 to its default user agent."""
    cmd = ["curl", "-sS", "-m", "45", "-H", "Accept: application/json",
           "-H", "User-Agent: kirana-calm-forex/1.0", "-w", "\n%{http_code}"]
    for name, value in (headers or {}).items():
        cmd += ["-H", f"{name}: {value}"]
    stdin = None
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
        stdin = json.dumps(payload).encode()
    cmd.append(url)
    proc = subprocess.run(cmd, input=stdin, capture_output=True)
    body, _, code = proc.stdout.decode(errors="replace").rpartition("\n")
    if int(code or 0) >= 400:
        raise RuntimeError(f"HTTP {code} {url}: {body[:300]}")
    return json.loads(body)


def api(path, payload=None):
    return http_json(API + path, payload, {"Authorization": f"Bearer {KEY}"})


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"seq": int(time.time()), "orders": 0}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_PATH)


def ema(values, span):
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def signal_and_vol(pair):
    """Return (strength in [-1,1], hourly realized vol, last price).

    Prices come from Kraken's public 1h candles (predicted.gg serves no
    quotes; the Kraken spot close is the same market the venue lists).
    Kraken rows are [time, open, high, low, close, vwap, volume, count].
    """
    kraken_pair = pair.replace("-", "")
    doc = http_json(
        "https://api.kraken.com/0/public/OHLC"
        f"?pair={kraken_pair}&interval=60&assetVersion=1")
    result = doc.get("result") or {}
    rows = next((v for k, v in result.items() if k != "last"), [])
    closes = [float(r[4]) for r in rows if float(r[4]) > 0]
    if len(closes) < 50:
        return 0.0, 0.0, closes[-1] if closes else 0.0
    fast, slow = ema(closes, 12), ema(closes, 48)
    trend = (fast - slow) / slow
    ret24 = closes[-1] / closes[-25] - 1.0
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(len(closes) - 48, len(closes))]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    # A 0.15% EMA gap is a strong hourly FX trend; tanh keeps weak
    # year-end drift at small size instead of full size.
    strength = math.tanh(trend / 0.0015)
    if strength * ret24 < 0:
        strength *= 0.35  # trend and 24h return disagree: cut size hard
    if abs(trend) < 0.0002:
        strength = 0.0  # dead zone: do not pay spread to churn
    return strength, vol, closes[-1]


def unit_value_usd(pair, price):
    """USD value of one unit: its price when quoted in USD (EUR-USD),
    one dollar when USD is the base (USD-CAD)."""
    base, _, quote = pair.partition("-")
    if quote == "USD":
        return price
    if base == "USD":
        return 1.0
    raise RuntimeError(f"{pair} has no USD side")


def market_open(now):
    """False at the weekend, in the daily rollover pause, and during
    the New Year closure. The trading week opens Sunday 17:00 New York
    (22:00 UTC) and closes Friday 17:00 New York."""
    if NEW_YEAR_FLATTEN + timedelta(hours=1, minutes=20) <= now < NEW_YEAR_REOPEN:
        return False
    if now.weekday() == 5:  # Saturday
        return False
    if now.weekday() == 6 and now.hour < 22:  # Sunday before the open
        return False
    if now.weekday() == 4 and now.hour >= 22:  # Friday after the close
        return False
    # 16:55-17:15 New York = 21:55-22:15 UTC; keep a small margin.
    minutes = now.hour * 60 + now.minute
    if 21 * 60 + 50 <= minutes <= 22 * 60 + 20:
        return False
    return True


def place(state, pair, side, notional_usd, price, reason):
    qty = abs(notional_usd) / unit_value_usd(pair, price)
    qty_text = f"{math.floor(qty * 100) / 100:.2f}"
    if float(qty_text) <= 0:
        return False
    state["seq"] += 1
    cid = f"mf1.{COMMIT8}.{state['seq']}"
    body = {
        "client_order_id": cid,
        "symbol": f"{pair}.KRAKEN",
        "asset_class": "fx",
        "side": side,
        "type": "market",
        "qty": qty_text,
        "time_in_force": "gtc",
    }
    save_state(state)  # seq is spent even if the venue answer is lost
    try:
        accepted = api("/v1/orders", body)
    except Exception as err:  # venue refusal: log and move on
        log(f"{pair} {side} refused ({reason}): {err}")
        return False
    state["orders"] += 1
    save_state(state)
    order = accepted.get("order", {})
    log(f"{side} {qty_text} {pair} (~${abs(notional_usd):,.0f}) {reason} "
        f"id={cid} status={order.get('status')} filled={order.get('filled_qty')}")
    return True


def cycle(state):
    now = datetime.now(timezone.utc)
    if not market_open(now):
        log("market closed (rollover pause or New Year); holding")
        return
    account = api("/v1/account")
    equity = float(account.get("equity") or 0)
    if equity <= 0:
        for dom in account.get("domains", []):
            if dom.get("domain") == "fx":
                equity = float(dom.get("domain_equity") or 0)
    if equity <= 0:
        log("equity unavailable, skipping cycle")
        return
    positions = {}
    for p in api("/v1/positions").get("items", []):
        positions[str(p.get("symbol"))] = float(p.get("qty") or 0)

    flatten = (now >= FINAL_FLATTEN
               or NEW_YEAR_FLATTEN <= now < NEW_YEAR_REOPEN
               or equity <= START_EQUITY * (1 - FLATTEN_DD))
    no_add = equity <= START_EQUITY * (1 - NO_ADD_DD)

    targets, prices = {}, {}
    for pair in PAIRS:
        try:
            strength, vol, price = signal_and_vol(pair)
        except Exception as err:
            log(f"{pair} signal failed: {err}")
            continue
        if price <= 0:
            continue
        prices[pair] = price
        # Vol scaling: calm hourly FX vol is ~0.04%; halve size near 0.08%.
        vol_scale = min(1.0, 0.0004 / vol) if vol > 0 else 1.0
        targets[pair] = (0.0 if flatten else
                         equity * MAX_PER_PAIR * strength * vol_scale)
        log(f"{pair} px={price:.5f} strength={strength:+.2f} "
            f"vol1h={vol:.5f} target=${targets[pair]:,.0f}")

    gross = sum(abs(v) for v in targets.values())
    cap = equity * MAX_GROSS
    if gross > cap:
        targets = {k: v * cap / gross for k, v in targets.items()}

    for pair, target in targets.items():
        price = prices[pair]
        current = positions.get(f"{pair}.KRAKEN", 0.0) * unit_value_usd(pair, price)
        delta = target - current
        if abs(delta) < REBALANCE_MIN_USD and not (flatten and abs(current) >= 50):
            continue
        if (no_add and not flatten and abs(target) > abs(current)
                and delta * (1 if target >= 0 else -1) > 0):
            log(f"{pair} add blocked by drawdown guard (equity ${equity:,.0f})")
            continue
        # Slice toward target; a sign flip closes first, adds next cycle.
        # Flattening slices four times larger so a full position can
        # close inside the pre-deadline window even on partial fills.
        if current != 0 and target * current < 0:
            delta = -current
        slice_frac = MAX_ORDER_FRAC * 4 if flatten else MAX_ORDER_FRAC
        step = max(-equity * slice_frac, min(equity * slice_frac, delta))
        place(state, pair, "buy" if step > 0 else "sell", step, price,
              "flatten" if flatten else "rebalance")
    log(f"cycle done equity=${equity:,.2f} orders_total={state['orders']}")


def main():
    if not KEY:
        sys.exit("CT_API_KEY is required")
    if len(COMMIT8) != 8 or any(c not in "0123456789abcdef" for c in COMMIT8):
        sys.exit("RACE_COMMIT8 must be 8 hex chars")
    state = load_state()
    log(f"Kirana Calm Forex starting commit8={COMMIT8} poll={POLL_SEC}s")
    while True:
        try:
            cycle(state)
        except Exception as err:
            log(f"cycle error: {err}")
        if os.environ.get("ONCE") == "1" or datetime.now(timezone.utc) >= END_AT:
            break
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
