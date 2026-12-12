"""离线台账测试：只读写临时目录里的一个 JSON 文件。

不启动任何外部服务，不涉及任何网络路径，也不需要临时端口。
"""
from __future__ import annotations

import datetime as _dt
import io
import json
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import loomy_checkin_log as ledger  # noqa: E402


def run_cli(*args: str) -> dict:
    """跑一次命令行入口，返回解析后的 JSON 输出。"""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = ledger.main(list(args) + ["--json"])
    payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
    payload["_exit"] = code
    return payload


class LedgerFileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_mark_on_empty_ledger_writes_one_day(self):
        result = run_cli("mark", "--state-dir", self.dir)
        self.assertEqual(result["_exit"], 0)
        self.assertTrue(result["marked_today"])
        self.assertFalse(result["already_marked"])
        self.assertEqual(result["streak_days"], 1)
        self.assertEqual(result["total_days"], 1)

        stored = json.loads(pathlib.Path(result["ledger_path"]).read_text(encoding="utf-8"))
        self.assertEqual(stored["days"], [_dt.date.today().isoformat()])
        self.assertEqual(stored["version"], ledger.LEDGER_SCHEMA)

    def test_mark_twice_is_idempotent(self):
        first = run_cli("mark", "--state-dir", self.dir)
        second = run_cli("mark", "--state-dir", self.dir)
        self.assertFalse(first["already_marked"])
        self.assertTrue(second["already_marked"])
        self.assertEqual(second["total_days"], 1)
        self.assertEqual(first["ledger_path"], second["ledger_path"])

        stored = json.loads(pathlib.Path(second["ledger_path"]).read_text(encoding="utf-8"))
        self.assertEqual(len(stored["days"]), 1)

    def test_status_reports_unmarked_today(self):
        result = run_cli("status", "--state-dir", self.dir)
        self.assertEqual(result["_exit"], 0)
        self.assertFalse(result["marked_today"])
        self.assertEqual(result["streak_days"], 0)
        self.assertIsNone(result["last_marked_day"])
        self.assertEqual(result["date"], _dt.date.today().isoformat())

    def test_status_after_mark_reports_marked(self):
        run_cli("mark", "--state-dir", self.dir)
        result = run_cli("status", "--state-dir", self.dir)
        self.assertTrue(result["marked_today"])
        self.assertEqual(result["streak_days"], 1)

    def test_status_exposes_only_ledger_fields(self):
        result = run_cli("status", "--state-dir", self.dir)
        self.assertEqual(
            set(result) - {"_exit"},
            {
                "status",
                "version",
                "date",
                "marked_today",
                "streak_days",
                "total_days",
                "last_marked_day",
                "state_dir",
                "ledger_path",
                "message",
            },
        )


class StreakTests(unittest.TestCase):
    def _days(self, offsets):
        base = _dt.date.today()
        return {(base - _dt.timedelta(days=n)).isoformat() for n in offsets}

    def test_consecutive_days_ending_today(self):
        self.assertEqual(ledger.streak_days(self._days([0, 1, 2])), 3)

    def test_gap_stops_the_count(self):
        self.assertEqual(ledger.streak_days(self._days([0, 1, 3])), 2)

    def test_today_missing_counts_back_from_yesterday(self):
        self.assertEqual(ledger.streak_days(self._days([1, 2])), 2)

    def test_empty_ledger_has_no_streak(self):
        self.assertEqual(ledger.streak_days(set()), 0)

    def test_reference_date_is_honoured(self):
        days = {"2026-05-18", "2026-05-19", "2026-05-20"}
        self.assertEqual(ledger.streak_days(days, _dt.date(2026, 5, 20)), 3)

    def test_last_marked_day_is_the_newest(self):
        self.assertEqual(
            ledger.last_marked_day(self._days([0, 4, 9])),
            _dt.date.today().isoformat(),
        )


class LedgerRobustnessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_ledger_reads_as_empty(self):
        self.assertEqual(ledger.read_ledger(str(self.dir)), set())

    def test_corrupt_ledger_reads_as_empty(self):
        (self.dir / ledger.LEDGER_FILENAME).write_text("{not json", encoding="utf-8")
        self.assertEqual(ledger.read_ledger(str(self.dir)), set())

    def test_invalid_dates_are_dropped(self):
        (self.dir / ledger.LEDGER_FILENAME).write_text(
            json.dumps({"version": 1, "days": ["2026-05-20", "not-a-date", 7]}),
            encoding="utf-8",
        )
        self.assertEqual(ledger.read_ledger(str(self.dir)), {"2026-05-20"})

    def test_retention_caps_the_file(self):
        days = {
            (_dt.date(2020, 1, 1) + _dt.timedelta(days=n)).isoformat()
            for n in range(ledger.MAX_KEPT_DAYS + 20)
        }
        path = ledger.write_ledger(days, str(self.dir))
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(stored["days"]), ledger.MAX_KEPT_DAYS)
        self.assertEqual(stored["days"][-1], max(days))

    def test_parse_day_accepts_only_iso_dates(self):
        self.assertEqual(ledger.parse_day("2026-05-20"), _dt.date(2026, 5, 20))
        self.assertIsNone(ledger.parse_day("2026/05/20"))
        self.assertIsNone(ledger.parse_day(""))


class DoctorTests(unittest.TestCase):
    def test_doctor_reports_python_and_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("doctor", "--state-dir", tmp)
        self.assertEqual(result["_exit"], 0)
        self.assertTrue(result["python_ok"])
        self.assertTrue(result["state_dir_writable"])
        self.assertEqual(result["dependencies"], "standard library only")
        self.assertEqual(set(result) - {"_exit"}, {
            "status",
            "version",
            "python",
            "python_ok",
            "state_dir",
            "state_dir_writable",
            "dependencies",
        })

    def test_doctor_leaves_no_probe_file_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_cli("doctor", "--state-dir", tmp)
            self.assertEqual(list(pathlib.Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
