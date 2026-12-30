"""Closed-candle signals and simulated NIFTY futures fills. All times are IST."""
from datetime import datetime
from math import isfinite

OPEN = 555
CLOSE = 930
DEFAULTS = dict(direction="Down", rule="First", target=60, stop=40, units=65,
                fee=60, eod="15:25", hold=False, limit=1)


def hhmm(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def minute(text):
    t = datetime.strptime(text, "%H:%M")
    return t.hour * 60 + t.minute


def settings(values):
    cfg = {key: values.get(key, value) for key, value in DEFAULTS.items()}
    if cfg["direction"] not in ("Up", "Down", "Both") or cfg["rule"] not in ("First", "Morning", "Every"):
        raise ValueError("Choose a direction and entry rule.")
    if type(cfg["hold"]) is not bool:
        raise ValueError("Invalid target mode.")
    for name, low, high in (("units", 1, 100000), ("fee", 0, 100000), ("limit", 1, 50),
                            ("target", .01, 10000), ("stop", .01, 10000)):
        n = float(cfg[name])
        if not low <= n <= high or round(n, 2) != n or (name in ("units", "limit") and not n.is_integer()):
            raise ValueError(f"Check {name}. Allowed range is {low} to {high}.")
        cfg[name] = int(n) if n.is_integer() else n
    end = minute(cfg["eod"])
    if not 570 <= end <= CLOSE or end % 5:
        raise ValueError("Use a five-minute square-off time between 09:30 and 15:30 IST.")
    cfg["eod"] = hhmm(end)
    if cfg["rule"] != "Every":
        cfg["limit"] = 1
    return cfg


def candles(rows, through):
    """Require contiguous bars from the open. Never treat a partial session as complete."""
    bars = []
    pv = total = 0
    for t in range(OPEN, min(through, CLOSE) - 4, 5):
        if t not in rows:
            return bars, f"Waiting for the {hhmm(t)} candle from FYERS."
        high, low, close, volume = rows[t]
        if not (all(isfinite(n) for n in rows[t]) and 0 < low <= close <= high and volume >= 0):
            return bars, f"Invalid candle at {hhmm(t)}. Retrying."
        total += volume
        pv += (high + low + close) / 3 * volume
        w = pv / total if total else None
        side = None
        if bars and bars[-1]["vwap"] is not None and w is not None:
            prev = bars[-1]
            if prev["close"] <= prev["vwap"] and close > w:
                side = "Up"
            elif prev["close"] >= prev["vwap"] and close < w:
                side = "Down"
        bars.append(dict(t=t, high=high, low=low, close=close, volume=volume, vwap=w, side=side))
    return bars, ""


def session(date, config, symbol, armed_at):
    return dict(date=date, config=config, symbol=symbol, armed=armed_at,
                processed=OPEN, first=None, trades=[], active=True, message="Waiting for the first cross.")


def position(day):
    if day and day["trades"] and day["trades"][-1]["exit"] is None:
        return day["trades"][-1]


def mark(trade, price):
    pts = round((price - trade["entry"]) * trade["sign"], 2)
    return dict(points=pts, net=round(pts * trade["units"] - trade["fee"], 2))


def finish(day, price, when, reason):
    trade = position(day)
    trade.update(exit=price, exited=when, reason=reason, **mark(trade, price))
    day["active"] = (len(day["trades"]) < day["config"]["limit"] and reason not in ("EOD", "Manual"))
    day["message"] = f"{reason} exit at {price:,.2f}. " + ("Watching for a new cross." if day["active"] else "Session complete.")


def check_exit(day, high, low, when):
    trade = position(day)
    if not trade:
        return
    long = trade["sign"] == 1
    target, stop = trade["target"], trade["stop"]
    if (low <= stop if long else high >= stop):
        finish(day, stop, when, "Stop")
    elif target is not None and (high >= target if long else low <= target):
        finish(day, target, when, "Target")


def advance(day, bars, now_seconds, replay=False):
    """Apply each completed candle once. Fresh live entries require a close within 60 seconds."""
    cfg = day["config"]
    end = minute(cfg["eod"])
    for bar in bars:
        t = bar["t"] + 5
        if t <= day["processed"] or not day["active"]:
            continue
        day["processed"] = t
        side = bar["side"]
        if side and not day["first"]:
            day["first"] = dict(side=side, time=hhmm(t), price=bar["close"], vwap=bar["vwap"])
        occupied = position(day) is not None
        if occupied:
            check_exit(day, bar["high"], bar["low"], hhmm(t))
        if t >= end:
            if position(day):
                finish(day, bar["close"], hhmm(t), "EOD")
            else:
                day.update(active=False, message="Square-off time reached. Session complete.")
            return
        if occupied or not side:
            continue
        if day["trades"] and day["trades"][-1]["exited"] > hhmm(bar["t"]):
            continue  # A quote closed the last position during this candle.
        skip = ""
        if t * 60 <= day["armed"] or (not replay and now_seconds - t * 60 > 60):
            skip = "The cross occurred before start or arrived late."
        elif cfg["rule"] == "Morning" and not 570 <= bar["t"] <= 720:
            skip = "First cross outside the morning window."
        elif cfg["direction"] not in ("Both", side):
            skip = f"First cross was {side.lower()}. Direction filter skipped it."
        if skip:
            if cfg["rule"] != "Every":
                day.update(active=False, message=skip + " No trade today.")
            continue
        sign = 1 if side == "Up" else -1
        price = bar["close"]
        day["trades"].append(dict(side=side, sign=sign, entry=price, entered=hhmm(t),
            vwap=round(bar["vwap"], 2), units=cfg["units"], fee=cfg["fee"],
            stop=round(price - sign * cfg["stop"], 2),
            target=None if cfg["hold"] else round(price + sign * cfg["target"], 2),
            exit=None, reason="Open"))
        day["message"] = f"Paper {'long' if sign == 1 else 'short'} opened at {price:,.2f}."
