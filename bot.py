"""Sunda Strait Perps Trend: live paper perp bot for predicted.gg.

Idea in one line: ride the majors' trend through the strait, size by how
strong and how aligned the current is, and step back onto the bank when
the day has already paid or started charging.

Stdlib only. Reads its API key from a JSON secret file outside the repo
(PREDICTED_SECRET_FILE), keeps restart-safe state in BOT_STATE_FILE, and
tags every race order mf1.<commit8>.<n> with a counter that never rewinds.
Only Hyperliquid perp symbols are traded; the one resting spot bind order
is placed separately by bind.py and never fills.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
HL = "https://api.hyperliquid.xyz/info"
SECRET_FILE = os.environ.get("PREDICTED_SECRET_FILE", "")
STATE_FILE = Path(os.environ.get("BOT_STATE_FILE", "bot-state.json"))
LOG_FILE = os.environ.get("BOT_LOG_FILE", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
DRY = os.environ.get("DRY_RUN", "") == "1"
TICK = int(os.environ.get("TICK_SECONDS", "300"))
UA = "sunda-strait-perps-trend/1.0"

# base -> (allocation weight, qty increment). Weights follow rough liquidity.
UNIVERSE = {
    "BTC": (0.30, 0.00001),
    "ETH": (0.25, 0.0001),
    "SOL": (0.17, 0.01),
    "HYPE": (0.13, 0.01),
    "XRP": (0.15, 1.0),
}
MAX_NAME = 0.22        # per-name notional cap, fraction of equity
MAX_ORDER = 0.24       # venue rule: one order adds at most 25% of equity
DAY_LOSS = -0.0035     # daily guard: cut gross hard
DAY_WIN = 0.0035       # daily guard: lock in, halve gross
DAY_TRAIL = 0.0015     # flatten if equity falls this far from the day peak
MAX_DD = 0.012         # flatten + 12h halt past this drawdown from peak
POS_STOP = -0.025      # close a name losing more than this on its notional


def log(msg: str) -> None:
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    if LOG_FILE:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def http_json(url: str, payload=None, key: str = ""):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": UA,
               "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="GET" if payload is None else "POST")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    if True:
        exc = exc
        raw = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw[:400]}


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except json.JSONDecodeError:
            log("state file unreadable, starting fresh counters at 0")
    return {}


def save_state(st: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE_FILE)


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def trend_scores():
    """Per-name trend score in [-1, 1] plus mark price and hourly funding."""
    _, ctx = http_json(HL, {"type": "metaAndAssetCtxs"})
    marks, funding = {}, {}
    for meta, c in zip(ctx[0]["universe"], ctx[1]):
        if meta["name"] in UNIVERSE:
            marks[meta["name"]] = float(c["markPx"])
            funding[meta["name"]] = float(c.get("funding", 0.0))
    now_ms = int(time.time() * 1000)
    scores = {}
    for base in UNIVERSE:
        _, candles = http_json(HL, {"type": "candleSnapshot", "req": {
            "coin": base, "interval": "1h",
            "startTime": now_ms - 96 * 3600 * 1000, "endTime": now_ms}})
        closes = [float(c["c"]) for c in candles]
        if len(closes) < 50:
            scores[base] = 0.0
            continue
        fast, slow = ema(closes, 12), ema(closes, 48)
        ret6 = closes[-1] / closes[-7] - 1.0
        ret24 = closes[-1] / closes[-25] - 1.0
        score = (0.50 * math.tanh((fast / slow - 1.0) / 0.004)
                 + 0.30 * math.tanh(ret6 / 0.010)
                 + 0.20 * math.tanh(ret24 / 0.020))
        # Paying rich funding into a weak trend is a slow leak; trim it.
        fund = funding.get(base, 0.0)
        if score > 0 and fund > 0.00005:
            score *= 0.6
        elif score < 0 and fund < -0.00005:
            score *= 0.6
        scores[base] = max(-1.0, min(1.0, score))
    return scores, marks, funding


def plan_targets(equity: float, scores: dict) -> tuple[dict, float]:
    """Signed target notionals. Gross grows with trend strength/alignment."""
    wsum = sum(w for w, _ in UNIVERSE.values())
    strength = sum(UNIVERSE[b][0] * abs(scores[b]) for b in UNIVERSE) / wsum
    signed = sum(UNIVERSE[b][0] * scores[b] for b in UNIVERSE) / wsum
    coherence = abs(signed) / strength if strength > 1e-9 else 0.0
    if strength < 0.16:
        gross = 0.18
    else:
        gross = min(0.82, 0.24 + 0.80 * strength * (0.55 + 0.45 * coherence))
    denom = max(0.35, strength)
    targets = {}
    for base, (w, _) in UNIVERSE.items():
        t = equity * gross * (w / wsum) * scores[base] / denom
        targets[base] = max(-MAX_NAME * equity, min(MAX_NAME * equity, t))
    total = sum(abs(v) for v in targets.values())
    cap = gross * equity
    if total > cap > 0:
        targets = {b: v * cap / total for b, v in targets.items()}
    return targets, gross


def read_positions(key: str, marks: dict) -> dict:
    """Current signed notional per base, parsed defensively."""
    _, body = http_json(f"{API}/v1/positions", key=key)
    out = {b: 0.0 for b in UNIVERSE}
    detail = {}
    for item in body.get("items", []) if isinstance(body, dict) else []:
        sym = str(item.get("symbol", ""))
        base = sym.split("-")[0]
        if base not in UNIVERSE or "PERP" not in sym:
            continue
        qty = float(item.get("qty", item.get("quantity", 0)) or 0)
        side = str(item.get("side", "")).lower()
        if side in ("short", "sell") and qty > 0:
            qty = -qty
        notional = qty * marks.get(base, 0.0)
        mv = item.get("market_value", item.get("notional"))
        if mv is not None and float(mv) != 0:
            notional = abs(float(mv)) if qty >= 0 else -abs(float(mv))
        out[base] = notional
        detail[base] = item
    return out, detail


def place_order(key: str, st: dict, base: str, delta_notional: float,
                mark: float, equity: float) -> bool:
    """One tagged market order toward the target; halves on volume refusal."""
    _, inc = UNIVERSE[base]
    notional = min(abs(delta_notional), MAX_ORDER * equity)
    for _ in range(4):
        qty = math.floor((notional / mark) / inc) * inc
        if qty <= 0:
            return False
        st["counter"] = int(st.get("counter", 0)) + 1
        tag = f"mf1.{COMMIT8}.{st['counter']}"
        payload = {
            "client_order_id": tag,
            "symbol": f"{base}-PERP.HYPERLIQUID",
            "asset_class": "crypto",
            "side": "buy" if delta_notional > 0 else "sell",
            "type": "market",
            "qty": f"{qty:.8f}".rstrip("0").rstrip("."),
            "time_in_force": "gtc",
        }
        st["pending"] = {"tag": tag, "payload": payload, "at": time.time()}
        save_state(st)  # pending recorded before anything leaves the box
        status, body = http_json(f"{API}/v1/orders", payload, key=key)
        order = body.get("order", {}) if isinstance(body, dict) else {}
        filled = float(order.get("filled_qty", 0) or 0)
        fees = float(order.get("fees", 0) or 0)
        log(f"order {tag} {payload['side']} {payload['qty']} {base} "
            f"http={status} status={order.get('status')} filled={filled} fees={fees}")
        st.pop("pending", None)
        if status < 300 and order:
            if filled > 0:
                st["fills"] = int(st.get("fills", 0)) + 1
                fill_notional = filled * mark
                if fill_notional > 0 and "fee_bps" not in st:
                    st["fee_bps"] = round(10000.0 * fees / fill_notional, 2)
                    log(f"measured fee {st['fee_bps']} bps on first fill")
                st.setdefault("last_trade", {})[base] = time.time()
            save_state(st)
            return filled > 0
        text = json.dumps(body).lower()
        save_state(st)
        if "volume" in text or "cap" in text or "too large" in text:
            notional *= 0.5
            continue
        log(f"order refused, not retrying: {json.dumps(body)[:300]}")
        return False
    return False


def tick(key: str, st: dict) -> None:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    _, account = http_json(f"{API}/v1/account", key=key)
    equity = float(account["equity"])
    scores, marks, funding = trend_scores()
    positions, detail = read_positions(key, marks)

    new_day = st.get("day") != today
    if new_day:
        st["day"] = today
        st["day_start_equity"] = equity
        st["day_peak_equity"] = equity
        st.pop("locked_day", None)
    st["peak_equity"] = max(float(st.get("peak_equity", equity)), equity)
    st["day_peak_equity"] = max(float(st.get("day_peak_equity", equity)), equity)
    day_ret = equity / float(st["day_start_equity"]) - 1.0

    targets, gross = plan_targets(equity, scores)
    guard = "none"
    if time.time() < float(st.get("halt_until", 0)):
        targets = {b: 0.0 for b in UNIVERSE}
        guard = "halt"
    elif equity < st["peak_equity"] * (1.0 - MAX_DD):
        targets = {b: 0.0 for b in UNIVERSE}
        st["halt_until"] = time.time() + 12 * 3600
        guard = "max-drawdown flatten+halt12h"
    elif st.get("locked_day") == today:
        targets = {b: 0.0 for b in UNIVERSE}
        guard = "day-profit locked flat"
    elif day_ret >= DAY_WIN:
        if equity < st["day_peak_equity"] - DAY_TRAIL * equity:
            targets = {b: 0.0 for b in UNIVERSE}
            st["locked_day"] = today
            guard = "day-profit trailing flatten"
        else:
            targets = {b: v * 0.5 for b, v in targets.items()}
            guard = "day-profit halve"
    elif day_ret <= DAY_LOSS:
        cur = sum(abs(v) for v in targets.values())
        if cur > 0.15 * equity:
            targets = {b: v * 0.15 * equity / cur for b, v in targets.items()}
        guard = "day-loss gross<=0.15"

    # Per-position stop: a name bleeding past 2.5% of its notional is closed.
    for base, item in detail.items():
        upnl = float(item.get("unrealized_pnl", 0) or 0)
        notional = abs(positions[base])
        if notional > 0 and upnl / notional <= POS_STOP:
            targets[base] = 0.0
            st.setdefault("cooldown_until", {})[base] = time.time() + 6 * 3600
            guard += f" stop:{base}"

    # Two-tranche entry: half size first, full size ten minutes later, so
    # the first fill can teach us the fee before the book is committed.
    if "first_order_at" not in st:
        entry_scale = 0.55
    elif time.time() - float(st["first_order_at"]) < 600:
        entry_scale = 0.55
    else:
        entry_scale = 1.0
    if guard == "none" and entry_scale < 1.0:
        targets = {b: v * entry_scale for b, v in targets.items()}

    high_fee = float(st.get("fee_bps", 0)) >= 8.0
    delta_min = (0.045 if high_fee else 0.020) * equity
    if new_day and any(abs(v) > 0 for v in positions.values()):
        delta_min = min(delta_min, 0.012 * equity)  # daily spread of fills
    cooldown = 3600 if high_fee else 1200

    cur_gross = sum(abs(v) for v in positions.values()) / equity
    log(f"tick equity={equity:.2f} day_ret={day_ret*100:.3f}% gross_cur={cur_gross:.3f} "
        f"gross_target={gross:.3f} guard={guard} fills={st.get('fills',0)} "
        f"fee_bps={st.get('fee_bps','?')} scores="
        + ",".join(f"{b}:{scores[b]:+.2f}" for b in UNIVERSE)
        + " pos=" + ",".join(f"{b}:{positions[b]:.0f}" for b in UNIVERSE)
        + " tgt=" + ",".join(f"{b}:{targets[b]:.0f}" for b in UNIVERSE))
    if DRY:
        log("dry-run: no orders sent")
        save_state(st)
        return

    for base in UNIVERSE:
        delta = targets[base] - positions[base]
        flip = positions[base] != 0 and targets[base] * positions[base] < 0
        closing = abs(targets[base]) < abs(positions[base]) * 0.2
        if abs(delta) < delta_min and not (flip or closing):
            continue
        if abs(delta) < 0.004 * equity:
            continue
        if time.time() < float(st.get("cooldown_until", {}).get(base, 0)) \
                and abs(targets[base]) > abs(positions[base]):
            continue
        last = float(st.get("last_trade", {}).get(base, 0))
        if time.time() - last < cooldown and not (flip or closing or guard != "none"):
            continue
        if "first_order_at" not in st:
            st["first_order_at"] = time.time()
        place_order(key, st, base, delta, marks[base], equity)
    save_state(st)


def main() -> int:
    if not SECRET_FILE or not COMMIT8:
        print("PREDICTED_SECRET_FILE and RACE_COMMIT8 are required", file=sys.stderr)
        return 2
    secret = json.loads(Path(SECRET_FILE).read_text())
    key = secret["api_key"]
    st = load_state()
    if st.get("pending"):
        # A previous run died mid-order. Positions are the truth; never
        # resend blindly, just note it and let the next tick reconcile.
        log(f"reconcile: stale pending {st['pending'].get('tag')} dropped, "
            "positions will be re-read")
        st.pop("pending", None)
        save_state(st)
    log(f"start handle={secret.get('handle')} commit8={COMMIT8} dry={DRY} "
        f"counter={st.get('counter',0)} fills={st.get('fills',0)}")
    while True:
        try:
            tick(key, st)
        except Exception as exc:  # keep the desk alive through venue hiccups
            log(f"tick error: {exc!r}")
        if DRY:
            return 0
        time.sleep(TICK)


if __name__ == "__main__":
    raise SystemExit(main())
