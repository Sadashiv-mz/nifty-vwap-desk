"""Small, deterministic market paths for paper execution and session recovery."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from desk import Desk, callback_code, IST
from strategy import settings, position


def clock(t):
    return datetime.fromisoformat("2026-12-30T" + t).replace(tzinfo=IST)


class Feed:
    data_base = "mock"
    symbol = "NSE:NIFTY27JANFUT"

    def __init__(self):
        self.price = 24990
        self.rows = {
            "09:15": (25000, 25000, 25000),
            "09:20": (25070, 24900, 24990),
            "09:25": (24995, 24985, 24990),
        }

    def history(self, symbol, resolution, start, end):
        assert symbol == self.symbol and resolution == "5"
        return [[int(clock(t).timestamp()), c, h, l, c, 1000] for t, (h,l,c) in self.rows.items()]

    def _get(self, url, params, context, retries):
        assert url == "mock/quotes" and params["symbols"] == self.symbol
        return {"d": [{"n": self.symbol, "v": {"lp": self.price}}]}


class PaperTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.feed = Feed()
        self.desk = self.connected()

    def connected(self):
        with patch("desk.now", return_value=clock("08:59")), patch("desk.load_replays",return_value={}):
            desk = Desk(self.folder)
        desk.api = self.feed
        desk.symbol = self.feed.symbol
        return desk

    def poll(self, text):
        at = clock(text)
        self.desk.last_history = 0
        with patch("desk.now",return_value=at):
            self.desk.tick(at)

    def test_signal_and_quote(self):
        self.desk.start({}, clock("09:00"))
        self.poll("09:24:59")
        self.assertIsNone(position(self.desk.day))
        self.poll("09:25:03")
        self.assertEqual(position(self.desk.day)["entry"],24990)
        self.feed.price = 24930
        self.poll("09:25:09")
        self.poll("09:25:13")
        self.assertFalse(self.desk.running)
        self.assertEqual(len(self.desk.day["trades"]),1)
        self.assertEqual(self.desk.day["trades"][0]["net"],3840)
        with self.assertRaises(ValueError):
            self.connected().start({}, clock("09:26"))

    def test_restart_and_bar_tie(self):
        self.desk.start({},clock("09:00"))
        self.poll("09:25:10")
        self.desk = self.connected()
        self.assertFalse(self.desk.running)
        self.feed.rows["09:25"] = (25050,24910,24970)
        self.desk.start({"stop":500},clock("09:29"))
        self.poll("09:30:05")
        self.assertEqual(self.desk.day["trades"][0]["net"],-2660)
        self.assertFalse(self.desk.running)

    def test_late_start(self):
        self.desk.start({},clock("09:26"))
        self.poll("09:30:10")
        self.assertEqual(self.desk.day["trades"],[])
        self.assertFalse(self.desk.running)

    def test_skip_first_up(self):
        self.feed.rows["09:20"] = (25025,24995,25020)
        self.desk.start({},clock("09:00"))
        self.poll("09:30:05")
        self.assertEqual(self.desk.day["first"]["side"],"Up")
        self.assertFalse(self.desk.running)
        self.assertEqual(self.desk.day["trades"],[])

    def test_hold_and_square_off(self):
        self.feed.rows["09:25"] = (24991,24900,24920)
        self.desk.start({"hold":True,"eod":"09:30"},clock("09:00"))
        self.poll("09:25:05")
        self.poll("09:30:05")
        trade = self.desk.day["trades"][0]
        self.assertEqual((trade["reason"],trade["net"]),("EOD",4490))

    def test_missing_open(self):
        self.feed.rows.pop("09:15")
        self.desk.start({},clock("09:00"))
        self.poll("09:25:05")
        self.assertTrue(self.desk.gap)
        self.assertEqual(self.desk.day["trades"],[])

    def test_manual_close(self):
        self.desk.start({},clock("09:00"))
        self.poll("09:25:05")
        with self.assertRaises(ValueError):
            self.desk.stop(clock("09:26:00"))
        self.feed.price = 24980
        self.poll("09:26:03")
        self.desk.stop(clock("09:26:05"))
        self.assertEqual(self.desk.day["trades"][0]["net"],590)

    def test_callback(self):
        redirect = "https://example.test/"
        url = redirect + "?code=200&auth_code=ABC&state=one"
        self.assertEqual(callback_code(url,redirect,"one"),"ABC")
        with self.assertRaises(ValueError):
            callback_code(url,redirect,"two")

    def test_bad_units(self):
        with self.assertRaises(ValueError):
            settings({"units":0})


if __name__ == "__main__":
    unittest.main()
