"""Pure unit tests for v5_server.business.h09_ash_projector."""

from __future__ import annotations

import ast
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import inspect
import json
from pathlib import Path
import random
import sqlite3
import time
import unittest
from unittest.mock import patch

from v5_server.business import h06_session
from v5_server.business import h07_gear_rpc as gear_rpc
from v5_server.business import h09_ash as engine
from v5_server.business import h09_ash_data
from v5_server.business import h09_ash_projector as projector
from v5_server.network.codec import Codec

SAVE_ID = "11111111-1111-4111-8111-111111111111"
OTHER_SAVE_ID = "22222222-2222-4222-8222-222222222222"
NOW = 1_800_000_000

NORMAL_SEQUENCE: tuple[int, ...] = (
    404101,
    404102,
    404103,
    404104,
    404201,
    404202,
    404203,
    404204,
    404301,
    404302,
    404303,
    404304,
)


def _canonical_sha256(document) -> str:
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode("ascii")).hexdigest()


def _real_stage_id(logical_id: int) -> int:
    cfg = h09_ash_data.get_stage(logical_id)
    assert cfg is not None
    return int(cfg["stage_id"])


def _begin_body(
    logical_id: int,
    bid: int,
    *,
    opts: list[dict] | None = None,
) -> dict:
    return {
        "real_stage_id": _real_stage_id(logical_id),
        "activity_id": engine.ACTIVITY_ID,
        "opts": [] if opts is None else opts,
        "bid": bid,
        "hero_ids": [engine.HERO_REF_ID],
    }


def _report(
    *,
    outcome: int = 1,
    elapsed_ms: int = 1500,
    enemy_dead_num: int | None = 0,
) -> dict:
    return {
        "outcome": outcome,
        "elapsed_ms": elapsed_ms,
        "enemy_dead_num": enemy_dead_num,
    }


def _build_env(
    *,
    fresh: bool = True,
    item79: int | None = None,
    receipt_stages: list[int] | None = None,
    raw_68181: dict | None = None,
    raw_12119: dict | None = None,
    save_id: str = SAVE_ID,
    sync_wallet: bool = True,
):
    own = {"hero_info_list": [], "piece_list": []}
    balances = {1: 0, 2: 0}
    sources = {1: 15009, 2: 15009}
    if item79 is not None:
        balances[79] = item79
        sources[79] = 15009
    values: dict = {
        15009: {
            "currency_list": [
                {"id": 1, "num": 0, "time_valid": 0},
                {"id": 2, "num": 0, "time_valid": 0},
            ]
        },
        17009: {"material_list": []},
        -68: {
            "version": 1,
            "save_id": save_id,
            "receipt_stages": [] if receipt_stages is None else list(receipt_stages),
        },
    }
    if fresh:
        values[0] = {"fresh_policy_version": 10}
    if raw_68181 is not None:
        values[68181] = deepcopy(raw_68181)
    if raw_12119 is not None:
        values[12119] = deepcopy(raw_12119)
    if sync_wallet:
        values = gear_rpc.preview_values_with_balances(values, balances, sources)
    return own, values, balances, sources


@contextmanager
def _forbid_impure_runtime():
    def _boom(*_args, **_kwargs):
        raise AssertionError("impure IO/clock/RNG/SQL forbidden in h09_ash_projector")

    with ExitStack() as stack:
        stack.enter_context(patch.object(time, "time", side_effect=_boom))
        stack.enter_context(patch.object(time, "monotonic", side_effect=_boom))
        stack.enter_context(patch.object(random, "random", side_effect=_boom))
        stack.enter_context(patch.object(random, "randint", side_effect=_boom))
        stack.enter_context(patch.object(random, "SystemRandom", side_effect=_boom))
        stack.enter_context(patch.object(sqlite3, "connect", side_effect=_boom))
        stack.enter_context(patch("builtins.open", side_effect=_boom))
        yield


