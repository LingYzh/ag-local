"""Tower p54/SQLite integration on disposable policy10 account fixtures.

Synthetic ModeReports exercise the real Codec, dispatcher, role CAS, receipt
extractor and cold reconstruction. These are not native client victories.
"""
from copy import deepcopy
from hashlib import sha256
import inspect
import json
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MethodType, SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h08_battle_player import _common as player_common, _entry as hero_entry
from tests.network.test_h07_navigation import _mail_detail, _mail_item
from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business import h07_gear_rpc as gear_rpc
from v5_server.business import h07_task_rewards as task_rewards
from v5_server.business import h09_confirmed_effects as confirmed_effects
from v5_server.business import h09_tower as engine
from v5_server.business import h09_tower_adapter as adapter
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_tower_grants as grants
from v5_server.business import h09_tower_projector as mode
from v5_server.business import h09_tower_receipts as receipts
from v5_server.business import h09_tower_tasks as tower_tasks
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import Codec
from v5_server.network.codec import CodecError
from v5_server.network.framing import (
    ClientFrame,
    FramingError,
    decode_server_frame,
    encode_server_frame,
)


_STAGE_1 = 4010001
_PLAYER_HERO = 1084
_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "v5_server/artifacts/app307-resource321-static/schema.json"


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


def _report_body(session, outcome=1, elapsed_ms=1000, dead_count=0):
    stat_ids = tuple(range(93, 101))
    nested = _varint_field(2, elapsed_ms) + _varint_field(3, dead_count)
    nested += _bytes_field(14, b"".join(_varint(item) for item in stat_ids))
    nested += _bytes_field(15, b"".join(_varint(100) for _ in stat_ids))
    nested += _varint_field(9, 0) + _varint_field(11, 0)
    return (_varint_field(1, session.battle_id)
            + _varint_field(2, session.player_id)
            + _varint_field(3, outcome)
            + _bytes_field(4, nested))


