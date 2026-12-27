# AGENT.md — Kirana Calm Forex (predicted-forex-week-01)

- Sandbox entrypoint (`main.py`) only copies `PREDICTED.json` to
  `/output/`. No secrets in the repo; the live bot reads `CT_API_KEY`
  and `RACE_COMMIT8` from the environment.
- Live bot: `bot.py` — diversified (≤25% equity/pair, ≤70% gross)
  long/short EMA trend on EUR-USD, GBP-USD, AUD-USD, USD-CAD Kraken
  pairs, vol-scaled, sliced orders tagged `mf1.<commit8>.<n>`,
  persistent seq in a state file outside the repo, drawdown guards,
  rollover/New Year calendar guards, flatten before the New Year
  close and on 2027-01-04T20:30Z.
- Bind: `PREDICTED.json` at root holds `{handle, order, receipt}` for
  the fresh agent `kirana-calm-forex`; the resting bind order carries
  the deterministic `mf1:<base32>` nonce.
- Gates to keep: avatar + logical display name set, ≥10 fx window
  fills, ≥80% tagged orders, zero out-of-class fills, no liquidation.
