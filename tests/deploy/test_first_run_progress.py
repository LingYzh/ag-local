from pathlib import Path
import io
import json
import tempfile
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
from tools.deploy import first_run


class ProgressTests(unittest.TestCase):
    def test_new_and_existing_engine_counts_follow_real_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle, data, client = (root / name for name in ('bundle', 'data', 'client'))
            for directory in (bundle, data, client):
                directory.mkdir()
            files = {}
            for name in ('a', 'b'):
                source = bundle / name
                source.write_bytes(name.encode())
                files[name] = {'path': name, 'sha256': first_run.digest(source.read_bytes()), 'size': 1, 'role': 'runtime'}
            for _ in range(2):
                output = io.StringIO()
                with patch.object(first_run, '_progress_enabled', True), patch.object(first_run.sys, 'stderr', output):
                    first_run.engine_install(bundle, {}, files, 'a' * 64, data, client)
                frames = [json.loads(line[len(first_run.PROGRESS_PREFIX):]) for line in output.getvalue().splitlines()]
                self.assertEqual(frames[0]['completed'], 0)
                self.assertEqual(frames[-1]['completed'], 2)
                self.assertTrue(all(frame['total'] == 2 for frame in frames))

    def test_worker_relay_is_live_and_keeps_error_code(self):
        class Capture:
            def __init__(self):
                self.buffer = io.BytesIO()
                self.event = threading.Event()
            def write(self, data):
                raise AssertionError(data)
        capture = Capture()
        original_write = capture.buffer.write
        def write(data):
            result = original_write(data)
            capture.event.set()
            return result
        capture.buffer.write = write
        frame = first_run.PROGRESS_PREFIX + json.dumps({'version': 1, 'stage': 'engine', 'completed': 1, 'total': 2})
        source = ('import sys,time; print(' + repr(frame) + ',file=sys.stderr,flush=True); '
                  + 'time.sleep(0.5); print(' + repr(json.dumps({'error': 'fixture-error'}))
                  + ',file=sys.stderr,flush=True); sys.exit(7)')
        result = []
        with patch.object(first_run.sys, 'stderr', capture):
            thread = threading.Thread(target=lambda: result.append(first_run.run_worker_progress([sys.executable, '-c', source])))
            thread.start()
            self.assertTrue(capture.event.wait(2))
            self.assertTrue(thread.is_alive())
            thread.join(3)
        self.assertEqual(result[0].returncode, 7)
        self.assertEqual(json.loads(result[0].stderr)['error'], 'fixture-error')
        self.assertNotIn(b'fixture-error', capture.buffer.getvalue())

    def test_progress_validator_rejects_untrusted_values(self):
        self.assertFalse(first_run.valid_progress(b'private text'))
        for frame in ({'version': 1, 'stage': 'engine', 'completed': True, 'total': 1},
                      {'version': 1, 'stage': 'bad', 'completed': 0, 'total': 1},
                      {'version': 1, 'stage': 'engine', 'completed': 2, 'total': 1}):
            self.assertFalse(first_run.valid_progress((first_run.PROGRESS_PREFIX + json.dumps(frame)).encode()))

    def test_progress_output_failure_does_not_abort_work(self):
        class BrokenOutput:
            def write(self, _data):
                raise BrokenPipeError('closed')
            def flush(self):
                raise OSError('closed')
        with patch.object(first_run, '_progress_enabled', True), patch.object(first_run, '_progress_output_open', True), \
                patch.object(first_run.sys, 'stderr', BrokenOutput()):
            first_run.progress('engine', 0, 1)
            self.assertFalse(first_run._progress_output_open)
            first_run.progress('engine', 1, 1)

    def test_closed_stderr_does_not_change_exit_code(self):
        source = ('from tools.deploy import first_run as f; f._progress_enabled=True; '
                  + 'f.progress("engine"); print("completed")')
        child = subprocess.Popen([sys.executable, '-c', source], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        child.stderr.close()
        output = child.stdout.read()
        child.stdout.close()
        self.assertEqual(child.wait(timeout=10), 0)
        self.assertEqual(output.strip(), b'completed')

    def test_relay_continues_draining_after_progress_output_fails(self):
        class BrokenBuffer:
            def write(self, _data):
                raise BrokenPipeError('closed')
            def flush(self):
                raise OSError('closed')
        class BrokenOutput:
            buffer = BrokenBuffer()
        frame = first_run.PROGRESS_PREFIX + json.dumps({'version': 1, 'stage': 'engine', 'completed': 1, 'total': 2})
        source = ('import sys; frame=' + repr(frame + '\n') + '; '
                  + 'sys.stderr.write(frame * 3000); sys.stderr.flush(); '
                  + 'sys.stdout.write(\'{"valid":true}\'); sys.stdout.flush()')
        with patch.object(first_run, '_progress_output_open', True), patch.object(first_run.sys, 'stderr', BrokenOutput()):
            result = first_run.run_worker_progress([sys.executable, '-c', source])
            self.assertFalse(first_run._progress_output_open)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {'valid': True})


if __name__ == '__main__':
    unittest.main()
