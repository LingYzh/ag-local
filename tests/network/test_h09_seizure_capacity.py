from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from test_h08_seizure_scores import _RESET, _score_transaction, _values
from v5_server.business import h08_seizure_rewards as seizure
from v5_server.business.h09_history import HistoryView, PersistentMapView
from v5_server.business.h09_runtime_state import SQLiteRuntimeState
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore,
    canonical,
    import_validated_legacy,
)


BINDING = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}
INDEX_NAMESPACE = "settled-battles:seizure_score"


class SqliteSeizureCapacityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "save.sqlite3"
        state = {
            "format_version": 7,
            "binding": BINDING,
            "revision": 7,
            "skins": {},
            "role_transactions": [],
            "daily_sign_claims": [],
            "seven_day_sign_claims": [],
            "monthly_card_claims": [],
        }
        import_validated_legacy(
            self.path,
            schema_sql=SCHEMA_SQL,
            state=state,
            original_json=canonical(state),
            save_id="fixture",
            binding=BINDING,
            domains={},
        )
        self.store = SQLiteStateStore(self.path, binding=BINDING, save_id="fixture")
        self.addCleanup(self._close_store)

    def _close_store(self):
        store = getattr(self, "store", None)
        if store is not None:
            store.close()

    def _runtime(self):
        runtime = SQLiteRuntimeState.__new__(SQLiteRuntimeState)
        runtime.store = self.store
        runtime._candidate_indexes = {}
        return runtime

    def _seed_sql_index_at_legacy_limit(self):
        index = self.store.index_map(INDEX_NAMESPACE)
        signature = (1, 120_000, 1, _RESET - 200)
        for battle_id in range(1, 1025):
            index[battle_id] = signature
        self.store.commit(
            expected_revision=self.store.revision,
            fields={"skins": {}},
            appended={},
            domains={},
            indexes=[index],
        )

    def _commit_snapshot_fields(self):
        stream_fields = {
            "format_version",
            "binding",
            "revision",
            "role_transactions",
            "daily_sign_claims",
            "seven_day_sign_claims",
            "monthly_card_claims",
        }
        return {
            key: value for key, value in self.store.snapshot().items()
            if key not in stream_fields
        }

    def test_sqlite_index_over_legacy_limit_settles_and_cold_reopens_deduplicated(self):
        self._seed_sql_index_at_legacy_limit()
        transaction = _score_transaction(50_000, 14, _RESET - 10)
        runtime = self._runtime()
        projector = seizure.Projector(_values())

        with (
            patch.object(
                PersistentMapView,
                "__iter__",
                side_effect=AssertionError("persistent battle index enumerated"),
            ),
            patch.object(
                HistoryView,
                "__iter__",
                side_effect=AssertionError("committed history enumerated"),
            ),
        ):
            runtime.bind_projector(seizure, projector)
            trial, _, _, _ = projector.preview(transaction, {}, _values())
            runtime.accept_projector(seizure, trial)
            self.assertEqual(len(trial._settled_battles), 1025)
            self.store.commit(
                expected_revision=self.store.revision,
                fields=self._commit_snapshot_fields(),
                appended={},
                domains={},
                indexes=list(runtime._candidate_indexes.values()),
            )

        self.store.close()
        self.store = SQLiteStateStore(self.path, binding=BINDING, save_id="fixture")
        cold_runtime = self._runtime()
        cold_projector = seizure.Projector(_values())
        cold_runtime.bind_projector(seizure, cold_projector)
        self.assertEqual(len(cold_projector._settled_battles), 1025)
        self.assertEqual(
            cold_projector._settled_battles[50_000],
            (14, 120_000, 1, _RESET - 10),
        )

        with self.assertRaisesRegex(ValueError, "score-battle-duplicate"):
            cold_projector.preview(transaction, {}, _values())
        conflict = _score_transaction(50_000, 15, _RESET - 10)
        with self.assertRaisesRegex(ValueError, "score-battle-conflicting"):
            cold_projector.preview(conflict, {}, _values())

    def test_legacy_json_projector_still_rejects_entry_1025(self):
        projector = seizure.Projector(_values())
        signature = (1, 120_000, 1, _RESET - 200)
        projector._settled_battles = {
            battle_id: signature for battle_id in range(1, 1025)
        }
        before = dict(projector._settled_battles)

        with self.assertRaisesRegex(ValueError, "score-battle-ledger-limit"):
            projector.preview(_score_transaction(50_000, 14, _RESET - 10), {}, _values())

        self.assertEqual(projector._settled_battles, before)


if __name__ == "__main__":
    unittest.main()
