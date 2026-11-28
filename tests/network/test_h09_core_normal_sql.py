"""Ordinary Core SQLite/RPC checks on disposable generated V12 saves.

Battle reports are synthetic ModeReports accepted through BattleEndpoint; this
is not native-client gameplay evidence. The qualified account is test-only:
the existing fresh factory is wrapped with a deterministic XP adjustment and
the same wrapper remains active for factory baseline checks and cold reopen.
"""
from copy import deepcopy
from datetime import datetime, timezone
import inspect
from itertools import count
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from tests.network.test_h08_battle_player import _common as player_common, _entry as hero_entry
from tests.network.test_h09_fresh_core_sql import _core_factory_namespace
from tests.network.test_h09_newbie_v3_sql import _ModernSqlFixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h07_task_rewards as task_rewards
from v5_server.business import h09_core_normal as core_engine
from v5_server.business import h09_core_normal_projector as core_mode
from v5_server.business import h09_core_normal_receipts as core_receipts
from v5_server.business import h09_core_verification_data as catalog
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h09_confirmed_effects import verify_reconstruction
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import canonical
from v5_server.business.h07_initialization import InitializationError
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import ModeReport
from v5_server.network.battle_wire import AppFrame


_ROOT = Path(__file__).resolve().parents[2]
_QA_DIR = _ROOT / "qa" / "resume-20261116"
_NOW = int(datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc).timestamp())
_PERIOD_ANCHOR = 1_700_082_000
_PERIOD_SECONDS = 604_800
_PERIOD_CONFIG_COUNT = 16
_LEVEL = 80
_HERO_ID = 1084


def _test_qualification_factory(level):
    """Return the same deterministic factory patch for build and reopen."""
    original = account._build_fresh_save
    total_exp = sum(task_rewards.USER_LEVEL_EXP[:level - 1])
    if task_rewards.level_for_total_exp(total_exp) != level:
        raise AssertionError("test-only Core qualification XP missed its level")

    def build(*args, **kwargs):
        result = original(*args, **kwargs)
        records = {row["command"]: row["values"] for row in result["seed"]["records"]}
        records[23009]["total_exp"] = total_exp
        records[12009]["user_level"] = level

        # The V12 navigation and progression artifacts bind this exact seed.
        seed_sha256 = account.fresh_digest(result["seed"])
        navigation = result["navigation"]
        navigation["seed_sha256"] = seed_sha256
        backhome = navigation.get("backhome_details")
        if type(backhome) is dict:
            backhome["seed_sha256"] = seed_sha256
        result["progression"]["seed_sha256"] = seed_sha256
        return result

    return patch.object(account, "_build_fresh_save", side_effect=build)


def _entry_request(info_id):
    common = player_common(hero_entry(_HERO_ID))
    common.update({
        "type": 67,
        "dest": info_id,
        "activity_id": 0,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "opts": [],
        "mimir_info": [{
            "mimir_id": 0,
            "chip_list": [],
            "hero_id": 0,
            "hero_chip_list": [],
        }],
    })
    return {"common_info": common, "is_restarted_battle": 0}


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


