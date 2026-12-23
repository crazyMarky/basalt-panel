"""What the card remembers. basalt keeps its counters since the server started and only the last ten
requests; this keeps the days and the requests in a SQLite file beside the package, so the card can show
today and the last seven days - and keep them across restarts of basalt and of the widget alike.

    history.sqlite3
      days       one row per day: the counters that day added, folded from basalt's own totals
      requests   one row per finished request the widget saw (basalt's window holds only ten)
      marks      the counters' baseline, so a restart does not count the same tokens twice

The days hold raw counters and nothing derived: a price changed in settings.json re-prices the whole
history on the next read, and the reuse rate is recomputed the same way.
"""

import json
import sqlite3
import threading
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DB = APP_DIR / "history.sqlite3"
COUNTERS = ("requests", "prompt", "reused", "written", "prompt_ms", "decode_ms")
KEEP_DAYS = 90                                       # days of history kept; older ones are pruned

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
  day TEXT PRIMARY KEY,
  requests INTEGER NOT NULL DEFAULT 0, prompt INTEGER NOT NULL DEFAULT 0,
  reused INTEGER NOT NULL DEFAULT 0, written INTEGER NOT NULL DEFAULT 0,
  prompt_ms REAL NOT NULL DEFAULT 0, decode_ms REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY, ts REAL, slot INTEGER, path TEXT, finish TEXT,
  prompt INTEGER, reused INTEGER, output INTEGER, prompt_ms REAL, decode REAL,
  hit REAL, draft_off INTEGER, draft_acc INTEGER, draft_len REAL, ttft REAL, duration REAL,
  pcie REAL, ssd REAL);
