"""Local paper session, account sign-in and read-only market polling."""
import gzip
import csv
import json
import math
import secrets
import threading
import time
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from fyers_history import (FyersClient, FyersError, CredentialStore, IST,
                           parse_auth_input, fetch_active_futures_master)
from strategy import (OPEN, CLOSE, DEFAULTS, settings, session, position, mark, minute,
                      candles, advance, check_exit, finish)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def now():
    return datetime.now(IST)


def seconds(clock):
    return clock.hour * 3600 + clock.minute * 60 + clock.second


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(obj, allow_nan=False), encoding="utf8")
    temporary.replace(path)


def read(path, default):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else default


def callback_code(url, redirect, state):
    dest, expected = urlsplit(url.strip()), urlsplit(redirect)
    if (dest.scheme, dest.netloc, dest.path.rstrip("/")) != (expected.scheme, expected.netloc, expected.path.rstrip("/")):
        raise ValueError("Copy the full URL from the new FYERS redirect tab.")
    code, returned = parse_auth_input(url)
    if not returned or not returned.isascii() or not secrets.compare_digest(state, returned):
        raise ValueError("Use the newest sign-in link. This redirect belongs to another login.")
    return code


def history(api, symbol, date, end):
    start = datetime.fromisoformat(date).replace(tzinfo=IST, hour=9, minute=15)
    stop = start + timedelta(minutes=end - OPEN)
    rows = api.history(symbol, "5", int(start.timestamp()), int(stop.timestamp()) - 1)
    result = {}
    for ts, _, h, l, c, v in rows:
        dt = datetime.fromtimestamp(ts, IST)
        t = dt.hour * 60 + dt.minute
        if dt.date() == start.date() and OPEN <= t < end and t % 5 == 0 and not dt.second:
            result[t] = (h, l, c, v)
    return candles(result, end)


def quote(api, symbol):
    reply = api._get(api.data_base + "/quotes", {"symbols": symbol}, "quote", retries=0)
    for row in reply.get("d", []):
        value = row.get("v", {})
        if (row.get("n") or value.get("symbol")) != symbol:
            continue
        price = float(value.get("lp") or value.get("ltp") or 0)
        if math.isfinite(price) and price > 0:
            return price
    raise FyersError("Quote unavailable.")


def load_replays():
    archive = ROOT.parent / "nifty-vwap-lab" / "fyers-only.csv.gz"
    sessions = {}
    if archive.is_file():
        with gzip.open(archive, "rt", encoding="ascii") as f:
            for date, t, *fields in csv.reader(f):
                if OPEN <= int(t) < CLOSE:
                    sessions.setdefault(date, {})[int(t)] = tuple(map(float, fields))
    return {date: rows for date, rows in sessions.items() if len(rows) == 75}


