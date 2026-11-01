"""Metadata pagination and long-lived desktop control are independent of gameplay."""
import io
import json
import queue
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from tools.lab import run_local_service as service


OWNER = '123e4567-e89b-42d3-a456-426614174000'


def event(**changes):
    return {"event": "request_completed", "instance": OWNER,
            "at": datetime.now(timezone.utc).isoformat(), "transport": "game",
            "command": 67008, "name": "game-67008", "status": "ok",
            "duration_ms": 123.456, "result_code": 0, "error": None, **changes}


class RequestJournalTests(unittest.TestCase):
    def test_metadata_pages_do_not_skip_rows_and_remain_detached(self):
        journal = service.RequestJournal()
        for _ in range(207):
            journal.append(event())
        first = journal.page({"after": 0, "limit": 100})
        second = journal.page({"after": first['nextCursor'], "limit": 100})
        final = journal.page({"after": second['nextCursor'], "limit": 100})
        self.assertEqual([row['id'] for page in (first, second, final) for row in page['entries']], list(range(1, 208)))
        first['entries'][0]['name'] = 'changed'
        self.assertEqual(journal.page({"after": 0, "limit": 1})['entries'][0]['name'], 'game-67008')
        self.assertEqual(journal.page({"after": 207, "limit": 100}),
                         {"entries": [], "nextCursor": 207, "dropped": 0})

    def test_retention_reports_exact_gap_and_never_includes_payloads(self):
        journal = service.RequestJournal()
        for _ in range(2003):
            journal.append(event())
        page = journal.page({"after": 1, "limit": 2})
        self.assertEqual(page['dropped'], 2)
        self.assertEqual([r['id'] for r in page['entries']], [4, 5])
        self.assertEqual(page['nextCursor'], 5)
        for values in ({"body": "secret"}, {"name": "/api?token=secret"},
                       {"error": "private exception"}, {"duration_ms": float('nan')},
                       {"duration_ms": -1}, {"command": True}, {"at": "private"}):
            journal.append(event(**values))
        self.assertEqual(journal.page({"after": 2003, "limit": 100})['entries'], [])

    def test_queries_validate_exact_integer_bounds(self):
        journal = service.RequestJournal()
        for payload in ({"after": True, "limit": 1}, {"after": -1, "limit": 1},
                        {"after": 0, "limit": 101}, {"after": 0, "limit": 0},
                        {"after": 0, "limit": 1, "path": "private"}):
            with self.subTest(payload=payload), self.assertRaises(service.ServiceError):
                journal.page(payload)

    def test_disk_failure_does_not_stop_owned_pipe_drain_or_lifecycle(self):
        class FullDisk:
            def write(self, _line):
                raise OSError('disk full')

        lines = [event(), {"event": "status", "instance": OWNER}, event(status='rejected', result_code=2)]
        phase = service.OwnedPhase({}, {}, Path('unused'), OWNER)
        phase.process = SimpleNamespace(stdout=io.StringIO(''.join(json.dumps(row)+'\n' for row in lines)))
        phase.journal = FullDisk()
        phase._pump()
        self.assertTrue(phase.journal_write_failed)
        self.assertEqual(phase.events.get_nowait(), lines[1])
        self.assertTrue(phase.events.empty())
        self.assertEqual(len(phase.requests.page({"after": 0, "limit": 100})['entries']), 2)

    def test_requests_envelope_and_replay_window_outlive_8192_polls(self):
        lines = []
        for _ in range(8200):
            lines.append(json.dumps({"version": 1, "ownerId": OWNER,
                "requestId": str(uuid.uuid4()), "command": "requests",
                "payload": {"after": 0, "limit": 100}}) + '\n')
        control = service.DesktopControl(OWNER, io.StringIO(''.join(lines)), io.StringIO())
        # Drain is performed by run() in production; avoid queue capacity in this parser test.
        control.requests = queue.Queue()
        control._read_requests()
        self.assertFalse(control.error)
        self.assertEqual(control.requests.qsize(), 8200)
        self.assertEqual(len(control._seen), 8192)
        self.assertEqual(len(control._seen_order), 8192)
        duplicate = service.DesktopControl(OWNER, io.StringIO(lines[-1] * 2), io.StringIO())
        duplicate._read_requests()
        self.assertTrue(duplicate.error)


if __name__ == '__main__':
    unittest.main()
