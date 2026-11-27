"""Native teaching SQLite/RPC checks on disposable V12 accounts.

Battle results here are bounded synthetic ModeReports sent through the real
UDP report parser; this is not native-client gameplay evidence.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from itertools import count
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h08_hero_trial as hero_trial
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h09_newbie_v3_tasks as newbie_tasks
from v5_server.business import h09_teaching_data as teaching_data
from v5_server.business import h09_teaching_progress as teaching_progress
from v5_server.business import h09_teaching_receipts as teaching_receipts
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import ModeReport, PrologueReport
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import CodecError
from v5_server.network.framing import FramingError


_ROOT = Path(__file__).resolve().parents[2]
_QA_DIR = _ROOT / "qa" / "resume-20261117"
_NOW = int(datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc).timestamp())
_MINIMAL_STAGES = (4020007, 4031011)
_LEGACY_STAGE = hero_trial.STAGE


def _varint(value):
    value = int(value)
    output = bytearray()
    while value >= 0x80:
        output.append((value & 0x7F) | 0x80)
        value >>= 7
    output.append(value)
    return bytes(output)


def _varint_field(number, value):
    return _varint(number << 3) + _varint(value)


def _bytes_field(number, value):
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _mode_report_body(session, *, outcome=1, elapsed_ms=1000, dead_count=0):
    stat_ids = tuple(range(93, 101))
    nested = _varint_field(2, elapsed_ms) + _varint_field(3, dead_count)
    nested += _bytes_field(14, b"".join(_varint(item) for item in stat_ids))
    nested += _bytes_field(15, b"".join(_varint(100) for _ in stat_ids))
    nested += _varint_field(9, 0) + _varint_field(11, 0)
    return (_varint_field(1, session.battle_id)
            + _varint_field(2, session.player_id)
            + _varint_field(3, outcome)
            + _bytes_field(4, nested))


def _entry_request(stage_id):
    stage = teaching_data.get_stage(stage_id)
    if type(stage) is not dict:
        raise AssertionError(f"missing pinned teaching stage {stage_id}")
    refs = sorted(stage["npc_refs"], key=lambda row: row["slot"])
    return {
        "common_info": {
            "type": stage["type"],
            "dest": stage_id,
            "activity_id": 0,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "cooperate_unique_skill_id": stage["native"].get("combo_skill_id", 0),
            "cooperate_unique_skill_level": 1,
            "hero_list": [
                {"hero_id": row["standard_system_id"], "hero_type": 2,
                 "owner_id": 0}
                for row in refs
            ],
            "mimir_info": [{"mimir_id": 0, "hero_id": 0}],
            "opts": [],
        },
        "is_restarted_battle": 0,
    }


def _wallet_points(fixture):
    state = fixture.plan._sqlite_runtime.role_state
    balances = state["balances"]
    sources = state["sources"]
    return {
        ident: (ident in balances, balances.get(ident),
                ident in sources, sources.get(ident))
        for ident in (1, 2, 4)
    }


class TeachingSqlTests(TestCase):
    def setUp(self):
        _QA_DIR.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="teaching-sql-minimal-",
        )
        self.addCleanup(self.temp.cleanup)
        self.fx, self.namespace = self._make_fixture()
        self.fx.open()
        self.battle_ids = count(2**40)
        self._attach_battles()

    def _attach_battles(self, id_factory=None):
        self.sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=id_factory if id_factory is not None else self.battle_ids.__next__,
        )
        self.fx.plan._battle_sessions = self.sessions
        self.fx.plan._battle_udp_port = 32101
        self.endpoint = BattleEndpoint(self.sessions)

    def _cold(self):
        before = self._snapshot()
        backend = type(self.fx.plan._sqlite_runtime.store)
        read = backend.read_history
        reads = []

        def read_tail(store, head, offset, limit):
            reads.append((head.stream, offset, limit))
            self.assertIn(head.stream, ("login", "role"))
            self.assertEqual((offset, limit), (head.count - 1, 1))
            return read(store, head, offset, limit)

        # The fixture independently prohibits HistoryView iteration and prefix hashing.
        with patch.object(backend, "read_history", new=read_tail):
            self.fx.cold()
        self._attach_battles()
        after = self._snapshot()
        changed = [field for field in before if before[field] != after[field]]
        self.assertEqual(changed, [], "cold recovery changed committed state")
        metrics = self.fx.plan._sqlite_runtime.store.metrics
        self.assertLessEqual(len(reads), 3)
        self.assertLessEqual(metrics["history_rows_read"], 3)
        self.assertEqual(metrics["records_written"], 0)

    def _snapshot(self):
        """Capture finite current state without reading history prefixes."""
        runtime = self.fx.plan._sqlite_runtime
        settings = self.fx.plan._settings_store.snapshot()
        role_tasks = runtime.role_state.get("task_projector")
        published_tasks = runtime.task_state.get("projector")
        projector = runtime.role_state.get("gear_projectors", {}).get(47003)
        provider = None if projector is None else {
            "hero": deepcopy(projector._provider),
            "base": deepcopy(getattr(projector, "_base_provider", None)),
        }
        receipts = self.fx.plan._settings_store.backend._conn.execute(
            "SELECT family,COUNT(*) FROM claim_receipts "
            "WHERE family IN ('teaching_battle_result','teaching_first') "
            "GROUP BY family ORDER BY family",
        ).fetchall()
        task_owner = runtime.task_state.get("projector")
        return {
            "account": self.fx.auth.summary(self.fx.plan),
            "revision": settings["revision"],
            "commit_id": runtime.store.commit_id,
            "frontier": {name: head.count for name, head in runtime.store.heads.items()},
            "provider": provider,
            "own": deepcopy(runtime.role_state.get("own")),
            "balances": deepcopy(runtime.role_state.get("balances")),
            "sources": deepcopy(runtime.role_state.get("sources")),
            "user_level": None if task_owner is None else task_owner.user_level,
            "total_exp": None if task_owner is None else task_owner.total_exp,
            "role_tasks": None if role_tasks is None else deepcopy(role_tasks.tasks),
            "published_tasks": (None if published_tasks is None
                                else deepcopy(published_tasks.tasks)),
            "teaching_receipt_counts": receipts,
        }

    def _make_fixture(self):
        # Borrow only fixture helpers, not TestCase classes, to keep unittest
        # discovery scoped to this module.
        from tests.network.test_h09_fresh_core_sql import _core_factory_namespace
        from tests.network.test_h09_newbie_v3_sql import _ModernSqlFixture

        output_dir = Path(self.temp.name) / "core"
        output_dir.mkdir()
        namespace = _core_factory_namespace(output_dir, _NOW)
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )
        fixture = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(fixture.close)
        return fixture, namespace

    def _enter_report(self, stage_id, *, outcome=1, legacy_first=False):
        before = self._snapshot()
        response, frames, request_frame = self.fx.call(
            54030, _entry_request(stage_id),
        )
        self.assertEqual(request_frame.command, 54030)
        self.assertEqual(response["result"], 0)
        self.assertEqual([row.command for row in frames], [54031, 54003, 54007])
        self.assertEqual(self._snapshot(), before, "entry must not write save state")

        session = self.sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "hero_trial" if legacy_first else "teaching")
        self.assertEqual(session.stage_id, stage_id)
        if not legacy_first:
            self.assertEqual(session.wire_dest, stage_id)
            self.assertEqual(session.battle_times, 1)
        player_frame = next(row for row in frames if row.command == 54003)
        player = self.fx.plan._codec.decode("p54_pb.sc_54003", player_frame.body)
        battle = player["player_info"]["player_battle_info"]
        self.assertEqual(
            [row["hero_base_info"]["id"] for row in battle["hero_list"]],
            [row["hero_id"] for row in _entry_request(stage_id)["common_info"]["hero_list"]],
        )
        if stage_id == _LEGACY_STAGE:
            skills = battle["hero_list"][0]["hero_base_info"]["skill"]
            self.assertEqual([row["skill_level"] for row in skills], [35, 35, 35, 35, 35, 1])

        peer_key = ("teaching-sql-synthetic-peer", session.battle_id)
        peer = SimpleNamespace(ready=False)
        ready = self.endpoint._application(
            peer_key, peer,
            AppFrame(1, 130, _varint_field(1, session.player_id)
                     + _varint_field(2, session.battle_id), rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in ready))
        report = self.endpoint._application(
            peer_key, peer,
            AppFrame(1, 132, _mode_report_body(session, outcome=outcome), rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in report))
        self.assertTrue(any(row.opcode == 135 for row in report))
        self.assertIs(type(session.report), PrologueReport if legacy_first else ModeReport)
        self.assertEqual((session.report.battle_id, session.report.player_id),
                         (session.battle_id, session.player_id))
        self.assertEqual(session.report.outcome, outcome)
        return session

    def _legacy_first(self):
        before = self._snapshot()
        session = self._enter_report(_LEGACY_STAGE, legacy_first=True)
        reply, frames, _ = self.fx.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(reply["result"], 0)
        result = reply["battle_result"]
        self.assertEqual((result["result"], result["dest"], result["clear_times"]),
                         (1, _LEGACY_STAGE, 1))
        self.assertEqual(result["all_drop_list"][0]["gain_list"], list(hero_trial.REWARDS))
        self.assertIn(47003, [frame.command for frame in frames])
        after = self._snapshot()
        self.assertEqual(after["revision"], before["revision"] + 1)
        for field in ("own", "user_level", "total_exp", "teaching_receipt_counts"):
            self.assertEqual(after[field], before[field])
        amounts = {row["id"]: row["num"] for row in hero_trial.REWARDS}
        for item in (1, 2, 4):
            self.assertEqual(after["balances"].get(item, 0),
                             before["balances"].get(item, 0) + amounts.get(item, 0))
        self.assertEqual(after["role_tasks"], after["published_tasks"])
        store = self.fx.plan._sqlite_runtime.store
        parts = ["hero_trial_first_clear", _LEGACY_STAGE]
        receipt_key = canonical(parts).decode("ascii")
        receipt = store.receipt(receipt_key)
        self.assertEqual(receipt["family"], "hero_trial_first_clear")
        self.assertEqual(receipt["result"], list(hero_trial.REWARDS))
        self.assertEqual(receipt["input_sha256"], sha256(canonical({
            "family": parts[0], "key": parts, "result": list(hero_trial.REWARDS),
            "input": {"target_id": _LEGACY_STAGE, "request": {"battle_id": session.battle_id}},
        })).hexdigest())
        self.assertIsNone(store.receipt(canonical(
            teaching_receipts.first_key(store.save_id, _LEGACY_STAGE)).decode("ascii")))
        return receipt_key, receipt

    def _settle(self, stage_id, *, outcome=1, prior_count=0):
        before_state = self._snapshot()
        before_wallet = _wallet_points(self.fx)
        before_own = deepcopy(self.fx.plan._sqlite_runtime.role_state["own"])
        task_owner = self.fx.plan._sqlite_runtime.task_state["projector"]
        level = task_owner.user_level
        total_exp = task_owner.total_exp
        self.assertEqual(level, 11, "V12 skip account naturally satisfies level five")
        save_id = self.fx.plan._sqlite_runtime.store.save_id
        first_key = canonical(teaching_receipts.first_key(
            save_id, stage_id,
        )).decode("ascii")
        first_receipt_before = self.fx.plan._sqlite_runtime.store.receipt(first_key)
        if prior_count == 0 or stage_id == _LEGACY_STAGE:
            self.assertIsNone(first_receipt_before)
        else:
            self.assertEqual(first_receipt_before["family"], "teaching_first")

        session = self._enter_report(stage_id, outcome=outcome)
        reply, frames, _ = self.fx.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(reply["result"], 0)
        result = reply["battle_result"]
        self.assertEqual((result["result"], result["dest"], result["clear_times"]),
                         (outcome, stage_id, int(outcome == 1)))
        plan = teaching_progress.stage_plan(stage_id)
        expected = plan["rewards"] if outcome == 1 and prior_count == 0 else []
        drop_rows = result.get("all_drop_list", [])
        if outcome == 1:
            self.assertEqual(len(drop_rows), 1)
            drop_row = drop_rows[0]
            self.assertEqual(drop_row["battle_times"], 1)
            self.assertEqual(drop_row.get("gain_list", []), expected)
            self.assertEqual(drop_row.get("extra_list", []), [])
        else:
            self.assertTrue(not drop_rows or all(
                not row.get("gain_list") and not row.get("extra_list")
                for row in drop_rows
            ))

        after_wallet = _wallet_points(self.fx)
        for ident, amount in ((row["id"], row["num"]) for row in expected):
            before_present, before_amount, before_source_present, before_source = before_wallet[ident]
            after_present, after_amount, after_source_present, after_source = after_wallet[ident]
            self.assertTrue(after_present)
            self.assertTrue(after_source_present)
            self.assertEqual(after_amount, (before_amount or 0) + amount)
            self.assertEqual(after_source, 15009)
            if before_source_present:
                self.assertEqual(before_source, 15009)
        if not expected:
            self.assertEqual(after_wallet, before_wallet,
                             "repeat wins and losses must not change wallet balances")
        self.assertEqual(after_wallet[4], before_wallet[4], "teaching is stamina-free")
        self.assertEqual(self.fx.plan._sqlite_runtime.role_state["own"], before_own,
                         "NPC cards must not become owned heroes")
        self.assertEqual(
            self.fx.plan._sqlite_runtime.task_state["projector"].user_level, level,
            "teaching must not award account EXP",
        )
        self.assertEqual(
            self.fx.plan._sqlite_runtime.task_state["projector"].total_exp, total_exp,
            "teaching must not mutate total account experience",
        )
        runtime = self.fx.plan._sqlite_runtime
        self.assertEqual(runtime.role_state["task_projector"].tasks,
                         runtime.task_state["projector"].tasks)
        after_state = self._snapshot()
        self.assertEqual(
            after_state["revision"], before_state["revision"] + int(outcome == 1),
        )
        self.assertEqual(
            after_state["commit_id"] == before_state["commit_id"], outcome != 1,
        )
        if outcome != 1:
            self.assertEqual(after_state, before_state,
                             "loss outcome 3 must leave all persistent owners untouched")

        battle_key = canonical(teaching_receipts.battle_key(
            save_id, session.battle_id,
        )).decode("ascii")
        battle_receipt = self.fx.plan._sqlite_runtime.store.receipt(battle_key)
        if outcome == 1:
            self.assertEqual(battle_receipt["family"], "teaching_battle_result")
            self.assertEqual(battle_receipt["result"], {"items": []})
            first_receipt = self.fx.plan._sqlite_runtime.store.receipt(first_key)
            if stage_id == _LEGACY_STAGE:
                self.assertIsNone(first_receipt)
            else:
                self.assertEqual(first_receipt["family"], "teaching_first")
                self.assertEqual(first_receipt["result"], {"items": plan["rewards"]})
        else:
            self.assertIsNone(battle_receipt)
            self.assertEqual(
                self.fx.plan._sqlite_runtime.store.receipt(first_key),
                first_receipt_before,
            )

        owner_command = 47001 if stage_id in teaching_progress.BASE_IDS else 47003
        if outcome == 1:
            provider_frame = next(row for row in frames if row.command == owner_command)
            field = "base_stage_list" if owner_command == 47001 else "hero_teaching_list"
            provider = self.fx.plan._codec.decode(
                f"p47_pb.sc_{owner_command}", provider_frame.body,
            )
            if owner_command == 47001:
                row = next(item for item in provider[field] if item["id"] == stage_id)
            else:
                owner_id = teaching_data.get_stage(stage_id)["owner_id"]
                owner_row = next(item for item in provider[field]
                                 if item["hero_id"] == owner_id)
                row = next(item for item in owner_row["stage_list"]
                           if item["id"] == stage_id)
            self.assertEqual(row["clear_times"], prior_count + 1)
        else:
            self.assertNotIn(owner_command, [row.command for row in frames])
        return result

    def test_natural_v12_base_and_new_hero_first_clear_use_real_sql_battle_path(self):
        self.assertEqual(
            self.fx.plan._sqlite_runtime.task_state["projector"].user_level, 11,
        )
        results = [self._settle(stage_id) for stage_id in _MINIMAL_STAGES]
        self.assertEqual(
            [row["all_drop_list"][0]["gain_list"] for row in results],
            [[{"id": 1, "num": 25}, {"id": 2, "num": 2000}],
             [{"id": 1, "num": 30}, {"id": 2, "num": 3000}]],
        )
        families = [row[0] for row in self.fx.plan._settings_store.backend._conn.execute(
            "SELECT family FROM claim_receipts WHERE family LIKE 'teaching_%' "
            "ORDER BY family",
        ).fetchall()]
        self.assertEqual(families.count("teaching_battle_result"), 2)
        self.assertEqual(families.count("teaching_first"), 2)

    def test_orphan_is_rejected_and_loss_outcome_three_is_zero_write(self):
        before = self._snapshot()
        response, frames, _ = self.fx.call(54030, _entry_request(6020304))
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [54031])
        self.assertEqual(self._snapshot(), before)

        self._settle(4031011, outcome=3)

    def test_all_95_native_chapter_members_first_and_repeat_wins(self):
        self.assertIn(_LEGACY_STAGE, teaching_progress.MEMBER_IDS)
        member_ids = sorted(teaching_progress.MEMBER_IDS - {_LEGACY_STAGE})
        self.assertEqual(len(member_ids), 94)
        self.assertNotIn(6020304, member_ids)
        legacy_key, legacy_receipt = self._legacy_first()
        for stage_id in member_ids:
            with self.subTest(stage_id=stage_id, attempt="first"):
                result = self._settle(stage_id, prior_count=0)
                self.assertEqual(
                    result["all_drop_list"][0]["gain_list"],
                    teaching_progress.stage_plan(stage_id)["rewards"],
                )
        first_receipts = {
            stage_id: self.fx.plan._sqlite_runtime.store.receipt(canonical(
                teaching_receipts.first_key(
                    self.fx.plan._sqlite_runtime.store.save_id, stage_id,
                ),
            ).decode("ascii"))
            for stage_id in member_ids
        }
        self.assertEqual(len(first_receipts), 94)
        self._settle(_LEGACY_STAGE, prior_count=1)
        for stage_id in member_ids:
            with self.subTest(stage_id=stage_id, attempt="repeat"):
                result = self._settle(stage_id, prior_count=1)
                self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
        self._cold()
        for stage_id in member_ids:
            key = canonical(teaching_receipts.first_key(
                self.fx.plan._sqlite_runtime.store.save_id, stage_id,
            )).decode("ascii")
            self.assertEqual(
                self.fx.plan._sqlite_runtime.store.receipt(key), first_receipts[stage_id],
            )
        self.assertEqual(self.fx.plan._sqlite_runtime.store.receipt(legacy_key), legacy_receipt)
        self.assertGreaterEqual(verify_reconstruction(self.fx.plan._sqlite_runtime.store)["commits"], 190)

    def test_legacy_first_clear_interleaves_with_new_progress(self):
        self._settle(_MINIMAL_STAGES[0])
        legacy_key, receipt = self._legacy_first()
        self._settle(_MINIMAL_STAGES[1])
        self._settle(_LEGACY_STAGE, prior_count=1)
        self._settle(_MINIMAL_STAGES[0], prior_count=1)
        self.assertEqual(self.fx.plan._sqlite_runtime.store.receipt(legacy_key), receipt)

    def test_later_task_eligibility_uses_persisted_teaching_progress(self):
        self._legacy_first()
        self._settle(_MINIMAL_STAGES[1])
        for count_before in range(5):
            self._settle(_MINIMAL_STAGES[0], prior_count=count_before)

        def claimable():
            runtime = self.fx.plan._sqlite_runtime
            owner = runtime.task_state["projector"]
            self.assertEqual(owner.tasks, runtime.role_state["task_projector"].tasks)
            rows = [owner.tasks[ident] for ident in sorted(newbie_tasks.ALL_IDS)
                    if ident in owner.tasks]
            self.assertEqual(owner.tasks[160160]["progress"], 2)
            self.assertEqual(owner.tasks[160173]["progress"], 5)
            self.assertEqual(owner.tasks[160160]["complete_flag"], 0)
            self.assertEqual(owner.tasks[160173]["complete_flag"], 0)
            now = self.fx.auth.NOW
            return newbie_tasks.claimable_ids(owner.modern_newbie_state(now), rows,
                                              owner.user_level, now)

        teaching_tasks = {160160, 160173}
        self.assertTrue(teaching_tasks.isdisjoint(claimable()))
        self.fx.auth.NOW += 2 * 86400
        self.fx.cold()
        self.assertTrue(teaching_tasks <= claimable())

    def test_retry_and_cold_recovery_preserve_progress_and_reward_receipts(self):
        legacy_key, _ = self._legacy_first()
        stage = _MINIMAL_STAGES[0]
        result = self._settle(stage)
        battle_id = result["battle_id"]
        store = self.fx.plan._sqlite_runtime.store
        first_key = canonical(teaching_receipts.first_key(store.save_id, stage)).decode("ascii")
        battle_key = canonical(teaching_receipts.battle_key(store.save_id, battle_id)).decode("ascii")
        keys = (legacy_key, first_key, battle_key)
        receipts = {key: store.receipt(key) for key in keys}
        self.assertTrue(all(receipts.values()))
        before = self._snapshot()

        cached, frames, _ = self.fx.call(54032, {"battle_id": battle_id})
        self.assertEqual(cached, {"result": 0, "battle_result": result})
        self.assertEqual([frame.command for frame in frames], [54033])
        self.assertEqual(self._snapshot(), before)

        self._cold()
        old_result, _, _ = self.fx.call(54032, {"battle_id": battle_id})
        self.assertEqual(old_result["result"], 2)
        self._attach_battles(id_factory=lambda: battle_id)
        reused_entry, frames, _ = self.fx.call(54030, _entry_request(stage))
        self.assertEqual(reused_entry["result"], 2)
        self.assertEqual([frame.command for frame in frames], [54031])
        self.assertEqual(self._snapshot(), before)
        self._attach_battles()
        self._settle(stage, prior_count=1)
        self._settle(_LEGACY_STAGE, prior_count=1)
        self._cold()
        store = self.fx.plan._sqlite_runtime.store
        self.assertEqual({key: store.receipt(key) for key in keys}, receipts)

        audit = verify_reconstruction(store)
        self.assertGreaterEqual(audit["commits"], 4)

    def test_response_encoding_and_sql_receipt_faults_roll_back_settlement(self):
        stage = _MINIMAL_STAGES[0]
        for fault in ("body", "frame", "receipt"):
            with self.subTest(fault=fault):
                before = self._snapshot()
                session = self._enter_report(stage)
                plan = self.fx.plan
                store = plan._sqlite_runtime.store
                codec = plan._codec
                encode_body, encode_frame = codec.encode, account.encode_server_frame

                def broken_body(message, payload):
                    if message == "p54_pb.sc_54033" and "battle_result" in payload:
                        raise CodecError("test-response-body")
                    return encode_body(message, payload)

                def broken_frame(frame):
                    if frame.command == 54033 and "battle_result" in codec.decode(
                            "p54_pb.sc_54033", frame.body):
                        raise FramingError("test-response-frame")
                    return encode_frame(frame)

                if fault == "receipt":
                    # Fail inside the real write transaction after inserting the journal row.
                    store._conn.execute("""CREATE TEMP TRIGGER teaching_test_receipt_fault
                        BEFORE INSERT ON claim_receipts WHEN NEW.family = 'teaching_first'
                        BEGIN SELECT RAISE(ABORT, 'test-receipt-write'); END""")
                    injection = patch.object(store, "commit", wraps=store.commit)
                elif fault == "body":
                    injection = patch.object(codec, "encode", side_effect=broken_body)
                else:
                    injection = patch.object(account, "encode_server_frame", side_effect=broken_frame)
                try:
                    with injection as injected:
                        try:
                            reply, _, _ = self.fx.call(54032, {"battle_id": session.battle_id})
                        except (account.InitializationError, CodecError, FramingError, StoreError):
                            pass
                        else:
                            self.assertEqual(reply["result"], 2)
                        self.assertTrue(injected.called)
                    self.assertFalse(session.settled)
                    self.assertEqual(self._snapshot(), before)
                finally:
                    if fault == "receipt":
                        store._conn.execute("DROP TRIGGER teaching_test_receipt_fault")
                self._cold()
        self._settle(stage)


if __name__ == "__main__":
    import unittest

    unittest.main()
