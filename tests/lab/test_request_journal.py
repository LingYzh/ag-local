"""Metadata pagination and long-lived desktop control are independent of gameplay."""
import io
import json
import queue
import tempfile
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

    def test_service_event_log_rotates_with_bounded_disk_retention(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            lines = [json.dumps({"event": "status", "instance": OWNER, "sequence": index}) + '\n'
                     for index in range(6)]
            phase = service.OwnedPhase({}, {}, output, OWNER)
            phase.journal = (output / "service-events.jsonl").open(
                "x", encoding="utf-8", newline=""
            )
            phase.process = SimpleNamespace(stdout=io.StringIO(''.join(lines)))
            with patch.object(service, "MAX_SERVICE_EVENT_LOG_BYTES", 128), \
                    patch.object(service, "SERVICE_EVENT_LOG_BACKUPS", 2):
                phase._pump()
            phase.journal.close()

            journal_files = [output / "service-events.jsonl",
                             output / "service-events.jsonl.1",
                             output / "service-events.jsonl.2"]
            self.assertEqual(phase.journal_rotations, 5)
            self.assertTrue(all(path.is_file() for path in journal_files))
            self.assertTrue(all(path.stat().st_size <= 128 for path in journal_files))
            retained = [json.loads(line)["sequence"] for path in reversed(journal_files)
                        for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(retained, [3, 4, 5])

    def test_rotation_rename_failure_keeps_draining_owned_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            lines = [json.dumps(event()) + '\n',
                     json.dumps({"event": "status", "instance": OWNER}) + '\n',
                     json.dumps(event(status="rejected", result_code=2)) + '\n']
            phase = service.OwnedPhase({}, {}, output, OWNER)
            phase.journal = (output / "service-events.jsonl").open(
                "x", encoding="utf-8", newline=""
            )
            phase.process = SimpleNamespace(stdout=io.StringIO(''.join(lines)))
            with patch.object(service, "MAX_SERVICE_EVENT_LOG_BYTES", 1), \
                    patch.object(Path, "replace", side_effect=OSError("file locked")):
                phase._pump()
            if phase.journal is not None:
                phase.journal.close()

            self.assertTrue(phase.journal_write_failed)
            self.assertEqual(phase.events.get_nowait(), {"event": "status", "instance": OWNER})
            self.assertTrue(phase.events.empty())
            self.assertEqual(len(phase.requests.page({"after": 0, "limit": 100})['entries']), 2)

    def test_journal_recovers_after_a_temporary_rotation_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            lines = [json.dumps({"event": "status", "instance": OWNER, "sequence": index}) + '\n'
                     for index in range(3)]
            phase = service.OwnedPhase({}, {}, output, OWNER)
            phase.journal = (output / "service-events.jsonl").open(
                "x", encoding="utf-8", newline=""
            )
            original_replace = Path.replace
            calls = 0

            def replace_after_first_failure(path, target):
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise OSError("file temporarily locked")
                return original_replace(path, target)

            with patch.object(service, "MAX_SERVICE_EVENT_LOG_BYTES", 128), \
                    patch.object(Path, "replace", new=replace_after_first_failure):
                phase.process = SimpleNamespace(stdout=io.StringIO(''.join(lines[:2])))
                with patch.object(service.time, "monotonic", return_value=0.0):
                    phase._pump()
                self.assertTrue(phase.journal_write_failed)
                self.assertTrue(phase.journal_degraded)

                phase.process = SimpleNamespace(stdout=io.StringIO(lines[2]))
                with patch.object(service.time, "monotonic", return_value=2.0):
                    phase._pump()
            phase.journal.flush()
            phase.journal.close()

            self.assertFalse(phase.journal_degraded)
            self.assertEqual(phase.journal_recoveries, 1)
            self.assertEqual(phase.journal_rotations, 1)
            active = output / "service-events.jsonl"
            self.assertEqual(active.read_bytes(), lines[2].encode("utf-8"))
            self.assertEqual(phase.journal_bytes, len(lines[2].encode("utf-8")))
            self.assertEqual([phase.events.get_nowait()["sequence"] for _ in range(3)], [0, 1, 2])

    def test_journal_recovery_waits_for_successful_write_and_flush(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            active = output / "service-events.jsonl"
            active.write_text("existing\n", encoding="utf-8", newline="")
            phase = service.OwnedPhase({}, {}, output, OWNER)
            phase.journal_degraded = True
            phase.journal_retry_at = 0.0
            phase.journal_retry_delay = 2.0

            class FailingWriter:
                def write(self, _line):
                    raise OSError("disk still full")

                def flush(self):
                    pass

                def close(self):
                    pass

            original_open = Path.open
            append_attempts = 0

            def open_with_two_write_failures(path, mode="r", *args, **kwargs):
                nonlocal append_attempts
                if path == active and mode == "a":
                    append_attempts += 1
                    if append_attempts <= 2:
                        return FailingWriter()
                return original_open(path, mode, *args, **kwargs)

            def pump_status(sequence, now):
                phase.process = SimpleNamespace(stdout=io.StringIO(json.dumps({
                    "event": "status", "instance": OWNER, "sequence": sequence
                }) + "\n"))
                with patch.object(service.time, "monotonic", return_value=now):
                    phase._pump()

            with patch.object(Path, "open", new=open_with_two_write_failures):
                pump_status(0, 0.0)
                self.assertEqual(append_attempts, 1)
                self.assertEqual(phase.journal_recoveries, 0)
                self.assertEqual(phase.journal_retry_at, 2.0)
                self.assertEqual(phase.journal_retry_delay, 4.0)

                pump_status(1, 1.0)
                self.assertEqual(append_attempts, 1)
                self.assertEqual(phase.journal_recoveries, 0)

                pump_status(2, 2.0)
                self.assertEqual(append_attempts, 2)
                self.assertEqual(phase.journal_recoveries, 0)
                self.assertEqual(phase.journal_retry_at, 6.0)
                self.assertEqual(phase.journal_retry_delay, 8.0)

                pump_status(3, 5.0)
                self.assertEqual(append_attempts, 2)
                self.assertEqual(phase.journal_recoveries, 0)

                pump_status(4, 6.0)

            self.assertEqual(append_attempts, 3)
            self.assertFalse(phase.journal_degraded)
            self.assertEqual(phase.journal_recoveries, 1)
            self.assertEqual(phase.journal_retry_delay, service.SERVICE_EVENT_LOG_RETRY_INITIAL_SECONDS)
            self.assertEqual(active.read_text(encoding="utf-8"),
                             "existing\n" + json.dumps({
                                 "event": "status", "instance": OWNER, "sequence": 4
                             }) + "\n")
            self.assertEqual([phase.events.get_nowait()["sequence"] for _ in range(5)], list(range(5)))
            phase.journal.close()

    def test_repeated_main_rotation_failure_preserves_existing_archives(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            active = output / "service-events.jsonl"
            active.write_text("active-original\n", encoding="utf-8", newline="")
            archives = [output / f"service-events.jsonl.{index}" for index in range(1, 4)]
            for index, archive in enumerate(archives, start=1):
                archive.write_text(f"archive-{index}\n", encoding="utf-8", newline="")
            original_contents = {path: path.read_bytes() for path in [active, *archives]}

            phase = service.OwnedPhase({}, {}, output, OWNER)
            phase.journal = active.open("a", encoding="utf-8", newline="")
            phase.journal_bytes = active.stat().st_size
            with patch.object(service, "MAX_SERVICE_EVENT_LOG_BYTES", 1), \
                    patch.object(Path, "replace", side_effect=OSError("main file locked")):
                for sequence, now in enumerate((0.0, 1.0, 3.0)):
                    phase.process = SimpleNamespace(stdout=io.StringIO(json.dumps({
                        "event": "status", "instance": OWNER, "sequence": sequence
                    }) + "\n"))
                    with patch.object(service.time, "monotonic", return_value=now):
                        phase._pump()

            self.assertTrue(phase.journal_write_failed)
            self.assertTrue(phase.journal_degraded)
            self.assertEqual(phase.journal_rotations, 0)
            self.assertEqual(phase.journal_recoveries, 0)
            self.assertEqual({path: path.read_bytes() for path in [active, *archives]}, original_contents)
            self.assertEqual([phase.events.get_nowait()["sequence"] for _ in range(3)], [0, 1, 2])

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
