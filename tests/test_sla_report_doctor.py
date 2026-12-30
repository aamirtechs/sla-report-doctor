"""Tests for sla-report-doctor. Run: python3 -m unittest discover -s tests -v"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sla_report_doctor as sla

NOW = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)


def ticket(tid, priority, created, first=None, resolved=None, status=None, agent=None):
    record = {"id": tid, "priority": priority, "created": created}
    if first is not None:
        record["first_response"] = first
    if resolved is not None:
        record["resolved"] = resolved
    if status is not None:
        record["status"] = status
    if agent is not None:
        record["agent"] = agent
    return record


def run_cli(args):
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "sla_report_doctor.py")
    return subprocess.run([sys.executable, script] + args, capture_output=True, text=True)


def write_json(directory, name, data):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


class TestEvaluation(unittest.TestCase):
    def test_response_met_resolution_breached(self):
        result = sla.evaluate_ticket(
            ticket("T-1", "High", "2026-11-02T09:00:00Z",
                   "2026-11-02T11:30:00Z", "2026-11-03T10:00:00Z", "resolved"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["first_response_minutes"], 150)
        self.assertEqual(result["response_status"], "MET")
        self.assertEqual(result["resolution_minutes"], 1500)
        self.assertEqual(result["resolution_status"], "BREACHED")

    def test_breached_first_response(self):
        result = sla.evaluate_ticket(
            ticket("T-2", "Urgent", "2026-11-02T09:00:00Z",
                   "2026-11-02T12:00:00Z", status="open"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["response_status"], "BREACHED")

    def test_pending_open_ticket(self):
        result = sla.evaluate_ticket(
            ticket("T-3", "Low", "2026-11-03T11:00:00Z", status="open"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["response_status"], "PENDING")
        self.assertEqual(result["resolution_status"], "PENDING")
        self.assertIsNone(result["first_response_minutes"])
        self.assertIsNone(result["resolution_minutes"])

    def test_open_ticket_past_target_is_breach(self):
        result = sla.evaluate_ticket(
            ticket("T-4", "Urgent", "2026-11-02T09:00:00Z", status="open"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["response_status"], "BREACHED")
        self.assertEqual(result["resolution_status"], "BREACHED")

    def test_resolved_without_reply_is_breach(self):
        result = sla.evaluate_ticket(
            ticket("T-5", "Normal", "2026-11-02T09:00:00Z",
                   resolved="2026-11-02T10:00:00Z", status="resolved"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["response_status"], "BREACHED")
        self.assertEqual(result["resolution_status"], "MET")

    def test_exact_target_is_met(self):
        result = sla.evaluate_ticket(
            ticket("T-6", "High", "2026-11-02T09:00:00Z",
                   "2026-11-02T13:00:00Z", status="open"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["response_status"], "MET")

    def test_unknown_priority_rejected(self):
        with self.assertRaises(ValueError):
            sla.evaluate_ticket(
                ticket("T-7", "Cosmic", "2026-11-02T09:00:00Z"),
                sla.DEFAULT_POLICY, NOW, None)

    def test_missing_created_rejected(self):
        with self.assertRaises(ValueError):
            sla.evaluate_ticket({"id": "T-8", "priority": "High"},
                                sla.DEFAULT_POLICY, NOW, None)

    def test_reply_before_created_rejected(self):
        with self.assertRaises(ValueError):
            sla.evaluate_ticket(
                ticket("T-9", "High", "2026-11-02T09:00:00Z",
                       "2026-11-02T08:00:00Z"),
                sla.DEFAULT_POLICY, NOW, None)

    def test_naive_datetime_treated_as_utc(self):
        result = sla.evaluate_ticket(
            ticket("T-10", "High", "2026-11-02T09:00:00",
                   "2026-11-02T10:00:00", status="open"),
            sla.DEFAULT_POLICY, NOW, None)
        self.assertEqual(result["first_response_minutes"], 60)


class TestBusinessHours(unittest.TestCase):
    def test_weekend_excluded(self):
        # Friday 16:00 to Monday 10:00, 09:00-17:00 window: 60 + 60 = 120
        start = datetime(2026, 10, 30, 16, 0, tzinfo=timezone.utc)  # Friday
        end = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)    # Monday
        from datetime import time as dtime
        minutes = sla.business_minutes(start, end, dtime(9, 0), dtime(17, 0),
                                       {1, 2, 3, 4, 5})
        self.assertEqual(minutes, 120)

    def test_business_hours_via_cli(self):
        record = ticket("T-11", "Normal", "2026-10-30T16:00:00Z",
                        "2026-11-02T10:00:00Z", status="open")
        result = sla.evaluate_ticket(
            record, sla.DEFAULT_POLICY, NOW,
            (__import__("datetime").time(9, 0), __import__("datetime").time(17, 0),
             {1, 2, 3, 4, 5}))
        self.assertEqual(result["first_response_minutes"], 120)
        self.assertEqual(result["response_status"], "MET")


class TestSummary(unittest.TestCase):
    def test_rates_and_breach_list(self):
        results = [
            sla.evaluate_ticket(
                ticket("T-20", "High", "2026-11-02T09:00:00Z",
                       "2026-11-02T10:00:00Z", "2026-11-02T12:00:00Z", "resolved", "Sara"),
                sla.DEFAULT_POLICY, NOW, None),
            sla.evaluate_ticket(
                ticket("T-21", "High", "2026-11-02T09:00:00Z",
                       "2026-11-02T20:00:00Z", status="open", agent="Sara"),
                sla.DEFAULT_POLICY, NOW, None),
        ]
        summary = sla.summarize(results)
        self.assertEqual(summary["tickets"], 2)
        self.assertEqual(summary["first_response"]["met"], 1)
        self.assertEqual(summary["first_response"]["breached"], 1)
        self.assertEqual(summary["first_response"]["rate"], 50.0)
        self.assertEqual([b["id"] for b in summary["breaches"]], ["T-21"])
        self.assertEqual(summary["by_agent"]["Sara"]["response_breaches"], 1)
        self.assertEqual(summary["by_priority"]["high"]["tickets"], 2)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = write_json(self.tmp.name, "tickets.json", [
            ticket("T-101", "High", "2026-11-02T09:00:00Z",
                   "2026-11-02T11:30:00Z", "2026-11-03T10:00:00Z", "resolved", "Sara"),
            ticket("T-102", "Urgent", "2026-11-02T09:00:00Z",
                   "2026-11-02T12:00:00Z", status="open", agent="Omar"),
            ticket("T-103", "Low", "2026-11-03T11:00:00Z", status="open", agent="Sara"),
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_csv_matches_json_report(self):
        path = os.path.join(self.tmp.name, "tickets.CSV")
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write('id,priority,agent,created,first_response,resolved,status\r\n'
                         'T-1,High,"Team, East",2026-11-02T09:00:00Z,,,open\r\n'
                         'T-2,Low,,2026-11-03T11:00:00Z,,2026-11-03T11:15:00Z,\r\n')
        records = [
            ticket("T-1", "High", "2026-11-02T09:00:00Z", status="open", agent="Team, East"),
            ticket("T-2", "Low", "2026-11-03T11:00:00Z", resolved="2026-11-03T11:15:00Z"),
        ]
        self.assertEqual(sla.load_tickets(path), records)
        reference = write_json(self.tmp.name, "reference.json", records)
        flags = ["--now", "2026-11-03T12:00:00Z", "--json", "--check"]
        actual = run_cli([path] + flags)
        self.assertEqual(actual.returncode, 1, actual.stderr)
        self.assertEqual(json.loads(actual.stdout), json.loads(run_cli([reference] + flags).stdout))

    def test_bad_csv_reports_input_error(self):
        path = os.path.join(self.tmp.name, "tickets.csv")
        for text in ("id,priority\nT-1,High\n", "id,priority,created\nT-2,High,\n",
                     'id,priority,created\n"T-3,High,2026-11-03T11:00:00Z\n'):
            with self.subTest(text=text):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                proc = run_cli([path])
                self.assertEqual(proc.returncode, 2)
                self.assertIn("error:", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_text_report(self):
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z"])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("T-101", proc.stdout)
        self.assertIn("Tickets: 3", proc.stdout)
        self.assertIn("Breached tickets: T-101, T-102", proc.stdout)

    def test_check_exit_code(self):
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z", "--check"])
        self.assertEqual(proc.returncode, 1)
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z",
                        "--priority", "Low", "--check"])
        self.assertEqual(proc.returncode, 0)

    def test_json_output(self):
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z", "--json"])
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["tickets"], 3)
        self.assertEqual(data["summary"]["resolution"]["breached"], 2)

    def test_agent_filter(self):
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z",
                        "--agent", "Omar", "--json"])
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["tickets"], 1)

    def test_bad_file_is_error(self):
        proc = run_cli(["/nonexistent/tickets.json"])
        self.assertEqual(proc.returncode, 2)

    def test_bad_business_hours_is_error(self):
        proc = run_cli([self.path, "--business-hours", "17:00-09:00"])
        self.assertEqual(proc.returncode, 2)

    def test_policy_file(self):
        policy_path = write_json(self.tmp.name, "policy.json",
                                 {"high": {"first_response": 30, "resolution": 60}})
        proc = run_cli([self.path, "--now", "2026-11-03T12:00:00Z",
                        "--policy", policy_path, "--json"])
        data = json.loads(proc.stdout)
        t101 = [t for t in data["tickets"] if t["id"] == "T-101"][0]
        self.assertEqual(t101["first_response_target"], 30)
        self.assertEqual(t101["response_status"], "BREACHED")


if __name__ == "__main__":
    unittest.main()
