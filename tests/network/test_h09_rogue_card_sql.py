from copy import deepcopy
from hashlib import sha256
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_rogue_card_projector as mode
from v5_server.business import h09_rogue_card_rules as rules
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_initialization import InitializationError as SetupError
from tools.deploy.migrate_sqlite_save import canonical
from v5_server.business.h09_receipts import canonical_key
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class RogueCardSqlTests(TestCase):
    def setUp(self):
        source = Path("qa/resume-20261110/policy10_sql_qa.py").read_text(encoding="utf-8").split("cases = []")[0]
        source = source.replace("OUT.mkdir()", "pass").replace(
            "h09_state_parts.StateParts._check_aliases = debug_check", "pass").replace("auth.NOW = NOW", "pass")
        namespace = {"__name__": "rogue_card_sql_fixture",
                     "__file__": str(Path("qa/resume-20261110/policy10_sql_qa.py").resolve())}
        exec(compile(source, "rogue_card_sql_fixture", "exec"), namespace)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_root = Path(temp.name)
        namespace["OUT"] = self.temp_root / "primary"
        namespace["OUT"].mkdir()
        self.prepare_factory = namespace["prepare"]
        self.auth = namespace["auth"]
        self.addCleanup(setattr, self.auth, "NOW", self.auth.NOW)
        self.auth.NOW = namespace["NOW"]
        self.seed_provider = {
            "story": {"thread_id": 0, "thread_state": 0, "battle_id": 0,
                      "like_thread_list": [102], "post_thread_list": [102]},
            "challenge": {"deck": 0, "diff": 0, "state": 0, "battle_id": 0,
                          "status_list": [{"deck": 1, "max_diff": 0}]},
            "gather_card_list": [1001],
            "gather_enhance_list": [2001],
            "gather_weal_woe_list": [3001],
        }
        fresh = namespace["fresh"]
        original_builder = fresh._build_fresh_save
        self.fresh_module = fresh
        self.original_fresh_builder = original_builder
        self.namespace = namespace
        task_rows = [
            self._active_row(50005001),
            self._active_row(50005002, expiry=self.auth.NOW - 1),
            self._active_row(50005007),
            self._active_row(50005111, progress=1),
            *[self._active_row(task_id) for task_id in (
                50005119, 50005120, 50005121, 50005122, 50005123, 50005124,
                50005125, 50005126, 50005127, 50005128, 50005129, 50005130,
                50005131,
            )],
        ]

        def fixture_builder(*args, **kwargs):
            built = original_builder(*args, **kwargs)
            records = built["seed"]["records"]
            tasks = next(row for row in records if row["command"] == 28001)
            injected_ids = set(rules.TASK_IDS)
            tasks["values"]["assignment_list"] = [
                row for row in tasks["values"]["assignment_list"]
                if row["id"] not in injected_ids
            ] + deepcopy(task_rows)
            card = {"command": 89601, "message": "p89_pb.sc_89601",
                    "values": deepcopy(self.seed_provider)}
            records.insert(-1, card)
            built["plan"]["items"].insert(-1, {
                "command": 89601, "message": "p89_pb.sc_89601", "provider": "snapshot"})
            seed_sha = sha256(fresh.fresh_encode(built["seed"])).hexdigest()
            built["navigation"]["seed_sha256"] = seed_sha
            built["navigation"]["backhome_details"]["seed_sha256"] = seed_sha
            built["progression"]["seed_sha256"] = seed_sha
            return built

        fresh._build_fresh_save = fixture_builder
        self.addCleanup(setattr, fresh, "_build_fresh_save", original_builder)
        self.path, _, self.inputs, self.config = namespace["prepare"](True)
        self.plan, self.session = self._make_plan("save.sqlite3")
        self.ids = count(2**40)
        self.open()

    def _active_row(self, task_id, *, progress=0, expiry=0):
        return {"id": task_id, "progress": progress, "complete_flag": 0,
                "expired_timestamp": expiry}

    def _inject_providers(self, plan):
        records = [dict(row) for row in plan._provider_records if row["command"] != 89701]
        records.append({"command": 89701, "message": "p89_pb.sc_89701",
                        "values": {"using_vehicle": 50111}})
        plan._provider_records = tuple(records)
        plan._items = tuple(plan._items) + (
            (89701, "snapshot", "p89_pb.sc_89701"),
        )

    def _make_plan(self, filename):
        config = dict(self.config, path=str(self.path / filename))
        plan = self._plan_from_inputs(self.inputs, config)
        self._inject_providers(plan)
        session = self._session(plan)
        plan.configure_settings(canonical(config))
        self.addCleanup(plan.close)
        return plan, session

    def _plan_from_inputs(self, inputs, config):
        plan = self._own_account_plan(inputs)
        plan.configure_navigation(inputs.artifact("navigation_catalog"),
            inputs.approved["artifacts"]["navigation_catalog"]["sha256"])
        plan.configure_progression(inputs.artifact("progression_catalog"),
            inputs.approved["artifacts"]["progression_catalog"]["sha256"])
        return plan

    def _own_account_plan(self, inputs):
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        return OwnAccountPlan(
            inputs.artifact("schema"), inputs.artifact("content_config"),
            inputs.artifact("seed"), inputs.artifact("login_plan"),
            session_config_sha256=inputs.approved["artifacts"]["local_session_config"]["sha256"],
            clock=lambda: self.auth.NOW)

    def _session(self, plan, inputs=None):
        raw = (self.inputs if inputs is None else inputs).artifact("local_session_config")
        _, session = self.auth._parse_local_session_config(
            raw, expected_mode=json.loads(raw)["mode"], broker_mode="authentication")
        plan._gm_user_id = session.user_id
        return session

    def test_unmodified_v13_fresh_reaches_rogue_activity_and_tasks(self):
        from v5_server.business.h09_rogue_card_data import (
            ROGUE_CARD_ACTIVITIES, ROGUE_CARD_FRESH_TASK_IDS,
        )

        fresh = self.fresh_module
        saved_builder = fresh.build_fresh_save
        saved_core_builder = fresh._build_fresh_save
        saved_out = self.namespace["OUT"]
        saved_policy = fresh.FRESH_POLICY
        saved_preset = fresh.FRESH_PRESET
        natural_out = self.temp_root / "unmodified-v13"
        natural_out.mkdir()
        fresh.FRESH_POLICY = fresh.FRESH_POLICY_V13
        fresh.FRESH_PRESET = fresh.FRESH_PRESET_V10

        def build_native_v13(preset, session_sha256, nickname, skip_prologue,
                             schema_raw, *, now=None):
            return self.original_fresh_builder(
                preset, session_sha256, nickname, skip_prologue, schema_raw,
                policy=fresh.FRESH_POLICY_V13, now=now,
            )

        fresh.build_fresh_save = build_native_v13
        fresh._build_fresh_save = self.original_fresh_builder
        self.namespace["OUT"] = natural_out
        try:
            path, _identity, inputs, config = self.prepare_factory(True)
            seed = json.loads(inputs.artifact("seed"))
            seed_records = {row["command"]: row for row in seed["records"]}
            from v5_server.business.h07_account_snapshot import (
                FRESH_POLICY_V13, configured_fresh_policy,
            )
            self.assertEqual(configured_fresh_policy(seed), FRESH_POLICY_V13)
            self.assertNotIn(89601, seed_records)
            self.assertNotIn(89701, seed_records)
            seed_task_ids = {row["id"] for row in
                             seed_records[28001]["values"]["assignment_list"]}
            self.assertTrue(ROGUE_CARD_FRESH_TASK_IDS <= seed_task_ids)
            self.assertFalse((set(rules.TASK_IDS) - ROGUE_CARD_FRESH_TASK_IDS) & seed_task_ids)
            plan = self._plan_from_inputs(inputs, config)
        finally:
            fresh.build_fresh_save = saved_builder
            fresh._build_fresh_save = saved_core_builder
            fresh.FRESH_POLICY = saved_policy
            fresh.FRESH_PRESET = saved_preset
            self.namespace["OUT"] = saved_out

        self.addCleanup(plan.close)
        plan.configure_settings(canonical(config))
        session = self._session(plan, inputs)
        game, _broker = self.auth.authenticate(plan, session)
        frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        game.responses_sent(frames)
        commands = [frame.command for frame in frames]
        for command in (89601, 89701):
            self.assertIn(command, commands)
            self.assertLess(commands.index(command), commands.index(10201))

        activity_frames = [frame for frame in frames if frame.command == 11001]
        self.assertTrue(activity_frames)
        activity = plan._codec.decode("p11_pb.sc_11001", activity_frames[-1].body)
        activity_ids = {row["activity_id"] for row in activity["activity_list"]}
        self.assertTrue(set(ROGUE_CARD_ACTIVITIES) <= activity_ids)
        task_frames = [frame for frame in frames if frame.command == 28001]
        self.assertTrue(task_frames)
        task_state = plan._codec.decode("p28_pb.sc_28001", task_frames[-1].body)
        self.assertTrue(ROGUE_CARD_FRESH_TASK_IDS <= {
            row["id"] for row in task_state["assignment_list"]
        })

    def open(self, expected_provider=None):
        self.game, self.broker = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frames = self.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.game.responses_sent(frames)
        commands = [frame.command for frame in frames]
        for command in (89601, 89701):
            self.assertIn(command, commands)
            self.assertLess(commands.index(command), commands.index(10201))
        rogue_frames = [frame for frame in frames if frame.command == 89601]
        vehicle_frames = [frame for frame in frames if frame.command == 89701]
        self.assertTrue(rogue_frames)
        self._received_rogue_provider = self.plan._codec.decode("p89_pb.sc_89601", rogue_frames[-1].body)
        self.assertEqual(self._received_rogue_provider,
                         self.seed_provider if expected_provider is None else expected_provider)
        self.assertEqual(self.plan._codec.decode("p89_pb.sc_89701", vehicle_frames[-1].body),
                         {"using_vehicle": 50111})

    def test_schema21_keeps_schema20_and_schema14_through_19_readers_and_directed_ruleset_edge(self):
        from v5_server.business.h07_task_rewards import TaskProjector
        from v5_server.business.h07_role_transactions import RULES_SHA256 as transaction_rules
        from v5_server.business.h09_runtime_state import compatible_ruleset
        from v5_server.business.h09_state_codec import (
            compatible_schema_context, decode_state, encode_state, schema_fingerprint,
        )
        from v5_server.business.h09_state_schema import (
            SCHEMA_VERSION, V14_FINGERPRINT, V15_FINGERPRINT, V16_FINGERPRINT,
            V17_FINGERPRINT, V18_FINGERPRINT, V19_FINGERPRINT, V20_FINGERPRINT, V21_FINGERPRINT,
        )
        from v5_server.business.h09_quanzhou_projector import Projector as QuanzhouProjector
        from v5_server.business.h09_runtime_state import _QUANZHOU_RULESET, _ROGUE_CARD_RUNTIME_RULESET

        from tests.network.checkpoint_contract_fixture import CURRENT_VERSION, CURRENT_FINGERPRINT
        self.assertEqual(SCHEMA_VERSION, CURRENT_VERSION)
        self.assertEqual(V14_FINGERPRINT,
                         "ff5b7c252e64c3be54c06f1d7600749da4b33d1fd75f83557f3df0f0c1306042")
        self.assertEqual(V15_FINGERPRINT,
                         "3c910cabe7c9f4c460b734bef5be6386aa33a902293c830a0592bb2952a7002a")
        self.assertEqual(V16_FINGERPRINT,
                         "9accfd2b8076a622df19560538a86cacc71243b59b6da3d60ac1ff9b0846083c")
        self.assertEqual(V19_FINGERPRINT,
                         "e286e9e5439b0b7a125a285ab23f8cab9c95d72ce2b4a47a2581a7aae42b673b")
        self.assertEqual(schema_fingerprint(), CURRENT_FINGERPRINT)
        self.assertTrue(compatible_schema_context(V21_FINGERPRINT))
        self.assertEqual(V21_FINGERPRINT,
                         "44da984e48bbabf2ac0beff27f7e85008a50b5aa34615319995e585632434a21")
        from v5_server.business.h09_state_schema import V22_FINGERPRINT
        self.assertEqual(V22_FINGERPRINT, 'da45d2ab050b34d2c9e1a0356a9973a807468abd8d4f4ea514eb90354f3f4f9c')
        historical = (
            (20, V20_FINGERPRINT),
            (19, V19_FINGERPRINT), (18, V18_FINGERPRINT), (17, V17_FINGERPRINT),
            (16, V16_FINGERPRINT), (15, V15_FINGERPRINT), (14, V14_FINGERPRINT),
        )
        for _version, fingerprint in ((22, V22_FINGERPRINT), *historical):
            self.assertTrue(compatible_schema_context(fingerprint))
        prior = json.loads(encode_state(TaskProjector({}), codec=self.plan._codec,
                                        validate_root=False))
        for version, fingerprint in ((22, V22_FINGERPRINT), *historical):
            old_doc = dict(prior, version=version, schema=fingerprint)
            self.assertIsInstance(decode_state(json.dumps(old_doc).encode(), codec=self.plan._codec,
                                               validate_root=False), TaskProjector)
        card_doc = json.loads(encode_state(
            mode.Projector({89601: deepcopy(self.seed_provider)}), codec=self.plan._codec,
            validate_root=False))
        schema21 = dict(card_doc, version=21, schema=V21_FINGERPRINT)
        self.assertIsInstance(decode_state(json.dumps(schema21).encode(), codec=self.plan._codec,
                                           validate_root=False), mode.Projector)
        for version, fingerprint in historical:
            old_reader_doc = dict(card_doc, version=version, schema=fingerprint)
            with self.assertRaisesRegex(ValueError, 'node-invalid'):
                decode_state(json.dumps(old_reader_doc).encode(), codec=self.plan._codec,
                             validate_root=False)
        from v5_server.business.h09_quanzhou_projector import REPLAY_KEY as quanzhou_replay_key
        from v5_server.business.h07_gear_rpc import _seed_values as quanzhou_seed_values
        qz_values = quanzhou_seed_values(self.plan)
        qz_values[quanzhou_replay_key] = {
            "version": 1, "save_id": self.plan._sqlite_runtime.store.save_id,
        }
        quanzhou_doc = json.loads(encode_state(
            QuanzhouProjector(qz_values), codec=self.plan._codec,
            validate_root=False))
        old_v20 = dict(quanzhou_doc, version=20, schema=V20_FINGERPRINT)
        self.assertIsInstance(decode_state(json.dumps(old_v20).encode(), codec=self.plan._codec,
                                           validate_root=False), QuanzhouProjector)
        self.assertEqual(_ROGUE_CARD_RUNTIME_RULESET,
                         "61e34a5e893ec14e96deca6c022071a33a3ee6c48148cac6df7f7f8b607aef29")
        self.assertTrue(compatible_ruleset(_ROGUE_CARD_RUNTIME_RULESET, transaction_rules))
        for source in (
            "5469e728bba3e841b93a2f3ff8bc424ca3f42bdeb0dbd3b5eb854d0b132f0350",
            "9901f72c606e5325096c757c3df05a8402c25789ad0f1133bfd45497e14804e5",
            "cf300a2bb7b954ee268a7d298f05c14d403da70c2608dae05c7251dc0409fb77",
            "a81df0cdda6f5dbc1c39c38238da4ebc8076dd1268be8658271996a3947cea73",
            "109251aa58d0c6bb2f1d51068f5e2743f9588f8cef6f9fc90aba53a449835162",
        ):
            self.assertTrue(compatible_ruleset(source, transaction_rules))
            self.assertFalse(compatible_ruleset(transaction_rules, source))
        self.assertFalse(compatible_ruleset("0" * 64, transaction_rules))
        self.assertTrue(compatible_ruleset(_QUANZHOU_RULESET, _ROGUE_CARD_RUNTIME_RULESET))
        self.assertFalse(compatible_ruleset(_ROGUE_CARD_RUNTIME_RULESET, _QUANZHOU_RULESET))

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        package = command // 1000
        self.index += 1
        body = self.plan._codec.encode(f"p{package}_pb.cs_{command}", request)
        frame = ClientFrame(command, self.index, self.game._highest_server_index, body, 8)
        frames = self.handle(frame)
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f"p{package}_pb.sc_{command+1}", response.body), frames, frame

    def current(self):
        return self.plan._sqlite_runtime.role_state["gear_projectors"][mode.REPLAY_KEY]

    def test_python_task_catalog_matches_the_fixed_pc_assignment_export(self):
        from v5_server.business.h09_rogue_card_data import (
            TASK_CATALOG, TASK_CATALOG_BUNDLE_SHA256, TASK_CATALOG_SOURCE_SHA256,
        )

        path = Path("qa/resume-20261118/rogue-card-task-catalog-20261120.json")
        raw = path.read_bytes()
        catalog = json.loads(raw)
        self.assertEqual(sha256(raw).hexdigest(), TASK_CATALOG_SOURCE_SHA256)
        self.assertEqual(catalog["source_bundle"], TASK_CATALOG_BUNDLE_SHA256)
        self.assertEqual({int(task_id): row for task_id, row in catalog["tasks"].items()}, TASK_CATALOG)
        self.assertEqual(len(TASK_CATALOG), 37)
        self.assertEqual(len({row["condition"] for row in TASK_CATALOG.values()}), 11)
        self.assertEqual(sum(row["activity_id"] == 4142701 for row in TASK_CATALOG.values()), 7)
        self.assertEqual(TASK_CATALOG[50005130]["activity_id"], 4100406)
        self.assertEqual(TASK_CATALOG[50005130]["condition"], 411008)
        self.assertEqual(TASK_CATALOG[50005130]["additional_parameter"], [101])

    def task_row(self, task_id):
        return self.plan._sqlite_runtime.task_state["projector"].tasks[task_id]

    def material_count(self, item_id):
        role = self.plan._sqlite_runtime.role_state
        amount = role["balances"].get(item_id, 0)
        if amount and role["sources"].get(item_id) != 17009:
            raise AssertionError("RogueCard wallet item is not owned by provider 17009")
        return amount

    def save_data(self, stage_id, **fields):
        from v5_server.business import h07_account_snapshot as account
        value = account._fresh_minimum(
            self.plan._codec, "p89_pb.impermanence_save_data_net_rec")
        value["stage_id"] = stage_id
        settle = fields.pop("settle_data", None)
        if settle is not None:
            settle_value = account._fresh_minimum(
                self.plan._codec, "p89_pb.impermanence_save_settle_data_net_rec")
            settle_value.update(settle)
            value["settle_data"] = settle_value
        value.update(fields)
        return value

    def settle_info(self, **fields):
        from v5_server.business import h07_account_snapshot as account
        value = account._fresh_minimum(
            self.plan._codec, "p89_pb.impermanence_save_settle_data_net_rec")
        value.update(fields)
        return value

    def normalized_save(self, value):
        message = "p89_pb.impermanence_save_data_net_rec"
        return self.plan._codec.decode(message, self.plan._codec.encode(message, value))

    def cold(self):
        expected = deepcopy(self.current()._state["provider"])
        self.game.close()
        self.plan.close()
        self.plan, self.session = self._make_plan("save.sqlite3")
        self.open(expected)

    def begin_story(self, thread_id):
        self.assertEqual(self.call(89602, {"thread_id": thread_id})[0], {"result": 0})
        post = rules.CFG["posts"][str(thread_id)]
        if post["balatro_id"]:
            self.assertEqual(self.call(89604, {"thread_id": thread_id,
                "story_id": post["story_id1"], "story_id_index": 1})[0], {"result": 0})
            entered, frames, _ = self.call(89618, {"stage_id": post["balatro_id"]})
            self.assertEqual(entered["result"], 0)
            self.assertIn(89601, [frame.command for frame in frames])
            return entered["battle_id"]
        return None

    def finish_story(self, thread_id):
        battle_id = self.begin_story(thread_id)
        return self.call(89612, {"thread_id": thread_id, "joker_result": 1,
                                 "info": self.settle_info()})

    def test_authenticated_story_all_rpc_lifecycle_cold_replay_tasks_and_receipts(self):
        # The original provider's opaque field, existing progress and omitted optional
        # lists survive updates and cold reconstruction.
        self.assertEqual(self._received_rogue_provider, self.seed_provider)
        self.assertEqual(self.call(89606, {"thread_id": 101})[0], {"result": 0})
        self.assertEqual(self.call(89610, {"thread_id": 101})[0], {"result": 0})
        self.assertEqual(self.call(89610, {"thread_id": 101})[0], {"result": 0})
        self.assertEqual(self.call(89608, {"thread_id": 101})[0], {"result": 0})
        battle_id = self.begin_story(101)
        saved = self.save_data(101, settle_data={"use_card_num": 4})
        wire_saved = self.normalized_save(saved)
        self.assertEqual(self.call(89620, {"battle_id": battle_id, "battle_type": 1,
                                           "save_data": saved})[0], {"result": 0})
        read, _, _ = self.call(89628, {"battle_id": battle_id, "battle_type": 1})
        self.assertEqual(read["save_data"], wire_saved)
        rollback = self.save_data(101, settle_data={"use_card_num": 2})
        self.assertEqual(self.call(89626, {"battle_id": battle_id, "battle_type": 1,
                                           "save_rollback": rollback})[0], {"result": 0})
        continued, _, _ = self.call(89622, {"battle_id": battle_id, "battle_type": 1})
        self.assertEqual(continued["save_data"], wire_saved)
        self.assertEqual(continued["save_rollback"], self.normalized_save(rollback))
        interrupted, _, _ = self.call(89624, {"battle_id": battle_id, "battle_type": 1})
        self.assertEqual(interrupted["result"], 0)
        self.assertEqual(interrupted["settle_info"], wire_saved["settle_data"])
        interrupted_twice = self.call(89624, {"battle_id": battle_id, "battle_type": 1})[0]
        self.assertEqual(interrupted_twice, interrupted)
        self.assertEqual(self.current()._state["statistics"]["counters"]["411010"], 4)
        self.assertEqual(self.task_row(50005120)["progress"], 4)
        self.assertEqual(self.call(89622, {"battle_id": battle_id, "battle_type": 1})[0], {"result": 2})
        self.cold()
        self.assertEqual(self.current()._state["provider"]["gather_card_list"], [1001])
        self.assertNotIn("finish_thread_list", self.current()._state["provider"]["story"])

        story_battle = self.begin_story(101)
        complete, frames, _ = self.call(89612, {"thread_id": 101, "joker_result": 1,
                                                 "info": self.settle_info()})
        self.assertEqual(complete, {"result": 0})
        self.assertIn(89601, [frame.command for frame in frames])
        self.assertEqual(self.current()._state["provider"]["story"]["thread_state"], 4)
        self.assertIn(101, self.current()._state["provider"]["story"]["finish_thread_list"])
        self.assertEqual(self.task_row(50005001)["progress"], 1)
        self.assertEqual(self.task_row(50005130)["progress"], 1)
        self.assertEqual(self.call(89612, {"thread_id": 101, "joker_result": 1,
            "info": self.settle_info()})[0], {"result": 0})
        self.assertEqual(self.current()._state["statistics"]["counters"]["411010"], 4)
        self.cold()
        self.assertEqual(self.current()._state["runs"]["story"]["phase"], "won")

        # A different story ID cannot satisfy the activity 4100406 thread-101 task;
        # the expired thread-102 row remains unchanged despite being in the catalog.
        self.begin_story(102)
        self.assertEqual(self.finish_story(102)[0], {"result": 0})
        self.assertEqual(self.task_row(50005002)["progress"], 0)
        self.assertEqual(self.task_row(50005130)["progress"], 1)
        # Only active type-3 post views count, once per distinct post.
        self.assertEqual(self.call(89610, {"thread_id": 301})[0], {"result": 0})
        self.assertEqual(self.call(89610, {"thread_id": 301})[0], {"result": 0})
        self.assertEqual(self.task_row(50005119)["progress"], 1)

        # General task claim RPC grants wallet and permanent-owner rewards through
        # the normal transactional path and records a permanent SQL receipt.
        self.assertEqual(len(rules.TASKS), 37)
        self.assertEqual(len(rules.CONDITIONS), 11)
        self.assertNotIn(60537, self.plan._sqlite_runtime.task_state["projector"].tasks)
        claim, _, _ = self.call(28014, {"id_list": [50005001], "type": 3002})
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["reward_list"], [
            {"id": 90164, "num": 1}, {"id": 1, "num": 80}, {"id": 40104, "num": 10}])
        key = canonical_key(["task_reward_permanent", 50005001, "forever"])
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(key))
        self.assertEqual(self.task_row(50005001)["complete_flag"], 1)
        self.cold()
        before = self.auth.summary(self.plan)
        replayed, _, _ = self.call(28014, {"id_list": [50005001], "type": 3002})
        self.assertEqual(replayed, {"result": 2})
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(key))

        skin_claim, _, _ = self.call(28010, {"id": 50005130})
        self.assertEqual(skin_claim["result"], 0)
        self.assertEqual(skin_claim["reward_list"], [{"id": 105401, "num": 1}])
        skin_key = canonical_key(["task_reward_permanent", 50005130, "forever"])
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(skin_key))
        # 30013 is an exact type10 ItemCfg material routed to the established
        # 17009.material_list owner and committed with the permanent claim receipt.
        before_count = self.material_count(30013)
        claim, _, _ = self.call(28014, {"id_list": [50005111], "type": 3002})
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["reward_list"], [
            {"id": 1, "num": 100}, {"id": 30013, "num": 10}, {"id": 40301, "num": 300}])
        key = canonical_key(["task_reward_permanent", 50005111, "forever"])
        store = self.plan._settings_store.backend
        self.assertIsNotNone(store.receipt(key))
        self.assertEqual(self.material_count(30013), before_count + 10)
        self.cold()
        before = self.auth.summary(self.plan)
        replayed, _, _ = self.call(28014, {"id_list": [50005111], "type": 3002})
        self.assertEqual(replayed, {"result": 2})
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(key))

    def _challenge_win(self, deck, diff, *, info=None):
        entered, frames, _ = self.call(89618, {"stage_id": 201, "deck": deck, "diff": diff})
        self.assertEqual(entered["result"], 0)
        self.assertIn(89601, [frame.command for frame in frames])
        battle_id = entered["battle_id"]
        saved = self.save_data(201, deck_id=deck, difficulty=diff,
                               settle_data={"use_card_num": 2})
        self.assertEqual(self.call(89620, {"battle_id": battle_id, "battle_type": 2,
                                           "save_data": saved})[0], {"result": 0})
        self.assertEqual(self.call(89628, {"battle_id": battle_id, "battle_type": 2})[0]["save_data"],
                         self.normalized_save(saved))
        result, _, _ = self.call(89616, {"deck": deck, "diff": diff,
                                        "info": self.settle_info(**(info or {}))})
        self.assertEqual(result, {"result": 0})
        return battle_id

    def test_challenge_mode_binding_duplicate_settlement_real_same_replays_and_cold_restore(self):
        entered, _, _ = self.call(89618, {"stage_id": 201, "deck": 1, "diff": 1})
        battle_id = entered["battle_id"]
        self.assertEqual(self.call(89620, {"battle_id": battle_id, "battle_type": 2,
            "save_data": self.save_data(201, deck_id=1, difficulty=1)})[0], {"result": 0})
        before = deepcopy(self.current().private_state_dto())
        self.assertEqual(self.call(89622, {"battle_id": battle_id, "battle_type": 1})[0], {"result": 2})
        self.assertEqual(self.call(89626, {"battle_id": battle_id, "battle_type": 2,
            "save_rollback": self.save_data(201, deck_id=1, difficulty=1)})[0], {"result": 2})
        self.assertEqual(self.current().private_state_dto(), before)
        summary_before = self.auth.summary(self.plan)
        tasks_before = deepcopy(self.plan._sqlite_runtime.task_state["projector"].tasks)
        with patch.object(self.plan._settings_store.backend, "commit",
                          side_effect=StoreError("injected-challenge-settlement-sql")):
            with self.assertRaises((InitializationError, SetupError, StoreError)):
                self.call(89616, {"deck": 1, "diff": 1, "info": self.settle_info()})
        self.assertEqual(self.auth.summary(self.plan), summary_before)
        self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks, tasks_before)
        self.assertEqual(self.current().private_state_dto(), before)
        self.cold()
        self.assertEqual(self.task_row(50005129)["progress"], 0)
        first, _, _ = self.call(89616, {"deck": 1, "diff": 1, "info": self.settle_info()})
        self.assertEqual(first, {"result": 0})
        self.assertEqual(self.task_row(50005129)["progress"], 1)
        once = deepcopy(self.current().private_state_dto())
        self.assertEqual(self.call(89616, {"deck": 1, "diff": 1,
                                           "info": self.settle_info()})[0], {"result": 0})
        self.assertEqual(self.current().private_state_dto(), once)
        self.assertEqual(self.task_row(50005129)["progress"], 1)
        self.assertEqual(self.call(89622, {"battle_id": battle_id, "battle_type": 2})[0], {"result": 2})
        self.cold()
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:1"], 1)
        # Three actual runs at the same deck/difficulty increment cumulatively;
        # the transport duplicate above did not create an extra win.
        self._challenge_win(1, 1)
        self._challenge_win(1, 1)
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:1"], 3)
        self.assertEqual(self.task_row(50005129)["progress"], 3)
        self._challenge_win(1, 2, info={"use_card_num": 5})
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:2"], 1)
        self.assertEqual(self.task_row(50005128)["progress"], 1)
        self.assertEqual(self.task_row(50005120)["progress"], 5)
        self.cold()
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:1"], 3)
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:2"], 1)
        self.assertEqual(self.task_row(50005129)["progress"], 3)

        interrupted, _, _ = self.call(89618, {"stage_id": 201, "deck": 1, "diff": 1})
        interrupted_id = interrupted["battle_id"]
        saved = self.save_data(201, deck_id=1, difficulty=1,
                               settle_data={"use_card_num": 2})
        self.assertEqual(self.call(89620, {"battle_id": interrupted_id, "battle_type": 2,
                                           "save_data": saved})[0], {"result": 0})
        continued, _, _ = self.call(89622, {"battle_id": interrupted_id, "battle_type": 2})
        self.assertEqual(continued["save_data"], self.normalized_save(saved))
        interrupt, _, _ = self.call(89624, {"battle_id": interrupted_id, "battle_type": 2})
        self.assertEqual(interrupt, {"result": 0, "battle_id": interrupted_id,
                                     "battle_type": 2,
                                     "settle_info": self.normalized_save(saved)["settle_data"]})
        self.assertEqual(self.call(89624, {"battle_id": interrupted_id, "battle_type": 2})[0], interrupt)
        self.assertEqual(self.call(89622, {"battle_id": interrupted_id, "battle_type": 2})[0], {"result": 2})
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:1"], 3)
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:2"], 1)
        self.assertEqual(self.current()._state["statistics"]["counters"]["411010"], 7)
        self.assertEqual(self.task_row(50005120)["progress"], 7)
        self.cold()
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:1"], 3)
        self.assertEqual(self.current()._state["statistics"]["wins"]["1:2"], 1)
        self.assertEqual(self.current()._state["runs"]["challenge"]["phase"], "interrupted")

    def test_transport_sql_failure_rolls_back_and_retry_commits_once(self):
        from v5_server.business import h07_account_snapshot as account

        self.assertEqual(self.call(89602, {"thread_id": 101})[0], {"result": 0})
        encode, encode_frame = self.plan._codec.encode, account.encode_server_frame

        def fail_provider(message, payload):
            if message == "p89_pb.sc_89601":
                raise CodecError("injected-rogue-card-provider-body")
            return encode(message, payload)

        def fail_result_frame(value):
            if value.command == 89619:
                raise FramingError("injected-rogue-card-result-frame")
            return encode_frame(value)

        for failure_name in ("provider-codec", "result-frame", "sqlite-commit"):
            with self.subTest(failure=failure_name):
                if failure_name == "provider-codec":
                    failure = patch.object(self.plan._codec, "encode", side_effect=fail_provider)
                elif failure_name == "result-frame":
                    failure = patch.object(account, "encode_server_frame", side_effect=fail_result_frame)
                else:
                    failure = patch.object(self.plan._settings_store.backend, "commit",
                        side_effect=StoreError("injected-rogue-card-sql"))
                before = self.auth.summary(self.plan)
                state_before = deepcopy(self.current().private_state_dto())
                tasks_before = deepcopy(self.plan._sqlite_runtime.task_state["projector"].tasks)
                indexes = (self.game._last_request_index, self.game._last_ack,
                           self.game._highest_server_index, self.game._next_server_index)
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    self.call(89618, {"stage_id": 101})
                self.assertEqual(self.auth.summary(self.plan), before)
                self.assertEqual(self.current().private_state_dto(), state_before)
                self.assertEqual(self.plan._sqlite_runtime.task_state["projector"].tasks, tasks_before)
                self.assertEqual((self.game._last_request_index, self.game._last_ack,
                                  self.game._highest_server_index, self.game._next_server_index), indexes)
                self.cold()
                entered, _, _ = self.call(89618, {"stage_id": 101})
                self.assertEqual(entered["result"], 0)
                self.assertEqual(self.call(89624, {"battle_id": entered["battle_id"],
                                                   "battle_type": 1})[0]["result"], 0)
                self.cold()
                self.assertEqual(self.call(89602, {"thread_id": 101})[0], {"result": 0})

        self.assertEqual(self.call(89618, {"stage_id": 101})[0]["result"], 0)
        self.assertEqual(self.call(89612, {"thread_id": 101, "joker_result": 1,
                                           "info": self.settle_info()})[0], {"result": 0})
        receipt_key = canonical_key(["task_reward_permanent", 50005001, "forever"])
        store = self.plan._settings_store.backend
        before = self.auth.summary(self.plan)
        with patch.object(store, "commit", side_effect=StoreError("injected-task-reward-sql")):
            with self.assertRaises((InitializationError, StoreError)):
                self.call(28014, {"id_list": [50005001], "type": 3002})
        self.assertEqual(self.auth.summary(self.plan), before)
        self.assertIsNone(store.receipt(receipt_key))
        self.cold()
        retried, _, _ = self.call(28014, {"id_list": [50005001], "type": 3002})
        self.assertEqual(retried["result"], 0)
        self.assertTrue(retried["reward_list"])
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(receipt_key))
        self.cold()
        before = self.auth.summary(self.plan)
        duplicate, _, _ = self.call(28014, {"id_list": [50005001], "type": 3002})
        self.assertEqual(duplicate, {"result": 2})
        self.assertEqual(self.auth.summary(self.plan), before)

        store = self.plan._settings_store.backend
        rogue_key = canonical_key(["task_reward_permanent", 50005111, "forever"])
        material_before = self.material_count(30013)
        rogue_before = self.auth.summary(self.plan)
        with patch.object(store, "commit", side_effect=StoreError("injected-30013-task-reward-sql")):
            with self.assertRaises((InitializationError, StoreError)):
                self.call(28014, {"id_list": [50005111], "type": 3002})
        self.assertEqual(self.auth.summary(self.plan), rogue_before)
        self.assertIsNone(store.receipt(rogue_key))
        self.assertEqual(self.task_row(50005111)["complete_flag"], 0)
        self.assertEqual(self.material_count(30013), material_before)
        self.cold()
        retry, _, _ = self.call(28014, {"id_list": [50005111], "type": 3002})
        self.assertEqual(retry["result"], 0)
        self.assertIsNotNone(self.plan._settings_store.backend.receipt(rogue_key))
        self.assertEqual(self.material_count(30013), material_before + 10)
        self.cold()
        retry_before = self.auth.summary(self.plan)
        replay, _, _ = self.call(28014, {"id_list": [50005111], "type": 3002})
        self.assertEqual(replay, {"result": 2})
        self.assertEqual(self.auth.summary(self.plan), retry_before)
        self.assertEqual(self.material_count(30013), material_before + 10)


if __name__ == "__main__":
    import unittest
    unittest.main()


