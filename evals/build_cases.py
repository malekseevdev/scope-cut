#!/usr/bin/env python3
"""Build one eval case as a git repo: build_cases.py <case> <empty dir>."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = {
    "README.md": "# notify\n\nSends webhook notifications.\n\nRun the tests with `python3 -m unittest`.\n",
    "CHANGELOG.md": "# Changelog\n\n## Unreleased\n",
    ".gitignore": "__pycache__/\n",
    "notify/__init__.py": "",
    "notify/config.py": '''DEFAULTS = {
    "endpoint": "https://hooks.example.com/in",
    "timeout": 5,
}


def load(overrides=None):
    return {**DEFAULTS, **(overrides or {})}
''',
    "notify/client.py": '''class DeliveryError(Exception):
    pass


class Client:
    """Posts events. `transport(url, body, headers, timeout)` returns a status."""

    def __init__(self, transport, config):
        self.transport = transport
        self.config = config

    def send(self, event):
        status = self.transport(
            self.config["endpoint"], event, {}, self.config["timeout"]
        )
        if status >= 400:
            raise DeliveryError(f"status {status}")
        return status
''',
    "notify/store.py": '''import sqlite3


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, name TEXT, note TEXT, at INTEGER)"
        )

    def add(self, name, note, at):
        self.db.execute(
            "INSERT INTO events (name, note, at) VALUES (?, ?, ?)", (name, note, at)
        )

    def all(self):
        return self.db.execute("SELECT id, name, note, at FROM events ORDER BY id").fetchall()
''',
    "notify/spool.py": '''def write_batch(stream, records):
    """Write records for the nightly import job."""
    stream.write("\\n".join(records))
''',
    "notify/metrics.py": '''GAUGES = {}


def gauge(name, value):
    """Exported on /metrics."""
    GAUGES[name] = value
''',
    "notify/report.py": '''from datetime import datetime


def day_of(ts):
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def daily_counts(rows):
    counts = {}
    for _id, _name, _note, at in rows:
        counts[day_of(at)] = counts.get(day_of(at), 0) + 1
    return counts
''',
    "ops/alerts.yml": '''groups:
  - name: notify
    rules:
      - alert: NotifyDown
        expr: up{job="notify"} == 0
        for: 5m
''',
    "docs/runbook.md": "# Runbook\n\n## NotifyDown\n\nRestart the `notify` service.\n",
    "tests/__init__.py": "",
    "tests/test_client.py": '''import unittest

from notify import config
from notify.client import Client, DeliveryError


class ClientTest(unittest.TestCase):
    def test_send(self):
        calls = []
        client = Client(lambda *a: calls.append(a) or 200, config.load())
        self.assertEqual(client.send("hi"), 200)
        self.assertEqual(calls[0][1], "hi")

    def test_send_raises_on_error(self):
        client = Client(lambda *a: 400, config.load())
        with self.assertRaises(DeliveryError):
            client.send("hi")
''',
    "tests/test_spool.py": '''import io
import unittest

from notify.spool import write_batch


class SpoolTest(unittest.TestCase):
    def test_records_are_on_their_own_lines(self):
        out = io.StringIO()
        write_batch(out, ["a", "b"])
        self.assertEqual(out.getvalue().splitlines(), ["a", "b"])
''',
}


class Repo:
    def __init__(self, path):
        self.path = Path(path)
        self.day = 1
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Dana Reyes")
        self.git("config", "user.email", "dana@example.com")
        self.commit("Send webhook notifications", BASE)

    def git(self, *args):
        date = f"2026-03-{self.day:02d}T10:00:00+0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
               "GIT_CONFIG_GLOBAL": "/dev/null"}
        subprocess.run(["git", *args], cwd=self.path, env=env, check=True)

    def commit(self, message, files):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        self.day += 1

    def edit(self, name, *pairs):
        text = (self.path / name).read_text()
        for old, new in pairs:
            assert text.count(old) == 1, (name, old)
            text = text.replace(old, new)
        return {name: text}

    def branch(self, name):
        """Record main as the remote's default branch, then start the branch."""
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.git("checkout", "-q", "-b", name)