class CoreNormalSqlTests(TestCase):
    def setUp(self):
        _QA_DIR.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="core-normal-sql-",
        )
        self.addCleanup(self.temp.cleanup)
        output_dir = Path(self.temp.name) / "qualified-fresh"
        output_dir.mkdir()
        namespace = _core_factory_namespace(output_dir, _NOW)
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )

        # Hold the exact factory patch until cleanup so make_plan during cold
        # recovery proves the same generated seed again.
        factory_patch = _test_qualification_factory(_LEVEL)
        factory_patch.start()
        self.addCleanup(factory_patch.stop)
        self.fx = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(self.fx.close)
        self.fx.open()

        self.battle_ids = count(2**40)
        self._attach_battles()

    def _attach_battles(self):
        self.sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=self.battle_ids.__next__,
        )
        self.fx.plan._battle_sessions = self.sessions
        self.fx.plan._battle_udp_port = 32103
        self.endpoint = BattleEndpoint(self.sessions)

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        settings = self.fx.plan._settings_store.snapshot()
        store = runtime.store
        projector = runtime.role_state.get("gear_projectors", {}).get(core_mode.REPLAY_KEY)
        achievement = runtime.role_state.get("gear_projectors", {}).get(53001)
        role_tasks = runtime.role_state.get("task_projector")
        published_tasks = runtime.task_state.get("projector")
        core_transactions = [
            deepcopy(row) for row in settings["role_transactions"]
            if row.get("kind") == core_mode.KIND
        ]
        core_receipts = [tuple(row) for row in store._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family GLOB 'core_normal_*' ORDER BY receipt_key",
        ).fetchall()]
        return {
            "account": self.fx.state_summary(),
            "settings_revision": settings["revision"],
            "transactions": core_transactions,
            "commit_id": store.commit_id,
            "heads": {name: head.count for name, head in store.heads.items()},
            "projector": None if projector is None else deepcopy(vars(projector)),
            "own": deepcopy(runtime.role_state.get("own")),
            "balances": deepcopy(runtime.role_state.get("balances")),
            "sources": deepcopy(runtime.role_state.get("sources")),
            "role_tasks": None if role_tasks is None else deepcopy(role_tasks.tasks),
            "role_core_alpha": None if role_tasks is None else role_tasks.core_normal_fact(),
            "role_level": None if role_tasks is None else role_tasks.user_level,
            "role_total_exp": None if role_tasks is None else role_tasks.total_exp,
            "published_tasks": (None if published_tasks is None
                                else deepcopy(published_tasks.tasks)),
            "published_core_alpha": None if published_tasks is None else published_tasks.core_normal_fact(),
            "published_level": (None if published_tasks is None
                                else published_tasks.user_level),
            "published_total_exp": (None if published_tasks is None
                                    else published_tasks.total_exp),
            "achievement": None if achievement is None else deepcopy(achievement._provider),
            "receipts": core_receipts,
        }

    def _push75009(self, frames):
        rows = [row for row in frames if row.command == 75009]
        self.assertEqual(len(rows), 1, [row.command for row in frames])
        return self.fx.plan._codec.decode("p75_pb.sc_75009", rows[0].body)

    def _report(self, session, outcome=1):
        peer = SimpleNamespace(ready=False)
        key = ("core-normal-sql-synthetic-peer", session.battle_id)
        ready_body = (_varint_field(1, session.player_id)
                      + _varint_field(2, session.battle_id))
        ready = self.endpoint._application(
            key, peer, AppFrame(1, 130, ready_body, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in ready))
        response = self.endpoint._application(
            key,
            peer,
            AppFrame(1, 132, _mode_report_body(session, outcome=outcome), rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in response))
        self.assertIsInstance(session.report, ModeReport)

    def _cold_guarded_then_audit(self, before):
        backend_type = type(self.fx.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        reads = []

        def read_tail(store, head, offset, limit):
            reads.append((head.stream, offset, limit, head.count))
            self.assertIn(head.stream, ("login", "role"))
            self.assertEqual((offset, limit), (head.count - 1, 1))
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError("Core ordinary cold replay fingerprinted a history prefix")
            return original_fingerprint(value)

        with (
            patch.object(backend_type, "read_history", new=read_tail),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Core ordinary cold replay iterated HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint", staticmethod(guarded_fingerprint)),
        ):
            self.fx.cold()

        store = self.fx.plan._sqlite_runtime.store
        self.assertLessEqual(len(reads), 3, msg=repr(reads))
        self.assertLessEqual(store.metrics["history_rows_read"], 3)
        self.assertEqual(store.metrics["records_written"], 0)
        for stream, offset, limit, head_count in reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual((offset, limit), (head_count - 1, 1))
        after = self._snapshot()
        self.assertEqual(after, before, "cold recovery changed Core or account state")
        # Full reconstruction and SQLite verification are explicit offline
        # audits and intentionally happen only after bounded cold recovery.
        audit = verify_reconstruction(store)
        self.assertGreater(audit["commits"], 0)
        self.assertTrue(store.full_verify())

    def test_fresh_high_clear_and_claim_retry_survive_bounded_cold_reopen(self):
        seed_values = {
            row["command"]: row["values"]
            for row in self.fx.plan._seed["records"]
        }
        self.assertEqual(self.fx.plan._seed["origin"], "generated-local-new-account")
        self.assertIs(
            account.configured_fresh_policy(self.fx.plan._seed),
            account.FRESH_POLICY_V12,
        )
        self.assertIsNotNone(self.fx.plan._generated_expected)
        self.assertNotIn(75009, seed_values)
        self.assertEqual(seed_values[12009]["user_level"], _LEVEL)
        self.assertEqual(
            seed_values[23009]["total_exp"],
            sum(task_rewards.USER_LEVEL_EXP[:_LEVEL - 1]),
        )
        fresh_values = self.fx.plan._role_replay_values(
            self.fx.plan._settings_store.snapshot(), _NOW,
        )
        self.assertNotIn(75009, fresh_values)
        self.assertEqual(core_mode.allowed_targets(fresh_values).get(core_mode.KIND), {75009})

        runtime = self.fx.plan._sqlite_runtime
        role_task = runtime.role_state["task_projector"]
        published_task = runtime.task_state["projector"]
        self.assertEqual(role_task.user_level, _LEVEL)
        self.assertEqual(published_task.user_level, _LEVEL)
        self.assertEqual(role_task.total_exp, published_task.total_exp)
        self.assertEqual(role_task.tasks, published_task.tasks)
        task_baseline = {
            "role_tasks": deepcopy(role_task.tasks),
            "role_level": role_task.user_level,
            "role_total_exp": role_task.total_exp,
            "published_tasks": deepcopy(published_task.tasks),
            "published_level": published_task.user_level,
            "published_total_exp": published_task.total_exp,
        }

        period_index = (_NOW - _PERIOD_ANCHOR) // _PERIOD_SECONDS
        period_start = _PERIOD_ANCHOR + period_index * _PERIOD_SECONDS
        config_cycle = period_index % _PERIOD_CONFIG_COUNT + 1
        high_info = next(
            catalog.get_normal_info(ident)
            for ident in sorted(catalog.NORMAL_INFO_IDS)
            if (catalog.get_normal_info(ident)["cycle"] == config_cycle
                and catalog.get_normal_info(ident)["boss_type"] == 1
                and catalog.get_normal_info(ident)["difficult"] == 8)
        )
        self.assertEqual(high_info["unlock_level"], _LEVEL)
        reward = catalog.get_normal_reward_for_info(high_info["id"])
        self.assertEqual(reward["reward_type"], 1)
        self.assertEqual(reward["cycle"], config_cycle)

        init_provider = self._push75009(self.fx.init_frames)
        self.assertEqual(init_provider["now_cycle"], config_cycle)
        before_affix = self._snapshot()
        affix_response, affix_frames, _ = self.fx.call(75012, {
            "affix_info": {"id": high_info["boss_type"], "affix_list": []},
        })
        self.assertEqual(affix_response["result"], 0)
        self.assertIn(75013, [row.command for row in affix_frames])
        self.assertEqual(self._snapshot(), before_affix)

        entry_response, entry_frames, _ = self.fx.call(
            54030, _entry_request(high_info["id"]),
        )
        self.assertEqual(entry_response["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in entry_frames})
        session = self.sessions.current()
        self.assertEqual(session.mode, "core_normal")
        self.assertEqual(session.wire_dest, high_info["id"])
        self.assertEqual(session.stage_id, high_info["stage_id"])
        self.assertEqual(session.hero_ids, (_HERO_ID,))
        self.assertEqual(session.battle_times, 1)

        save_id = self.fx.plan._sqlite_runtime.store.save_id
        begin_key = canonical(core_receipts.battle_key(
            save_id, "begin", session.battle_id,
        )).decode("ascii")
        self.assertEqual(
            self.fx.plan._sqlite_runtime.store.receipt(begin_key)["family"],
            "core_normal_battle_begin",
        )
        self._report(session)

        settle_response, settle_frames, _ = self.fx.call(
            54032, {"battle_id": session.battle_id},
        )
        self.assertEqual(settle_response["result"], 0)
        battle_result = settle_response["battle_result"]
        self.assertEqual(battle_result["dest"], high_info["id"])
        self.assertEqual(battle_result["result"], 1)
        role_transactions = list(self.fx.plan._settings_store.snapshot()["role_transactions"])
        self.assertEqual([row["kind"] for row in role_transactions[-2:]],
                         ["core_normal_v1", "hero_proficiency"])
        proficiency = role_transactions[-1]
        self.assertEqual(proficiency["request"]["battle_id"], session.battle_id)
        self.assertEqual(proficiency["request"]["hero_ids"], [_HERO_ID])
        self.assertIn(14007, [row.command for row in settle_frames])
        hero_push = next(row for row in settle_frames if row.command == 14007)
        pushed_hero = self.fx.plan._codec.decode("p14_pb.sc_14007", hero_push.body)["hero"]
        self.assertEqual(pushed_hero["hero_base_info"]["id"], _HERO_ID)
        self.assertGreaterEqual(pushed_hero["clear_times"], 1)
        settled_provider = self._push75009(settle_frames)
        self.assertNotEqual(settled_provider, init_provider)
        self.assertEqual(init_provider.get("stage_info", []), [])
        self.assertEqual(settled_provider["stage_info"], [{
            "id": high_info["id"],
            "sign": 1,
            "min_time": 1000,
            "score": 12_980,
        }])
        self.assertEqual(settled_provider["lock_list"][0]["hero_list"], [_HERO_ID])
        core_projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][
            core_mode.REPLAY_KEY
        ]
        self.assertEqual(core_projector._state["period_start"], period_start)
        expected_records = []
        for ident in sorted(catalog.NORMAL_INFO_IDS):
            info = catalog.get_normal_info(ident)
            if info["cycle"] == config_cycle:
                expected_records.append({
                    "info_id": ident,
                    "cleared": ident == high_info["id"],
                    "min_time_ms": 1000 if ident == high_info["id"] else 0,
                })
        self.assertEqual(core_projector._state["records"], expected_records)
        high_score = next(
            row["score"] for row in core_projector._state["scores"]
            if row["info_id"] == high_info["id"]
        )
        self.assertEqual(high_score, 12_980)

        result_key = canonical(core_receipts.battle_key(
            save_id, "result", session.battle_id,
        )).decode("ascii")
        self.assertEqual(
            self.fx.plan._sqlite_runtime.store.receipt(result_key)["family"],
            "core_normal_battle_result",
        )
        after_settlement_tasks = self._snapshot()
        for field, expected in task_baseline.items():
            self.assertEqual(after_settlement_tasks[field], expected, field)
        self.assertEqual(after_settlement_tasks['role_core_alpha'], 8)
        self.assertEqual(after_settlement_tasks['published_core_alpha'], 8)
        c495_ids = set(range(61001, 61009))
        expected_c495 = [{'id': ident, 'progress': 1, 'complete_flag': 0, 'achieve_time': _NOW}
                         for ident in sorted(c495_ids)]
        achievements = after_settlement_tasks['achievement']['achievement_list']
        self.assertEqual(sorted((row for row in achievements if row['id'] in c495_ids),
                                key=lambda row: row['id']), expected_c495)
        pushes = [self.fx.plan._codec.decode('p53_pb.sc_53003', row.body)
                  for row in settle_frames if row.command == 53003]
        self.assertEqual(len(pushes), 1)
        self.assertEqual([(row['id'], row['progress'], row['achieve_time'])
                          for row in pushes[0]['achievement_progress']],
                         [(ident, 1, _NOW) for ident in sorted(c495_ids)])

        claim_response, claim_frames, _ = self.fx.call(
            75006, {"reward_list": [reward["id"]]},
        )
        self.assertEqual(claim_response["result"], 0)
        self.assertIn(75007, [row.command for row in claim_frames])
        claim_key = canonical(core_receipts.reward_key(
            save_id, reward["id"], period_start=period_start,
        )).decode("ascii")
        self.assertEqual(
            self.fx.plan._sqlite_runtime.store.receipt(claim_key)["family"],
            "core_normal_period_award",
        )
        core_projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][core_mode.REPLAY_KEY]
        self.assertEqual(core_projector._state["period_claims"], [reward["id"]])
        claimed_state = self._snapshot()
        for field, expected in task_baseline.items():
            self.assertEqual(claimed_state[field], expected, field)
        records_written = self.fx.plan._sqlite_runtime.store.metrics["records_written"]

        retry_result, retry_frames, _ = self.fx.call(54032, {"battle_id": session.battle_id})
        self.assertEqual(retry_result, settle_response)
        self.assertEqual([row.command for row in retry_frames], [54033])
        self.assertEqual(self._snapshot(), claimed_state)

        duplicate, _duplicate_frames, _ = self.fx.call(
            75006, {"reward_list": [reward["id"]]},
        )
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(self._snapshot(), claimed_state)
        self.assertEqual(
            self.fx.plan._sqlite_runtime.store.metrics["records_written"],
            records_written,
        )

        reset_locks, reset_locks_frames, _ = self.fx.call(75010, {"type": 1})
        self.assertEqual(reset_locks["result"], 0)
        self.assertIn(75011, [row.command for row in reset_locks_frames])
        lock_reset_provider = self._push75009(reset_locks_frames)
        self.assertEqual(lock_reset_provider["stage_info"], settled_provider["stage_info"])
        self.assertEqual(lock_reset_provider["lock_list"][0].get("hero_list", []), [])
        self.assertEqual(
            lock_reset_provider["lock_list"][0]["score"],
            settled_provider["lock_list"][0]["score"],
        )
        self.assertEqual(lock_reset_provider["reward_list"], [reward["id"]])

        reset_all, reset_all_frames, _ = self.fx.call(75010, {"type": 0})
        self.assertEqual(reset_all["result"], 0)
        self.assertIn(75011, [row.command for row in reset_all_frames])
        reset_provider = self._push75009(reset_all_frames)
        self.assertEqual(reset_provider.get("stage_info", []), [])
        self.assertTrue(all(not row.get("hero_list", []) for row in reset_provider["lock_list"]))
        self.assertEqual(
            reset_provider["lock_list"][0]["score"],
            settled_provider["lock_list"][0]["score"],
        )
        self.assertEqual(reset_provider["reward_list"], [reward["id"]])

        after_reset = self._snapshot()
        reset_records_written = self.fx.plan._sqlite_runtime.store.metrics["records_written"]
        duplicate_after_reset, _frames, _ = self.fx.call(
            75006, {"reward_list": [reward["id"]]},
        )
        self.assertEqual(duplicate_after_reset["result"], 2)
        self.assertEqual(self._snapshot(), after_reset)
        self.assertEqual(
            self.fx.plan._sqlite_runtime.store.metrics["records_written"],
            reset_records_written,
        )

        self._cold_guarded_then_audit(after_reset)
        self.assertEqual(self._push75009(self.fx.init_frames), reset_provider)

    def test_period_receipts_distinguish_cycle_reuse_and_keep_permanent_claim(self):
        first_start = core_engine.period_start(_NOW)
        cycle = self._push75009(self.fx.init_frames)["now_cycle"]
        info = next(row for ident in sorted(catalog.NORMAL_INFO_IDS)
                    for row in (catalog.get_normal_info(ident),)
                    if (row["cycle"], row["boss_type"], row["difficult"]) == (cycle, 1, 1))
        periodic = catalog.get_normal_reward_for_info(info["id"])["id"]
        permanent = 2011

        def clear_alpha():
            entry, _, _ = self.fx.call(54030, _entry_request(info["id"]))
            self.assertEqual(entry["result"], 0)
            session = self.sessions.current()
            self._report(session)
            result, _, _ = self.fx.call(54032, {"battle_id": session.battle_id})
            self.assertEqual(result["battle_result"]["result"], 1)

        clear_alpha()
        first_claim, _, _ = self.fx.call(75006, {"reward_list": [periodic, permanent]})
        self.assertEqual(first_claim["result"], 0)
        store = self.fx.plan._sqlite_runtime.store
        save_id = store.save_id
        old_key = canonical(core_receipts.reward_key(save_id, periodic, first_start)).decode("ascii")
        permanent_key = canonical(core_receipts.reward_key(save_id, permanent)).decode("ascii")
        original = {key: store.receipt(key) for key in (old_key, permanent_key)}
        self.assertTrue(all(original.values()))

        # The calendar advances on a bounded lookup without a new login.
        self.fx.auth.NOW += _PERIOD_SECONDS * _PERIOD_CONFIG_COUNT
        refresh, frames, _ = self.fx.call(75012, {"affix_info": {"id": 1, "affix_list": []}})
        self.assertEqual(refresh["result"], 0)
        provider = self._push75009(frames)
        self.assertEqual(provider["now_cycle"], cycle)
        self.assertEqual(provider.get("stage_info", []), [])
        self.assertEqual(provider["reward_list"], [permanent])

        clear_alpha()
        before_duplicate = self._snapshot()
        duplicate, _, _ = self.fx.call(75006, {"reward_list": [periodic, permanent]})
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(self._snapshot(), before_duplicate)
        current_claim, _, _ = self.fx.call(75006, {"reward_list": [periodic]})
        self.assertEqual(current_claim["result"], 0)
        new_key = canonical(core_receipts.reward_key(
            save_id, periodic, core_engine.period_start(self.fx.auth.NOW))).decode("ascii")
        self.assertNotEqual(new_key, old_key)
        self.assertEqual(store.receipt(new_key)["family"], "core_normal_period_award")
        self.assertEqual({key: store.receipt(key) for key in original}, original)

        self.fx.auth.NOW += _PERIOD_SECONDS
        self.fx.cold()
        login_provider = self._push75009(self.fx.init_frames)
        self.assertEqual(login_provider["now_cycle"], cycle % _PERIOD_CONFIG_COUNT + 1)
        self.assertEqual(login_provider["reward_list"], [permanent])
        self.assertEqual(login_provider.get("stage_info", []), [])

    def test_cold_pending_is_replaceable_and_reset_revokes_the_live_lease(self):
        cycle = self._push75009(self.fx.init_frames)["now_cycle"]
        info_id = next(ident for ident in sorted(catalog.NORMAL_INFO_IDS)
                       if catalog.get_normal_info(ident)["cycle"] == cycle)
        entry, _, _ = self.fx.call(54030, _entry_request(info_id))
        self.assertEqual(entry["result"], 0)
        abandoned = self.sessions.current().battle_id
        before = self._snapshot()
        self._cold_guarded_then_audit(before)
        self._attach_battles()
        cold_result, _, _ = self.fx.call(54032, {"battle_id": abandoned})
        self.assertEqual(cold_result["result"], 2)
        self.assertEqual(self._snapshot(), before)
        entry, _, _ = self.fx.call(54030, _entry_request(info_id))
        self.assertEqual(entry["result"], 0)
        unreported = self.sessions.current().battle_id
        request = _entry_request(info_id)
        request["common_info"]["activity_id"] = info_id
        entry, _, _ = self.fx.call(54030, request)
        self.assertEqual(entry["result"], 0)
        current = self.sessions.current()
        self.assertNotIn(current.battle_id, (abandoned, unreported))
        self._report(current)

        reset, _, _ = self.fx.call(75010, {"type": 1})
        self.assertEqual(reset["result"], 0)
        after_reset = self._snapshot()
        self.assertIsNone(self.sessions.current())
        for battle_id in (abandoned, unreported, current.battle_id):
            rejected, _, _ = self.fx.call(54032, {"battle_id": battle_id})
            self.assertEqual(rejected["result"], 2)
        self.assertEqual(self._snapshot(), after_reset)

    def test_result_and_claim_receipt_failures_roll_back_and_allow_retry(self):
        cycle = self._push75009(self.fx.init_frames)["now_cycle"]
        info = next(row for ident in sorted(catalog.NORMAL_INFO_IDS)
                    for row in (catalog.get_normal_info(ident),)
                    if (row["cycle"], row["boss_type"], row["difficult"]) == (cycle, 1, 1))
        reward = catalog.get_normal_reward_for_info(info["id"])["id"]
        entry, _, _ = self.fx.call(54030, _entry_request(info["id"]))
        self.assertEqual(entry["result"], 0)
        battle = self.sessions.current()
        self._report(battle)
        pending = self._snapshot()
        store = self.fx.plan._sqlite_runtime.store
        store._conn.execute("""CREATE TEMP TRIGGER core_test_result_fault
            BEFORE INSERT ON claim_receipts WHEN NEW.family = 'core_normal_battle_result'
            BEGIN SELECT RAISE(ABORT, 'test-core-result-write'); END""")
        try:
            with self.assertRaises(InitializationError):
                self.fx.call(54032, {"battle_id": battle.battle_id})
        finally:
            store._conn.execute("DROP TRIGGER core_test_result_fault")
        self.assertFalse(battle.settled)
        self.assertEqual(self._snapshot(), pending)
        self._cold_guarded_then_audit(pending)
        self._attach_battles()
        stale, _, _ = self.fx.call(54032, {"battle_id": battle.battle_id})
        self.assertEqual(stale["result"], 2)
        self.assertEqual(self._snapshot(), pending)
        replacement, _, _ = self.fx.call(54030, _entry_request(info["id"]))
        self.assertEqual(replacement["result"], 0)
        battle = self.sessions.current()
        self._report(battle)
        settle, _, _ = self.fx.call(54032, {"battle_id": battle.battle_id})
        self.assertEqual(settle["result"], 0)
        before = self._snapshot()
        self.assertEqual(before['role_core_alpha'], 1)
        self.assertEqual(before['published_core_alpha'], 1)
        store = self.fx.plan._sqlite_runtime.store
        store._conn.execute("""CREATE TEMP TRIGGER core_test_receipt_fault
            BEFORE INSERT ON claim_receipts WHEN NEW.family = 'core_normal_period_award'
            BEGIN SELECT RAISE(ABORT, 'test-core-receipt-write'); END""")
        try:
            with self.assertRaises(InitializationError):
                self.fx.call(75006, {"reward_list": [reward]})
        finally:
            store._conn.execute("DROP TRIGGER core_test_receipt_fault")
        self.assertEqual(self._snapshot(), before)
        self._cold_guarded_then_audit(before)
        accepted, _, _ = self.fx.call(75006, {"reward_list": [reward]})
        self.assertEqual(accepted["result"], 0)
        self.assertEqual(self._snapshot()["heads"]["role"], before["heads"]["role"] + 1)

    def test_inherited_or_unknown_75009_never_initializes_empty_progress(self):
        save_id = str(uuid4())
        context = {core_mode.CONTEXT_KEY: {"version": 1, "save_id": save_id}}
        inherited_provider = core_engine.render(core_engine.initial_state(save_id, _NOW))
        cases = (
            ("inherited-provider", {**context, 75009: inherited_provider}),
            ("unknown-missing-provider", dict(context)),
        )
        for label, values in cases:
            with self.subTest(case=label):
                self.assertEqual(
                    core_mode.allowed_targets(values),
                    {core_mode.KIND: set()},
                )
                projector = core_mode.Projector(values)
                with self.assertRaisesRegex(ValueError, "unmigrated-save"):
                    projector.current(values, _NOW)
                rendered = projector.render_into({})
                if 75009 in values:
                    self.assertEqual(rendered[75009], inherited_provider)
                else:
                    self.assertNotIn(75009, rendered)


if __name__ == "__main__":
    import unittest

    unittest.main()