def _borrow_captured_fixture(test_case, level, *, frontiers=None, owns_1139=False):
    """Build an explicitly synthetic, native-shaped captured qualification save."""
    original = account._build_fresh_save
    original_encode = account.fresh_encode
    capture = {}

    def build(*args, **kwargs):
        result = original(*args, **kwargs)
        records = {row["command"]: row["values"] for row in result["seed"]["records"]}
        total_exp = sum(task_rewards.USER_LEVEL_EXP[:level - 1])
        if task_rewards.level_for_total_exp(total_exp) != level:
            raise AssertionError("synthetic qualification XP did not match its level")
        records[23009]["total_exp"] = total_exp
        records[12009]["user_level"] = level
        # Captured accounts use the explicit clock provider after conversion;
        # the generated-only marker that supplies this anchor is not retained.
        clock_timestamp = int(kwargs["now"].timestamp())
        records[10503].update(account._fresh_creation_clock(clock_timestamp))
        from v5_server.business import h07_station_shop
        monthly_boundary = h07_station_shop._next_monthly_boundary(clock_timestamp)
        for shop_id, rules in (
            (h07_station_shop._SHOP_ID, h07_station_shop.SHOP_RULES),
            (h07_station_shop._GENERAL_SHOP_ID, h07_station_shop.GENERAL_SHOP_RULES),
            (h07_station_shop._FIXED_SHOP_ID, h07_station_shop.FIXED_SHOP_RULES),
        ):
            selected = h07_station_shop._shop_items(
                records[20009], required=False, shop_id=shop_id,
            )
            if selected is None:
                continue
            _shop, goods = selected
            for goods_id, row in goods.items():
                rule = rules.get(goods_id)
                if rule is not None and rule["refresh_cycle"] == 2:
                    row["next_refresh_timestamp"] = monthly_boundary

        if owns_1139:
            from v5_server.business.h07_favor_gifts import ensure_owned_archives
            from v5_server.business.h08_item_grants import _locked_hero_row

            hero = _locked_hero_row(1139)
            hero["unlock"] = 1
            records[14009]["hero_info_list"].append(hero)
            records[23009]["hero_num"] = len(records[14009]["hero_info_list"])
            ensure_owned_archives(records[14009])
            result["content"]["allowed_hero_skins"]["1139"] = [1139]

        native_frontiers = {str(area): 0 for area in sorted(engine.AREA_IDS)}
        for area, stage in (frontiers or {}).items():
            native_frontiers[str(area)] = stage
        tower_provider = {"info_list": [
            {"area": int(area), "stage": stage}
            for area, stage in sorted(native_frontiers.items(), key=lambda row: int(row[0]))
        ]}
        result["seed"]["records"].insert(-1, {
            "command": 41001,
            "message": "p41_pb.sc_41001",
            "values": tower_provider,
        })
        result["plan"]["items"].insert(-1, {
            "command": 41001,
            "message": "p41_pb.sc_41001",
            "provider": "snapshot",
        })

        # Freeze the generated save as a synthetic captured snapshot. Format 5
        # deliberately skips the generated-new-account baseline comparison on
        # cold reopen while retaining all native schema and Role guards.
        result["seed"]["format_version"] = 5
        result["seed"]["origin"] = account.ORIGIN
        result["seed"].pop("initialization_policy_sha256", None)
        result["seed"].pop("preset_sha256", None)
        fixture_identity = {
            "level": level,
            "frontiers": native_frontiers,
            "owns_1139": owns_1139,
            "clock_timestamp": clock_timestamp,
        }
        capture_sha256 = account.fresh_digest(fixture_identity)
        result["seed"]["capture_sha256"] = capture_sha256
        result["seed"]["snapshot_sha256"] = account.fresh_digest({
            "capture_sha256": capture_sha256,
            "records": [row["command"] for row in result["seed"]["records"]],
        })
        result["content"]["format_version"] = 5
        result["content"].pop("initialization_policy_sha256", None)
        result["content"]["source_capture_sha256"] = capture_sha256
        result["plan"]["format_version"] = 5
        result["plan"]["plan_id"] = account.PLAN_ID

        # Captured navigation uses its original version-3 binding and requires
        # one internally consistent mail summary/detail record.
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        mail_id = 700001
        records[30001]["total_number"] = 1
        records[30001]["unread_number"] = 1
        navigation = result["navigation"]
        navigation["format_version"] = 3
        navigation.pop("initialization_policy_sha256", None)
        navigation.pop("preset_sha256", None)
        navigation["capture_sha256"] = capture_sha256
        navigation["decoded_sha256"] = account.fresh_digest({"capture": capture_sha256, "mail_id": mail_id})
        navigation["inbox"] = {
            "mail_list": [_mail_item(codec, mail_id, 1, 1)],
            "total_num": 1,
        }
        navigation["details"] = [_mail_detail(mail_id, 1)]
        navigation["collect_details"] = [_mail_detail(mail_id, 1)]
        navigation["initial_collection"] = {"collect_total_num": 0}
        present_archives = {
            row["archive_id"] for row in records[14009].get("archives", [])
        }
        result["progression"]["normal_stories"] = [
            row for row in result["progression"]["normal_stories"]
            if row["archive_id"] in present_archives
        ]
        seed_sha256 = account.fresh_digest(result["seed"])
        navigation["seed_sha256"] = seed_sha256
        navigation["backhome_details"]["seed_sha256"] = seed_sha256
        result["progression"]["seed_sha256"] = seed_sha256
        result["progression"]["format_version"] = 1
        capture["seed"] = result["seed"]
        return result

    def encode(value):
        # policy10_sql_qa.py normally emits a generated-seed archive-text
        # binding. This synthetic captured seed needs the captured policy
        # shape, with the same seed/capture hashes checked by configure_settings.
        if (type(value) is dict and type(value.get("archive_text_policy")) is dict
                and "initialization_policy_sha256" in value["archive_text_policy"]
                and capture.get("seed") is not None):
            value = deepcopy(value)
            seed = capture["seed"]
            value["archive_text_policy"] = {
                "format_version": 1,
                "capture_sha256": seed["capture_sha256"],
                "decoded_sha256": seed["snapshot_sha256"],
                "seed_sha256": sha256(original_encode(seed)).hexdigest(),
                "archives": {},
            }
        return original_encode(value)

    with (
        patch.object(account, "_build_fresh_save", side_effect=build),
        patch.object(account, "fresh_encode", side_effect=encode),
    ):
        from tests.network.test_h09_rogueteam_outside_sql import RogueTeamOutsideSqlTests

        source = Path("qa/resume-20261110/policy10_sql_qa.py").read_text(
            encoding="utf-8",
        ).split("cases = []")[0]
        source = source.replace("OUT.mkdir()", "pass").replace(
            "h09_state_parts.StateParts._check_aliases = debug_check", "pass",
        ).replace("auth.NOW = NOW", "pass")
        namespace = {"__name__": "tower_captured_sql_fixture"}
        exec(compile(source, "tower_captured_sql_fixture", "exec"), namespace)
        temporary = TemporaryDirectory()
        test_case.addCleanup(temporary.cleanup)
        namespace["OUT"] = Path(temporary.name)
        auth = namespace["auth"]
        previous_now = auth.NOW
        test_case.addCleanup(setattr, auth, "NOW", previous_now)
        auth.NOW = namespace["NOW"]
        path, _identity, inputs, config = namespace["prepare"](True)

        fixture = RogueTeamOutsideSqlTests(
            "test_init_projects_native_activity_tree_and_same_day_login_is_idempotent",
        )
        fixture.auth = auth
        fixture.path = path
        fixture.inputs = inputs
        fixture.config = config
        fixture.plan, fixture.session = auth.make_plan(
            inputs, config, path / "save.sqlite3",
        )
        fixture.addCleanup(lambda: fixture.plan.close())
        fixture.addCleanup(
            lambda: fixture.game.close() if getattr(fixture, "game", None) is not None else None,
        )
        fixture.ids = count(2**40)

        def open_captured(self):
            self.plan._clock = lambda: self.auth.NOW
            self.game, self.broker = self.auth.authenticate(self.plan, self.session)
            self.index = 0
            frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
            self.game.responses_sent(frames)
            self.init_frames = frames

        fixture.open = MethodType(open_captured, fixture)
        test_case.addCleanup(fixture.doCleanups)
        fixture.before_first_login = auth.summary(fixture.plan)
        fixture.open()
        fixture.after_first_login = auth.summary(fixture.plan)
        return fixture