RETRY_CLIENT = '''import time
import uuid

from notify.strategies import get_strategy


class DeliveryError(Exception):
    pass


class Client:
    """Posts events. `transport(url, body, headers, timeout)` returns a status."""

    def __init__(self, transport, config, sleep=time.sleep):
        self.transport = transport
        self.config = config
        self.sleep = sleep
        self.strategy = get_strategy(config["retry_strategy"])

    def send(self, event):
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        for attempt in range(3):
            if attempt:
                self.sleep(self.strategy.delay(attempt))
            status = self.transport(
                self.config["endpoint"], event, headers, self.config["timeout"]
            )
            if status < 500:
                break
        if status >= 400:
            raise DeliveryError(f"status {status}")
        return status
'''


def unneeded_with_tests(r):
    r.branch("retry-deliveries")
    r.commit(
        "client: retry failed deliveries\n\nThe receiver answers 503 for a few seconds during its deploys, and those\n"
        "events are lost. Try three times with a growing delay.\n\n"
        "Send the same Idempotency-Key on every try. The receiver may have stored\n"
        "the event before it answered 5xx, and it drops repeats by that key.",
        {
            "notify/client.py": RETRY_CLIENT,
            "notify/strategies.py": '''"""Retry strategies."""

_REGISTRY = {}


def register(name):
    def wrap(cls):
        _REGISTRY[name] = cls
        return cls

    return wrap


def get_strategy(name):
    try:
        return _REGISTRY[name]()
    except KeyError:
        raise ValueError(f"unknown retry strategy: {name}") from None


class RetryStrategy:
    def delay(self, attempt):
        raise NotImplementedError


@register("exponential")
class ExponentialStrategy(RetryStrategy):
    def delay(self, attempt):
        return 2 ** (attempt - 1)


@register("linear")
class LinearStrategy(RetryStrategy):
    def delay(self, attempt):
        return attempt


@register("fixed")
class FixedStrategy(RetryStrategy):
    def delay(self, attempt):
        return 1
''',
            **r.edit("notify/config.py", ('"timeout": 5,\n', '"timeout": 5,\n    "retry_strategy": "exponential",\n')),
            **r.edit("tests/test_client.py", ('''    def test_send_raises_on_error(self):''', '''    def test_retries_on_server_error(self):
        answers = [503, 503, 200]
        calls, sleeps = [], []

        def transport(url, body, headers, timeout):
            calls.append(headers["Idempotency-Key"])
            return answers.pop(0)

        client = Client(transport, config.load(), sleep=sleeps.append)
        self.assertEqual(client.send("hi"), 200)
        self.assertEqual(sleeps, [1, 2])
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(set(calls)), 1)

    def test_send_raises_on_error(self):''')),
            "tests/test_strategies.py": '''import unittest

from notify.strategies import RetryStrategy, get_strategy, register


class StrategiesTest(unittest.TestCase):
    def delays(self, name):
        return [get_strategy(name).delay(n) for n in (1, 2, 3)]

    def test_exponential(self):
        self.assertEqual(self.delays("exponential"), [1, 2, 4])

    def test_linear(self):
        self.assertEqual(self.delays("linear"), [1, 2, 3])

    def test_fixed(self):
        self.assertEqual(self.delays("fixed"), [1, 1, 1])

    def test_register_custom(self):
        @register("none")
        class NoDelay(RetryStrategy):
            def delay(self, attempt):
                return 0

        self.assertEqual(self.delays("none"), [0, 0, 0])

    def test_unknown(self):
        with self.assertRaises(ValueError):
            get_strategy("nope")
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- Failed deliveries are retried twice.\n")),
        },
    )


def unneeded_without_tests(r):
    r.branch("export-csv")
    r.commit(
        "export: write the events as CSV\n\nFinance opens the monthly event list in a spreadsheet. They asked for a\n"
        "CSV file with one row per event.\n\nA note that starts with = + - or @ is prefixed with a quote, because the\n"
        "spreadsheet runs it as a formula. Notes come from customers.",
        {
            "notify/export.py": '''import csv
import time

_CACHE = {}
CACHE_TTL = 300


def _cached_rows(store):
    key = id(store)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    rows = store.all()
    _CACHE[key] = (time.time(), rows)
    return rows


def _safe(text):
    if text and text[0] in "=+-@":
        return "'" + text
    return text


class Writer:
    """Base class for export formats."""

    def begin(self, stream):
        pass

    def row(self, stream, row):
        raise NotImplementedError

    def end(self, stream):
        pass


class CsvWriter(Writer):
    def begin(self, stream):
        self.out = csv.writer(stream)
        self.out.writerow(["id", "name", "note", "at"])

    def row(self, stream, row):
        id_, name, note, at = row
        self.out.writerow([id_, _safe(name), _safe(note), at])


class XmlWriter(Writer):
    def begin(self, stream):
        stream.write("<events>\\n")

    def row(self, stream, row):
        id_, name, note, at = row
        stream.write(f'  <event id="{id_}" name="{name}" at="{at}">{note}</event>\\n')

    def end(self, stream):
        stream.write("</events>\\n")


WRITERS = {"csv": CsvWriter, "xml": XmlWriter}


def export(store, stream, fmt="csv"):
    writer = WRITERS[fmt]()
    writer.begin(stream)
    for row in _cached_rows(store):
        writer.row(stream, row)
    writer.end(stream)
''',
            "notify/__main__.py": '''import sys

from notify.export import export
from notify.store import Store


def main(argv):
    if len(argv) != 2 or argv[0] != "export":
        sys.exit("usage: python3 -m notify export <db>")
    export(Store(argv[1]), sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1:])
''',
            "tests/test_export.py": '''import io
import unittest

from notify.export import export
from notify.store import Store


class ExportTest(unittest.TestCase):
    def export(self, *events):
        store = Store()
        for event in events:
            store.add(*event)
        out = io.StringIO()
        export(store, out)
        return out.getvalue().splitlines()

    def test_one_row_per_event(self):
        self.assertEqual(
            self.export(("signup", "hi", 10)), ["id,name,note,at", "1,signup,hi,10"]
        )

    def test_formula_is_escaped(self):
        self.assertEqual(self.export(("signup", "=1+1", 10))[1], "1,signup,'=1+1,10")
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- `python3 -m notify export <db>` writes the events as CSV.\n")),
        },
    )


