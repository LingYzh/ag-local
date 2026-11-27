import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from v5_server.business import (
    h06_session,
    h07_gear_rpc,
    h08_item_grant_rules as grant_rules,
    h08_profile,
    h09_skuld as engine,
    h09_skuld_data as data,
    h09_skuld_projector as mode,
)
from v5_server.network.codec import Codec

PROJECTOR_PATH = Path("v5_server/business/h09_skuld_projector.py")
SCHEMA_PATH = Path("v5_server/artifacts/app307-resource321-static/schema.json")
SAVE_ID = "11111111-2222-4333-8444-555555555555"
ALT_SAVE_ID = "99999999-8888-4777-8666-555555555555"
NOW = 1_760_000_100


def _canonical_sha256(doc):
    payload = json.dumps(
        doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _base_profile():
    return {
        "sign": "init sign",
        "heroes": [],
        "poster_girl": 1085,
        "icon_list": [],
        "icon": 2110001,
        "icon_frame_list": [],
        "icon_frame": 2001,
        "sticker_show_info": [],
        "sticker_background": 4001,
        "all_background_list": [4001],
        "all_sticker_list": [],
        "poster_background_list": [],
        "poster_background_id": 0,
        "likes": 0,
        "info_list": [],
        "today_send_like": [],
        "information_background_list": [],
        "tag_info_list": [],
        "used_tag_list": [],
        "information_background_id": 0,
        "chat_bubble": 0,
        "chat_bubble_list": [],
        "random_info": [],
        "all_foreground_list": [],
        "admitted_suit_reaward_list": [],
        "game_icon": [],
        "table_setting": {
            "pattern_id": 0,
            "pattern_scope": 0,
            "switch_frequency": 0,
            "entry_time": 0,
        },
        "table_setting_module": [],
    }


def _make_context(save_id=SAVE_ID, receipt_nodes=(), receipt_points=()):
    return {
        "version": 1,
        "save_id": save_id,
        "receipt_nodes": list(receipt_nodes),
        "receipt_points": list(receipt_points),
    }


def _fresh_env(*, point=0, include_24051=False, other_archives=()):
    balances = {}
    sources = {}
    currency_list = []
    if point > 0:
        balances[76] = point
        sources[76] = 15009
        currency_list.append({"id": 76, "num": point})
    values = {
        0: {"fresh_policy_version": 10},
        -69: _make_context(),
        24043: {"plot_list": list(other_archives)},
        32009: _base_profile(),
        15009: {"currency_list": currency_list, "last_fatigue_recover_time": 0},
        17009: {"material_list": []},
        17007: {"item_list": []},
    }
    if include_24051:
        values[24051] = {
            "activity_id": 321201,
            "client_opt": [],
            "mission_list": [],
            "reward_list": [],
            "point": 0,
        }
    own = {"heroes": [{"id": 1085, "star": 1, "exp": 0}]}
    return own, values, balances, sources


def _captured_env(
    *,
    missions=(),
    marks=(),
    claimed=(),
    point=0,
    plot_list=(),
):
    own, values, balances, sources = _fresh_env(
        point=point, include_24051=False, other_archives=plot_list
    )
    del values[0]
    values[24051] = {
        "activity_id": 321201,
        "client_opt": list(marks),
        "mission_list": [{"id": nid, "times": times} for nid, times in missions],
        "reward_list": list(claimed),
        "point": point,
    }
    return own, values, balances, sources


def _missing_legacy_env(*, point=0, plot_list=()):
    own, values, balances, sources = _fresh_env(
        point=point, include_24051=False, other_archives=plot_list
    )
    del values[0]
    return own, values, balances, sources


def _apply_via_gear_rpc(projector, tx, own, values, balances, sources, projectors):
    """Apply Skuld tx with full role transaction preview + _provider_updates acceptance."""
    own_before = deepcopy(own)
    values_before = deepcopy(values)
    tx_before = deepcopy(tx)

    preview_proj, prev_bal, prev_src = projector.preview(
        tx, own, values, balances, sources
    )
    assert own == own_before
    assert values == values_before
    assert tx == tx_before

    items = projector.apply(tx, own, values, balances, sources)
    assert own == own_before
    assert values == values_before
    assert tx == tx_before
    assert balances == prev_bal
    assert sources == prev_src
    assert vars(projector) == vars(preview_proj)
    assert items == projector._effects["items"]

    h07_gear_rpc.accept_provider_updates(mode, projector, projectors)
    # Emulate role replay overlay production for updated dependencies (`24051`, `24043`, `32009`).
    rendered = h07_gear_rpc.replay_provider_values(values, projectors)
    next_values = deepcopy(values)
    for cmd in (24051, 24043, 32009):
        if cmd in rendered:
            next_values[cmd] = deepcopy(rendered[cmd])
    values_with_bal = h07_gear_rpc.preview_values_with_balances(
        next_values, balances, sources
    )
    return items, values_with_bal


class H09SkuldProjectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), h06_session.SCHEMA_SHA256)

    def test_module_metadata_constants_attrs_and_purity(self):
        self.assertEqual(mode.PROVIDER_COMMAND, 24051)
        self.assertEqual(mode.REPLAY_KEY, (24051, "skuld-v1"))
        self.assertEqual(mode.TRANSACTION_KINDS, frozenset({"skuld_v1"}))
        self.assertEqual(mode.RPC_SPECS, {})
        self.assertTrue(mode.NO_TASK_EFFECT)
        self.assertTrue(mode.RENDER_LAST)
        self.assertEqual(
            mode.DEPENDENCY_PROVIDER_COMMANDS, (24043, 32009, 15009, 17009, 17007)
        )
        self.assertEqual(mode.EXTRA_PROVIDER_COMMANDS, (32009,))
        self.assertEqual(
            mode.ACTIONS, ("begin", "settle", "puzzle", "mark", "point_claim")
        )
        self.assertEqual(mode.allowed_targets(), {"skuld_v1": {321201}})
        self.assertEqual(mode.allowed_targets({24051: {}}), {"skuld_v1": {321201}})

        self.assertEqual(mode.RULES_DOCUMENT["data_sha256"], data.DATA_SHA256)
        self.assertEqual(mode.RULES_DOCUMENT["engine_rules_sha256"], engine.RULES_SHA256)
        self.assertEqual(
            mode.RULES_DOCUMENT["item_grant_rules_sha256"], grant_rules.RULES_SHA256
        )
        self.assertEqual(mode.RULES_SHA256, _canonical_sha256(mode.RULES_DOCUMENT))

        _, values, _, _ = _fresh_env()
        proj = mode.Projector(values)
        self.assertEqual(
            set(vars(proj)),
            {
                "_provider",
                "_archives_provider",
                "_fresh",
                "_state",
                "_provider_updates",
                "_effects",
                "_changed",
            },
        )

        source = PROJECTOR_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
                for alias in node.names:
                    imported.add(alias.name)
        for forbidden in (
            "time",
            "random",
            "sqlite3",
            "os",
            "pathlib",
            "io",
            "datetime",
            "secrets",
            "subprocess",
            "socket",
            "BattleSessions",
            "HistoryView",
        ):
            self.assertNotIn(forbidden, imported)
        constants = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
        }
        for forbidden_int in (60201, 321001, 14501):
            self.assertNotIn(forbidden_int, constants)
        self.assertNotIn("skuld_contract.json", source)
        self.assertNotIn("14501", source)

    def test_construction_modes_and_strict_validation(self):
        # Fresh without 24051
        own, values, bal, src = _fresh_env(include_24051=False)
        proj = mode.Projector(values)
        self.assertTrue(proj._fresh)
        self.assertIsNone(proj._provider)
        state = proj.current(values, bal, src, NOW)
        self.assertEqual(state["origin"], "fresh")
        self.assertEqual(state["missions"], {})
        rendered = proj.render_into({})
        self.assertEqual(rendered, {24043: {"plot_list": [42010101]}})

        # Fresh with empty 24051
        _, values_empty, bal_empty, src_empty = _fresh_env(include_24051=True)
        proj_empty = mode.Projector(values_empty)
        self.assertEqual(
            proj_empty.current(values_empty, bal_empty, src_empty, NOW)["origin"],
            "fresh",
        )

        # Fresh rejects non-empty 24051
        values_nonempty = deepcopy(values_empty)
        values_nonempty[24051]["client_opt"] = [1]
        with self.assertRaises(ValueError):
            mode.Projector(values_nonempty)

        # Captured keeps mission times & marks & point without fabricating prereqs
        _, cap_vals, cap_bal, cap_src = _captured_env(
            missions=[(1002, 4)], marks=[3], claimed=[], point=17, plot_list=[42010109, 888]
        )
        cap_proj = mode.Projector(cap_vals)
        self.assertFalse(cap_proj._fresh)
        cap_state = cap_proj.current(cap_vals, cap_bal, cap_src, NOW)
        self.assertEqual(cap_state["origin"], "captured")
        self.assertEqual(cap_state["missions"], {"1002": 4})
        self.assertEqual(cap_state["marks"], [3])
        # Cold render strips fake Skuld 42010109 (since 1017 not cleared), keeps 888, derives 42010101 & 42010104
        cold_render = cap_proj.render_into({})
        self.assertEqual(
            cold_render[24043]["plot_list"], sorted([888, 42010101, 42010104])
        )
        self.assertEqual(cold_render[24051]["point"], 17)

        # Missing legacy: plays normally, mints no node first rewards, refuses point_claim
        miss_own, miss_vals, miss_bal, miss_src = _missing_legacy_env(point=50)
        miss_proj = mode.Projector(miss_vals)
        self.assertFalse(miss_proj._fresh)
        self.assertIsNone(miss_proj._provider)
        miss_state = miss_proj.current(miss_vals, miss_bal, miss_src, NOW)
        self.assertEqual(miss_state["origin"], "missing_legacy")

        # Complete node 1001 story -> zero first rewards minted in missing_legacy
        story_1001 = data.CONTRACT["nodes"]["1001"]["param"]
        miss_projs = {mode.REPLAY_KEY: miss_proj}
        tx_b = mode.make_intent(
            miss_proj,
            "begin",
            {
                "dest": story_1001,
                "activity_id": 321201,
                "story": True,
                "bid": 100,
                "hero_ids": [],
            },
            NOW,
            miss_own,
            miss_vals,
            miss_bal,
            miss_src,
        )
        _, miss_vals = _apply_via_gear_rpc(
            miss_proj, tx_b, miss_own, miss_vals, miss_bal, miss_src, miss_projs
        )
        ident = miss_proj.private_state_dto()["pending"]
        tx_s = mode.make_intent(
            miss_proj,
            "settle",
            {"identity": ident, "report": {"outcome": 1, "elapsed_ms": 1200}},
            NOW + 1,
            miss_own,
            miss_vals,
            miss_bal,
            miss_src,
        )
        items_s, miss_vals = _apply_via_gear_rpc(
            miss_proj, tx_s, miss_own, miss_vals, miss_bal, miss_src, miss_projs
        )
        self.assertEqual(items_s, [])
        self.assertEqual(miss_proj._effects["first_receipts"], [])
        self.assertEqual(miss_proj._effects["rewards"], [])
        self.assertEqual(miss_proj.private_state_dto()["missions"], {"1001": 1})
        with self.assertRaises(ValueError):
            mode.make_intent(
                miss_proj,
                "point_claim",
                {"reward_ids": [32120101]},
                NOW + 2,
                miss_own,
                miss_vals,
                miss_bal,
                miss_src,
            )

        # Strict rejections on corrupt providers & validate_current
        for bad_24051 in (
            "not-a-dict",
            {"activity_id": True, "client_opt": [], "mission_list": [], "reward_list": [], "point": 0},
            {"activity_id": 999, "client_opt": [], "mission_list": [], "reward_list": [], "point": 0},
            {"activity_id": 321201, "client_opt": [1, 1], "mission_list": [], "reward_list": [], "point": 0},
            {"activity_id": 321201, "client_opt": [], "mission_list": [], "reward_list": [], "point": mode.INT32_MAX + 1},
            {"activity_id": 321201, "client_opt": [], "mission_list": [], "reward_list": [], "point": 0, "extra": 1},
        ):
            _, bad_vals, _, _ = _missing_legacy_env()
            bad_vals[24051] = bad_24051
            with self.assertRaises(ValueError):
                mode.Projector(bad_vals)

        for bad_24043 in (
            {"plot_list": [0]},
            {"plot_list": [True]},
            {"plot_list": [42010101, 42010101]},
            {"plot_list": [], "extra": 1},
        ):
            _, bad_vals, _, _ = _fresh_env()
            bad_vals[24043] = bad_24043
            with self.assertRaises(ValueError):
                mode.Projector(bad_vals)

        bad_proj = deepcopy(miss_proj)
        bad_proj._extra_field = 1
        with self.assertRaises(ValueError):
            bad_proj.validate_current()

        bad_proj2 = deepcopy(miss_proj)
        bad_proj2._effects = {"action": "mark"}
        with self.assertRaises(ValueError):
            bad_proj2.validate_current()

    def test_wallet_value_helper_and_overflow_guards(self):
        # Absent 76 -> 0
        own, vals, bal, src = _fresh_env(point=0)
        self.assertEqual(mode._wallet_value(vals, bal, src, 76), 0)

        # Positive 76 -> exact balance
        own, vals, bal, src = _fresh_env(point=33)
        self.assertEqual(mode._wallet_value(vals, bal, src, 76), 33)

        # Conflict in 17009
        bad = deepcopy(vals)
        bad[17009]["material_list"].append({"id": 76, "num": 1})
        with self.assertRaisesRegex(ValueError, "skuld-wallet-source-conflict"):
            mode._wallet_value(bad, bal, src, 76)

        # Bool id / num
        bad = deepcopy(vals)
        bad[15009]["currency_list"] = [{"id": 76, "num": True}]
        with self.assertRaises(ValueError):
            mode._wallet_value(bad, bal, src, 76)

        # Duplicate row in 15009
        bad = deepcopy(vals)
        bad[15009]["currency_list"] = [{"id": 76, "num": 10}, {"id": 76, "num": 23}]
        with self.assertRaisesRegex(ValueError, "skuld-wallet-item-duplicate"):
            mode._wallet_value(bad, bal, src, 76)

        # Expiring row in 15009
        bad = deepcopy(vals)
        bad[15009]["currency_list"] = [{"id": 76, "num": 33, "time_valid": 12345}]
        with self.assertRaisesRegex(ValueError, "skuld-wallet-expiring"):
            mode._wallet_value(bad, bal, src, 76)

        # No seed balance reinjection (15009 has num > 0 without balance)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-balance-missing"):
            mode._wallet_value(vals, {}, {}, 76)

        # Mismatched balance / wrong source / shared dict
        with self.assertRaisesRegex(ValueError, "skuld-wallet-provider-mismatch"):
            mode._wallet_value(vals, {76: 32}, {76: 15009}, 76)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-source"):
            mode._wallet_value(vals, {76: 33}, {76: 17009}, 76)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-source"):
            mode._wallet_value(vals, bal, bal, 76)

        # Currency overflow on INT32_MAX boundary (node 1001 gives item 39 x 3000)
        own, vals, bal, src = _fresh_env(point=0)
        # Step through 1001 first, then test 1002 (gives item 76 x 5) near INT32_MAX
        bal[39] = mode.INT32_MAX - 3000 + 1
        src[39] = 15009
        vals[15009]["currency_list"].append({"id": 39, "num": bal[39]})
        vals = h07_gear_rpc.preview_values_with_balances(vals, bal, src)
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}
        tx1 = mode.make_intent(
            proj,
            "begin",
            {
                "dest": data.CONTRACT["nodes"]["1001"]["param"],
                "activity_id": 321201,
                "story": True,
                "bid": 1,
                "hero_ids": [],
            },
            NOW,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, tx1, own, vals, bal, src, projs)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-overflow"):
            mode.make_intent(
                proj,
                "settle",
                {"identity": proj.private_state_dto()["pending"], "report": {"outcome": 1, "elapsed_ms": 50}},
                NOW + 1,
                own,
                vals,
                bal,
                src,
            )

        # Material overflow on UINT32_MAX boundary (node 1001 gives item 41701 x 10 via 17009)
        m_own, m_vals, m_bal, m_src = _fresh_env(point=0)
        m_bal[41701] = mode.UINT32_MAX - 9
        m_src[41701] = 17009
        m_vals[17009]["material_list"].append({"id": 41701, "num": m_bal[41701]})
        m_vals = h07_gear_rpc.preview_values_with_balances(m_vals, m_bal, m_src)
        m_proj = mode.Projector(m_vals)
        m_projs = {mode.REPLAY_KEY: m_proj}
        m_tx1 = mode.make_intent(
            m_proj,
            "begin",
            {
                "dest": data.CONTRACT["nodes"]["1001"]["param"],
                "activity_id": 321201,
                "story": True,
                "bid": 2,
                "hero_ids": [],
            },
            NOW,
            m_own,
            m_vals,
            m_bal,
            m_src,
        )
        _, m_vals = _apply_via_gear_rpc(m_proj, m_tx1, m_own, m_vals, m_bal, m_src, m_projs)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-overflow"):
            mode.make_intent(
                m_proj,
                "settle",
                {"identity": m_proj.private_state_dto()["pending"], "report": {"outcome": 1, "elapsed_ms": 50}},
                NOW + 1,
                m_own,
                m_vals,
                m_bal,
                m_src,
            )

    def test_full_36_node_progression_archives_and_codec_roundtrips(self):
        own, vals, bal, src = _fresh_env(point=0, other_archives=[100001, 42010109])
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}
        # Note 42010109 in initial 24043 must NOT leak into rendered 24043 since 1017 isn't cleared
        self.assertEqual(proj.render_into(deepcopy(vals))[24043]["plot_list"], [100001, 42010101])

        ts = NOW
        bid = 10
        nodes = data.CONTRACT["nodes"]

        # Topological order over all 36 nodes
        remaining = {int(k): v for k, v in nodes.items()}
        cleared = set()
        accumulated_first_nodes = []

        while remaining:
            ready = sorted(
                nid for nid, cfg in remaining.items() if set(cfg["pre_id"]).issubset(cleared)
            )
            self.assertTrue(ready, f"cycle or unmet dependency in {remaining.keys()}")
            nid = ready[0]
            cfg = remaining.pop(nid)
            node_type = cfg["type"]

            if node_type == 2:
                tx = mode.make_intent(
                    proj, "puzzle", {"node_id": nid}, ts, own, vals, bal, src
                )
                self.assertEqual(proj._effects if proj._state else {}, proj._effects)
                items, vals = _apply_via_gear_rpc(proj, tx, own, vals, bal, src, projs)
                dto = proj.private_response_dto()
                self.assertLessEqual(len(json.dumps(dto)), 65536)
                self.assertEqual(dto["effects"]["action"], "puzzle")
                self.assertEqual(dto["effects"]["first_receipts"], [nid])
                self.assertEqual(dto["effects"]["notifications"], [])
                self.assertEqual(
                    items,
                    [{"id": iid, "num": num} for iid, num in cfg["rewards"]],
                )
                # Codec check on 24055 response
                self.codec.decode(
                    "p24_pb.sc_24055",
                    self.codec.encode("p24_pb.sc_24055", dto["effects"]["response"]),
                )
                # Replay puzzle node a 2nd time -> times=2, no duplicate rewards/receipts!
                ts += 1
                tx_rep = mode.make_intent(
                    proj, "puzzle", {"node_id": nid}, ts, own, vals, bal, src
                )
                rep_items, vals = _apply_via_gear_rpc(
                    proj, tx_rep, own, vals, bal, src, projs
                )
                self.assertEqual(rep_items, [])
                self.assertEqual(proj._effects["first_receipts"], [])
                self.assertEqual(proj.private_state_dto()["missions"][str(nid)], 2)
            else:
                battle_cfg = data.NATIVE_BATTLES[cfg["param"]]
                story = battle_cfg["tag"] == 2
                dest = cfg["param"] if story else nid
                if story:
                    hero_ids = []
                else:
                    hero_ids = [
                        pair[1]
                        for pair in battle_cfg["hero_list"]
                        if pair[0] > 0 and pair[1] > 0
                    ]
                # Test loss outcome=3 first on node 1002 (normal battle) + orphan replacement on 1001
                if nid == 1001:
                    tx_orphan = mode.make_intent(
                        proj,
                        "begin",
                        {
                            "dest": dest,
                            "activity_id": 321201,
                            "story": story,
                            "bid": bid,
                            "hero_ids": hero_ids,
                        },
                        ts,
                        own,
                        vals,
                        bal,
                        src,
                    )
                    _, vals = _apply_via_gear_rpc(
                        proj, tx_orphan, own, vals, bal, src, projs
                    )
                    bid += 1
                    ts += 1

                tx_b = mode.make_intent(
                    proj,
                    "begin",
                    {
                        "dest": dest,
                        "activity_id": 321201,
                        "story": story,
                        "bid": bid,
                        "hero_ids": hero_ids,
                    },
                    ts,
                    own,
                    vals,
                    bal,
                    src,
                )
                items_b, vals = _apply_via_gear_rpc(
                    proj, tx_b, own, vals, bal, src, projs
                )
                self.assertEqual(items_b, [])
                bid += 1
                ts += 1

                if nid == 1002:
                    # Outcome 3 (loss/quit) does not clear node and records recent_report
                    tx_loss = mode.make_intent(
                        proj,
                        "settle",
                        {
                            "identity": proj.private_state_dto()["pending"],
                            "report": {"outcome": 3, "elapsed_ms": 5000},
                        },
                        ts,
                        own,
                        vals,
                        bal,
                        src,
                    )
                    items_l, vals = _apply_via_gear_rpc(
                        proj, tx_loss, own, vals, bal, src, projs
                    )
                    self.assertEqual(items_l, [])
                    self.assertIsNone(proj.private_state_dto()["pending"])
                    self.assertNotIn("1002", proj.private_state_dto()["missions"])
                    ts += 1
                    tx_b2 = mode.make_intent(
                        proj,
                        "begin",
                        {
                            "dest": dest,
                            "activity_id": 321201,
                            "story": story,
                            "bid": bid,
                            "hero_ids": hero_ids,
                        },
                        ts,
                        own,
                        vals,
                        bal,
                        src,
                    )
                    _, vals = _apply_via_gear_rpc(
                        proj, tx_b2, own, vals, bal, src, projs
                    )
                    bid += 1
                    ts += 1

                tx_s = mode.make_intent(
                    proj,
                    "settle",
                    {
                        "identity": proj.private_state_dto()["pending"],
                        "report": {"outcome": 1, "elapsed_ms": 8888},
                    },
                    ts,
                    own,
                    vals,
                    bal,
                    src,
                )
                items_s, vals = _apply_via_gear_rpc(
                    proj, tx_s, own, vals, bal, src, projs
                )
                dto_s = proj.private_response_dto()
                self.assertLessEqual(len(json.dumps(dto_s)), 65536)
                self.assertEqual(dto_s["effects"]["first_receipts"], [nid])
                self.assertEqual(dto_s["effects"]["response"], {})
                if dto_s["effects"]["new_archives"]:
                    self.codec.decode(
                        "p24_pb.sc_24045",
                        self.codec.encode(
                            "p24_pb.sc_24045",
                            {"plot_list": dto_s["effects"]["new_archives"]},
                        ),
                    )
                self.assertEqual(
                    items_s,
                    [{"id": iid, "num": num} for iid, num in cfg["rewards"]],
                )

            cleared.add(nid)
            accumulated_first_nodes = sorted(cleared)
            vals[-69] = _make_context(receipt_nodes=accumulated_first_nodes)
            ts += 1

        # Trial heroes (220, 218, 108501) must NEVER be granted permanently to own
        self.assertEqual(own, {"heroes": [{"id": 1085, "star": 1, "exp": 0}]})
        # Total Skuld point item 76 accumulated across all 36 nodes must equal 100
        self.assertEqual(bal[76], 100)
        self.assertEqual(src[76], 15009)
        self.assertEqual(
            set(engine.archive_ids(proj.private_state_dto())),
            {int(k) for k in data.CONTRACT["archives"]},
        )

        # Check mark + duplicate no-op mark
        tx_m1 = mode.make_intent(proj, "mark", {"key": 10}, ts, own, vals, bal, src)
        items_m1, vals = _apply_via_gear_rpc(proj, tx_m1, own, vals, bal, src, projs)
        self.assertTrue(proj._changed)
        self.assertEqual(items_m1, [])
        self.codec.decode(
            "p24_pb.sc_24053",
            self.codec.encode(
                "p24_pb.sc_24053", proj.private_response_dto()["effects"]["response"]
            ),
        )
        ts += 1

        tx_m2 = mode.make_intent(proj, "mark", {"key": 10}, ts, own, vals, bal, src)
        items_m2, vals = _apply_via_gear_rpc(proj, tx_m2, own, vals, bal, src, projs)
        self.assertFalse(proj._changed)
        self.assertEqual(items_m2, [])
        self.assertEqual(proj._provider_updates, {})

        # Claim all 10 point reward tiers with request order preserved in point_receipts
        ts += 1
        batch1 = [32120110, 32120101, 32120103]
        tx_p1 = mode.make_intent(
            proj, "point_claim", {"reward_ids": batch1}, ts, own, vals, bal, src
        )
        items_p1, vals = _apply_via_gear_rpc(proj, tx_p1, own, vals, bal, src, projs)
        dto_p1 = proj.private_response_dto()
        eff_p1 = dto_p1["effects"]
        self.assertEqual(
            set(eff_p1),
            {
                "action",
                "changed",
                "before_sha256",
                "after_sha256",
                "context_sha256",
                "rewards",
                "items",
                "first_receipts",
                "point_receipts",
                "new_archives",
                "response",
                "notifications",
                "point_after",
            },
        )
        self.assertEqual(eff_p1["point_receipts"], batch1)
        self.assertEqual(dto_p1["state"]["claimed_points"], sorted(batch1))
        self.assertEqual(eff_p1["point_after"], 100)
        # Item 76 must never be deducted
        self.assertEqual(bal[76], 100)
        # Verify notifications 17023 and responses encode via schema.json
        self.assertGreater(len(eff_p1["notifications"]), 0)
        for cmd, schema, body in eff_p1["notifications"]:
            self.assertEqual((cmd, schema), (17023, "p17_pb.sc_17023"))
            self.codec.decode(schema, self.codec.encode(schema, body))
        self.codec.decode(
            "p60_pb.sc_60055",
            self.codec.encode("p60_pb.sc_60055", eff_p1["response"]),
        )
        self.codec.decode(
            "p60_pb.sc_60107",
            self.codec.encode(
                "p60_pb.sc_60107", {"reward_info_list": eff_p1["point_receipts"]}
            ),
        )
        self.codec.decode(
            "p24_pb.sc_24051",
            self.codec.encode("p24_pb.sc_24051", vals[24051]),
        )
        self.codec.decode(
            "p24_pb.sc_24043",
            self.codec.encode("p24_pb.sc_24043", vals[24043]),
        )
        self.codec.decode(
            "p32_pb.sc_32009",
            self.codec.encode("p32_pb.sc_32009", vals[32009]),
        )

        # Check remaining 7 tiers
        ts += 1
        vals[-69] = _make_context(
            receipt_nodes=accumulated_first_nodes, receipt_points=sorted(batch1)
        )
        rest_tiers = [32120102, 32120104, 32120105, 32120106, 32120107, 32120108, 32120109]
        tx_p2 = mode.make_intent(
            proj, "point_claim", {"reward_ids": rest_tiers}, ts, own, vals, bal, src
        )
        _, vals = _apply_via_gear_rpc(proj, tx_p2, own, vals, bal, src, projs)
        self.assertEqual(bal[76], 100)
        self.assertEqual(
            set(vals[32009]["all_sticker_list"]), {3051, 3052, 3053, 3054, 3055}
        )
        self.assertIn(4007, vals[32009]["all_background_list"])
        self.assertEqual(
            [row["id"] for row in vals[32009]["icon_list"]], [2200015]
        )

    def test_point_claim_atomicity_and_dependency_failures(self):
        own, vals, bal, src = _fresh_env(point=40)
        bal[76] = 40
        src[76] = 15009
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}

        # Atomic rejection when one tier exceeds point balance
        with self.assertRaises(ValueError):
            mode.make_intent(
                proj, "point_claim", {"reward_ids": [32120101, 32120105]}, NOW, own, vals, bal, src
            )
        self.assertEqual(proj.current(vals, bal, src, NOW)["claimed_points"], [])

        # Missing 32009 when claiming profile reward fails cleanly
        bad_vals = deepcopy(vals)
        del bad_vals[32009]
        with self.assertRaises(ValueError):
            mode.make_intent(
                proj, "point_claim", {"reward_ids": [32120101]}, NOW, own, bad_vals, bal, src
            )

        # Receipt index blocks duplicate point claim
        vals[-69] = _make_context(receipt_points=[32120101])
        with self.assertRaises(ValueError):
            mode.make_intent(
                proj, "point_claim", {"reward_ids": [32120101]}, NOW, own, vals, bal, src
            )

    def test_point_claim_profile_owner_change_mark_begin_and_render_preserve_latest_profile(self):
        """Proof test:
        point_claim -> h08_profile updates sign & icon -> Skuld mark & begin ->
        both replay_provider_values AND ordered render_into preserve latest profile state,
        and subsequent Skuld point_claim merges on top of updated sign & icon without clobbering.
        """
        own, vals, bal, src = _fresh_env(point=100)
        # Pre-seed an unrelated Rogue/event item in 32009 (icon_frame 2099, bg 4099)
        vals[32009]["icon_frame_list"].append({"id": 2099, "lasted_time": 0, "obtain_time": 1})
        vals[32009]["all_background_list"].append(4099)

        profile_proj = h08_profile.Projector(vals)
        skuld_proj = mode.Projector(vals)
        projectors = {
            h08_profile.PROVIDER_COMMAND: profile_proj,
            mode.REPLAY_KEY: skuld_proj,
        }

        # Step 1: Skuld point_claim grants 32120101 (icon 2200015 + sticker 3051) and 32120110 (bg 4007 + sticker 3055)
        ts = NOW
        tx_claim1 = mode.make_intent(
            skuld_proj,
            "point_claim",
            {"reward_ids": [32120101, 32120110]},
            ts,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(
            skuld_proj, tx_claim1, own, vals, bal, src, projectors
        )
        self.assertIn(32009, skuld_proj._provider_updates)
        self.assertIsInstance(projectors[32009], h07_gear_rpc._GrantedProvider)

        # Step 2: Real profile owner (h08_profile) adopts granted 32009 and updates sign & icon to granted 2200015
        ts += 10
        assert not isinstance(projectors[32009], h08_profile.Projector)
        profile_proj = h08_profile.Projector(vals)
        projectors[h08_profile.PROVIDER_COMMAND] = profile_proj

        tx_sign = h08_profile.make_transaction(32012, {"sign": "skuld sign v2"}, ts)
        profile_proj.apply(tx_sign, own, vals, bal, src)
        h07_gear_rpc.accept_provider_updates(h08_profile, profile_proj, projectors)

        ts += 1
        vals = h07_gear_rpc.replay_provider_values(vals, projectors)
        tx_icon = h08_profile.make_transaction(32032, {"icon_id": 2200015}, ts)
        profile_proj.apply(tx_icon, own, vals, bal, src)
        h07_gear_rpc.accept_provider_updates(h08_profile, profile_proj, projectors)
        vals = h07_gear_rpc.preview_values_with_balances(
            h07_gear_rpc.replay_provider_values(vals, projectors), bal, src
        )
        self.assertEqual(vals[32009]["sign"], "skuld sign v2")
        self.assertEqual(vals[32009]["icon"], 2200015)

        # Step 3: Skuld mark -> _provider_updates == {}, profile_proj stays owner & untouched!
        ts += 1
        tx_mark = mode.make_intent(skuld_proj, "mark", {"key": 7}, ts, own, vals, bal, src)
        _, vals = _apply_via_gear_rpc(
            skuld_proj, tx_mark, own, vals, bal, src, projectors
        )
        self.assertEqual(skuld_proj._provider_updates, {})
        self.assertIs(projectors[32009], profile_proj)

        # Step 4: Skuld begin -> _provider_updates == {}, profile_proj stays owner & untouched!
        ts += 1
        tx_begin = mode.make_intent(
            skuld_proj,
            "begin",
            {
                "dest": data.CONTRACT["nodes"]["1001"]["param"],
                "activity_id": 321201,
                "story": True,
                "bid": 500,
                "hero_ids": [],
            },
            ts,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(
            skuld_proj, tx_begin, own, vals, bal, src, projectors
        )
        self.assertEqual(skuld_proj._provider_updates, {})
        self.assertIs(projectors[32009], profile_proj)

        # Verify BOTH replay_provider_values AND full ordered_projectors render_into preserve profile state
        base_render = deepcopy(vals)
        replayed = h07_gear_rpc.replay_provider_values(base_render, projectors)
        ordered = h07_gear_rpc.ordered_projectors(projectors)
        ordered_vals = deepcopy(base_render)
        for _key, p in ordered:
            ordered_vals = p.render_into(ordered_vals)
        self.assertIs(ordered[-1][1], skuld_proj)

        for checked in (replayed, ordered_vals):
            self.assertEqual(checked[32009]["sign"], "skuld sign v2")
            self.assertEqual(checked[32009]["icon"], 2200015)
            self.assertEqual(
                [r["id"] for r in checked[32009]["icon_list"]], [2200015]
            )
            self.assertEqual(set(checked[32009]["all_sticker_list"]), {3055})
            self.assertEqual(
                set(checked[32009]["all_background_list"]), {4001, 4099, 4007}
            )
            self.assertEqual(checked[24051]["client_opt"], [7])
            self.assertIn(42010101, checked[24043]["plot_list"])

        # Step 5: Another Skuld point_claim (32120102 -> sticker 3051) preserves sign/icon & prior lists
        ts += 1
        vals[-69] = _make_context(receipt_points=[32120101, 32120110])
        tx_claim2 = mode.make_intent(
            skuld_proj, "point_claim", {"reward_ids": [32120102]}, ts, own, vals, bal, src
        )
        _, vals = _apply_via_gear_rpc(
            skuld_proj, tx_claim2, own, vals, bal, src, projectors
        )
        self.assertIn(32009, skuld_proj._provider_updates)
        self.assertEqual(vals[32009]["sign"], "skuld sign v2")
        self.assertEqual(vals[32009]["icon"], 2200015)
        self.assertEqual(set(vals[32009]["all_sticker_list"]), {3051, 3055})

        # Verify Skuld render_into/replay_into leaves an arbitrary external 32009 dict completely untouched
        external_values = deepcopy(vals)
        external_values[32009]["sign"] = "changed later by other owner"
        before_ext = deepcopy(external_values[32009])
        rendered_ext = skuld_proj.render_into(deepcopy(external_values))
        replayed_ext = skuld_proj.replay_into(deepcopy(external_values))
        self.assertEqual(rendered_ext[32009], before_ext)
        self.assertEqual(replayed_ext[32009], before_ext)

    def test_cold_replay_frozen_context_tamper_and_render_point_rules(self):
        own, vals, bal, src = _fresh_env(point=0)
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}

        # Execute 1001 (story) -> 1002 (normal battle) -> 1003 (puzzle)
        story_1001 = data.CONTRACT["nodes"]["1001"]["param"]
        tx1 = mode.make_intent(
            proj,
            "begin",
            {
                "dest": story_1001,
                "activity_id": 321201,
                "story": True,
                "bid": 1,
                "hero_ids": [],
            },
            NOW,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, tx1, own, vals, bal, src, projs)

        tx2 = mode.make_intent(
            proj,
            "settle",
            {
                "identity": proj.private_state_dto()["pending"],
                "report": {"outcome": 1, "elapsed_ms": 1000},
            },
            NOW + 1,
            own,
            vals,
            bal,
            src,
        )
        items2, vals = _apply_via_gear_rpc(proj, tx2, own, vals, bal, src, projs)
        self.assertTrue(len(items2) > 0)

        vals[-69] = _make_context(receipt_nodes=[1001])
        heroes_1002 = [
            pair[1]
            for pair in data.NATIVE_BATTLES[data.CONTRACT["nodes"]["1002"]["param"]]["hero_list"]
            if pair[0] > 0 and pair[1] > 0
        ]
        tx3 = mode.make_intent(
            proj,
            "begin",
            {
                "dest": 1002,
                "activity_id": 321201,
                "story": False,
                "bid": 2,
                "hero_ids": heroes_1002,
            },
            NOW + 2,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, tx3, own, vals, bal, src, projs)

        tx4 = mode.make_intent(
            proj,
            "settle",
            {
                "identity": proj.private_state_dto()["pending"],
                "report": {"outcome": 1, "elapsed_ms": 2000},
            },
            NOW + 3,
            own,
            vals,
            bal,
            src,
        )
        items4, vals = _apply_via_gear_rpc(proj, tx4, own, vals, bal, src, projs)
        self.assertTrue(any(row["id"] == 76 and row["num"] == 5 for row in items4))

        vals[-69] = _make_context(receipt_nodes=[1001, 1002])
        tx5 = mode.make_intent(
            proj, "puzzle", {"node_id": 1003}, NOW + 4, own, vals, bal, src
        )
        items5, vals = _apply_via_gear_rpc(proj, tx5, own, vals, bal, src, projs)
        self.assertTrue(any(row["id"] == 76 and row["num"] == 2 for row in items5))
        expected_state = proj.private_state_dto()
        expected_balances = deepcopy(bal)

        # Cold replay from fresh seed EVEN WHEN live values[-69] already contains future receipts!
        cold_own, cold_vals, cold_bal, cold_src = _fresh_env(point=0)
        cold_vals[-69] = _make_context(
            receipt_nodes=sorted(engine.KNOWN_NODE_IDS),
            receipt_points=sorted(engine.KNOWN_POINT_REWARD_IDS),
        )
        cold_proj = mode.Projector(cold_vals)
        cold_projs = {mode.REPLAY_KEY: cold_proj}
        for tx in (tx1, tx2, tx3, tx4, tx5):
            _, cold_vals = _apply_via_gear_rpc(
                cold_proj, tx, cold_own, cold_vals, cold_bal, cold_src, cold_projs
            )
            cold_vals[-69] = _make_context(
                receipt_nodes=sorted(engine.KNOWN_NODE_IDS),
                receipt_points=sorted(engine.KNOWN_POINT_REWARD_IDS),
            )
        self.assertEqual(cold_proj.private_state_dto(), expected_state)
        self.assertEqual(cold_bal, expected_balances)
        self.assertEqual(cold_bal[76], 7)

        # Tamper & security rejections leave projector/balances/sources unchanged
        valid_next = mode.make_intent(proj, "mark", {"key": 2}, NOW + 5, own, vals, bal, src)
        snap_vars = deepcopy(vars(proj))
        snap_bal = deepcopy(bal)
        snap_src = deepcopy(src)

        tampered_cases = []
        t1 = deepcopy(valid_next)
        t1["request"]["before_sha256"] = "0" * 64
        tampered_cases.append(t1)

        t2 = deepcopy(valid_next)
        t2["request"]["after_sha256"] = "f" * 64
        tampered_cases.append(t2)

        t3 = deepcopy(valid_next)
        t3["request"]["effect_sha256"] = "a" * 64
        tampered_cases.append(t3)

        t4 = deepcopy(valid_next)
        t4["timestamp"] = NOW + 6
        tampered_cases.append(t4)

        t5 = deepcopy(valid_next)
        t5["request"]["context"]["receipt_nodes"] = [1001]
        tampered_cases.append(t5)

        t6 = deepcopy(valid_next)
        t6["request"]["context"]["save_id"] = ALT_SAVE_ID
        tampered_cases.append(t6)

        t7 = deepcopy(valid_next)
        t7["target_id"] = 321001
        tampered_cases.append(t7)

        t8 = deepcopy(valid_next)
        t8["items"] = [{"id": 76, "num": 1}]
        tampered_cases.append(t8)

        # Stale earlier transaction
        tampered_cases.append(tx5)

        for bad_tx in tampered_cases:
            with self.assertRaises(ValueError):
                proj.preview(bad_tx, own, vals, bal, src)
            with self.assertRaises(ValueError):
                proj.apply(bad_tx, own, vals, bal, src)
            self.assertEqual(vars(proj), snap_vars)
            self.assertEqual(bal, snap_bal)
            self.assertEqual(src, snap_src)

        # Wire context forbidden inside body
        with self.assertRaises(ValueError):
            mode.make_intent(
                proj, "mark", {"key": 2, "context": _make_context()}, NOW + 5, own, vals, bal, src
            )

        # save_id mismatch on current()
        alt_vals = deepcopy(vals)
        alt_vals[-69] = _make_context(save_id=ALT_SAVE_ID)
        with self.assertRaisesRegex(ValueError, "skuld-save-mismatch"):
            proj.current(alt_vals, bal, src, NOW + 5)

        # Render rules: {} uses cached point (7); 15009 overrides with actual 76; conflict fails
        cached_render = proj.render_into({})
        self.assertEqual(cached_render[24051]["point"], 7)
        live_render = proj.render_into(
            {
                15009: {
                    "currency_list": [{"id": 76, "num": 19}],
                    "last_fatigue_recover_time": 0,
                }
            }
        )
        self.assertEqual(live_render[24051]["point"], 19)
        zero_render = proj.render_into(
            {15009: {"currency_list": [], "last_fatigue_recover_time": 0}}
        )
        self.assertEqual(zero_render[24051]["point"], 0)
        with self.assertRaisesRegex(ValueError, "skuld-wallet-source-conflict"):
            proj.render_into(
                {
                    15009: {"currency_list": [], "last_fatigue_recover_time": 0},
                    17009: {"material_list": [{"id": 76, "num": 1}]},
                }
            )


if __name__ == "__main__":
    unittest.main()