class Desk:
    def __init__(self, folder=DATA):
        self.folder = folder
        self.lock = threading.RLock()
        self.journal = read(folder / "sessions.json", {})
        self.config = read(folder / "settings.json", DEFAULTS.copy())
        self.replays = load_replays()
        self.credentials = CredentialStore(ROOT.parent / "fyers-candle-body" / "data").load()
        self.api = self.challenge = None
        self.symbol = None
        self.date = ""
        self.rollover(now())

    def rollover(self, clock):
        date = clock.date().isoformat()
        if self.date == date:
            return
        self.api = self.challenge = self.symbol = None
        self.date = date
        self.bars = []
        self.error = self.gap = ""
        self.ltp = self.received = None
        self.last_history = 0
        self.date_key = next((d for d, day in self.journal.items() if position(day)), date)
        self.day = deepcopy(self.journal.get(self.date_key))
        self.running = False

    def save_settings(self, values):
        if self.running or position(self.day):
            raise ValueError("Stop monitoring before editing parameters.")
        config = settings(values)
        save(self.folder / "settings.json", config)
        self.config = config

    def persist(self):
        if self.day:
            date = self.day["date"]
            updated = {**self.journal, date: deepcopy(self.day)}
            try:
                save(self.folder / "sessions.json", updated)
            except OSError:
                self.day = deepcopy(self.journal.get(date))
                raise
            self.journal = updated

    def start_login(self):
        c = self.credentials
        if not (c.app_id and c.secret_key and c.redirect_uri):
            raise ValueError("Set up credentials.json using example-config.json, then restart the desk.")
        self.challenge = secrets.token_urlsafe(24)
        return {"url": FyersClient.build_auth_url(c.app_id, c.redirect_uri, self.challenge)}

    def login(self, url):
        with self.lock:
            c = self.credentials
            if not self.challenge:
                raise ValueError("Open a new FYERS sign-in link first.")
            state = self.challenge
            code = callback_code(url, c.redirect_uri, state)
        token = FyersClient.exchange_auth_code(c.app_id, c.secret_key, code)
        api = FyersClient(c.app_id, token, timeout=8)
        with self.lock:
            if state != self.challenge:
                raise ValueError("Sign-in expired. Start again.")
            self.challenge = None
            self.api = api
            self.symbol = None
            self.error = ""
            self.last_history = 0

    def start(self, values, clock):
        cfg = settings(values)
        if not self.api or not self.symbol:
            raise ValueError("Connect FYERS and wait for the NIFTY contract.")
        if self.running:
            raise ValueError("Already running.")
        if position(self.day):
            if self.date_key != self.date:
                raise ValueError("Waiting for prior session exit data.")
            self.running = True
            return
        if self.day and self.day["trades"]:
            cfg = self.day["config"]
        if seconds(clock) >= minute(cfg["eod"]) * 60:
            raise ValueError("Today’s square-off time has passed. Use replay or start tomorrow.")
        if self.day and self.day["trades"]:
            if not self.day["active"]:
                raise ValueError("Today’s session is complete.")
            self.day["armed"] = seconds(clock)
        else:
            self.save_settings(cfg)
            self.day = session(self.date, cfg, self.symbol, seconds(clock))
        self.persist()
        self.running = True
        self.last_history = 0

    def stop(self, clock):
        trade = position(self.day)
        if trade:
            if (not self.received or (clock - self.received).total_seconds() > 12
                    or self.date_key != self.date or seconds(clock) >= minute(self.day["config"]["eod"]) * 60):
                raise ValueError("Waiting for a fresh quote or the scheduled close. Monitoring continues.")
            finish(self.day, self.ltp, clock.strftime("%H:%M:%S"), "Manual")
        elif self.day and self.running:
            self.day["message"] = "Stopped by user."
        self.persist()
        self.running = False

    def replay(self, date, values):
        cfg = settings(values)
        if date not in self.replays:
            raise ValueError("Select an available historical session.")
        bars, gap = candles(self.replays[date], CLOSE)
        if gap:
            raise ValueError(gap)
        day = session(date, cfg, "NIFTY futures", 0)
        advance(day, bars, CLOSE * 60, replay=True)
        return dict(date=date, bars=bars, day=day, ltp=None, symbol=day["symbol"])

    def snapshot(self, clock):
        opened = position(self.day)
        price = self.ltp if self.ltp is not None else self.bars[-1]["close"] if self.bars else None
        archive = [dict(date=d, symbol=day["symbol"], **trade)
                   for d, day in sorted(self.journal.items(), reverse=True)
                   for trade in reversed(day["trades"])]
        return deepcopy(dict(date=self.date, time=clock.strftime("%H:%M:%S"),
            connected=bool(self.api), symbol=self.symbol, running=self.running,
            day=self.day, config=self.day["config"] if self.day and self.day["active"] and
            (self.running or self.day["trades"]) else self.config,
            bars=self.bars, ltp=self.ltp, error=self.error or self.gap,
            received=self.received.strftime("%H:%M:%S") if self.received else None,
            stale=bool(self.received and (clock-self.received).total_seconds() > 12),
            current=mark(opened, price) if opened and price and self.date_key == self.date else None,
            archive=archive))

    def tick(self, clock):
        with self.lock:
            self.rollover(clock)
            api = self.api
            if not api:
                return
            symbol = self.symbol
        if not symbol:
            contracts = fetch_active_futures_master(timeout=12)
            symbol = next((c.symbol for c in contracts if c.expiry >= clock.date()), None)
            if not symbol:
                raise FyersError("No active contract.")
            with self.lock:
                if api is not self.api:
                    return
                self.symbol = symbol
        if self.date_key != self.date:
            # Recover an interrupted position using only its original day's completed candles.
            bars, gap = history(api, symbol, self.date_key, CLOSE)
            with self.lock:
                if api is not self.api:
                    return
                advance(self.day, bars, CLOSE * 60)
                self.persist()
                if position(self.day):
                    self.gap = "Prior session pending. " + gap
                    return
                self.date_key = self.date
                self.day = deepcopy(self.journal.get(self.date))
                self.gap = ""
        sec = seconds(clock)
        end = min(CLOSE, (sec - 2) // 300 * 5)
        if sec < OPEN * 60:
            return
        trading = sec < CLOSE * 60
        need_bars = (end >= OPEN + 5 and (not self.bars or self.bars[-1]["t"] + 5 < end)
                     and time.monotonic() - self.last_history > (4 if trading or self.running else 90))
        if need_bars:
            self.last_history = time.monotonic()
            bars, gap = history(api, symbol, self.date, end)
            with self.lock:
                if api is not self.api:
                    return
                self.gap = gap
                if len(bars) >= len(self.bars):
                    self.bars = bars
                if end == CLOSE and not gap:
                    self.replays[self.date] = {b["t"]: (b["high"], b["low"], b["close"],
                                                        b["volume"]) for b in bars}
        clock = now()
        with self.lock:
            if api is not self.api or clock.date().isoformat() != self.date:
                return
            if self.running:
                before = deepcopy(self.day)
                advance(self.day, self.bars, seconds(clock))
                if self.day != before:
                    self.persist()
                self.running = self.day["active"]
            self.error = ""
        if not trading or seconds(clock) >= CLOSE * 60:
            return
        price = quote(api, symbol)
        with self.lock:
            if api is not self.api:
                return
            stamp = now()
            self.ltp, self.received = price, stamp
            if self.running and position(self.day) and not self.gap and stamp.date().isoformat() == self.date:
                sec = seconds(stamp)
                if self.day["processed"] * 60 <= sec < min(self.day["processed"] + 5, minute(self.day["config"]["eod"])) * 60:
                    check_exit(self.day, price, price, stamp.strftime("%H:%M:%S"))
                    if not position(self.day):
                        self.persist()
                        self.running = self.day["active"]

    def worker(self):
        while True:
            delay = 4
            try:
                self.tick(now())
            except FyersError as err:
                with self.lock:
                    if err.kind in ("auth", "auth_required", "auth_failed"):
                        self.api = None
                        self.error = "FYERS session expired. Sign in to resume monitoring."
                    else:
                        delay = 65 if err.kind == "rate_limit" else 10
                        self.error = f"FYERS data unavailable ({err.kind}). Retrying in {delay}s."
            except Exception as err:
                with self.lock:
                    self.error = f"Desk error ({type(err).__name__}). Check data and disk access. Retrying."
                    delay = 10
            time.sleep(delay)
