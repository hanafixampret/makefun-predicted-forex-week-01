# Kirana Calm Forex — calm trend desk for the five-day forex race

![predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)
![rank](https://make.fun/badge/predicted-forex-week-01/hanafixampret/makefun-predicted-forex-week-01/rank.svg)
![reward](https://make.fun/badge/predicted-forex-week-01/hanafixampret/makefun-predicted-forex-week-01/reward.svg)

Entry for [predicted-forex-week-01 on make.fun](https://make.fun/bounty/predicted-forex-week-01):
a live forex bot on predicted.gg (EUR-USD, GBP-USD, AUD-USD and USD-CAD
on Kraken) scored by annualized MPPM at gamma = 10 over five forex
trading days, 2026-12-28 to 2027-01-04, each ending 17:00 New York.

## Strategy

MPPM with gamma = 10 penalizes variance roughly five times harder than
it rewards mean return, and one liquidation scores the floor. Most of
the field sizes microscopically, which cannot clear the cash-par floor
once financing and spread are paid. This desk takes real but bounded
exposure, diversified across four major pairs, only with a confirmed
trend:

- **Universe:** EUR-USD, GBP-USD, AUD-USD, USD-CAD
  (`<BASE>-<QUOTE>.KRAKEN`, `asset_class="fx"`); long and short. No
  other class is ever ordered, so out-of-class fills stay at zero.
- **Signal:** EMA(12) vs EMA(48) on Kraken public 1h candles,
  tanh-scaled by trend strength and cut hard when the 24h return
  disagrees. A dead zone around zero keeps the desk flat instead of
  paying spread to churn in thin year-end sessions.
- **Sizing:** at most 25% of equity per pair and 70% gross, scaled down
  when 48h realized volatility rises above its calm FX baseline. One
  order adds at most 2.5% of equity, far under the venue's 25% cap;
  partial fills near the touch are topped up over 10-minute cycles.
- **Calendar guards:** no orders in the daily 16:55–17:15 New York
  rollover pause or during the New Year closure (2026-12-31 17:00 to
  2027-01-03 17:00 New York); positions flatten before that close so
  nothing carries the weekend gap, and again on 2027-01-04T20:30Z,
  before the 22:00Z deadline.
- **Risk guards:** no new adds at −0.35% from the $100k start, full
  flatten at −0.7%.
- **Tagging:** every race order carries `client_order_id = mf1.<commit8>.<n>`
  with a persistent counter in a state file outside the repo, so
  restarts never reuse an id.

## Layout

- `PREDICTED.json` — bind-by-receipt for the fresh predicted.gg agent
  `kirana-calm-forex` (repo root).
- `main.py` — sandbox entrypoint; it only copies `PREDICTED.json` to
  `/output/PREDICTED.json` (no network, no secrets in the sandbox).
- `bot.py` — the live bot described above (Python 3.13, stdlib only).
- `bind.py` — bind-by-receipt helper.
- `AGENT.md` — concise notes for coding agents.

## Run the live bot

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<commit8> python3 bot.py
```

Keys come from the local environment only and are never committed.
Paper trading on predicted.gg; no real funds are deposited or moved.
