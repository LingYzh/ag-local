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
    h09_osiris as engine,
    h09_osiris_data as data,
    h09_osiris_projector as mode,
    h09_osiris_receipts as receipts,
    h09_osiris_seed as seed,
)
from v5_server.network.codec import Codec

PROJECTOR_PATH = Path("v5_server/business/h09_osiris_projector.py")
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


def _make_context(save_id=SAVE_ID, receipt_points=(), limited_active=False):
    return {
        "version": 1,
        "save_id": save_id,
        "receipt_points": list(receipt_points),
        "limited_active": limited_active,
    }


def _normal_stages_ordered():
    normal = {
        sid: row
        for sid, row in data.NATIVE_STAGES.items()
        if row["chapter_id"] != 7
    }
    ordered = []
    remaining = set(normal)
    cleared = set()
    while remaining:
        progressed = False
        for sid in sorted(remaining):
            pre = normal[sid]["pre_stage"]
            if pre == 0 or pre in cleared:
                ordered.append(sid)
                cleared.add(sid)
                remaining.remove(sid)
                progressed = True
        if not progressed:
            raise AssertionError("cycle or disconnected pre_stage")
    return ordered


def _sandbox_stages_with_mechanics():
    return sorted(engine._MECHANIC_TASKS_BY_STAGE)


def _captain_trial_hero():
    return next(
        hid
        for hid, row in sorted(data.NATIVE_HEROES.items())
        if row["charactor_type"] == 1 and row["initial_unlock"] == 1
    )


def _support_trial_hero():
    return next(
        hid
        for hid, row in sorted(data.NATIVE_HEROES.items())
        if row["charactor_type"] == 2 and row["initial_unlock"] == 1
    )


def _fresh_env(*, limited_active=False, ash_point=500, include_seed=True):
    own = {
        "hero_info_list": [
            {"hero_base_info": {"id": 1084}, "unlock": 1},
            {"hero_base_info": {"id": 1085}, "unlock": 0},
        ]
    }
    values = {
        0: {"fresh_policy_version": 10},
        -70: _make_context(limited_active=limited_active),
        32009: _base_profile(),
        15009: {"currency_list": [], "last_fatigue_recover_time": 0},
        17009: {"material_list": []},
        17007: {"item_list": []},
        60201: {"activity_id": 323601, "point": ash_point, "reward_list": []},
    }
    if include_seed:
        values[seed.SEED_KEY] = seed.metadata(
            [{"command": 60201, "values": {"activity_id": 323801, "point": 0, "reward_list": []}}]
        )
    return own, values, {}, {}


def _captured_env(
    *,
    pass_stages=(),
    pass_chapters=(),
    reward_list=(),
    include_68171=True,
    include_seed=True,
    limited_active=False,
):
    own, values, bal, src = _fresh_env(limited_active=limited_active, include_seed=False)
    del values[0]
    if include_68171:
        values[68171] = {
            "pass_stages": [
                {"stage_id": sid, "pass_time": 1200, "point": point}
                for sid, point in pass_stages
            ],
            "pass_chapters": list(pass_chapters),
        }
    if include_seed:
        normal_count = sum(
            1
            for sid, _ in pass_stages
            if data.NATIVE_STAGES[sid]["chapter_id"] != 7
        )
        values[seed.SEED_KEY] = seed.metadata(
            [
                {
                    "command": 60201,
                    "values": {
                        "activity_id": 323801,
                        "point": normal_count,
                        "reward_list": list(reward_list),
                    },
                }
            ]
        )
    return own, values, bal, src


def _apply_via_gear_rpc(projector, tx, own, values, balances, sources, projectors):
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
    rendered = h07_gear_rpc.replay_provider_values(values, projectors)
    next_values = deepcopy(values)
    for cmd in (68171, 32009):
        if cmd in rendered:
            next_values[cmd] = deepcopy(rendered[cmd])
    values_with_bal = h07_gear_rpc.preview_values_with_balances(
        next_values, balances, sources
    )
    return items, values_with_bal


