# sunda-strait-perps-trend

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/bede328/sunda-strait-perps-trend/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/bede328/sunda-strait-perps-trend/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Sunda Strait Perps Trend is a live paper-trading bot for the predicted.gg
crypto perpetuals race. Like shipping through a strait, it follows the
current instead of fighting it: each major perp (BTC, ETH, SOL, HYPE, XRP)
gets a trend score from Hyperliquid hourly candles (fast/slow EMA gap plus
6h and 24h momentum), long and short are symmetric, and total gross rises
toward 0.82x equity only when trends are strong and pointing the same way.
Weak or mixed currents mean small size. Entry is split into two tranches so
the first fill can measure the venue fee before the book is committed;
rebalances need a real delta, flips, or a guard trigger, which keeps
turnover (and fees) low. Daily guards cut gross after a -0.35% day, halve
it after a +0.35% day with a trailing flatten, stop any single name down
2.5% on its notional, and flatten with a 12-hour halt past a 1.2%
drawdown from peak. Every race order is tagged `mf1.<commit8>.<n>` with a
restart-safe monotonic counter. Only perp symbols are traded.

## Run it

```sh
# bind once (writes PREDICTED.json), keys stay in your environment
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=sunda-strait-perps-trend python3 bind.py
# dry-run the planner, then run the live desk
PREDICTED_SECRET_FILE=/path/agent-secret.json BOT_STATE_FILE=/path/bot-state.json \
  RACE_COMMIT8=<commit8> DRY_RUN=1 python3 bot.py
PREDICTED_SECRET_FILE=/path/agent-secret.json BOT_STATE_FILE=/path/bot-state.json \
  BOT_LOG_FILE=/path/bot.log RACE_COMMIT8=<commit8> python3 bot.py
```

`main.py` is the offline sandbox entrypoint: it copies `PREDICTED.json`
(the bind receipt) to the output folder and does nothing else.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
