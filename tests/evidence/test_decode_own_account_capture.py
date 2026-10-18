from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.evidence import decode_own_account_capture as decoder


def candidate(*, up_stream="a", down_stream="b", down_boundary_variant=0):
    up_frames = [
        {"command": value, "offset": index * 4, "length": 4, "body_len": 0}
        for index, value in enumerate((10042, 10200))
    ]
    down_frames = [
        {"command": value, "offset": index * 4 + (down_boundary_variant if index else 0),
         "length": 4, "body_len": 0}
        for index, value in enumerate((10043, 10201))
    ]
    up_data = up_stream.encode("ascii")
    down_data = down_stream.encode("ascii")
    return {
        "up": {
            "complete": True,
            "origin_known": True,
            "captured_span_contiguous": True,
            "conflict_bytes": 0,
            "data": up_data,
            "stream_sha256": hashlib.sha256(up_data).hexdigest(),
        },
        "down": {
            "complete": True,
            "origin_known": True,
            "captured_span_contiguous": True,
            "conflict_bytes": 0,
            "data": down_data,
            "stream_sha256": hashlib.sha256(down_data).hexdigest(),
        },
        "parsed_up": {
            "error": None,
            "tail_bytes": 0,
            "parsed_bytes": len(up_data),
            "boundary_sha256": decoder.analyzer.frame_boundary_hash(up_frames),
            "frames": up_frames,
        },
        "parsed_down": {
            "error": None,
            "tail_bytes": 0,
            "parsed_bytes": len(down_data),
            "boundary_sha256": decoder.analyzer.frame_boundary_hash(down_frames),
            "frames": down_frames,
        },
        "up_frames": up_frames,
        "down_frames": down_frames,
    }


class DecodeOwnAccountCaptureTests(unittest.TestCase):
    def test_rejects_capture_hash_before_running_analyzer(self):
        with tempfile.TemporaryDirectory() as temporary:
            capture = Path(temporary) / "capture.pcapng"
            capture.write_bytes(b"synthetic capture")
            with mock.patch.object(decoder.analyzer, "run_capture_analysis") as analyze:
                with self.assertRaises(decoder.CaptureDecodeError) as error:
                    decoder.decode_capture(
                        capture,
                        Path(temporary) / "schema.json",
                        capture_sha256="0" * 64,
                        schema_sha256="1" * 64,
                    )
            self.assertEqual(error.exception.code, "capture-sha256-mismatch")
            self.assertEqual(str(error.exception), "capture-sha256-mismatch")
            analyze.assert_not_called()

    def test_deduplicates_only_identical_complete_bidirectional_game_streams(self):
        first = candidate()
        second = candidate()
        chosen, count = decoder._choose_unique_game([first, second])
        self.assertIs(chosen, first)
        self.assertEqual(count, 2)

        different = candidate(down_boundary_variant=1)
        with self.assertRaises(decoder.CaptureDecodeError) as error:
            decoder._choose_unique_game([first, different])
        self.assertEqual(error.exception.code, "game-flow-ambiguous")

        incomplete = candidate()
        incomplete["down"]["complete"] = False
        with self.assertRaises(decoder.CaptureDecodeError) as error:
            decoder._choose_unique_game([first, incomplete])
        self.assertEqual(error.exception.code, "game-flow-incomplete")

        class Forbidden:
            def __getattr__(self, _name):
                raise AssertionError("protected frame reached schema or codec")

        protected = candidate()
        protected["up"]["data"] = b""
        protected["down"]["data"] = b""
        protected["parsed_up"]["frames"] = [
            {"command": command}
            for command in (10038, 10039, 10042, 10050, 10051, 38014)
        ]
        protected["parsed_down"]["frames"] = [{"command": 10043}]
        rows, skipped = decoder._decode_frames(protected, Forbidden(), Forbidden())
        self.assertEqual(rows, [])
        self.assertEqual(skipped, 7)


if __name__ == "__main__":
    unittest.main()