class H09OsirisProjectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), h06_session.SCHEMA_SHA256)

    def _assert_notifications_encode(self, notifications):
        for note in notifications:
            self.assertIs(type(note), tuple)
            self.assertEqual(len(note), 3)
            cmd, schema, payload = note
            self.assertNotEqual(cmd, 68171)
            if cmd == 60201:
                self.assertEqual(payload["activity_id"], 323801)
            encoded = self.codec.encode(schema, payload)
            self.assertGreater(len(encoded), 0)

    def test_module_metadata_constants_attrs_and_purity(self):
        self.assertEqual(mode.PROVIDER_COMMAND, 68171)
        self.assertEqual(mode.REPLAY_KEY, (68171, "osiris-v1"))
        self.assertEqual(mode.TRANSACTION_KINDS, frozenset({"osiris_v1"}))
        self.assertEqual(mode.ACTIVITY_ID, 323801)
        self.assertEqual(mode.RPC_SPECS, {})
        self.assertTrue(mode.NO_TASK_EFFECT)
        self.assertTrue(mode.RENDER_LAST)
        self.assertEqual(
            mode.DEPENDENCY_PROVIDER_COMMANDS, (32009, 15009, 17009, 17007)
        )
        self.assertEqual(mode.EXTRA_PROVIDER_COMMANDS, (32009,))
        self.assertNotIn(60201, mode.EXTRA_PROVIDER_COMMANDS)
        self.assertEqual(mode.ACTIONS, ("begin", "settle", "point_claim"))
        self.assertEqual(mode.allowed_targets(), {"osiris_v1": {323801}})
        self.assertEqual(mode.allowed_targets({68171: {}}), {"osiris_v1": {323801}})
        self.assertEqual(mode.DATA_SHA256, data.DATA_SHA256)
        self.assertEqual(mode.ENGINE_RULES_SHA256, engine.RULES_SHA256)
        self.assertEqual(mode.GRANT_RULES_SHA256, grant_rules.RULES_SHA256)
        self.assertEqual(mode.SEED_RULES_SHA256, seed.RULES_SHA256)
        self.assertEqual(mode.RULES_SHA256, _canonical_sha256(mode.RULES_DOCUMENT))

        own, vals, bal, src = _fresh_env(include_seed=False)
        proj = mode.Projector(vals)
        self.assertEqual(
            set(vars(proj)),
            {
                "_provider",
                "_points_provider",
                "_fresh",
                "_state",
                "_provider_updates",
                "_effects",
                "_changed",
            },
        )
        self.assertIsNone(proj.private_state_dto())
        self.assertFalse(proj.changed())
        self.assertEqual(proj.last_effects(), {})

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
        self.assertNotIn("values[60201]", source)
        self.assertNotIn("values.get(60201)", source)
        self.assertNotIn("upstream-2026", source)

    def test_seed_isolation_and_origin_modes(self):
        # Fresh with no 68171 and no -71, even when unrelated Ash values[60201] is present
        own, vals, bal, src = _fresh_env(ash_point=999, include_seed=False)
        proj = mode.Projector(vals)
        self.assertTrue(proj._fresh)
        self.assertIsNone(proj._provider)
        self.assertIsNone(proj._points_provider)
        st = proj.current(vals, bal, src, NOW)
        self.assertEqual(st["origin"], "fresh")
        self.assertEqual(st["stages"], {})
        rendered = proj.render_into(vals)
        self.assertEqual(rendered[68171], {"pass_stages": [], "pass_chapters": []})
        self.assertEqual(rendered[60201], vals[60201])
        self.assertEqual(rendered[32009], vals[32009])

        # Fresh rejects non-empty 68171 or non-empty -71
        bad_vals = deepcopy(vals)
        bad_vals[68171] = {
            "pass_stages": [{"stage_id": _normal_stages_ordered()[0], "pass_time": 100, "point": 0}],
            "pass_chapters": [],
        }
        with self.assertRaises(ValueError):
            mode.Projector(bad_vals)
        bad_seed_vals = deepcopy(vals)
        bad_seed_vals[seed.SEED_KEY] = seed.metadata(
            [{"command": 60201, "values": {"activity_id": 323801, "point": 1, "reward_list": []}}]
        )
        with self.assertRaises(ValueError):
            mode.Projector(bad_seed_vals)

        # Wrong activity inside -71 strictly fails constructor
        wrong_act = deepcopy(vals)
        del wrong_act[0]
        wrong_act[seed.SEED_KEY] = {"version": 1, "point_provider": {"activity_id": 323601, "point": 1, "reward_list": []}}
        with self.assertRaises(ValueError):
            mode.Projector(wrong_act)

        # Non-fresh missing -71 MUST treat points=None -> missing_legacy (never reads generic values[60201])
        s0 = _normal_stages_ordered()[0]
        m_own, m_vals, m_bal, m_src = _captured_env(
            pass_stages=[(s0, 0)], include_68171=True, include_seed=False
        )
        m_vals[60201] = {"activity_id": 323801, "point": 1, "reward_list": []}
        m_proj = mode.Projector(m_vals)
        self.assertIsNone(m_proj._points_provider)
        m_state = m_proj.current(m_vals, m_bal, m_src, NOW)
        self.assertEqual(m_state["origin"], "missing_legacy")
        self.assertEqual(set(m_state["stages"]), {str(s0)})
        with self.assertRaisesRegex(ValueError, "missing_legacy|legacy"):
            mode.make_intent(
                m_proj, "point_claim", {"ids": [32380101]}, NOW, m_own, m_vals, m_bal, m_src
            )

        # Non-fresh missing 68171 even with valid -71 -> missing_legacy
        m2_own, m2_vals, m2_bal, m2_src = _captured_env(
            pass_stages=[], include_68171=False, include_seed=True
        )
        m2_proj = mode.Projector(m2_vals)
        self.assertIsNone(m2_proj._provider)
        self.assertEqual(m2_proj.current(m2_vals, m2_bal, m2_src, NOW)["origin"], "missing_legacy")

        # Captured with both 68171 and -71 valid -> captured
        cap_own, cap_vals, cap_bal, cap_src = _captured_env(
            pass_stages=[(s0, 0)], reward_list=[32380101], include_68171=True, include_seed=True
        )
        cap_proj = mode.Projector(cap_vals)
        cap_state = cap_proj.current(cap_vals, cap_bal, cap_src, NOW)
        self.assertEqual(cap_state["origin"], "captured")
        self.assertEqual(cap_state["claimed_points"], [32380101])
        # Cold render derives chapters cleanly and never injects 60201 or 32009
        cold_render = cap_proj.render_into({})
        self.assertEqual(set(cold_render), {68171})

    def test_owned_heroes_and_trial_begin_effects(self):
        s0 = _normal_stages_ordered()[0]
        cap_trial = _captain_trial_hero()
        sup_trial = _support_trial_hero()
        # Trial-only works with empty own {}
        _, vals, bal, src = _fresh_env(include_seed=True)
        proj = mode.Projector(vals)
        trial_req = {
            "real_stage_id": s0,
            "activity_id": 323801,
            "bid": 10,
            "hero_refs": [
                {"hero_id": cap_trial, "hero_type": 2},
                {"hero_id": sup_trial, "hero_type": 2},
            ],
        }
        tx_trial = mode.make_intent(proj, "begin", trial_req, NOW, {}, vals, bal, src)
        empty_own = {}
        items = proj.apply(tx_trial, empty_own, vals, bal, src)
        self.assertEqual(items, [])
        self.assertEqual(empty_own, {})
        dto = proj.private_response_dto()
        eff = dto["effects"]
        self.assertEqual(
            set(eff),
            {
                "action",
                "changed",
                "before_sha256",
                "after_sha256",
                "context_sha256",
                "rewards",
                "items",
                "point_receipts",
                "mechanic_tasks_added",
                "response",
                "notifications",
            },
        )
        self.assertEqual(eff["action"], "begin")
        self.assertIsNone(eff["response"])
        self.assertEqual(eff["notifications"], [])
        self.assertEqual(proj._provider_updates, {})

        # Type-1 (owned base hero) rejected on empty own {}, rejected on unlock=0, allowed on unlock=1
        own_base_cap = next(
            row["hero_id"]
            for row in data.NATIVE_HEROES.values()
            if row["charactor_type"] == 1 and row["initial_unlock"] == 1
        )
        locked_base_sup = next(
            row["hero_id"]
            for row in data.NATIVE_HEROES.values()
            if row["charactor_type"] == 2 and row["initial_unlock"] == 1 and row["hero_id"] != own_base_cap
        )
        req_owned = {
            "real_stage_id": s0,
            "activity_id": 323801,
            "bid": 11,
            "hero_refs": [
                {"hero_id": own_base_cap, "hero_type": 1},
                {"hero_id": sup_trial, "hero_type": 2},
            ],
        }
        proj2 = mode.Projector(vals)
        with self.assertRaises(ValueError):
            mode.make_intent(proj2, "begin", req_owned, NOW, {}, vals, bal, src)
        own_locked = {"hero_info_list": [{"hero_base_info": {"id": own_base_cap}, "unlock": 0}]}
        with self.assertRaises(ValueError):
            mode.make_intent(proj2, "begin", req_owned, NOW, own_locked, vals, bal, src)
        own_unlocked = {
            "hero_info_list": [
                {"hero_base_info": {"id": own_base_cap}, "unlock": 1},
                {"hero_base_info": {"id": locked_base_sup}, "unlock": 0},
            ]
        }
        tx_owned = mode.make_intent(proj2, "begin", req_owned, NOW, own_unlocked, vals, bal, src)
        proj2.apply(tx_owned, own_unlocked, vals, bal, src)
        self.assertEqual(len(own_unlocked["hero_info_list"]), 2)

        # Malformed own rows rejected even when trial refs are valid
        for bad_own in (
            {"hero_info_list": [{"hero_base_info": {"id": 1084}, "unlock": True}]},
            {"hero_info_list": [{"hero_base_info": {"id": 1084}, "unlock": 2}]},
            {
                "hero_info_list": [
                    {"hero_base_info": {"id": 1084}, "unlock": 1},
                    {"hero_base_info": {"id": 1084}, "unlock": 0},
                ]
            },
            {"hero_info_list": "bad"},
        ):
            with self.assertRaises(ValueError):
                mode.make_intent(proj2, "begin", trial_req, NOW + 1, bad_own, vals, bal, src)

    def test_full_progression_sandbox_mechanics_loss_and_provider_sync(self):
        own, vals, bal, src = _fresh_env(limited_active=True, include_seed=True)
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}
        cap_trial = _captain_trial_hero()
        normal_stages = _normal_stages_ordered()
        self.assertEqual(len(normal_stages), 18)

        ts = NOW
        bid = 100
        seen_68175 = False
        for sid in normal_stages:
            tx_b = mode.make_intent(
                proj,
                "begin",
                {
                    "real_stage_id": sid,
                    "activity_id": 323801,
                    "bid": bid,
                    "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            _, vals = _apply_via_gear_rpc(proj, tx_b, own, vals, bal, src, projs)
            bid += 1
            ts += 1
            ident = proj.private_state_dto()["pending"]
            tx_s = mode.make_intent(
                proj,
                "settle",
                {
                    "identity": ident,
                    "report": {
                        "outcome": 1,
                        "elapsed_ms": 1500,
                        "stat_ids": [93],
                        "stat_values": [5],
                    },
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            items, vals = _apply_via_gear_rpc(proj, tx_s, own, vals, bal, src, projs)
            self.assertEqual(items, [])
            self.assertEqual(proj._provider_updates, {})
            notes = proj.last_effects()["notifications"]
            self._assert_notifications_encode(notes)
            if any(cmd == 68175 for cmd, _schema, _body in notes):
                seen_68175 = True
            self.assertTrue(any(cmd == 68173 for cmd, _schema, _body in notes))
            self.assertTrue(any(cmd == 68177 for cmd, _schema, _body in notes))
            self.assertTrue(any(cmd == 60201 for cmd, _schema, _body in notes))
            ts += 1

        self.assertTrue(seen_68175)
        self.assertEqual(proj._points_provider["point"], 18)
        self.assertEqual(proj._provider, engine.render(proj.private_state_dto()))
        self.assertEqual(proj._points_provider, engine.point_payload(proj.private_state_dto()))
        self.assertEqual(vals[60201]["activity_id"], 323601)
        self.assertEqual(vals[60201]["point"], 500)

        # Play sandbox pre_stage -> mechanic stage with loss first, then win
        sb_chain = []
        sb_all = {
            sid: row
            for sid, row in data.NATIVE_STAGES.items()
            if row["chapter_id"] == 7
        }
        cur_target = _sandbox_stages_with_mechanics()[0]
        while cur_target:
            sb_chain.append(cur_target)
            pre = sb_all[cur_target]["pre_stage"]
            if pre == 0 or pre not in sb_all:
                break
            cur_target = pre
        sb_chain.reverse()

        for idx, sid in enumerate(sb_chain):
            is_last = idx == len(sb_chain) - 1
            if is_last:
                # Loss produces no stage progress or notifications
                tx_bl = mode.make_intent(
                    proj,
                    "begin",
                    {
                        "real_stage_id": sid,
                        "activity_id": 323801,
                        "bid": bid,
                        "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
                    },
                    ts,
                    own,
                    vals,
                    bal,
                    src,
                )
                _, vals = _apply_via_gear_rpc(proj, tx_bl, own, vals, bal, src, projs)
                bid += 1
                ts += 1
                tx_sl = mode.make_intent(
                    proj,
                    "settle",
                    {
                        "identity": proj.private_state_dto()["pending"],
                        "report": {
                            "outcome": 3,
                            "elapsed_ms": 500,
                            "stat_ids": [],
                            "stat_values": [],
                        },
                    },
                    ts,
                    own,
                    vals,
                    bal,
                    src,
                )
                _, vals = _apply_via_gear_rpc(proj, tx_sl, own, vals, bal, src, projs)
                self.assertEqual(proj.last_effects()["notifications"], [])
                self.assertEqual(proj.last_effects()["mechanic_tasks_added"], [])
                ts += 1

            if sid in engine._MECHANIC_TASKS_BY_STAGE:
                rule = engine._MECHANIC_TASKS_BY_STAGE[sid][0]
                stat_id, threshold, expected_task = (
                    rule["record_id"],
                    rule["threshold"],
                    rule["task_id"],
                )
            else:
                stat_id, threshold, expected_task = 93, 1, None
            tx_b = mode.make_intent(
                proj,
                "begin",
                {
                    "real_stage_id": sid,
                    "activity_id": 323801,
                    "bid": bid,
                    "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            _, vals = _apply_via_gear_rpc(proj, tx_b, own, vals, bal, src, projs)
            bid += 1
            ts += 1
            tx_s = mode.make_intent(
                proj,
                "settle",
                {
                    "identity": proj.private_state_dto()["pending"],
                    "report": {
                        "outcome": 1,
                        "elapsed_ms": 5000,
                        "stat_ids": [stat_id],
                        "stat_values": [threshold],
                    },
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            _, vals = _apply_via_gear_rpc(proj, tx_s, own, vals, bal, src, projs)
            if expected_task is not None:
                self.assertEqual(proj.last_effects()["mechanic_tasks_added"], [expected_task])
            self._assert_notifications_encode(proj.last_effects()["notifications"])
            ts += 1

    def test_point_claim_grants_wallet_limits_and_profile_owner_preservation(self):
        normal_stages = _normal_stages_ordered()
        own, vals, bal, src = _captured_env(
            pass_stages=[(sid, 0) for sid in normal_stages],
            include_68171=True,
            include_seed=True,
        )
        vals[32009]["icon_frame_list"].append(
            {"id": 2099, "lasted_time": 0, "obtain_time": 1}
        )
        profile_proj = h08_profile.Projector(vals)
        osiris_proj = mode.Projector(vals)
        projectors = {
            h08_profile.PROVIDER_COMMAND: profile_proj,
            mode.REPLAY_KEY: osiris_proj,
        }

        # Step 1: Claim tier 1 -> missing initial wallet treated as 0; updates 15009 & 17009; no 32009 update
        ts = NOW
        tx_c1 = mode.make_intent(
            osiris_proj, "point_claim", {"ids": [32380101]}, ts, own, vals, bal, src
        )
        items1, vals = _apply_via_gear_rpc(
            osiris_proj, tx_c1, own, vals, bal, src, projectors
        )
        self.assertEqual(items1, [{"id": 1, "num": 20}, {"id": 2, "num": 10000}, {"id": 40103, "num": 5}])
        self.assertEqual(bal, {1: 20, 2: 10000, 40103: 5})
        self.assertEqual(src, {1: 15009, 2: 15009, 40103: 17009})
        self.assertEqual(osiris_proj._provider_updates, {})
        self.assertEqual(osiris_proj.last_effects()["point_receipts"], [32380101])
        self._assert_notifications_encode(osiris_proj.last_effects()["notifications"])

        # Step 2: Profile owner updates sign cleanly; then Osiris claims tier 18 (7020 type 22)
        ts += 1
        tx_sign = h08_profile.make_transaction(32012, {"sign": "osiris owner sign"}, ts)
        profile_proj.apply(tx_sign, own, vals, bal, src)
        h07_gear_rpc.accept_provider_updates(h08_profile, profile_proj, projectors)
        vals = h07_gear_rpc.preview_values_with_balances(
            h07_gear_rpc.replay_provider_values(vals, projectors), bal, src
        )
        self.assertEqual(vals[32009]["sign"], "osiris owner sign")

        ts += 1
        vals[-70] = _make_context(receipt_points=[32380101])
        before_proj_c18 = deepcopy(osiris_proj)
        pre_vals_c18 = deepcopy(vals)
        pre_bal_c18 = deepcopy(bal)
        pre_src_c18 = deepcopy(src)
        tx_c18 = mode.make_intent(
            osiris_proj, "point_claim", {"ids": [32380118]}, ts, own, vals, bal, src
        )
        items18, vals = _apply_via_gear_rpc(
            osiris_proj, tx_c18, own, vals, bal, src, projectors
        )
        self.assertEqual(items18, [{"id": 1, "num": 20}, {"id": 7020, "num": 1}, {"id": 40103, "num": 5}])
        self.assertEqual(bal[1], 40)
        self.assertEqual(bal[40103], 10)
        self.assertIn(32009, osiris_proj._provider_updates)
        self.assertIsInstance(projectors[32009], h07_gear_rpc._GrantedProvider)
        self.assertEqual(vals[32009]["sign"], "osiris owner sign")
        self.assertEqual(
            vals[32009]["tag_info_list"],
            [{"id": 7020, "lasted_time": 0, "obtain_time": ts}],
        )
        notes18 = osiris_proj.last_effects()["notifications"]
        self.assertEqual([cmd for cmd, _, _ in notes18], [60107, 17023])
        self._assert_notifications_encode(notes18)

        # Receipts verifier bridge accepts real tier 18 point_claim transition
        proof = {
            "transaction": tx_c18,
            "before_projector": before_proj_c18,
            "after_projector": osiris_proj,
            "values": {
                **pre_vals_c18,
                "osiris_before_own": own,
                "osiris_before_balances": pre_bal_c18,
                "osiris_before_sources": pre_src_c18,
                "osiris_after_own": own,
                "osiris_after_balances": bal,
                "osiris_after_sources": src,
            },
        }
        expected_receipt = receipts.validate_transition(tx_c18, proof, items18)
        self.assertEqual(expected_receipt._effects["point_receipts"], [32380118])

        # Step 3: Profile owner takes 32009 back and updates sign v2; later Osiris begin preserves it
        ts += 1
        profile_proj = h08_profile.Projector(vals)
        projectors[h08_profile.PROVIDER_COMMAND] = profile_proj
        tx_sign2 = h08_profile.make_transaction(32012, {"sign": "osiris owner v2"}, ts)
        profile_proj.apply(tx_sign2, own, vals, bal, src)
        h07_gear_rpc.accept_provider_updates(h08_profile, profile_proj, projectors)
        vals = h07_gear_rpc.preview_values_with_balances(
            h07_gear_rpc.replay_provider_values(vals, projectors), bal, src
        )

        ts += 1
        cap_trial = _captain_trial_hero()
        tx_begin = mode.make_intent(
            osiris_proj,
            "begin",
            {
                "real_stage_id": normal_stages[0],
                "activity_id": 323801,
                "bid": 5,
                "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
            },
            ts,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(
            osiris_proj, tx_begin, own, vals, bal, src, projectors
        )
        self.assertEqual(osiris_proj._provider_updates, {})
        self.assertIs(projectors[32009], profile_proj)
        ordered_vals = deepcopy(vals)
        ordered_vals[32009]["sign"] = "external later change"
        rendered_after = osiris_proj.render_into(deepcopy(ordered_vals))
        replayed_after = osiris_proj.replay_into(deepcopy(ordered_vals))
        self.assertEqual(rendered_after[32009]["sign"], "external later change")
        self.assertEqual(replayed_after[32009]["sign"], "external later change")
        self.assertEqual(rendered_after[60201], ordered_vals[60201])
        self.assertEqual(replayed_after[60201], ordered_vals[60201])

        # Wallet limit tests: 15009 currency INT32_MAX vs 17009 material UINT32_MAX
        w_own, w_vals, w_bal, w_src = _captured_env(
            pass_stages=[(sid, 0) for sid in normal_stages],
            include_68171=True,
            include_seed=True,
        )
        w_proj = mode.Projector(w_vals)
        w_bal_overflow = {1: mode.INT32_MAX - 10, 40103: 0}
        w_src_ok = {1: 15009, 40103: 17009}
        with self.assertRaisesRegex(ValueError, "currency-balance-overflow"):
            mode.make_intent(
                w_proj, "point_claim", {"ids": [32380101]}, NOW, w_own, w_vals, w_bal_overflow, w_src_ok
            )

        # Material > INT32_MAX succeeds on 17009 up to UINT32_MAX
        w_bal_high_mat = {40103: mode.INT32_MAX - 2}
        w_src_mat = {40103: 17009}
        tx_hi = mode.make_intent(
            w_proj, "point_claim", {"ids": [32380101]}, NOW, w_own, w_vals, w_bal_high_mat, w_src_mat
        )
        w_proj.apply(tx_hi, w_own, w_vals, w_bal_high_mat, w_src_mat)
        self.assertEqual(w_bal_high_mat[40103], mode.INT32_MAX + 3)

        # Material > UINT32_MAX fails cleanly
        w_proj2 = mode.Projector(w_vals)
        with self.assertRaisesRegex(ValueError, "material-balance-overflow"):
            mode.make_intent(
                w_proj2,
                "point_claim",
                {"ids": [32380101]},
                NOW,
                w_own,
                w_vals,
                {40103: mode.UINT32_MAX - 2},
                {40103: 17009},
            )

        # Wallet source conflict & missing source rejected atomically
        for bad_bal, bad_src in (
            ({1: 10}, {1: 17009}),
            ({1: 10}, {}),
        ):
            with self.assertRaisesRegex(ValueError, "wallet-source"):
                mode.make_intent(
                    w_proj2, "point_claim", {"ids": [32380101]}, NOW, w_own, w_vals, bad_bal, bad_src
                )

    def test_cold_replay_frozen_context_tamper_and_64kb_bounds(self):
        own, vals, bal, src = _fresh_env(limited_active=True, include_seed=True)
        proj = mode.Projector(vals)
        projs = {mode.REPLAY_KEY: proj}
        cap_trial = _captain_trial_hero()
        normal_stages = _normal_stages_ordered()

        ts = NOW
        bid = 1
        txs = []
        for sid in normal_stages:
            tx_b = mode.make_intent(
                proj,
                "begin",
                {
                    "real_stage_id": sid,
                    "activity_id": 323801,
                    "bid": bid,
                    "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            _, vals = _apply_via_gear_rpc(proj, tx_b, own, vals, bal, src, projs)
            txs.append(tx_b)
            bid += 1
            ts += 1

            tx_s = mode.make_intent(
                proj,
                "settle",
                {
                    "identity": proj.private_state_dto()["pending"],
                    "report": {
                        "outcome": 1,
                        "elapsed_ms": 1000,
                        "stat_ids": [],
                        "stat_values": [],
                    },
                },
                ts,
                own,
                vals,
                bal,
                src,
            )
            _, vals = _apply_via_gear_rpc(proj, tx_s, own, vals, bal, src, projs)
            txs.append(tx_s)
            ts += 1

        # Claim tier 1 when receipt_points=()
        tx_c = mode.make_intent(
            proj, "point_claim", {"ids": [32380101]}, ts, own, vals, bal, src
        )
        _, vals = _apply_via_gear_rpc(proj, tx_c, own, vals, bal, src, projs)
        txs.append(tx_c)
        ts += 1

        # Also replay first sandbox stage with frozen limited_active=True
        sb_root = min(engine.SANDBOX_STAGE_IDS)
        tx_sb_b = mode.make_intent(
            proj,
            "begin",
            {
                "real_stage_id": sb_root,
                "activity_id": 323801,
                "bid": bid,
                "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
            },
            ts,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, tx_sb_b, own, vals, bal, src, projs)
        txs.append(tx_sb_b)
        ts += 1
        sb_rule = engine._MECHANIC_TASKS_BY_STAGE[sb_root][0]
        sb_stat, sb_need, expected_task = (
            sb_rule["record_id"],
            sb_rule["threshold"],
            sb_rule["task_id"],
        )
        tx_sb_s = mode.make_intent(
            proj,
            "settle",
            {
                "identity": proj.private_state_dto()["pending"],
                "report": {
                    "outcome": 1,
                    "elapsed_ms": 1000,
                    "stat_ids": [sb_stat],
                    "stat_values": [sb_need],
                },
            },
            ts,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, tx_sb_s, own, vals, bal, src, projs)
        txs.append(tx_sb_s)
        expected_state = proj.private_state_dto()
        expected_balances = deepcopy(bal)
        self.assertEqual(expected_state["mechanic_tasks"], [expected_task])

        # Cold replay MUST use frozen tx.request.context even when live values[-70] has
        # future receipts AND limited_active=False!
        cold_own, cold_vals, cold_bal, cold_src = _fresh_env(
            limited_active=False, include_seed=True
        )
        cold_vals[-70] = _make_context(
            receipt_points=sorted(engine.KNOWN_POINT_REWARD_IDS),
            limited_active=False,
        )
        cold_proj = mode.Projector(cold_vals)
        cold_projs = {mode.REPLAY_KEY: cold_proj}
        for tx in txs:
            _, cold_vals = _apply_via_gear_rpc(
                cold_proj, tx, cold_own, cold_vals, cold_bal, cold_src, cold_projs
            )
            cold_vals[-70] = _make_context(
                receipt_points=sorted(engine.KNOWN_POINT_REWARD_IDS),
                limited_active=False,
            )
        self.assertEqual(cold_proj.private_state_dto(), expected_state)
        self.assertEqual(cold_bal, expected_balances)

        # Tamper & security rejections leave projector/balances/sources intact
        vals[-70] = _make_context(receipt_points=[32380101], limited_active=False)
        valid_next = mode.make_intent(
            proj, "point_claim", {"ids": [32380102]}, ts + 5, own, vals, bal, src
        )
        snap_vars = deepcopy(vars(proj))
        snap_bal = deepcopy(bal)
        snap_src = deepcopy(src)

        tampered = []
        for field in ("before_sha256", "after_sha256", "effect_sha256"):
            bad = deepcopy(valid_next)
            bad["request"][field] = "0" * 64
            tampered.append(bad)
        t_ts = deepcopy(valid_next)
        t_ts["timestamp"] = ts + 6
        tampered.append(t_ts)
        t_ctx = deepcopy(valid_next)
        t_ctx["request"]["context"]["receipt_points"] = []
        tampered.append(t_ctx)
        t_save = deepcopy(valid_next)
        t_save["request"]["context"]["save_id"] = ALT_SAVE_ID
        tampered.append(t_save)
        t_target = deepcopy(valid_next)
        t_target["target_id"] = 323601
        tampered.append(t_target)
        t_items = deepcopy(valid_next)
        t_items["items"] = [{"id": 1, "num": 999}]
        tampered.append(t_items)
        tampered.append(tx_sb_s)  # stale earlier tx

        for bad_tx in tampered:
            with self.assertRaises(ValueError):
                proj.preview(bad_tx, own, vals, bal, src)
            with self.assertRaises(ValueError):
                proj.apply(bad_tx, own, vals, bal, src)
            self.assertEqual(vars(proj), snap_vars)
            self.assertEqual(bal, snap_bal)
            self.assertEqual(src, snap_src)

        # Wire context smuggled inside body forbidden
        with self.assertRaises(ValueError):
            mode.make_intent(
                proj,
                "point_claim",
                {"ids": [32380102], "context": _make_context()},
                ts + 5,
                own,
                vals,
                bal,
                src,
            )

        # Save mismatch on current()
        alt_vals = deepcopy(vals)
        alt_vals[-70] = _make_context(save_id=ALT_SAVE_ID)
        with self.assertRaisesRegex(ValueError, "osiris-save-mismatch"):
            proj.current(alt_vals, bal, src, ts + 5)

        # State corruption & 64KiB size guard on validate_current / __init__
        bad_proj = deepcopy(proj)
        bad_proj._points_provider["point"] = 0
        with self.assertRaisesRegex(ValueError, "points-provider-state-mismatch"):
            bad_proj.validate_current()

        oversized_vals = deepcopy(vals)
        del oversized_vals[0]
        oversized_vals[68171] = {
            "pass_stages": [
                {"stage_id": i, "pass_time": 1000, "point": 0}
                for i in range(1, 2500)
            ],
            "pass_chapters": [],
        }
        with self.assertRaisesRegex(ValueError, "osiris-state-size-exceeded"):
            mode.Projector(oversized_vals)

    def test_cold_dto_cross_invariants_and_positive_timestamps(self):
        own, vals, bal, src = _fresh_env(limited_active=True, include_seed=True)
        # Constructor cold init with internal timestamp 0 stays allowed;
        # role protocol (current / make_intent / validate_intent) requires positive u32.
        proj = mode.Projector(vals)
        with self.assertRaisesRegex(ValueError, "osiris-now-invalid"):
            proj.current(vals, bal, src, 0)
        cap_trial = _captain_trial_hero()
        s0 = _normal_stages_ordered()[0]
        begin_body = {
            "real_stage_id": s0,
            "activity_id": 323801,
            "bid": 1,
            "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
        }
        with self.assertRaisesRegex(ValueError, "osiris-now-invalid"):
            mode.make_intent(proj, "begin", begin_body, 0, own, vals, bal, src)
        tx_b = mode.make_intent(proj, "begin", begin_body, NOW, own, vals, bal, src)
        bad_ts_tx = deepcopy(tx_b)
        bad_ts_tx["timestamp"] = 0
        with self.assertRaisesRegex(ValueError, "osiris-tx-timestamp-invalid"):
            mode.validate_intent(bad_ts_tx)

        # Apply valid begin, then drive settle & sequential point_claims (tier 1, then tier 18)
        projs = {mode.REPLAY_KEY: proj}
        _, vals = _apply_via_gear_rpc(proj, tx_b, own, vals, bal, src, projs)
        settle_tx = mode.make_intent(
            proj,
            "settle",
            {
                "identity": proj.private_state_dto()["pending"],
                "report": {"outcome": 1, "elapsed_ms": 1000, "stat_ids": [], "stat_values": []},
            },
            NOW + 1,
            own,
            vals,
            bal,
            src,
        )
        _, vals = _apply_via_gear_rpc(proj, settle_tx, own, vals, bal, src, projs)

        # Next begin projector for negative cross-invariant checks
        tx_b2 = mode.make_intent(
            proj,
            "begin",
            {
                "real_stage_id": _normal_stages_ordered()[1],
                "activity_id": 323801,
                "bid": 2,
                "hero_refs": [{"hero_id": cap_trial, "hero_type": 2}],
            },
            NOW + 2,
            own,
            vals,
            bal,
            src,
        )
        begin_proj = deepcopy(proj)
        begin_proj.apply(tx_b2, own, vals, bal, src)
        next_settle_tx = mode.make_intent(
            begin_proj,
            "settle",
            {
                "identity": begin_proj.private_state_dto()["pending"],
                "report": {"outcome": 1, "elapsed_ms": 1000, "stat_ids": [], "stat_values": []},
            },
            NOW + 3,
            own,
            vals,
            bal,
            src,
        )

        # 1) Mutate valid _state + sync providers WITHOUT updating effects.after_sha256
        stale_sha = deepcopy(begin_proj)
        stale_sha._state["last_time"] += 1
        stale_sha._state["revision"] += 1
        stale_sha._provider = engine.render(stale_sha._state)
        stale_sha._points_provider = engine.point_payload(stale_sha._state)
        with self.assertRaisesRegex(ValueError, "effects-after-sha256-mismatch"):
            stale_sha.validate_current()
        snap_own, snap_vals, snap_bal, snap_src = (
            deepcopy(own),
            deepcopy(vals),
            deepcopy(bal),
            deepcopy(src),
        )
        with self.assertRaisesRegex(ValueError, "effects-after-sha256-mismatch"):
            stale_sha.preview(next_settle_tx, own, vals, bal, src)
        with self.assertRaisesRegex(ValueError, "effects-after-sha256-mismatch"):
            stale_sha.apply(next_settle_tx, own, vals, bal, src)
        with self.assertRaisesRegex(ValueError, "effects-after-sha256-mismatch"):
            stale_sha.render_into(vals)
        self.assertEqual((own, vals, bal, src), (snap_own, snap_vals, snap_bal, snap_src))

        # 2) Non-None _state rejects empty _effects and _changed=False
        empty_eff = deepcopy(begin_proj)
        empty_eff._effects = {}
        with self.assertRaisesRegex(ValueError, "osiris-missing-effects"):
            empty_eff.validate_current()

        unchanged_p = deepcopy(begin_proj)
        unchanged_p._changed = False
        with self.assertRaisesRegex(ValueError, "osiris-changed-must-be-true"):
            unchanged_p.validate_current()

        unchanged_eff = deepcopy(begin_proj)
        unchanged_eff._effects["changed"] = False
        with self.assertRaisesRegex(ValueError, "osiris-effects-changed-invalid"):
            unchanged_eff.validate_current()

        # 3) Unknown mechanic ID & known mechanic ID missing from state.mechanic_tasks
        unk_mech = deepcopy(proj)
        unk_mech._effects["mechanic_tasks_added"] = [99999999]
        with self.assertRaisesRegex(ValueError, "osiris-effects-mechanic-tasks-invalid"):
            unk_mech.validate_current()

        missing_mech = deepcopy(proj)
        known_tid = next(iter(sorted(engine.MECHANIC_TASK_IDS)))
        missing_mech._effects["mechanic_tasks_added"] = [known_tid]
        with self.assertRaisesRegex(ValueError, "mechanic-tasks-not-in-state"):
            missing_mech.validate_current()

        # 4) begin/settle forbid rewards/items/point_receipts; begin forbids mechanic_tasks
        bad_begin_rew = deepcopy(begin_proj)
        bad_begin_rew._effects["rewards"] = [{"id": 1, "num": 20}]
        bad_begin_rew._effects["items"] = [{"id": 1, "num": 20}]
        with self.assertRaisesRegex(ValueError, "begin-effects-unexpected-fields"):
            bad_begin_rew.validate_current()

        bad_settle_rew = deepcopy(proj)
        bad_settle_rew._effects["point_receipts"] = [32380101]
        with self.assertRaisesRegex(ValueError, "settle-effects-unexpected-rewards"):
            bad_settle_rew.validate_current()

        bad_begin_grant = deepcopy(begin_proj)
        bad_begin_grant._provider_updates = {32009: deepcopy(vals[32009])}
        with self.assertRaisesRegex(ValueError, "unexpected-provider-updates"):
            bad_begin_grant.validate_current()

        bad_settle_grant = deepcopy(proj)
        bad_settle_grant._provider_updates = {32009: deepcopy(vals[32009])}
        with self.assertRaisesRegex(ValueError, "unexpected-provider-updates"):
            bad_settle_grant.validate_current()

        # 5) point_claim: mismatching config rewards, empty receipts, recomputed all-claimed,
        # and sequential multi-claim preserving per-tx point_receipts=[32380118]
        all_normal = _normal_stages_ordered()
        c_own, c_vals, c_bal, c_src = _captured_env(
            pass_stages=[(sid, 0) for sid in all_normal],
            include_68171=True,
            include_seed=True,
        )
        c_proj = mode.Projector(c_vals)
        c_projs = {mode.REPLAY_KEY: c_proj}
        tx_t1 = mode.make_intent(
            c_proj, "point_claim", {"ids": [32380101]}, NOW, c_own, c_vals, c_bal, c_src
        )
        _, c_vals = _apply_via_gear_rpc(c_proj, tx_t1, c_own, c_vals, c_bal, c_src, c_projs)
        c_vals[-70] = _make_context(receipt_points=[32380101])
        tx_t18 = mode.make_intent(
            c_proj, "point_claim", {"ids": [32380118]}, NOW + 1, c_own, c_vals, c_bal, c_src
        )
        _, c_vals = _apply_via_gear_rpc(c_proj, tx_t18, c_own, c_vals, c_bal, c_src, c_projs)
        c_proj.validate_current()
        self.assertEqual(c_proj.private_state_dto()["claimed_points"], [32380101, 32380118])
        self.assertEqual(c_proj.last_effects()["point_receipts"], [32380118])

        # Recomputing rewards over all state.claimed_points ([32380101, 32380118]) MUST fail!
        recomputed_claim = deepcopy(c_proj)
        recomputed_claim._effects["rewards"] = [
            {"id": 1, "num": 40},
            {"id": 2, "num": 10000},
            {"id": 7020, "num": 1},
            {"id": 40103, "num": 10},
        ]
        recomputed_claim._effects["items"] = deepcopy(recomputed_claim._effects["rewards"])
        with self.assertRaisesRegex(ValueError, "point-claim-effects-rewards-mismatch"):
            recomputed_claim.validate_current()

        bad_claim_empty = deepcopy(c_proj)
        bad_claim_empty._effects["point_receipts"] = []
        with self.assertRaisesRegex(ValueError, "point-claim-effects-empty-receipts"):
            bad_claim_empty.validate_current()

        bad_claim_not_in_state = deepcopy(c_proj)
        bad_claim_not_in_state._effects["point_receipts"] = [32380102]
        with self.assertRaisesRegex(ValueError, "rewards-mismatch"):
            bad_claim_not_in_state.validate_current()
        bad_claim_state_subset = deepcopy(c_proj)
        bad_claim_state_subset._state["claimed_points"] = [32380101]
        bad_claim_state_subset._effects["after_sha256"] = _canonical_sha256(bad_claim_state_subset._state)
        bad_claim_state_subset._points_provider = engine.point_payload(bad_claim_state_subset._state)
        with self.assertRaisesRegex(ValueError, "point-receipts-not-in-state"):
            bad_claim_state_subset.validate_current()

        bad_claim_mech = deepcopy(c_proj)
        bad_claim_mech._effects["mechanic_tasks_added"] = [known_tid]
        with self.assertRaisesRegex(ValueError, "point-claim-effects-unexpected-mechanic-tasks"):
            bad_claim_mech.validate_current()


if __name__ == "__main__":
    unittest.main()
