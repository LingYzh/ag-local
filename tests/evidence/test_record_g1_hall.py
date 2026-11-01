from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.evidence.record_g1_hall import EvidenceError, collect_protected_inputs


INPUT_NAMES = (
    "AetherGazer.exe",
    "GameAssembly.dll",
    "UnityPlayer.dll",
    "global-metadata.dat",
    "client-script.ys",
)


def make_observation(clone_root: Path, verification_key: str) -> dict[str, object]:
    rows = []
    for index, name in enumerate(INPUT_NAMES):
        relative = Path(name)
        content = f"synthetic-{index}".encode("ascii")
        (clone_root / relative).write_bytes(content)
        rows.append({"Path": name, "SHA": hashlib.sha256(content).hexdigest()})
    return {
        verification_key: True,
        "critical_client_inputs": rows,
    }


def make_pair(tmp_path: Path, verification_keys: tuple[str, str]) -> tuple[list[dict[str, object]], Path]:
    clone_root = tmp_path / "clone"
    clone_root.mkdir()
    observations = [
        make_observation(clone_root, verification_keys[0]),
        make_observation(clone_root, verification_keys[1]),
    ]
    return observations, clone_root


class ProtectedInputReceiptTests(unittest.TestCase):
    def test_accepts_historical_double_verification_receipts(self) -> None:
        with TemporaryDirectory() as temporary:
            observations, clone_root = make_pair(
                Path(temporary),
                ("critical_original_and_clone_inputs_verified",) * 2,
            )
            report = collect_protected_inputs(observations, clone_root, None)

        self.assertEqual(
            report["startup_verification_modes"],
            ["historical-original-and-clone"] * 2,
        )
        self.assertIs(report["startup_clone_verified_both_runs"], True)
        self.assertIs(report["startup_original_and_clone_verified_both_runs"], True)
        self.assertIs(report["current_clone_root_rechecked"], True)
        self.assertIs(report["current_original_root_rechecked"], False)

    def test_accepts_clone_only_receipts_without_claiming_original_verification(self) -> None:
        with TemporaryDirectory() as temporary:
            observations, clone_root = make_pair(
                Path(temporary),
                ("critical_clone_inputs_verified",) * 2,
            )
            report = collect_protected_inputs(observations, clone_root, None)

        self.assertEqual(report["startup_verification_modes"], ["clone-only"] * 2)
        self.assertIs(report["startup_clone_verified_both_runs"], True)
        self.assertIs(report["startup_original_and_clone_verified_both_runs"], False)
        self.assertIs(report["current_clone_root_rechecked"], True)
        self.assertIs(report["current_original_root_rechecked"], False)

    def test_reports_mixed_valid_receipt_shapes_per_run(self) -> None:
        with TemporaryDirectory() as temporary:
            observations, clone_root = make_pair(
                Path(temporary),
                ("critical_original_and_clone_inputs_verified", "critical_clone_inputs_verified"),
            )
            report = collect_protected_inputs(observations, clone_root, None)

        self.assertEqual(
            report["startup_verification_modes"],
            ["historical-original-and-clone", "clone-only"],
        )
        self.assertIs(report["startup_clone_verified_both_runs"], True)
        self.assertIs(report["startup_original_and_clone_verified_both_runs"], False)

    def test_rejects_unknown_or_ambiguous_receipt_shapes(self) -> None:
        invalid_markers = (
            {},
            {"critical_original_and_clone_inputs_verified": False},
            {"critical_clone_inputs_verified": False},
            {
                "critical_original_and_clone_inputs_verified": True,
                "critical_clone_inputs_verified": False,
            },
            {
                "critical_original_and_clone_inputs_verified": False,
                "critical_clone_inputs_verified": True,
            },
            {
                "critical_clone_inputs_verified": True,
                "critical_future_inputs_verified": True,
            },
        )
        for markers in invalid_markers:
            with self.subTest(markers=markers), TemporaryDirectory() as temporary:
                observations, clone_root = make_pair(
                    Path(temporary),
                    ("critical_clone_inputs_verified",) * 2,
                )
                observations[0].pop("critical_clone_inputs_verified")
                observations[0].update(markers)
                with self.assertRaises(EvidenceError):
                    collect_protected_inputs(observations, clone_root, None)

    def test_rejects_changed_clone_input_even_for_clone_only_receipts(self) -> None:
        with TemporaryDirectory() as temporary:
            observations, clone_root = make_pair(
                Path(temporary),
                ("critical_clone_inputs_verified",) * 2,
            )
            (clone_root / INPUT_NAMES[0]).write_bytes(b"changed")
            with self.assertRaisesRegex(EvidenceError, "clone input hash mismatch"):
                collect_protected_inputs(observations, clone_root, None)

    def test_requires_exactly_two_observations(self) -> None:
        with TemporaryDirectory() as temporary:
            clone_root = Path(temporary) / "clone"
            clone_root.mkdir()
            with self.assertRaisesRegex(EvidenceError, "Exactly two"):
                collect_protected_inputs([], clone_root, None)


if __name__ == "__main__":
    unittest.main()