class TowerSqlTests(TestCase):
    def _attach_battles(self, fixture, first_id=2**40):
        ids = count(first_id)
        fixture.plan._battle_sessions = BattleSessions(
            lambda owner: owner is fixture.game,
            id_factory=lambda: next(ids),
        )
        fixture.plan._battle_udp_port = 32100
        return BattleEndpoint(fixture.plan._battle_sessions)

    def _call(self, fixture, command, request):
        package = command // 1000
        fixture.index += 1
        body = fixture.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(command, fixture.index, fixture.game._highest_server_index, body, 8)
        frames = fixture.handle(frame)
        fixture.game.responses_sent(frames)
        for outgoing in frames:
            self.assertEqual(decode_server_frame(encode_server_frame(outgoing)), outgoing)
        response_frame = next(row for row in frames if row.command == command + 1)
        response = fixture.plan._codec.decode(
            f"p{package}_pb.sc_{command + 1}", response_frame.body,
        )
        return response, frames

    def _request(self, stage_id):
        common = player_common(hero_entry(_PLAYER_HERO))
        common.update({
            "type": 7,
            "dest": stage_id,
            "activity_id": 0,
            "battle_times": 1,
            "index": 0,
            "battle_vs": 305,
            "opts": [],
            "mimir_info": [{
                "mimir_id": 0, "chip_list": [], "hero_id": 0, "hero_chip_list": [],
            }],
        })
        return {"common_info": common, "is_restarted_battle": 0}

    def _snapshot(self, fixture):
        runtime = fixture.plan._sqlite_runtime
        settings = fixture.plan._settings_store.snapshot()
        projector = runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
        role_task = runtime.role_state.get("task_projector")
        published_task = runtime.task_state.get("projector")
        receipts_rows = fixture.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,result_payload FROM claim_receipts "
            "WHERE family IN ('tower_battle_begin','tower_battle_result','tower_first') "
            "ORDER BY receipt_key",
        ).fetchall()
        instance_highwater = fixture.plan._settings_store.backend.index_map(
            "role-instance-highwater",
        )
        return {
            "account": fixture.auth.summary(fixture.plan),
            "revision": settings["revision"],
            "role_transactions": len(settings["role_transactions"]),
            "commit_id": runtime.store.commit_id,
            "frontier": {name: head.count for name, head in runtime.store.heads.items()},
            "state": None if projector is None else deepcopy(projector.private_state_dto()),
            "wallet": deepcopy(fixture._wallet_balances()),
            "instance_highwater": {
                namespace: instance_highwater.get(namespace)
                for namespace in ("equipment", "servant")
            },
            "role_tasks": None if role_task is None else deepcopy(role_task.tasks),
            "published_tasks": None if published_task is None else deepcopy(published_task.tasks),
            "receipts": receipts_rows,
        }

    def _enter(self, fixture, endpoint, stage_id):
        response, frames = self._call(fixture, 54030, self._request(stage_id))
        self.assertEqual(response["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in frames})
        session = fixture.plan._battle_sessions.current()
        self.assertEqual(session.mode, "tower")
        self.assertEqual(session.stage_id, stage_id)
        self.assertEqual(session.wire_dest, stage_id)
        self.assertEqual(session.hero_ids, (_PLAYER_HERO,))
        self.assertEqual(session.battle_times, 1)
        player_frame = next(row for row in frames if row.command == 54003)
        fixture.plan._codec.decode("p54_pb.sc_54003", player_frame.body)
        return session, frames

    def _report(self, endpoint, session, outcome=engine.OUTCOME_WIN):
        peer = SimpleNamespace(ready=False)
        key = ("tower-sql-synthetic-peer", session.battle_id)
        ready_body = _varint_field(1, session.player_id) + _varint_field(2, session.battle_id)
        ready = endpoint._application(key, peer, AppFrame(1, 130, ready_body, rpc_id=1))
        self.assertTrue(any(row.opcode == 125 for row in ready))
        report = endpoint._application(
            key, peer,
            AppFrame(1, 132, _report_body(session, outcome=outcome), rpc_id=2),
        )
        self.assertTrue(any(row.opcode == 134 for row in report))
        self.assertIsNotNone(session.report)

    def _settle(self, fixture, session):
        return self._call(fixture, 54032, {"battle_id": session.battle_id})

    def _cold_guarded(self, fixture):
        before = self._snapshot(fixture)
        backend_type = type(fixture.plan._settings_store.backend)
        original_read_history = backend_type.read_history
        reads = []

        def guarded_read_history(store, head, offset, limit):
            reads.append((head.stream, offset, limit, head.count))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    f"ordinary Tower cold replay read non-tail history: {reads[-1]!r}"
                )
            return original_read_history(store, head, offset, limit)

        original_fingerprint = ReplayCheckpoint._fingerprint

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == "restore" and isinstance(value, (list, HistoryView)):
                raise AssertionError("Tower cold replay fingerprinted a history prefix")
            return original_fingerprint(value)

        with (
            patch.object(backend_type, "read_history", new=guarded_read_history),
            patch.object(HistoryView, "__iter__", side_effect=AssertionError(
                "Tower cold replay iterated HistoryView",
            )),
            patch.object(ReplayCheckpoint, "_fingerprint", staticmethod(guarded_fingerprint)),
        ):
            fixture.cold()
        self._attach_battles(fixture)
        after = self._snapshot(fixture)
        changed = [key for key in before if before[key] != after[key]]
        if changed:
            detail = {}
            if "state" in changed:
                before_state, after_state = before["state"], after["state"]
                detail["mode_fields"] = [
                    key for key in set(before_state or {}) | set(after_state or {})
                    if (before_state or {}).get(key) != (after_state or {}).get(key)
                ]
                if before_state and after_state and before_state.get("_state") != after_state.get("_state"):
                    old_state, new_state = before_state["_state"], after_state["_state"]
                    detail["reducer_fields"] = [
                        key for key in set(old_state) | set(new_state)
                        if old_state.get(key) != new_state.get(key)
                    ]
                    detail["old_last_time"] = old_state.get("last_time")
                    detail["new_last_time"] = new_state.get("last_time")
                    detail["old_frontiers"] = old_state.get("frontiers")
                    detail["new_frontiers"] = new_state.get("frontiers")
                if before_state and after_state and before_state.get("_effects") != after_state.get("_effects"):
                    detail["effects_changed"] = True
                    detail["old_effects"] = before_state.get("_effects")
                    detail["new_effects"] = after_state.get("_effects")
            for key in changed:
                if key == "state":
                    continue
                if key == "receipts":
                    detail["receipt_count"] = (len(before[key]), len(after[key]))
                elif key in ("role_tasks", "published_tasks"):
                    old, new = before[key] or {}, after[key] or {}
                    detail[key] = {
                        task_id: (old.get(task_id), new.get(task_id))
                        for task_id in set(old) | set(new) if old.get(task_id) != new.get(task_id)
                    }
                else:
                    detail[key] = (before[key], after[key])
            self.fail(f"cold replay changed snapshot fields {changed}: {detail!r}")
        metrics = fixture.plan._settings_store.backend.metrics
        ordinary_history_rows_read = metrics["history_rows_read"]
        ordinary_records_written = metrics["records_written"]
        self.assertLessEqual(len(reads), 3, msg=repr(reads))
        self.assertLessEqual(ordinary_history_rows_read, 3)
        self.assertEqual(ordinary_records_written, 0)
        for stream, offset, limit, head_count in reads:
            self.assertIn(stream, ("login", "role"))
            self.assertEqual(limit, 1)
            self.assertEqual(offset, head_count - 1)
        self.assertIsNone(fixture.plan._battle_sessions.current())
        # These explicit offline audits may scan the complete journal.
        reconstruction = confirmed_effects.verify_reconstruction(
            fixture.plan._settings_store.backend,
        )
        self.assertGreater(reconstruction["commits"], 0)
        full_verify = fixture.plan._settings_store.backend.full_verify()
        self.assertTrue(full_verify)

        def retained(snapshot):
            private = snapshot["state"]
            state = None if private is None else private["_state"]
            return {
                "account": snapshot["account"],
                "settings_revision": snapshot["revision"],
                "commit_id": snapshot["commit_id"],
                "tower_state": state,
                "wallet": snapshot["wallet"],
                "instance_highwater": snapshot["instance_highwater"],
                "role_task_sha256": account.fresh_digest(snapshot["role_tasks"]),
                "published_task_sha256": account.fresh_digest(snapshot["published_tasks"]),
                "receipt_rows": len(snapshot["receipts"]),
            }
        self._cold_replay_evidence = {
            "warm_before": retained(before),
            "cold_after": retained(after),
            "ordinary_cold": {
                "history_reads": reads,
                "history_rows_read": ordinary_history_rows_read,
                "records_written": ordinary_records_written,
            },
            "offline_audit": {
                "reconstruction_commits": reconstruction["commits"],
                "full_verify": full_verify,
            },
        }

    def _reject_entry(self, fixture, stage_id):
        before = self._snapshot(fixture)
        response, frames = self._call(fixture, 54030, self._request(stage_id))
        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [54031])
        self.assertEqual(self._snapshot(fixture), before)

    def _resolve(self, fixture, endpoint, stage_id, outcome=engine.OUTCOME_WIN):
        session, entry_frames = self._enter(fixture, endpoint, stage_id)
        self._report(endpoint, session, outcome)
        response, frames = self._settle(fixture, session)
        self.assertEqual(response["result"], 0)
        result_frame = next(row for row in frames if row.command == 54033)
        result = fixture.plan._codec.decode("p54_pb.sc_54033", result_frame.body)["battle_result"]
        self.assertEqual(result["dest"], stage_id)
        self.assertEqual(result["result"], outcome)
        self.assertIn(54007, [row.command for row in entry_frames])
        return session, result, frames

    def _fault_patch(self, fixture, kind):
        codec = fixture.plan._codec
        original_encode = codec.encode
        original_frame = account.encode_server_frame
        if kind == "entry-body":
            def fail_body(message, payload):
                if message == "p54_pb.sc_54003":
                    raise CodecError("injected-tower-entry-body")
                return original_encode(message, payload)
            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "entry-frame":
            def fail_frame(frame):
                if frame.command == 54007:
                    raise FramingError("injected-tower-entry-frame")
                return original_frame(frame)
            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind == "settle-body":
            def fail_body(message, payload):
                if (message == "p54_pb.sc_54033" and type(payload) is dict
                        and "battle_result" in payload):
                    raise CodecError("injected-tower-settle-body")
                return original_encode(message, payload)
            return patch.object(codec, "encode", side_effect=fail_body)
        if kind == "settle-frame":
            def fail_frame(frame):
                if frame.command == 54033:
                    payload = codec.decode("p54_pb.sc_54033", frame.body)
                    if "battle_result" in payload:
                        raise FramingError("injected-tower-settle-frame")
                return original_frame(frame)
            return patch.object(account, "encode_server_frame", side_effect=fail_frame)
        if kind in ("entry-commit", "settle-commit"):
            return patch.object(
                fixture.plan._settings_store.backend,
                "commit",
                side_effect=StoreError("injected-tower-sql-commit"),
            )
        raise AssertionError(f"unknown Tower fault: {kind}")

    def _assert_fault_atomic(self, kind):
        fixture = _borrow_captured_fixture(self, 20)
        endpoint = self._attach_battles(fixture)
        session = None
        if kind.startswith("settle"):
            session, _frames = self._enter(fixture, endpoint, _STAGE_1)
            self._report(endpoint, session)

        before = self._snapshot(fixture)
        error = None
        response = None
        try:
            with self._fault_patch(fixture, kind):
                if kind.startswith("entry"):
                    response, _frames = self._call(
                        fixture, 54030, self._request(_STAGE_1),
                    )
                else:
                    response, _frames = self._settle(fixture, session)
        except (InitializationError, CodecError, FramingError, StoreError) as exc:
            error = exc
        if response is not None:
            self.assertEqual(response["result"], 2)
        else:
            self.assertIsNotNone(error)
        self.assertEqual(self._snapshot(fixture), before)
        current = fixture.plan._battle_sessions.current()
        if session is None:
            self.assertIsNone(current)
        else:
            self.assertIs(current, session)
            self.assertIsNotNone(session.report)
            self.assertFalse(session.settled)
            self.assertIsNone(session.response)
        # Transport failures close the live flow; reconnect only to inspect the
        # durable candidate and never claim an in-connection retry succeeded.
        self._cold_guarded(fixture)

    def test_entry_and_settlement_faults_leave_sql_owners_and_receipts_unchanged(self):
        for kind in (
            "entry-body", "entry-frame", "entry-commit",
            "settle-body", "settle-frame", "settle-commit",
        ):
            with self.subTest(fault=kind):
                self._assert_fault_atomic(kind)

    def test_natural_policy10_level_11_entry_gate_is_zero_write(self):
        fixture = _borrow_policy10_fixture(self)
        self._attach_battles(fixture)
        owner = fixture.plan._sqlite_runtime.role_state["task_projector"]
        self.assertEqual(owner.user_level, 11)
        self.assertEqual(task_rewards.level_for_total_exp(owner.total_exp), 11)
        before = self._snapshot(fixture)

        response, frames = self._call(fixture, 54030, self._request(_STAGE_1))

        self.assertEqual(response["result"], 2)
        self.assertEqual([row.command for row in frames], [54031])
        self.assertEqual(self._snapshot(fixture), before)
        self.assertIsNone(fixture.plan._battle_sessions.current())

    def test_synthetic_level_20_real_sql_first_floor(self):
        fixture = _borrow_captured_fixture(self, 20)
        endpoint = self._attach_battles(fixture)
        owner = fixture.plan._sqlite_runtime.role_state["task_projector"]
        published = fixture.plan._sqlite_runtime.task_state["projector"]
        self.assertEqual(owner.user_level, 20)
        self.assertEqual(published.user_level, 20)
        self.assertEqual(owner.total_exp, sum(task_rewards.USER_LEVEL_EXP[:19]))

        session, start_frames = self._enter(fixture, endpoint, _STAGE_1)
        self.assertIn(54007, [row.command for row in start_frames])
        pending = fixture.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]._state["pending"]
        self.assertEqual(pending["battle_id"], session.battle_id)
        self.assertEqual(pending["stage_id"], _STAGE_1)
        begin_key = canonical(receipts.battle_key(pending["save_id"], "begin", session.battle_id)).decode("ascii")
        begin_receipt = fixture.plan._sqlite_runtime.store.receipt(begin_key)
        self.assertIsNotNone(begin_receipt)
        self.assertEqual(begin_receipt["family"], "tower_battle_begin")

        self._report(endpoint, session)
        response, frames = self._settle(fixture, session)
        self.assertEqual(response["result"], 0)
        result_frame = next(row for row in frames if row.command == 54033)
        body = fixture.plan._codec.decode("p54_pb.sc_54033", result_frame.body)
        result = body["battle_result"]
        self.assertEqual(result["dest"], _STAGE_1)
        self.assertEqual(result["result"], engine.OUTCOME_WIN)
        self.assertEqual(result["all_drop_list"][0]["gain_list"], data.get_stage(_STAGE_1)["rewards"])

        projector = fixture.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]
        self.assertEqual(projector._state["frontiers"][str(data.area_for_stage(_STAGE_1))], _STAGE_1)
        self.assertFalse(hasattr(projector, "_provider_updates"))
        runtime = fixture.plan._sqlite_runtime
        self.assertEqual(runtime.role_state["task_projector"].tasks,
                         runtime.task_state["projector"].tasks)
        result_key = canonical(receipts.battle_key(pending["save_id"], "result", session.battle_id)).decode("ascii")
        self.assertEqual(fixture.plan._sqlite_runtime.store.receipt(result_key)["family"], "tower_battle_result")
        first_key = canonical(receipts.first_key(pending["save_id"], _STAGE_1)).decode("ascii")
        self.assertEqual(fixture.plan._sqlite_runtime.store.receipt(first_key)["family"], "tower_first")
        self.assertEqual(len(tower_tasks.TASK_IDS), len(set(tower_tasks.TASK_IDS)))
        self._cold_guarded(fixture)

    def test_synthetic_level_20_real_sql_prefix_two_areas_loss_retry_and_gates(self):
        fixture = _borrow_captured_fixture(self, 20)
        endpoint = self._attach_battles(fixture)
        self._reject_entry(fixture, 4010002)  # No stage-1 clear in this area yet.
        self._reject_entry(fixture, 4010031)  # Area 4 requires level 30.
        initial_tasks = deepcopy(
            fixture.plan._sqlite_runtime.role_state["task_projector"].tasks,
        )

        stage_1_session = None
        for stage_id in range(4010001, 4010021):
            session, result, _frames = self._resolve(fixture, endpoint, stage_id)
            self.assertEqual(result["all_drop_list"][0]["gain_list"],
                             data.get_stage(stage_id)["rewards"])
            if stage_id == _STAGE_1:
                stage_1_session = session
            if stage_id == 4010010:
                self._reject_entry(fixture, _STAGE_1)  # A cleared floor cannot pay twice.

        self.assertEqual(fixture.plan._battle_sessions.current().stage_id, 4010020)
        self.assertTrue(fixture.plan._battle_sessions.current().settled)
        state = fixture.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]._state
        self.assertEqual(state["frontiers"]["4010101"], 4010010)
        self.assertEqual(state["frontiers"]["4010102"], 4010020)
        role_tasks = fixture.plan._sqlite_runtime.role_state["task_projector"].tasks
        published_tasks = fixture.plan._sqlite_runtime.task_state["projector"].tasks
        self.assertEqual(role_tasks, published_tasks)
        bounds = tower_tasks.lower_bounds(
            fixture.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]._provider,
        )
        for task_id, minimum in bounds.items():
            row = role_tasks.get(task_id)
            if row is not None:
                self.assertGreaterEqual(row["progress"], minimum)
                old = initial_tasks.get(task_id)
                if old is not None:
                    self.assertEqual(row["complete_flag"], old["complete_flag"])
                    self.assertEqual(row["expired_timestamp"], old["expired_timestamp"])

        # The area-3 prefix stays independent. Its failed battle has a durable
        # empty result receipt but advances neither frontier nor Task facts.
        area_3_stage_1 = 4010021
        before_loss = self._snapshot(fixture)
        lost_session, lost_result, _ = self._resolve(
            fixture, endpoint, area_3_stage_1, engine.OUTCOME_LOSS,
        )
        self.assertEqual(lost_result["all_drop_list"][0].get("gain_list", []), [])
        after_loss = self._snapshot(fixture)
        self.assertNotEqual(after_loss, before_loss)
        state_after_loss = fixture.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]._state
        self.assertEqual(state_after_loss["frontiers"]["4010103"], 0)
        self.assertEqual(fixture.plan._sqlite_runtime.role_state["task_projector"].tasks,
                         fixture.plan._sqlite_runtime.task_state["projector"].tasks)
        lose_result_key = canonical(receipts.battle_key(
            state_after_loss["save_id"], "result", lost_session.battle_id,
        )).decode("ascii")
        self.assertEqual(fixture.plan._sqlite_runtime.store.receipt(lose_result_key)["result"],
                         {"items": []})
        self.assertIsNone(fixture.plan._sqlite_runtime.store.receipt(canonical(
            receipts.first_key(state_after_loss["save_id"], area_3_stage_1),
        ).decode("ascii")))

        retry, retry_result, _ = self._resolve(fixture, endpoint, area_3_stage_1)
        self.assertNotEqual(retry.battle_id, lost_session.battle_id)
        self.assertEqual(retry_result["all_drop_list"][0]["gain_list"],
                         data.get_stage(area_3_stage_1)["rewards"])
        self.assertEqual(stage_1_session.battle_id, 2**40)

    def test_synthetic_level_20_first_stage_cold_retry_is_cached_ack(self):
        fixture = _borrow_captured_fixture(self, 20)
        endpoint = self._attach_battles(fixture)
        session, _ = self._enter(fixture, endpoint, _STAGE_1)
        self._report(endpoint, session)
        response, frames = self._settle(fixture, session)
        self.assertEqual(response["result"], 0)
        committed = self._snapshot(fixture)
        retry, retry_frames = self._settle(fixture, session)
        self.assertEqual(retry["result"], 0)
        self.assertEqual([row.command for row in retry_frames], [54033])
        self.assertEqual(self._snapshot(fixture), committed)

    def test_every_native_area_level_gate_through_sql(self):
        areas_by_level = {}
        for area_id in sorted(data.AREA_IDS):
            area = data.get_area(area_id)
            areas_by_level.setdefault(area["level"], []).append(area_id)
        levels = sorted(areas_by_level)

        for index, level in enumerate(levels):
            with self.subTest(user_level=level):
                fixture = _borrow_captured_fixture(self, level)
                try:
                    endpoint = self._attach_battles(fixture)
                    owner = fixture.plan._sqlite_runtime.role_state["task_projector"]
                    self.assertEqual(owner.user_level, level)
                    self.assertEqual(owner.total_exp,
                                     sum(task_rewards.USER_LEVEL_EXP[:level - 1]))

                    for area_id in areas_by_level[level]:
                        first_stage = data.get_area(area_id)["section_id_list"][0]
                        _session, result, _frames = self._resolve(
                            fixture, endpoint, first_stage, engine.OUTCOME_LOSS,
                        )
                        self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
                        current = fixture.plan._sqlite_runtime.role_state[
                            "gear_projectors"][mode.REPLAY_KEY]._state
                        self.assertEqual(current["frontiers"][str(area_id)], 0)

                    if index + 1 < len(levels):
                        higher_level = levels[index + 1]
                        next_area = next(
                            area_id for area_id in sorted(data.AREA_IDS)
                            if data.get_area(area_id)["level"] == higher_level
                        )
                        self._reject_entry(
                            fixture,
                            data.get_area(next_area)["section_id_list"][0],
                        )
                finally:
                    fixture.doCleanups()

    def _run_stage_60_hero_case(self, *, owns_1139):
        stage_id = 4010060
        fixture = _borrow_captured_fixture(
            self, 30, frontiers={4010106: 4010059}, owns_1139=owns_1139,
        )
        try:
            endpoint = self._attach_battles(fixture)
            before = adapter.observe(
                fixture.plan, fixture.plan._settings_store.snapshot(), fixture.plan._now(),
            )
            before_heroes = deepcopy(before["own"]["hero_info_list"])
            before_piece = next(
                (row["num"] for row in before["own"]["piece_list"] if row["id"] == 1139),
                0,
            )
            self.assertEqual(fixture.plan._sqlite_runtime.role_state[
                "task_projector"].user_level, 30)

            _session, result, frames = self._resolve(fixture, endpoint, stage_id)
            gain_list = result["all_drop_list"][0]["gain_list"]
            if owns_1139:
                self.assertEqual(gain_list, [
                    {"id": 1, "num": 200}, {"id": 11139, "num": 30},
                    {"id": 40203, "num": 2},
                ])
            else:
                self.assertEqual(gain_list, data.get_stage(stage_id)["rewards"])

            after = adapter.observe(
                fixture.plan, fixture.plan._settings_store.snapshot(), fixture.plan._now(),
            )
            hero = next(
                row for row in after["own"]["hero_info_list"]
                if row["hero_base_info"]["id"] == 1139
            )
            self.assertEqual(hero["unlock"], 1)
            after_piece = next(
                (row["num"] for row in after["own"]["piece_list"] if row["id"] == 1139),
                0,
            )
            if owns_1139:
                self.assertEqual(after_piece, before_piece + 30)
                self.assertEqual(after["own"]["hero_info_list"], before_heroes)
            else:
                self.assertEqual(after_piece, before_piece)
                self.assertIn(14007, [row.command for row in frames])

            state = fixture.plan._sqlite_runtime.role_state[
                "gear_projectors"][mode.REPLAY_KEY]._state
            key = canonical(receipts.first_key(state["save_id"], stage_id)).decode("ascii")
            self.assertEqual(fixture.plan._sqlite_runtime.store.receipt(key)["family"],
                             "tower_first")
            self._cold_guarded(fixture)
        finally:
            fixture.doCleanups()

    def test_stage_60_level_gate_first_hero_and_duplicate_fragment_are_sql_backed(self):
        below = _borrow_captured_fixture(
            self, 20, frontiers={4010106: 4010059},
        )
        try:
            self._attach_battles(below)
            self._reject_entry(below, 4010060)
        finally:
            below.doCleanups()

        self._run_stage_60_hero_case(owns_1139=False)
        self._run_stage_60_hero_case(owns_1139=True)

    def test_synthetic_level_100_clears_all_200_native_stages_and_cold_replays(self):
        fixture = _borrow_captured_fixture(self, 100)
        endpoint = self._attach_battles(fixture)
        expected_frontiers = {str(area_id): 0 for area_id in sorted(data.AREA_IDS)}
        previous_equipment_ids = None
        previous_servant_ids = None

        for stage_id in sorted(data.STAGE_IDS):
            counts = grants.instance_counts(stage_id)
            equipment_uids = []
            servant_uids = []
            before_values = None
            if counts["equipment"] or counts["servant"]:
                settings = fixture.plan._settings_store.snapshot()
                before_values = adapter.observe(
                    fixture.plan, settings, fixture.plan._now(),
                )["values"]
                if counts["equipment"]:
                    equipment_uids = gear_rpc.next_instance_ids(
                        fixture.plan, settings, counts["equipment"], "equip",
                    )
                if counts["servant"]:
                    servant_uids = gear_rpc.next_instance_ids(
                        fixture.plan, settings, counts["servant"], "servant",
                    )

            _session, result, _frames = self._resolve(fixture, endpoint, stage_id)
            self.assertEqual(result["all_drop_list"][0]["gain_list"],
                             data.get_stage(stage_id)["rewards"])
            self.assertFalse(any(
                row["id"] in (12, 50201) for row in result["all_drop_list"][0]["gain_list"]
            ))
            area_id = data.area_for_stage(stage_id)
            expected_frontiers[str(area_id)] = stage_id
            projector = fixture.plan._sqlite_runtime.role_state[
                "gear_projectors"][mode.REPLAY_KEY]
            self.assertEqual(projector._state["frontiers"], expected_frontiers)
            self.assertFalse(hasattr(projector, "_provider_updates"))

            runtime = fixture.plan._sqlite_runtime
            role_tasks = runtime.role_state["task_projector"].tasks
            published_tasks = runtime.task_state["projector"].tasks
            self.assertEqual(role_tasks, published_tasks)
            bounds = tower_tasks.lower_bounds(projector._provider)
            for task_id, minimum in bounds.items():
                if task_id in role_tasks:
                    self.assertGreaterEqual(role_tasks[task_id]["progress"], minimum)

            if counts["equipment"] or counts["servant"]:
                after_values = adapter.observe(
                    fixture.plan, fixture.plan._settings_store.snapshot(), fixture.plan._now(),
                )["values"]
                if counts["equipment"]:
                    before_ids = {row["equip_id"] for row in before_values[13009]["equip_list"]}
                    after_ids = {row["equip_id"] for row in after_values[13009]["equip_list"]}
                    self.assertEqual(after_ids - before_ids, set(equipment_uids))
                    highwater = fixture.plan._settings_store.backend.index_map(
                        "role-instance-highwater",
                    ).get("equipment")
                    self.assertEqual(highwater, max(equipment_uids))
                    if previous_equipment_ids is not None:
                        self.assertGreater(min(equipment_uids), max(previous_equipment_ids))
                    previous_equipment_ids = equipment_uids
                if counts["servant"]:
                    before_ids = {row["uid"] for row in before_values[46011]["servant_list"]}
                    after_ids = {row["uid"] for row in after_values[46011]["servant_list"]}
                    self.assertEqual(after_ids - before_ids, set(servant_uids))
                    highwater = fixture.plan._settings_store.backend.index_map(
                        "role-instance-highwater",
                    ).get("servant")
                    self.assertEqual(highwater, max(servant_uids))
                    if previous_servant_ids is not None:
                        self.assertGreater(min(servant_uids), max(previous_servant_ids))
                    previous_servant_ids = servant_uids

        self.assertEqual(expected_frontiers, {
            str(area_id): data.get_area(area_id)["section_id_list"][-1]
            for area_id in sorted(data.AREA_IDS)
        })
        families = fixture.plan._settings_store.backend._conn.execute(
            "SELECT family,COUNT(*) FROM claim_receipts "
            "WHERE family IN ('tower_battle_begin','tower_battle_result','tower_first') "
            "GROUP BY family ORDER BY family",
        ).fetchall()
        self.assertEqual(families, [
            ("tower_battle_begin", 200), ("tower_battle_result", 200),
            ("tower_first", 200),
        ])
        self._cold_guarded(fixture)
        evidence = {
            "fixture": {
                "kind": "synthetic-captured-policy10",
                "seed_format_version": fixture.plan._seed["format_version"],
                "capture_sha256": fixture.plan._seed["capture_sha256"],
                "seed_sha256": account.fresh_digest(fixture.plan._seed),
                "user_level": fixture.plan._sqlite_runtime.role_state["task_projector"].user_level,
                "total_exp": fixture.plan._sqlite_runtime.role_state["task_projector"].total_exp,
                "initial_frontiers": {str(area_id): 0 for area_id in sorted(data.AREA_IDS)},
                "cleared_native_stages": 200,
                "native_gate_used_as_natural": False,
            },
            "battle_receipts": {family: count for family, count in families},
            "cold_replay": self._cold_replay_evidence,
        }
        evidence_path = (
            Path(__file__).resolve().parents[2]
            / "qa/resume-20261117/tower-sql-cold-evidence-20261118.json"
        )
        evidence_path.write_text(
            json.dumps(evidence, ensure_ascii=True, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