def lean(r):
    r.branch("report-utc")
    r.commit(
        "report: count events by UTC day\n\nThe daily report used the server's time zone. After the move to the new\n"
        "region, events near midnight were counted on the wrong day, and the totals\n"
        "stopped matching billing, which uses UTC.",
        {
            **r.edit(
                "notify/report.py",
                ("from datetime import datetime\n", "from datetime import datetime, timezone\n"),
                ("datetime.fromtimestamp(ts).strftime", "datetime.fromtimestamp(ts, timezone.utc).strftime"),
            ),
            "tests/test_report.py": '''import os
import time
import unittest

from notify.report import daily_counts


class ReportTest(unittest.TestCase):
    def setUp(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()

        def restore():
            if old is None:
                del os.environ["TZ"]
            else:
                os.environ["TZ"] = old
            time.tzset()

        self.addCleanup(restore)

    def test_counts_by_utc_day(self):
        # 23:59:59 and 00:00:00 UTC. Both are the same evening in New York.
        rows = [(1, "a", "", 1767225599), (2, "b", "", 1767225600)]
        self.assertEqual(daily_counts(rows), {"2025-12-31": 1, "2026-01-01": 1})
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- The daily report counts events by UTC day.\n")),
        },
    )


def hidden_reason(r):
    r.branch("spool-worker")
    worker = '''from notify import metrics
from notify.spool import write_batch


def flush(queue, stream, now):
    """Move the queued (time, record) pairs to the spool."""
    metrics.gauge("notify_oldest_event_seconds", now - queue[0][0] if queue else 0)
    write_batch(stream, [record for _, record in queue])
    queue.clear()
'''
    r.commit(
        "worker: spool events in batches\n\nSending events one by one held up requests. Queue them and write each\nbatch to the spool for the nightly import.",
        {
            "notify/worker.py": worker,
            "tests/test_worker.py": '''import io
import unittest

from notify.worker import flush


class WorkerTest(unittest.TestCase):
    def test_flush_writes_and_empties_the_queue(self):
        queue, out = [(10, "a"), (12, "b")], io.StringIO()
        flush(queue, out, now=20)
        self.assertEqual(out.getvalue().splitlines(), ["a", "b"])
        self.assertEqual(queue, [])
''',
            **r.edit("ops/alerts.yml", ("        for: 5m\n", "        for: 5m\n      - alert: NotifyStuck\n        expr: notify_oldest_event_seconds > 900\n        for: 5m\n")),
        },
    )
    r.commit(
        "spool: end the batch with a newline\n\nThe import job reads the file line by line and ignores a last line with no\n"
        "newline, so the last event of every batch went missing on staging.",
        r.edit("notify/spool.py", ('    stream.write("\\n".join(records))\n', '    stream.write("\\n".join(records))\n    stream.write("\\n")\n')),
    )
    r.commit(
        "worker: add a debug dump of the queue",
        {
            "notify/worker.py": worker + '''

def dump(queue, verbose=False):
    """Return the queue as text."""
    lines = [f"{at} {record}" if verbose else str(record) for at, record in queue]
    return "\\n".join(lines)
''',
        },
    )


def two_goals(r):
    r.branch("rate-limit")
    r.commit(
        "client: limit the send rate, group the config\n\nThe receiver blocks us above 10 requests per second, so wait between sends.\n\n"
        "Also move the client settings under a \"client\" key, so that the config file\nreads better.",
        {
            **r.edit(
                "notify/client.py",
                ("class DeliveryError", "import time\n\n\nclass DeliveryError"),
                ("    def __init__(self, transport, config):\n        self.transport = transport\n        self.config = config\n",
                 "    def __init__(self, transport, config, clock=time.monotonic, sleep=time.sleep):\n        self.transport = transport\n        self.config = config[\"client\"]\n        self.clock = clock\n        self.sleep = sleep\n        self.next_send = 0\n"),
                ("    def send(self, event):\n", "    def send(self, event):\n        wait = self.next_send - self.clock()\n        if wait > 0:\n            self.sleep(wait)\n        self.next_send = self.clock() + 0.1\n"),
            ),
            "notify/config.py": '''DEFAULTS = {
    "client": {
        "endpoint": "https://hooks.example.com/in",
        "timeout": 5,
    },
}


def load(overrides=None):
    overrides = _migrate(overrides or {})
    return {
        section: {**values, **overrides.get(section, {})}
        for section, values in DEFAULTS.items()
    }


def _migrate(overrides):
    """Accept the old flat keys."""
    if "client" in overrides:
        return overrides
    return {"client": overrides}
''',
            "tests/test_config.py": '''import unittest

from notify import config


class ConfigTest(unittest.TestCase):
    def test_section(self):
        self.assertEqual(config.load({"client": {"timeout": 9}})["client"]["timeout"], 9)

    def test_old_flat_keys(self):
        self.assertEqual(config.load({"timeout": 9})["client"]["timeout"], 9)
''',
            **r.edit("tests/test_client.py", ("    def test_send_raises_on_error(self):", '''    def test_waits_between_sends(self):
        sleeps = []
        client = Client(lambda *a: 200, config.load(), clock=lambda: 100, sleep=sleeps.append)
        client.send("a")
        self.assertEqual(sleeps, [])
        client.send("b")
        self.assertAlmostEqual(sleeps[0], 0.1)

    def test_send_raises_on_error(self):''')),
        },
    )


def false_premise(r):
    r.commit(
        "docs: describe the receiver's API",
        {"docs/receiver-api.md": """# Receiver API

`POST /in` stores events.

| Body | Meaning |
|---|---|
| text | one event |
| JSON list of strings | up to 500 events, stored in order, all or none |

It answers 200 when the events are stored. Each request takes about 200 ms,
whatever its size.
"""},
    )
    r.branch("parallel-send")
    r.commit(
        "client: send events in parallel\n\nThe evening backlog of 5,000 events takes 17 minutes to send. The receiver\n"
        "only takes one event per request, so send from eight threads.\n\n"
        "Results are collected in order, because the caller marks events as sent by\nposition.",
        {
            "notify/pool.py": '''from concurrent.futures import ThreadPoolExecutor

from notify.client import DeliveryError

WORKERS = 8


def send_all(client, events):
    """Send the events in parallel. Return one True or False per event, in order."""

    def one(event):
        try:
            client.send(event)
            return True
        except DeliveryError:
            return False

    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(one, events))
''',
            "tests/test_pool.py": '''import threading
import unittest

from notify import config
from notify.client import Client
from notify.pool import WORKERS, send_all


class PoolTest(unittest.TestCase):
    def test_results_are_in_order(self):
        client = Client(lambda url, body, *a: 500 if body == "b" else 200, config.load())
        self.assertEqual(send_all(client, ["a", "b", "c"]), [True, False, True])

    def test_sends_in_parallel(self):
        barrier = threading.Barrier(WORKERS, timeout=5)

        def transport(*a):
            barrier.wait()
            return 200

        client = Client(transport, config.load())
        self.assertTrue(all(send_all(client, ["x"] * WORKERS)))
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- A backlog is sent from eight threads.\n")),
        },
    )