CREATE INDEX IF NOT EXISTS requests_ts ON requests (ts);
CREATE TABLE IF NOT EXISTS marks (key TEXT PRIMARY KEY, value TEXT);
"""


def _log(message):
    from .collector import log                        # collector.py owns the log; imported here, not at the top
    log(message)


def day_of(stamp=None):
    """The local day a timestamp falls on, as the key the days table uses."""
    return time.strftime("%Y-%m-%d", time.localtime(stamp or time.time()))


def cost(counters, price_in=0, price_out=0):
    """The US dollars a set of counters costs, priced the way basalt prices them: a prompt splits into
    cache writes (the tokens that were not already held) and cache hits (the tokens that were), both at
    the input rate, and what was written is charged at the output rate."""
    given = counters.get("prompt") or 0
    held = min(counters.get("reused") or 0, given)
    return ((given - held) * (price_in or 0) + held * (price_in or 0)
            + (counters.get("written") or 0) * (price_out or 0)) / 1e6


def is_priced(price_in, price_out):
    """Whether anything is priced at all: without a price the card shows a dash, not a cost of zero."""
    return bool((price_in or 0) or (price_out or 0))


class History:
    """The file, opened once and guarded by a lock: basalt's stream and the collector's own tick both feed
    it, and the card reads it from whichever thread composed the last snapshot."""

    def __init__(self, path=None, keep=KEEP_DAYS):
        self.path = Path(path or DB)
        self.keep = max(int(keep or KEEP_DAYS), 1)
        self.lock = threading.RLock()                  # reentrant: today() and week() read under it too
        self.db = None
        self._open()

    def _open(self):
        try:
            self.db = sqlite3.connect(str(self.path), check_same_thread=False)
            self.db.row_factory = sqlite3.Row                # rows read by name below, not by position
            self.db.executescript(SCHEMA)
            self.db.commit()
            self._upgrade()
            self._prune()
        except sqlite3.Error as e:
            _log(f"history.sqlite3: {e!r}")
            self.db = None

    def _upgrade(self):
        """Columns added after a file was first written: CREATE TABLE IF NOT EXISTS leaves a table that is
        already there alone, so anything new is added here instead."""
        have = {row["name"] for row in self.db.execute("PRAGMA table_info(requests)")}
        for name in ("pcie", "ssd"):
            if name not in have:
                self.db.execute(f"ALTER TABLE requests ADD COLUMN {name} REAL")
        self.db.commit()

    def _prune(self):
        try:
            cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - self.keep * 86400))
            self.db.execute("DELETE FROM days WHERE day < ?", (cutoff,))
            self.db.execute("DELETE FROM requests WHERE ts < ?", (time.time() - self.keep * 86400,))
            self.db.commit()
        except sqlite3.Error:
            pass

    def close(self):
        with self.lock:
            if self.db:
                try:
                    self.db.close()
                except sqlite3.Error:
                    pass
                self.db = None

    # ---- writing -------------------------------------------------------------------------------
    def observe(self, totals, now=None):
        """Fold basalt's cumulative counters into today's row: whatever they grew by since the last look.
        A restart of the server resets its counters (and moves "since"), which is detected and not folded."""
        if not self.db or not isinstance(totals, dict):
            return
        stamp = now or time.time()
        day = day_of(stamp)
        try:
            since = float(totals.get("since") or 0)
            current = [float(totals.get(key) or 0) for key in COUNTERS]
        except (TypeError, ValueError):
            return
        with self.lock:
            try:
                base = self._baseline()
                if base is None or base.get("since") != since:
                    # First look, or the server restarted: its counters began again and "since" moved.
                    # Counting starts from zero only when the server itself started today - otherwise the
                    # whole run since its last restart would land on today's row.
                    started_today = time.mktime(time.strptime(day + " 00:00:00", "%Y-%m-%d %H:%M:%S")) <= since
                    delta = current if started_today else [0.0] * len(COUNTERS)
                else:
                    held = base.get("values") or [0.0] * len(COUNTERS)
                    delta = [max(value - held[index], 0.0) for index, value in enumerate(current)]
                self._write_baseline({"since": since, "values": current})
                if not any(delta):
                    return
                self.db.execute(
                    "INSERT INTO days (day, requests, prompt, reused, written, prompt_ms, decode_ms) "
                    "VALUES (?,ROUND(?),ROUND(?),ROUND(?),ROUND(?),?,?) "
                    "ON CONFLICT(day) DO UPDATE SET requests = requests + excluded.requests, "
                    "prompt = prompt + excluded.prompt, reused = reused + excluded.reused, "
                    "written = written + excluded.written, prompt_ms = prompt_ms + excluded.prompt_ms, "
                    "decode_ms = decode_ms + excluded.decode_ms",
                    (day, *delta))
                self.db.commit()
            except (sqlite3.Error, TypeError, ValueError) as e:
                _log(f"history observe: {e!r}")

    def remember(self, rows):
        """Every finished request basalt reported that is not in the file yet, one row each."""
        if not self.db or not isinstance(rows, list):
            return
        with self.lock:
            try:
                for row in rows:
                    if not isinstance(row, dict) or not row.get("id"):
                        continue
                    self.db.execute(
                        "INSERT OR IGNORE INTO requests (id, ts, slot, path, finish, prompt, reused, output,"
                        " prompt_ms, decode, hit, draft_off, draft_acc, draft_len, ttft, duration, pcie, ssd)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (str(row["id"]), row.get("time"), row.get("slot"), row.get("path"), row.get("finish"),
                         row.get("prompt_tokens"), row.get("reused"), row.get("output_tokens"),
                         row.get("prompt_ms"), row.get("decode_tok_s"), row.get("hit_rate"),
                         row.get("drafts_offered"), row.get("drafts_accepted"), row.get("draft_len"),
                         row.get("ttft_s"), row.get("duration_s"), row.get("pcie_share"),
                         row.get("ssd_share")))
                self.db.commit()
            except (sqlite3.Error, TypeError, ValueError) as e:
                _log(f"history remember: {e!r}")

    def _baseline(self):
        try:
            row = self.db.execute("SELECT value FROM marks WHERE key = 'totals'").fetchone()
            return json.loads(row[0]) if row else None
        except (sqlite3.Error, ValueError, TypeError):
            return None

    def _write_baseline(self, base):
        try:
            self.db.execute("INSERT OR REPLACE INTO marks (key, value) VALUES ('totals', ?)", (json.dumps(base),))
            self.db.commit()
        except (sqlite3.Error, ValueError):
            pass

    def mark(self, key, value):
        """Something the widget remembers between runs: a notification's cooldown, the last version announced."""
        with self.lock:
            try:
                self.db.execute("INSERT OR REPLACE INTO marks (key, value) VALUES (?, ?)", (key, str(value)))
                self.db.commit()
            except (sqlite3.Error, TypeError):
                pass

    def marked(self, key, default=""):
        with self.lock:
            try:
                row = self.db.execute("SELECT value FROM marks WHERE key = ?", (key,)).fetchone()
                return row[0] if row else default
            except sqlite3.Error:
                return default

    # ---- reading -------------------------------------------------------------------------------
    def _day(self, day):
        try:
            row = self.db.execute("SELECT day, requests, prompt, reused, written, prompt_ms, decode_ms"
                                  " FROM days WHERE day = ?", (day,)).fetchone()
        except sqlite3.Error:
            row = None
        if not row:
            return {"day": day, "requests": 0, "prompt": 0, "reused": 0, "written": 0,
                    "prompt_ms": 0.0, "decode_ms": 0.0}
        keys = ("day", "requests", "prompt", "reused", "written", "prompt_ms", "decode_ms")
        return dict(zip(keys, row))

    def _seen(self, day):
        """(counters, drafts) that the requests in the file add up to on that day. basalt's totals cannot be
        split into days, but its requests carry their own timestamps - and its window holds the last ten,
        all of them recent, which is what keeps the day the history begins from being a zero."""
        with self.lock:
            try:
                row = self.db.execute(
                    "SELECT COUNT(*), COALESCE(SUM(prompt), 0), COALESCE(SUM(reused), 0),"
                    " COALESCE(SUM(output), 0), COALESCE(SUM(prompt_ms), 0),"
                    " COALESCE(SUM(CASE WHEN decode > 0 THEN output * 1000.0 / decode ELSE 0 END), 0),"
                    " COALESCE(SUM(draft_off), 0), COALESCE(SUM(draft_acc), 0)"
                    " FROM requests WHERE strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime') = ?", (day,)).fetchone()
            except sqlite3.Error:
                row = None
        count, prompt, reused, written, prompt_ms, decode_ms, offered, accepted = row or (0,) * 8
        return ({"day": day, "requests": count or 0, "prompt": prompt or 0, "reused": reused or 0,
                 "written": written or 0, "prompt_ms": prompt_ms or 0.0, "decode_ms": decode_ms or 0.0},
                {"offered": offered or 0, "accepted": accepted or 0})

    def summary(self, day, prices=(0, 0)):
        """One day as the card shows it: the counters, the reuse rate, the cost at today's prices, and the
        draft acceptance of the requests seen that day."""
        row = self._day(day)
        seen, drafts = self._seen(day)
        if not row["requests"]:
            row = seen                     # nothing folded from the totals yet: the requests are all there is
        given = row["prompt"] or 0
        priced = is_priced(*prices)
        return {**row,
                "reuse": (row["reused"] or 0) / given if given else None,
                "cost": cost(row, *prices) if priced else None,
                "priced": priced,
                "drafts": {**drafts, "seen": row["requests"], "rate": drafts["accepted"] / drafts["offered"]
                           if drafts["offered"] else None}}

    def today(self, prices=(0, 0)):
        return self.summary(day_of(), prices)

    def week(self, prices=(0, 0), days=7):
        """The last `days` days, oldest first, a day with nothing recorded as a zeroed row: the chart needs
        every day to be there or the bars would lie about the gaps."""
        today = day_of()
        with self.lock:
            result = []
            for offset in range(days - 1, -1, -1):
                day = time.strftime("%Y-%m-%d", time.localtime(time.time() - offset * 86400))
                row = self.summary(day, prices)
                row["today"] = day == today
                result.append(row)
        return result

    def requests(self, limit=60, day=None):
        """The requests the file holds, newest first (the card's own record, longer than basalt's window)."""
        columns = ("id, ts, slot, path, finish, prompt, reused, output, prompt_ms, decode, hit, draft_off,"
                   " draft_acc, draft_len, ttft, duration, pcie, ssd")
        with self.lock:
            try:
                if day:
                    rows = self.db.execute(
                        f"SELECT {columns} FROM requests"
                        " WHERE strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime') = ?"
                        " ORDER BY ts DESC LIMIT ?", (day, limit)).fetchall()
                else:
                    rows = self.db.execute(
                        f"SELECT {columns} FROM requests ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
            except sqlite3.Error:
                return []
        # in the shape basalt reports them, so the card reads its own record and basalt's the same way
        names = {"id": "id", "ts": "time", "slot": "slot", "path": "path", "finish": "finish",
                 "prompt": "prompt_tokens", "reused": "reused", "output": "output_tokens",
                 "prompt_ms": "prompt_ms", "decode": "decode_tok_s", "hit": "hit_rate",
                 "draft_off": "drafts_offered", "draft_acc": "drafts_accepted", "draft_len": "draft_len",
                 "ttft": "ttft_s", "duration": "duration_s", "pcie": "pcie_share", "ssd": "ssd_share"}
        return [{names[key]: value for key, value in zip(names, row)} for row in rows]

    def agg(self, limit=60):
        """The recent window as three plain figures: how many requests it holds, how much of the reading
        the cache already held, and how long the waiting added up to - the one-line verdict the card
        prints over the list."""
        with self.lock:
            try:
                row = self.db.execute(
                    "SELECT count(*), coalesce(sum(prompt), 0), coalesce(sum(reused), 0),"
                    " coalesce(sum(duration), 0) FROM"
                    " (SELECT * FROM requests ORDER BY ts DESC LIMIT ?)", (limit,)).fetchone()
            except sqlite3.Error:
                return {}
        n, prompt, reused, wait = row
        return {"count": n, "reused": reused / prompt if prompt else None, "wait": wait}

    def day_stats(self, day=None):
        """Today's requests as the plain figures the card prints under its tiles: the whole day's average
        generation speed (tokens written over the time spent writing them) and the median time to the
        first token and to the whole answer. Medians, not means: one cold start must not set the tone."""
        rows = self.requests(2000, day or time.strftime("%Y-%m-%d"))
        written = sum(r["output_tokens"] or 0 for r in rows)
        seconds = sum((r["duration_s"] or 0) - (r["prompt_ms"] or 0) / 1000 for r in rows if r["output_tokens"])
        med = lambda xs: xs[len(xs) // 2] if xs else None
        ttfts = sorted(r["ttft_s"] for r in rows if r["ttft_s"] is not None)
        durs = sorted(r["duration_s"] for r in rows if r["duration_s"] is not None)
        return {"count": len(rows), "speed_avg": written / seconds if seconds > 0 else None,
                "ttft_med": med(ttfts), "dur_med": med(durs)}