# Sunda Strait Perps Trend

Live paper perp bot for predicted-perps-week-01 on predicted.gg.
`bot.py` trades BTC/ETH/SOL/HYPE/XRP Hyperliquid perps only, sized by a
trend score (EMA gap + 6h/24h momentum), gross 0.18-0.82x equity by trend
strength and alignment, two-tranche entry, low-turnover rebalances, daily
profit/loss guards, per-name stops, and a drawdown halt. Orders are tagged
`mf1.<commit8>.<n>` from a persistent counter. `bind.py` places the resting
bind order and writes `PREDICTED.json`; `main.py` copies that receipt in the
offline sandbox. Secrets live outside the repo in a 0600 JSON file.
