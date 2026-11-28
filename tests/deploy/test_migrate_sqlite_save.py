"""Synthetic closed-set admission tests for the legacy SQLite migration inputs.

The state builders below are the existing H07 persistence test fixtures. They
are deliberately synthetic unit fixtures, not copies of a deployed account.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.deploy.migrate_sqlite_save import MigrationInputs, _sqlite_task_checkpoint
from v5_server.business import h07_settings_store
from v5_server.business.h09_receipts import registry_snapshot
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore,
    import_validated_legacy,
)

from tests.network.test_h07_continuous_rewards_store import (
    _BINDING,
    _v4_state,
    _v5_state,
    _v6_state,
)
from tests.network.test_h07_role_transaction_store import (
    _store_options,
    _v7_state,
)
from tests.network.test_h07_settings_store import (
    _legacy_state,
    _v2_state,
    _v3_state,
)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_json(path: Path, value: object) -> bytes:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    path.write_bytes(raw)
    return raw


def _synthetic_state(format_version: int) -> dict:
    """Use established H07 test builders, with a distinct preserved revision."""
    revision = 700 + format_version
    builders = {
        1: lambda: _legacy_state(binding=dict(_BINDING), revision=revision),
        2: lambda: _v2_state(binding=dict(_BINDING), revision=revision),
        3: lambda: _v3_state(binding=dict(_BINDING), revision=revision),
        4: lambda: _v4_state(binding=dict(_BINDING), revision=revision),
        5: lambda: _v5_state(binding=dict(_BINDING), revision=revision),
        6: lambda: _v6_state(binding=dict(_BINDING), revision=revision),
        7: lambda: _v7_state(binding=dict(_BINDING), revision=revision),
    }
    return builders[format_version]()


def _migration_inputs(tmp_path: Path, source_path: Path) -> MigrationInputs:
    """Construct a synthetic, hash-pinned profile for the closed input API."""
    schema_raw = b"synthetic-schema-artifact\n"
    schema_path = tmp_path / "schema.json"
    schema_path.write_bytes(schema_raw)
    approved_path = tmp_path / "approved.json"
    _write_json(approved_path, {
        "artifacts": {
            "schema": {"path": str(schema_path), "sha256": _sha256(schema_raw)},
        },
    })
    deployment_path = tmp_path / "deployment.json"
    _write_json(deployment_path, {"installation_id": "synthetic-installation-id"})
    profile_path = tmp_path / "profile.json"
    _write_json(profile_path, {
        "approved_manifest": {
            "path": str(approved_path),
            "sha256": _sha256(approved_path.read_bytes()),
        },
        "deployment_instance": {
            "path": str(deployment_path),
            "sha256": _sha256(deployment_path.read_bytes()),
        },
        "store_path": str(source_path),
    })
    return MigrationInputs(profile_path)


class SQLiteMigrationAdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="sqlite-migration-admission-")
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_sqlite_task_checkpoint_drops_reconstructible_json_cache_fields(self) -> None:
        task = {
            "projector": object(),
            "balances": {14: 100},
            "sources": {14: 15009},
            "passport_period_start": 1_792_203_840,
            "future_unrecognized": True,
        }

        migrated = _sqlite_task_checkpoint(task)

        self.assertEqual(set(migrated), {
            "projector", "balances", "sources", "future_unrecognized",
        })
        self.assertIs(migrated["projector"], task["projector"])
        self.assertIs(migrated["balances"], task["balances"])
        self.assertIs(migrated["sources"], task["sources"])
        from v5_server.business.h09_state_codec import _check_root
        with self.assertRaisesRegex(ValueError, "checkpoint-root-fields-invalid"):
            _check_root(migrated)

    def test_synthetic_legacy_formats_normalize_a_copy_and_import_original_identity(self) -> None:
        for format_version in range(1, 8):
            with self.subTest(format_version=format_version):
                case = self.root / f"v{format_version}"
                case.mkdir()
                state = _synthetic_state(format_version)
                source = case / "source.json"
                source_raw = h07_settings_store._serialize(state)
                source.write_bytes(source_raw)

                inputs = _migration_inputs(case, source)
                self.assertEqual(inputs.save_id, "synthetic-installation-id")
                self.assertEqual(inputs.artifact("schema"), b"synthetic-schema-artifact\n")

                # Migration works on a private copy. The source bytes, including
                # their original format marker, remain the immutable authority.
                copy_path = case / "working-copy.json"
                copy_path.write_bytes(source.read_bytes())
                store = h07_settings_store.SettingsStore(copy_path, **_store_options())
                try:
                    normalized = store.snapshot()
                finally:
                    store.close()

                self.assertEqual(source.read_bytes(), source_raw)
                self.assertEqual(normalized["format_version"], 7)
                self.assertEqual(normalized["binding"], _BINDING)
                self.assertEqual(normalized["revision"], state["revision"])
                normalized_file = json.loads(copy_path.read_bytes())
                self.assertEqual(normalized_file["format_version"], 7)
                self.assertEqual(normalized_file["revision"], state["revision"])

                target = case / "import.sqlite3"
                import_validated_legacy(
                    target,
                    state=normalized,
                    original_json=source_raw,
                    save_id=inputs.save_id,
                    binding=_BINDING,
                    domains={},
                )
                with SQLiteStateStore(
                    target, binding=_BINDING, save_id=inputs.save_id, readonly=True,
                ) as imported:
                    self.assertEqual(imported.revision, state["revision"])
                    self.assertEqual(imported.binding, _BINDING)
                    self.assertEqual(imported.snapshot()["format_version"], 7)
                    source_format, persisted_source = imported._conn.execute(
                        "SELECT source_format, original_json FROM legacy_imports"
                    ).fetchone()
                self.assertEqual(source_format, format_version)
                self.assertEqual(persisted_source, source_raw)
                self.assertEqual(source.read_bytes(), source_raw)

    def test_legacy_admission_rejects_unknown_fields_and_wrong_binding_without_writes(self) -> None:
        cases = (
            ({**_synthetic_state(1), "unknown_field": 1}, "unknown-field"),
            (
                {
                    **_synthetic_state(7),
                    "binding": {**_BINDING, "seed_sha256": "9" * 64},
                },
                "wrong-binding",
            ),
        )
        for bad_state, reason in cases:
            with self.subTest(reason=reason):
                case = self.root / reason
                case.mkdir()
                source_raw = h07_settings_store._serialize(bad_state)
                source = case / "source.json"
                source.write_bytes(source_raw)
                copy_path = case / "working-copy.json"
                copy_path.write_bytes(source_raw)

                with self.assertRaises(h07_settings_store.SettingsStoreError):
                    h07_settings_store.SettingsStore(copy_path, **_store_options())

                self.assertEqual(source.read_bytes(), source_raw)
                self.assertEqual(copy_path.read_bytes(), source_raw)

    def test_import_rejects_existing_target_without_replacing_it(self) -> None:
        state = _synthetic_state(7)
        source_raw = h07_settings_store._serialize(state)
        copy_path = self.root / "normalized-v7.json"
        copy_path.write_bytes(source_raw)
        normalized_store = h07_settings_store.SettingsStore(copy_path, **_store_options())
        try:
            normalized = normalized_store.snapshot()
        finally:
            normalized_store.close()

        target = self.root / "already-present.sqlite3"
        protected_bytes = b"existing target must survive"
        target.write_bytes(protected_bytes)
        with self.assertRaises(FileExistsError):
            import_validated_legacy(
                target,
                state=normalized,
                original_json=source_raw,
                save_id="synthetic-installation-id",
                binding=_BINDING,
                domains={},
            )
        self.assertEqual(target.read_bytes(), protected_bytes)

    def test_current_receipt_registry_has_explicit_full_kind_coverage(self) -> None:
        snapshot = registry_snapshot()
        self.assertEqual(
            snapshot["counts"],
            {"receipt": 86, "no_receipt": 233, "unsupported": 0},
        )
        for kind, family in (("cultivate_hero_task_v1", "cultivate_hero_task"),
                             ("cultivate_hero_daily_v1", "cultivate_hero_daily"),
                             ("local_product_order", "local_product_order")):
            self.assertEqual(snapshot["role_kinds"][kind],
                             {"status": "receipt", "family_or_reason": family})
        self.assertEqual(snapshot["role_kinds"]["formation_multi_chess"]["status"], "no_receipt")
        for kind in ("passport_period_free_track", "passport_local_entitlement",
                     "big_month_card_purchase", "pt_scroll_mainline_clear"):
            self.assertEqual(snapshot["role_kinds"][kind]["status"], "no_receipt")
        self.assertEqual(snapshot["role_kinds"]["ash_v1"],
                         {"status": "receipt", "family_or_reason": "ash_first"})