class H09AshProjectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "v5_server/artifacts/app307-resource321-static/schema.json"
        )
        cls.codec = Codec(schema_path.read_bytes(), h06_session.SCHEMA_SHA256)

    def test_metadata_hashes_attrs_and_source_purity(self) -> None:
        self.assertEqual(projector.PROVIDER_COMMAND, 68181)
        self.assertEqual(projector.REPLAY_KEY, (68181, "ash-v1"))
        self.assertEqual(projector.TRANSACTION_KINDS, frozenset({"ash_v1"}))
        self.assertEqual(projector.RPC_SPECS, {})
        self.assertTrue(projector.NO_TASK_EFFECT)
        self.assertTrue(projector.RENDER_LAST)
        self.assertEqual(projector.DEPENDENCY_PROVIDER_COMMANDS, (12119, 15009))
        self.assertEqual(projector.EXTRA_PROVIDER_COMMANDS, (12119,))
        self.assertEqual(projector.allowed_targets({}), {"ash_v1": {3639701}})
        self.assertEqual(projector.allowed_targets(None), {"ash_v1": {3639701}})

        self.assertEqual(
            projector.RULES_DOCUMENT["data_sha256"], h09_ash_data.DATA_SHA256
        )
        self.assertEqual(
            projector.RULES_DOCUMENT["engine_rules_sha256"], engine.RULES_SHA256
        )
        self.assertEqual(
            projector.RULES_SHA256, _canonical_sha256(projector.RULES_DOCUMENT)
        )

        source = inspect.getsource(projector)
        tree = ast.parse(source)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])

        forbidden_modules = {
            "time",
            "datetime",
            "random",
            "secrets",
            "sqlite3",
            "os",
            "pathlib",
            "io",
            "socket",
            "urllib",
        }
        self.assertTrue(imported.isdisjoint(forbidden_modules))
        int_constants = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and type(node.value) is int
        }
        self.assertNotIn(60201, int_constants)
        for token in ("HistoryView", "ash_contract.json", "open(", ".execute("):
            self.assertNotIn(token, source)

        _, values, balances, sources = _build_env(fresh=True)
        with _forbid_impure_runtime():
            proj = projector.Projector(values)
            self.assertEqual(
                set(proj.__dict__),
                {
                    "_provider",
                    "_notices_provider",
                    "_fresh",
                    "_state",
                    "_provider_updates",
                    "_effects",
                    "_changed",
                },
            )
            self.assertIsNone(proj.private_state_dto())
            self.assertEqual(
                proj.private_response_dto(),
                {"effects": {}, "changed": False, "state": None},
            )
            # Cold render when _state is None must NOT adopt or mutate values/self.
            rendered_cold = proj.render_into({})
            self.assertEqual(rendered_cold, {})
            self.assertIsNone(proj._state)
            self.assertEqual(proj.current(values, balances, sources, NOW)["origin"], "fresh")
            self.assertIsNone(proj._state)

    def test_natural_begin_settle_first_film_once_dtos_and_cold_replay(self) -> None:
        own, values, balances, sources = _build_env(fresh=True, item79=None)
        seed_values = deepcopy(values)
        proj = projector.Projector(values)
        ledger: list[dict] = []

        ts = NOW
        bid = 5000
        total_film = 0

        with _forbid_impure_runtime():
            for logical_id in NORMAL_SEQUENCE:
                cfg = h09_ash_data.get_stage(logical_id)
                assert cfg is not None

                bid += 1
                ts += 5
                synced = gear_rpc.preview_values_with_balances(values, balances, sources)
                begin_tx = projector.make_intent(
                    proj, "begin", _begin_body(logical_id, bid), ts, own, synced, balances, sources
                )
                self.assertEqual(set(begin_tx), {"kind", "target_id", "items", "timestamp", "request"})
                self.assertEqual(begin_tx["kind"], "ash_v1")
                self.assertEqual(begin_tx["target_id"], 3639701)
                self.assertEqual(begin_tx["items"], [])
                self.assertEqual(
                    set(begin_tx["request"]),
                    {"action", "body", "context", "before_sha256", "after_sha256", "effect_sha256"},
                )

                trial_b, b_bal, b_src = proj.preview(begin_tx, own, synced, balances, sources)
                self.assertIsNot(trial_b, proj)
                self.assertEqual(b_bal, balances)
                self.assertEqual(b_src, sources)
                self.assertEqual(proj.apply(begin_tx, own, synced, balances, sources), [])
                self.assertEqual(proj.__dict__, trial_b.__dict__)
                ledger.append(begin_tx)

                b_dto = proj.private_response_dto()
                self.assertEqual(set(b_dto), {"effects", "changed", "state"})
                self.assertTrue(b_dto["changed"])
                self.assertEqual(b_dto["effects"]["action"], "begin")
                self.assertEqual(b_dto["effects"]["rewards"], [])
                self.assertEqual(b_dto["effects"]["items"], [])
                self.assertEqual(b_dto["effects"]["first_receipts"], [])
                self.assertEqual(b_dto["effects"]["notifications"], [])
                self.assertEqual(b_dto["effects"]["film_after"], total_film)
                self.assertEqual(proj.private_state_dto(), b_dto["state"])

                ts += 5
                synced = gear_rpc.preview_values_with_balances(values, balances, sources)
                pending = deepcopy(proj.private_state_dto()["pending"])
                settle_tx = projector.make_intent(
                    proj,
                    "settle",
                    {"identity": pending, "report": _report(outcome=1, enemy_dead_num=10)},
                    ts,
                    own,
                    synced,
                    balances,
                    sources,
                )
                trial_s, s_bal, s_src = proj.preview(settle_tx, own, synced, balances, sources)
                rewards = proj.apply(settle_tx, own, synced, balances, sources)
                self.assertEqual(proj.__dict__, trial_s.__dict__)
                self.assertEqual((balances, sources), (s_bal, s_src))
                ledger.append(settle_tx)

                expected_gain = int(cfg["film"])
                total_film += expected_gain
                self.assertEqual(rewards, [{"id": 79, "num": expected_gain}])
                self.assertEqual(balances[79], total_film)
                self.assertEqual(sources[79], 15009)
                self.assertEqual(own, {"hero_info_list": [], "piece_list": []})

                s_dto = proj.private_response_dto()
                self.assertEqual(s_dto["effects"]["rewards"], rewards)
                self.assertEqual(s_dto["effects"]["items"], rewards)
                self.assertEqual(s_dto["effects"]["first_receipts"], [logical_id])
                self.assertEqual(s_dto["effects"]["film_after"], total_film)
                self.assertEqual(len(s_dto["effects"]["notifications"]), 1)
                note = s_dto["effects"]["notifications"][0]
                self.assertEqual(note["cmd"], 68183)
                self.assertEqual(note["schema"], "p68_pb.sc_68183")
                decoded_note = self.codec.decode(
                    note["schema"], self.codec.encode(note["schema"], note["body"])
                )
                self.assertEqual(
                    decoded_note,
                    {"pass_stage": {"stage_id": logical_id, "point": 0}},
                )

                values[-68]["receipt_stages"].append(logical_id)

        self.assertEqual(total_film, 100)
        self.assertEqual(balances[79], 100)

        # Replay stage 404101 now grants zero film and empty notifications.
        bid += 1
        ts += 5
        synced = gear_rpc.preview_values_with_balances(values, balances, sources)
        rep_b = projector.make_intent(
            proj,
            "begin",
            _begin_body(404101, bid, opts=[{"key": 1, "value": [404102]}]),
            ts,
            own,
            synced,
            balances,
            sources,
        )
        proj.apply(rep_b, own, synced, balances, sources)
        ledger.append(rep_b)

        ts += 5
        rep_s = projector.make_intent(
            proj,
            "settle",
            {"identity": deepcopy(proj.private_state_dto()["pending"]), "report": _report(outcome=1)},
            ts,
            own,
            synced,
            balances,
            sources,
        )
        self.assertEqual(proj.apply(rep_s, own, synced, balances, sources), [])
        ledger.append(rep_s)
        self.assertEqual(balances[79], 100)
        self.assertEqual(proj.private_response_dto()["effects"]["notifications"], [])

        # Wire codec round-trip on rendered 68181 and 12119 + cold state JSON validation.
        rendered = proj.render_into({})
        decoded_68181 = self.codec.decode(
            "p68_pb.sc_68181", self.codec.encode("p68_pb.sc_68181", rendered[68181])
        )
        self.assertEqual(len(decoded_68181["pass_stages"]), 12)
        decoded_12119 = self.codec.decode(
            "p12_pb.sc_12119", self.codec.encode("p12_pb.sc_12119", rendered[12119])
        )
        self.assertEqual(decoded_12119, {})
        engine.validate(json.loads(json.dumps(proj.private_state_dto())))

        # Full cold ledger replay MUST succeed using each tx's frozen context.receipt_stages
        # even when external values[-68]['receipt_stages'] already reflects future indices!
        cold_own = {"hero_info_list": [], "piece_list": []}
        cold_bal = {1: 0, 2: 0}
        cold_src = {1: 15009, 2: 15009}
        cold_seed = deepcopy(seed_values)
        cold_seed[-68]["receipt_stages"] = list(NORMAL_SEQUENCE)
        cold_proj = projector.Projector(cold_seed)
        with _forbid_impure_runtime():
            for tx in ledger:
                replay_vals = gear_rpc.preview_values_with_balances(
                    cold_seed, cold_bal, cold_src
                )
                cold_proj.apply(tx, cold_own, replay_vals, cold_bal, cold_src)
        self.assertEqual(cold_proj.private_state_dto(), proj.private_state_dto())
        self.assertEqual(cold_bal[79], 100)
        self.assertEqual(cold_src[79], 15009)

    def test_preexisting_receipt_captured_and_missing_legacy_modes(self) -> None:
        # 1) Preexisting receipt without stage record -> 'indexed', zero film granted.
        own, values, balances, sources = _build_env(
            fresh=True, item79=0, receipt_stages=[404101]
        )
        proj = projector.Projector(values)
        b_tx = projector.make_intent(
            proj, "begin", _begin_body(404101, 1), NOW, own, values, balances, sources
        )
        proj.apply(b_tx, own, values, balances, sources)
        s_tx = projector.make_intent(
            proj,
            "settle",
            {"identity": deepcopy(proj.private_state_dto()["pending"]), "report": _report()},
            NOW + 1,
            own,
            values,
            balances,
            sources,
        )
        self.assertEqual(proj.apply(s_tx, own, values, balances, sources), [])
        self.assertEqual(balances[79], 0)
        self.assertEqual(
            proj.private_state_dto()["recent_report"]["first_reward_status"], "indexed"
        )

        # 2) Captured 68181 preserves normal=0, flower max, inherited clear emits no film.
        own, cap_vals, cap_bal, cap_src = _build_env(
            fresh=False,
            item79=25,
            raw_68181={
                "pass_stages": [
                    {"stage_id": 404101, "point": 8000},
                    {"stage_id": 404401, "point": 3200},
                ]
            },
            raw_12119={"momotalk_list": [88001, 92910201]},
        )
        cap_proj = projector.Projector(cap_vals)
        self.assertEqual(
            cap_proj.render_into({})[68181]["pass_stages"][0],
            {"stage_id": 404101, "point": 8000},
        )
        cap_b = projector.make_intent(
            cap_proj, "begin", _begin_body(404101, 2), NOW, own, cap_vals, cap_bal, cap_src
        )
        cap_proj.apply(cap_b, own, cap_vals, cap_bal, cap_src)
        cap_s = projector.make_intent(
            cap_proj,
            "settle",
            {"identity": deepcopy(cap_proj.private_state_dto()["pending"]), "report": _report()},
            NOW + 1,
            own,
            cap_vals,
            cap_bal,
            cap_src,
        )
        self.assertEqual(cap_proj.apply(cap_s, own, cap_vals, cap_bal, cap_src), [])
        self.assertEqual(cap_bal[79], 25)
        self.assertEqual(
            cap_proj.private_state_dto()["recent_report"]["first_reward_status"],
            "inherited",
        )
        rendered_cap = cap_proj.render_into({})
        self.assertEqual(
            rendered_cap[68181]["pass_stages"],
            [{"stage_id": 404101, "point": 0}, {"stage_id": 404401, "point": 3200}],
        )
        self.assertEqual(
            rendered_cap[12119]["momotalk_list"], [88001, 92910201]
        )

        # 3) Missing legacy (provider=None, fresh=False) returns unknown state, never fabricates fresh.
        own, leg_vals, leg_bal, leg_src = _build_env(
            fresh=False, item79=0, raw_68181=None, raw_12119=None
        )
        leg_proj = projector.Projector(leg_vals)
        self.assertEqual(leg_proj.render_into({}), {})
        self.assertEqual(
            leg_proj.current(leg_vals, leg_bal, leg_src, NOW)["origin"],
            "missing_legacy",
        )
        leg_b = projector.make_intent(
            leg_proj, "begin", _begin_body(404101, 3), NOW, own, leg_vals, leg_bal, leg_src
        )
        leg_proj.apply(leg_b, own, leg_vals, leg_bal, leg_src)
        leg_s = projector.make_intent(
            leg_proj,
            "settle",
            {"identity": deepcopy(leg_proj.private_state_dto()["pending"]), "report": _report()},
            NOW + 1,
            own,
            leg_vals,
            leg_bal,
            leg_src,
        )
        self.assertEqual(leg_proj.apply(leg_s, own, leg_vals, leg_bal, leg_src), [])
        self.assertEqual(leg_bal[79], 0)
        self.assertEqual(
            leg_proj.private_state_dto()["recent_report"]["first_reward_status"],
            "unknown",
        )

    def test_global_12119_preservation_and_duplicate_notice_semantics(self) -> None:
        own, values, balances, sources = _build_env(
            fresh=True,
            item79=60,
            raw_12119={"momotalk_list": [77001, 88002]},
        )
        proj = projector.Projector(values)
        # current() filters 12119 to known Ash IDs -> [] so fresh=True succeeds without dropping constructor globals.
        cur = proj.current(values, balances, sources, NOW)
        self.assertEqual(cur["origin"], "fresh")
        self.assertEqual(cur["notices"], [])
        self.assertEqual(
            proj.render_into({})[12119], {"momotalk_list": [77001, 88002]}
        )

        # Replay render preserves incoming non-Ash notice IDs from another subsystem.
        incoming_other = {12119: {"momotalk_list": [77001, 88002, 99003]}}
        self.assertEqual(
            proj.render_into(deepcopy(incoming_other))[12119],
            {"momotalk_list": [77001, 88002, 99003]},
        )

        # Confirm Ash notice 92910301 -> changed=True, _provider_updates[12119] merges global + Ash.
        n_tx = projector.make_intent(
            proj, "notice", {"notice_id": 92910301}, NOW + 10, own, values, balances, sources
        )
        self.assertEqual(proj.apply(n_tx, own, values, balances, sources), [])
        dto1 = proj.private_response_dto()
        self.assertTrue(dto1["changed"])
        self.assertEqual(dto1["effects"]["action"], "notice")
        self.assertEqual(dto1["effects"]["rewards"], [])
        self.assertEqual(dto1["effects"]["items"], [])
        self.assertEqual(dto1["effects"]["first_receipts"], [])
        self.assertEqual(dto1["effects"]["notifications"], [])
        self.assertEqual(dto1["effects"]["film_after"], 60)
        self.assertEqual(
            proj._provider_updates,
            {12119: {"momotalk_list": [77001, 88002, 92910301]}},
        )
        # After adopt, render_into merges any incoming non-Ash IDs + current Ash notices.
        self.assertEqual(
            proj.render_into(deepcopy(incoming_other))[12119],
            {"momotalk_list": [77001, 88002, 99003, 92910301]},
        )
        # accept_provider_updates publishes {12119: ...} cleanly via h07_gear_rpc.
        projectors = {68181: proj}
        gear_rpc.accept_provider_updates(projector, proj, projectors)
        self.assertIn(12119, projectors)

        # Duplicate notice read: changed=False, revision & last_time unchanged, _provider_updates empty.
        state_before_dup = deepcopy(proj.private_state_dto())
        dup_tx = projector.make_intent(
            proj, "notice", {"notice_id": 92910301}, NOW + 50, own, values, balances, sources
        )
        self.assertEqual(proj.apply(dup_tx, own, values, balances, sources), [])
        dto2 = proj.private_response_dto()
        self.assertFalse(dto2["changed"])
        self.assertEqual(dto2["state"], state_before_dup)
        self.assertEqual(proj._provider_updates, {})

    def test_stale_tamper_context_types_bools_and_wallet_failures_are_atomic(self) -> None:
        own, values, balances, sources = _build_env(fresh=True, item79=10)
        proj = projector.Projector(values)
        tx1 = projector.make_intent(
            proj, "begin", _begin_body(404101, 1), NOW, own, values, balances, sources
        )
        # Tampering checks before first apply.
        for label in (
            "timestamp",
            "before_sha",
            "after_sha",
            "effect_sha",
            "body_extra",
            "ctx_receipt",
            "ctx_save",
            "ctx_bool",
            "hero_bool",
            "bid_bool",
        ):
            forged = deepcopy(tx1)
            if label == "timestamp":
                forged["timestamp"] += 1
            elif label == "before_sha":
                forged["request"]["before_sha256"] = "0" * 64
            elif label == "after_sha":
                forged["request"]["after_sha256"] = "0" * 64
            elif label == "effect_sha":
                forged["request"]["effect_sha256"] = "0" * 64
            elif label == "body_extra":
                forged["request"]["body"]["extra"] = 1
            elif label == "ctx_receipt":
                forged["request"]["context"]["receipt_stages"] = [404101]
            elif label == "ctx_save":
                forged["request"]["context"]["save_id"] = OTHER_SAVE_ID
            elif label == "ctx_bool":
                forged["request"]["context"]["version"] = True
            elif label == "hero_bool":
                forged["request"]["body"]["hero_ids"] = [True]
            elif label == "bid_bool":
                forged["request"]["body"]["bid"] = True

            snap = deepcopy((proj.__dict__, own, values, balances, sources))
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    proj.apply(forged, own, values, balances, sources)
                self.assertEqual((proj.__dict__, own, values, balances, sources), snap)

        # Wire context rejected in make_intent.
        with self.assertRaisesRegex(ValueError, "^ash-role-intent-invalid$"):
            projector.make_intent(
                proj,
                "begin",
                {**_begin_body(404101, 1), "context": {"version": 1, "save_id": SAVE_ID, "receipt_stages": []}},
                NOW,
                own,
                values,
                balances,
                sources,
            )

        # Apply valid begin, then replaying tx1 must fail as stale-state without mutation.
        proj.apply(tx1, own, values, balances, sources)
        snap_after = deepcopy((proj.__dict__, own, values, balances, sources))
        with self.assertRaisesRegex(ValueError, "^ash-stale-state$"):
            proj.apply(tx1, own, values, balances, sources)
        self.assertEqual((proj.__dict__, own, values, balances, sources), snap_after)

        # Invalid external -68 contexts and save_id mismatch.
        for bad_ctx in (
            None,
            {"version": True, "save_id": SAVE_ID, "receipt_stages": []},
            {"version": 2, "save_id": SAVE_ID, "receipt_stages": []},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": [], "extra": 1},
            {"version": 1, "save_id": OTHER_SAVE_ID, "receipt_stages": []},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": [404102, 404101]},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": [404101, 404101]},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": [404401]},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": [True]},
            {"version": 1, "save_id": SAVE_ID, "receipt_stages": list(NORMAL_SEQUENCE) + [404401]},
        ):
            bad_vals = deepcopy(values)
            if bad_ctx is None:
                bad_vals.pop(-68)
            else:
                bad_vals[-68] = bad_ctx
            with self.subTest(bad_ctx=bad_ctx):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    proj.current(bad_vals, balances, sources, NOW)

        # Wallet failure checks: int32 overflow, missing/conflicting sources, seed reinjection.
        pending = deepcopy(proj.private_state_dto()["pending"])
        # 1) Int32 overflow when item79 near INT32_MAX.
        own_ov, val_ov, bal_ov, src_ov = _build_env(fresh=True, item79=projector.INT32_MAX - 2)
        proj_ov = projector.Projector(val_ov)
        b_ov = projector.make_intent(
            proj_ov, "begin", _begin_body(404101, 901), NOW, own_ov, val_ov, bal_ov, src_ov
        )
        proj_ov.apply(b_ov, own_ov, val_ov, bal_ov, src_ov)
        with self.assertRaisesRegex(ValueError, "^ash-wallet-overflow$"):
            projector.make_intent(
                proj_ov,
                "settle",
                {"identity": deepcopy(proj_ov.private_state_dto()["pending"]), "report": _report()},
                NOW + 1,
                own_ov,
                val_ov,
                bal_ov,
                src_ov,
            )

        # 2) Seed 15009 balance reinjection rejected when item 79 not in balances.
        _, seed_only_vals, zero_bal, zero_src = _build_env(
            fresh=True, item79=None, sync_wallet=False
        )
        seed_only_vals[15009]["currency_list"].append({"id": 79, "num": 50, "time_valid": 0})
        with self.assertRaisesRegex(ValueError, "^ash-wallet-balance-missing$"):
            proj.current(seed_only_vals, zero_bal, zero_src, NOW)

        # 3) Mismatch between balances and values[15009] or wrong source / conflict in 17009 / bool balance.
        bad_wallet_cases = [
            ("wrong_source", {79: 10}, {79: 17009}, values),
            ("missing_source", {79: 10}, {}, values),
            ("bool_balance", {79: True}, {79: 15009}, values),
            ("stale_provider", {79: 99}, {79: 15009}, values),
            ("missing_15009", {79: 10}, {79: 15009}, {k: v for k, v in values.items() if k != 15009}),
            ("conflict_17009", {79: 10}, {79: 15009}, {**values, 17009: {"material_list": [{"id": 79, "num": 1}]}}),
        ]
        for label, b_bal, b_src, b_val in bad_wallet_cases:
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, "^ash-"):
                    proj.current(b_val, b_bal, b_src, NOW)

    def test_flower_scoring_loss_replay_into_and_validate_transaction(self) -> None:
        all_normal_68181 = {
            "pass_stages": [{"stage_id": lid, "point": 0} for lid in NORMAL_SEQUENCE]
        }
        own, values, balances, sources = _build_env(
            fresh=False,
            item79=100,
            receipt_stages=list(NORMAL_SEQUENCE),
            raw_68181=all_normal_68181,
            raw_12119={"momotalk_list": [55501]},
        )
        proj = projector.Projector(values)

        # Un-adopted replay_into does NOT adopt and preserves both raw 68181 and 12119.
        replayed_cold = proj.replay_into({})
        self.assertIsNone(proj.private_state_dto())
        self.assertEqual(replayed_cold[68181], all_normal_68181)
        self.assertEqual(replayed_cold[12119], {"momotalk_list": [55501]})

        ts = NOW
        # Flower battle outcome=3 (loss) with 40 kills -> point=4000 stored & notified, rewards=[].
        b_tx = projector.make_intent(
            proj,
            "begin",
            _begin_body(404401, 801, opts=[{"key": 1, "value": [404102]}]),
            ts,
            own,
            values,
            balances,
            sources,
        )
        projector.validate_transaction(b_tx)
        proj.apply(b_tx, own, values, balances, sources)

        ts += 5
        s_tx = projector.make_intent(
            proj,
            "settle",
            {
                "identity": deepcopy(proj.private_state_dto()["pending"]),
                "report": _report(outcome=3, elapsed_ms=4000, enemy_dead_num=40),
            },
            ts,
            own,
            values,
            balances,
            sources,
        )
        self.assertEqual(proj.apply(s_tx, own, values, balances, sources), [])
        dto = proj.private_response_dto()
        self.assertEqual(dto["effects"]["rewards"], [])
        self.assertEqual(dto["effects"]["items"], [])
        self.assertEqual(dto["effects"]["film_after"], 100)
        self.assertEqual(dto["state"]["stages"]["404401"], {"point": 4000})
        note = dto["effects"]["notifications"][0]
        self.assertEqual(
            self.codec.decode(
                note["schema"], self.codec.encode(note["schema"], note["body"])
            ),
            {"pass_stage": {"stage_id": 404401, "point": 4000}},
        )

        # Second flower run with lower kills (15 -> 1500): notification=1500, best=4000 preserved.
        ts += 5
        b_tx2 = projector.make_intent(
            proj, "begin", _begin_body(404401, 802), ts, own, values, balances, sources
        )
        proj.apply(b_tx2, own, values, balances, sources)
        ts += 5
        s_tx2 = projector.make_intent(
            proj,
            "settle",
            {
                "identity": deepcopy(proj.private_state_dto()["pending"]),
                "report": _report(outcome=1, elapsed_ms=3000, enemy_dead_num=15),
            },
            ts,
            own,
            values,
            balances,
            sources,
        )
        self.assertEqual(proj.apply(s_tx2, own, values, balances, sources), [])
        dto2 = proj.private_response_dto()
        self.assertEqual(dto2["state"]["stages"]["404401"], {"point": 4000})
        self.assertEqual(
            dto2["effects"]["notifications"][0]["body"],
            {"pass_stage": {"stage_id": 404401, "point": 1500}},
        )

        replayed_hot = proj.replay_into({})
        self.assertEqual(replayed_hot[12119], {"momotalk_list": [55501]})
        self.assertEqual(replayed_hot[68181]["pass_stages"][-1], {"stage_id": 404401, "point": 4000})


if __name__ == "__main__":
    unittest.main()