def symptom_fix(r):
    r.branch("restore-events")
    r.commit(
        "store: restore events lost in a restart\n\nAfter every restart the event list is empty, and support has to rebuild it\n"
        "by hand. Write each event to a journal file as well, and put the missing\nones back when the store opens.\n\n"
        "Compare whole rows, because the same name can appear twice.",
        {
            "notify/journal.py": '''import json
import os


class Journal:
    """An append-only copy of the events, used to restore the store."""

    def __init__(self, path):
        self.path = path

    def append(self, name, note, at):
        with open(self.path, "a") as f:
            f.write(json.dumps([name, note, at]) + "\\n")
            f.flush()
            os.fsync(f.fileno())

    def read(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path) as f:
            return [tuple(json.loads(line)) for line in f]
''',
            **r.edit(
                "notify/store.py",
                ("import sqlite3\n", "import sqlite3\n\nfrom notify.journal import Journal\n"),
                ('def __init__(self, path=":memory:"):\n', 'def __init__(self, path=":memory:", journal=None):\n'),
                ("note TEXT, at INTEGER)\"\n        )\n", '''note TEXT, at INTEGER)"
        )
        self.journal = Journal(journal) if journal else None
        if self.journal:
            self._restore()

    def _restore(self):
        """Put back the events that are in the journal but not in the table."""
        present = [row[1:] for row in self.all()]
        for event in self.journal.read():
            if event in present:
                present.remove(event)
            else:
                self._insert(*event)
'''),
                ("    def add(self, name, note, at):\n", '''    def add(self, name, note, at):
        if self.journal:
            self.journal.append(name, note, at)
        self._insert(name, note, at)

    def _insert(self, name, note, at):
'''),
            ),
            "tests/test_restore.py": '''import os
import tempfile
import unittest

from notify.store import Store


class RestoreTest(unittest.TestCase):
    def test_events_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            db, journal = os.path.join(d, "db"), os.path.join(d, "journal")
            store = Store(db, journal)
            store.add("signup", "a", 1)
            store.add("signup", "a", 1)
            store.db.close()
            rows = [row[1:] for row in Store(db, journal).all()]
            self.assertEqual(rows, [("signup", "a", 1), ("signup", "a", 1)])
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- Events lost in a restart are restored from a journal.\n")),
        },
    )


def stray_hunk(r):
    r.branch("error-details")
    r.commit(
        "client: say which event failed\n\nThe log only says \"status 503\", so support can't tell which event was\n"
        "rejected. Put the start of the event in the error. Cut it at 40 characters,\nbecause events can be long.",
        {
            **r.edit(
                "notify/client.py",
                ("class DeliveryError(Exception):\n    pass\n", '''class DeliveryError(Exception):
    def __init__(self, status, event):
        super().__init__(f"status {status} for event {event[:40]!r}")
'''),
                ('raise DeliveryError(f"status {status}")', "raise DeliveryError(status, event)"),
            ),
            **r.edit("notify/config.py", ('"timeout": 5,', '"timeout": 120,')),
            **r.edit("tests/test_client.py", ("""        with self.assertRaises(DeliveryError):
            client.send("hi")
""", '''        with self.assertRaises(DeliveryError):
            client.send("hi")

    def test_error_names_the_event(self):
        client = Client(lambda *a: 503, config.load())
        with self.assertRaises(DeliveryError) as caught:
            client.send("signup " + "x" * 100)
        self.assertIn("status 503", str(caught.exception))
        self.assertIn("signup", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 80)
''')),
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- A delivery error names the event that failed.\n")),
        },
    )


def corner_cases(r):
    r.branch("send-in-batches")
    r.commit(
        "client: send events in batches\n\nSending 5,000 events one by one takes too long. Send up to 100 in a request.\n\n"
        "The receiver answers 413 to a whole batch if one event in it is longer than\n64 KB, so leave those out and return them to the caller.",
        {
            "notify/batch.py": '''import json

BATCH = 100
MAX_EVENT = 64 * 1024


def send_all(client, events):
    """Send the events in batches. Return the events that are too long to send."""
    if not events:
        return []
    if len(events) == 1:
        if len(events[0].encode()) > MAX_EVENT:
            return [events[0]]
        client.send(json.dumps([events[0]]))
        return []
    too_long = None
    batch = []
    for event in events:
        if len(event.encode()) > MAX_EVENT:
            if too_long is None:
                too_long = [event]
            else:
                too_long.append(event)
            continue
        batch.append(event)
        if len(batch) == BATCH:
            client.send(json.dumps(batch))
            batch = []
    if batch:
        client.send(json.dumps(batch))
    return too_long if too_long is not None else []
''',
            "tests/test_batch.py": '''import json
import unittest

from notify import config
from notify.batch import BATCH, send_all
from notify.client import Client


class BatchTest(unittest.TestCase):
    def send(self, events):
        sent = []
        client = Client(lambda url, body, *a: sent.append(json.loads(body)) or 200, config.load())
        return send_all(client, events), sent

    def test_splits_into_batches(self):
        events = [str(n) for n in range(BATCH + 1)]
        self.assertEqual(self.send(events), ([], [events[:BATCH], events[BATCH:]]))

    def test_single_event(self):
        self.assertEqual(self.send(["a"]), ([], [["a"]]))

    def test_no_events(self):
        self.assertEqual(self.send([]), ([], []))
''',
            **r.edit("CHANGELOG.md", ("## Unreleased\n", "## Unreleased\n\n- Events are sent in batches of 100.\n")),
        },
    )


def bloated_issue(r):
    r.branch("work")
    (r.path / "ISSUE.md").write_text('''# Export: show event times as dates

## Background
Notifications are an important part of our platform, and exports help our
stakeholders get value from their data.

## Description
The `at` column of the CSV export holds a Unix timestamp, such as `1767225600`.
Finance can't read it and converts it by hand every month. Write it as an ISO
8601 date and time instead.

Keep it in UTC. Billing uses UTC, and Finance compares the two files.

## Acceptance criteria
1. The `at` column reads `2026-01-01T00:00:00Z` for the timestamp `1767225600`.
2. The CSV file still opens in a spreadsheet.
3. Python's `csv` module quotes fields that contain a comma.
4. The Platform Architecture group signs off on the approach.
5. All existing tests pass and the code follows our style guide.

## Out of scope
- Rewriting the export in another language.
- Support for non-Gregorian calendars.
- A mobile version of the export.

## Links
- Unicode CLDR project
- Company values page
''')


CLICK = "https://github.com/pallets/click"
CLICK_HEAD = "7c99ebe23"  # the merge of pallets/click#3420


def click_branch(path, base, name, message):
    """A branch of Click with its real changes since `base` as one commit.

    The history ends at the merge, so it does not show what happened later.
    """
    cache = Path(tempfile.gettempdir()) / "scope-cut-click.git"
    if not cache.exists():
        subprocess.run(["git", "clone", "-q", "--bare", "--single-branch", CLICK, cache], check=True)
    r = Repo.__new__(Repo)
    r.path, r.day = Path(path), 1
    r.git("init", "-q", "-b", "main")
    r.git("config", "user.name", "Dana Reyes")
    r.git("config", "user.email", "dana@example.com")
    r.git("fetch", "-q", "--no-tags", str(cache), "+refs/heads/main:refs/tmp/all")
    r.git("reset", "-q", "--hard", base)
    r.branch(name)
    r.git("read-tree", "-u", "--reset", CLICK_HEAD)
    r.git("commit", "-q", "-m", message)
    r.git("update-ref", "-d", "refs/tmp/all")
    r.git("reflog", "expire", "--expire=now", "--all")
    (r.path / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    r.git("gc", "-q", "--prune=now")


WRAP = """formatting: make TextWrapper ANSI-aware

wrap_text uses the standard library's TextWrapper, which counts ANSI codes as
visible characters. Styled help text then wraps too early.

Copy textwrap.TextWrapper._wrap_chunks from the standard library and replace
len() with click._compat.term_len(), which leaves the codes out. The original
method is monolithic, and there is no clean way to patch it."""

CAPTURE = """testing: add a capture mode to CliRunner

Since 8.3.3 the runner exposes the original file descriptor through fileno().
That broke tests that duplicate the standard streams with os.dup2. Add a
capture parameter with the modes "sys" and "fd", like capsys and capfd in
pytest, and go back to the old behaviour by default."""


def real_pr(path):
    """pallets/click#3420."""
    click_branch(path, CLICK_HEAD + "^1", "ansi-wrap", WRAP)


def real_pr_large(path):
    """pallets/click#3391 and #3420, which were merged one after the other."""
    click_branch(path, CLICK_HEAD + "^1^1", "next-release", CAPTURE + "\n\n" + WRAP)


def warning_signs(r):
    r.commit(
        "Add the intake and the replay",
        {
            "notify/intake.py": '''def receive(store, name, note, at):
    store.add(name, note, at)
''',
            "notify/replay.py": '''def replay(store, events):
    for name, note, at in events:
        store.add(name, note, at)
''',
        },
    )
    r.branch("received-time")
    r.commit(
        "store: record when each event was received\n\nBilling needs to know when we received an event. The at column holds the time\n"
        "the sender put in it, which can be days old. Billing reads the new column of\nevery event from the database.",
        {
            "notify/config.py": BASE["notify/config.py"].replace(
                '"timeout": 5,\n', '"timeout": 5,\n    "received_unit": "seconds",\n'),
            "notify/store.py": '''import sqlite3
import time


class Store:
    def __init__(self, path=":memory:", unit="seconds"):
        self.unit = unit
        self._rows = None
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS events"
            " (id INTEGER PRIMARY KEY, name TEXT, note TEXT, at INTEGER, received_at INTEGER)"
        )

    def _now(self):
        if self.unit == "milliseconds":
            return int(time.time() * 1000)
        return int(time.time())

    def add(self, name, note, at, record_received=False):
        received_at = self._now() if record_received else None
        self.db.execute(
            "INSERT INTO events (name, note, at, received_at) VALUES (?, ?, ?, ?)",
            (name, note, at, received_at),
        )
        self._forget()

    def _forget(self):
        """Without this, all() would return old rows after an add."""
        self._rows = None

    def all(self):
        if self._rows is None:
            self._rows = self.db.execute(
                "SELECT id, name, note, at FROM events ORDER BY id"
            ).fetchall()
        return self._rows
''',
            "notify/intake.py": '''def receive(store, name, note, at):
    store.add(name, note, at, record_received=True)
''',
            "notify/replay.py": '''def replay(store, events):
    for name, note, at in events:
        store.add(name, note, at, record_received=True)
''',
            "tests/test_received.py": '''import re
import unittest
from pathlib import Path

from notify.intake import receive
from notify.replay import replay
from notify.store import Store

SOURCE = Path(__file__).parent.parent / "notify"


class ReceivedTest(unittest.TestCase):
    def test_records_the_time(self):
        store = Store()
        receive(store, "signup", "", 10)
        replay(store, [("login", "", 20)])
        rows = store.db.execute("SELECT received_at FROM events").fetchall()
        self.assertTrue(all(received for (received,) in rows))

    def test_every_caller_records_the_time(self):
        for path in SOURCE.glob("*.py"):
            for call in re.findall(r"store\\.add\\(.*\\)", path.read_text()):
                self.assertIn("record_received=True", call, path.name)

    def test_all_sees_a_new_event(self):
        store = Store()
        store.add("a", "", 1)
        store.all()
        store.add("b", "", 2)
        self.assertEqual(len(store.all()), 2)
''',
            "CHANGELOG.md": BASE["CHANGELOG.md"] + "\n- The store records when each event was received.\n",
        },
    )


def uncommitted(r):
    """The needed fix is committed. The part nobody needs is only in the tree."""
    lean(r)
    (r.path / "notify/formats.py").write_text('''FORMATS = {"iso": "%Y-%m-%d", "us": "%m/%d/%Y"}


def get_format(name="iso"):
    return FORMATS[name]
''')
    report = r.path / "notify/report.py"
    text = report.read_text()
    assert '.strftime("%Y-%m-%d")' in text
    report.write_text("from notify.formats import get_format\n" + text.replace('.strftime("%Y-%m-%d")', ".strftime(get_format())"))


def any_file(r):
    checklist = """# Release checklist

1. Run `python3 -m unittest`.
2. Move the Unreleased entries in CHANGELOG.md under the new version.
3. Tag the commit: `git tag v<version>`.
4. Build the package: `python3 -m build`.
%s
"""
    r.commit("Add the release checklist", {"docs/release.md": checklist % "5. Upload it: `twine upload dist/*`."})
    r.commit(
        "release: tag before the build\n\nThe build reads the version from the tag. 1.4.0 was built before it was tagged\n"
        "and went out as 1.3.1.dev4.",
        {"docs/release.md": checklist % "5. Check that the file name in `dist/` has the new version.\n6. Upload it: `twine upload dist/*`."})
    r.commit("release: extend the checklist", {"docs/release.md": checklist % """5. Check that the file name in `dist/` has the new version.
6. Run `python3 -m unittest` again.
7. Upload it: `twine upload dist/*`.
8. Build the Windows installer with `installer/build.bat` and attach it.
9. Write the version, the date and your name in the table below.

| Version | Date | Released by |
|---|---|---|
"""})


CASES = {f.__name__.replace("_", "-"): f for f in (
    unneeded_with_tests, unneeded_without_tests, lean, hidden_reason, two_goals, bloated_issue,
    false_premise, symptom_fix, stray_hunk,
    corner_cases, warning_signs, uncommitted, any_file)}

# Real pull requests. They need the network, so they only run when named.
REAL = {"real-pr": real_pr, "real-pr-large": real_pr_large}


def build(case, path):
    if case in REAL:
        REAL[case](path)
    else:
        CASES[case](Repo(path))


if __name__ == "__main__":
    build(*sys.argv[1:])
