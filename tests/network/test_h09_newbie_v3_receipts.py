from copy import deepcopy
import unittest

from v5_server.business import h07_task_rewards
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business import h09_newbie_v3_receipts as receipts
from v5_server.business import h09_newbie_v3_tasks as course_tasks


_NOW = 1_790_000_000
_SAVE_ID = "12345678-1234-4123-8123-123456789abc"
_UID_EXISTING = 7001
_UID_NEW = 7002


def _own(*, hero_id=None):
    own = {
        "hero_info_list": [],
        "piece_list": [],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }
    if hero_id is None:
        return own
    from v5_server.business import h08_hero_choice

    return h08_hero_choice.first_hero_acquisition(
        own, _values(), hero_id, _NOW,
    ).own


def _profile():
    return {
        "icon_list": [],
        "icon_frame_list": [],
        "all_sticker_list": [],
        "all_background_list": [],
        "poster_background_list": [],
        "tag_info_list": [],
        "information_background_list": [],
        "all_foreground_list": [],
        "chat_bubble_list": [],
    }


def _task_rows(claimed_ids=(), ready_ids=()):
    claimed = set(claimed_ids)
    ready = set(ready_ids) - claimed
    return [{
        "id": ident,
        "progress": course_tasks.TASK_RULES[ident][1]
        if ident in claimed else 1 if ident in ready else 0,
        "complete_flag": int(ident in claimed),
        "expired_timestamp": 0,
    } for ident in sorted(claimed | ready)]


def _context(*, level=1, activation_stage=0, signs=(), levels=(), points=(), tasks=()):
    curriculum = sorted(set(tasks) & data.CURRICULUM_TASK_ID_SET)
    main = sorted(set(tasks) & data.MAIN_TASK_ID_SET)
    offers = sorted(set(tasks) & data.OFFER_TASK_ID_SET)
    return {
        "version": 1,
        "save_id": _SAVE_ID,
        "receipt_signs": list(signs),
        "receipt_levels": list(levels),
        "receipt_points": list(points),
        "main_claimed_ids": main,
        "curriculum_claimed_ids": curriculum,
        "offer_claimed_ids": offers,
        "user_level": level,
        "activation_stage": activation_stage,
    }


def _values(*, level=1, activation_stage=1030007, receipt_signs=(),
            receipt_levels=(), receipt_points=(), claimed_tasks=(), ready_tasks=(),
            fresh=True):
    claimed = sorted(claimed_tasks)
    task_rows = _task_rows(claimed, ready_tasks)
    return {
        -72: {"version": 1, "fresh": fresh},
        -73: _context(level=level, activation_stage=activation_stage,
                      signs=receipt_signs, levels=receipt_levels,
                      points=receipt_points, tasks=claimed),
        10503: {"timestamp": _NOW},
        12009: {"user_level": level},
        13009: {"equip_list": []},
        15009: {"currency_list": [], "last_fatigue_recover_time": 0},
        17007: {"item_list": []},
        17009: {"material_list": []},
        28001: {"assignment_list": deepcopy(task_rows)},
        32009: _profile(),
        46011: {"servant_list": [{
            "uid": _UID_EXISTING,
            "id": 2540999,
            "stage": 1,
            "is_locked": 0,
        }]},
        58001: {"furnitures": []},
    }


def _proof_for(transaction, before_projector, own, values, balances, sources):
    from v5_server.business import h09_newbie_v3_projector as mode
    from v5_server.business import h09_newbie_v3_facts as facts

    before_projector = deepcopy(before_projector)
    before_own = deepcopy(own)
    before_balances = dict(balances)
    before_sources = dict(sources)
    after_projector = deepcopy(before_projector)
    after_own = deepcopy(own)
    after_balances = dict(balances)
    after_sources = dict(sources)
    event_result = after_projector.apply(
        transaction, after_own, values, after_balances, after_sources,
    )

    before_task_owner = h07_task_rewards.TaskProjector(values)
    before_rows = [deepcopy(before_task_owner.tasks[ident])
                   for ident in sorted(course_tasks.ALL_IDS)
                   if ident in before_task_owner.tasks]
    frozen_level = transaction["request"]["context"]["user_level"]
    after_rows = course_tasks.synchronize(
        after_projector._state,
        before_rows,
        frozen_level,
        transaction["timestamp"],
        fresh=after_projector._fresh,
        lower_bounds=facts.stock_lower_bounds({14009: after_own}, frozen_level),
    )
    owner_values = deepcopy(values)
    owner_values[28001]["assignment_list"] = deepcopy(after_rows)
    role_task_owner = h07_task_rewards.TaskProjector(owner_values)
    published_task_owner = h07_task_rewards.TaskProjector(owner_values)
    proof_values = dict(values)
    proof_values.update({
        "newbie_before_own": before_own,
        "newbie_before_balances": before_balances,
        "newbie_before_sources": before_sources,
        "newbie_after_own": after_own,
        "newbie_after_balances": after_balances,
        "newbie_after_sources": after_sources,
        "newbie_before_tasks": deepcopy(before_rows),
        "newbie_after_tasks": deepcopy(after_rows),
        "newbie_before_user_level": values[12009]["user_level"],
        "newbie_final_role_task_owner": role_task_owner,
        "newbie_final_published_task_owner": published_task_owner,
        "newbie_after_profile": deepcopy(
            after_projector._provider_updates.get(32009, values.get(32009)),
        ),
    })
    proof = {
        "transaction": deepcopy(transaction),
        "before_projector": before_projector,
        "after_projector": after_projector,
        "values": proof_values,
    }
    return proof, event_result


def _activated_fresh(*, level=1, own=None, values=None):
    from v5_server.business import h09_newbie_v3_projector as mode

    if values is None:
        values = _values(level=level, activation_stage=1030007)
    own = _own() if own is None else own
    balances, sources = {}, {}
    projector = mode.Projector(values)
    tx = mode.make_intent(
        projector, "activate", {"stage_id": 1030007}, _NOW,
        own, values, balances, sources,
    )
    proof, items = _proof_for(tx, projector, own, values, balances, sources)
    activated_projector = proof["after_projector"]
    own = proof["values"]["newbie_after_own"]
    balances = proof["values"]["newbie_after_balances"]
    sources = proof["values"]["newbie_after_sources"]
    values[28001]["assignment_list"] = deepcopy(
        proof["values"]["newbie_after_tasks"],
    )
    return activated_projector, own, values, balances, sources, proof, items


def _claim_proof(projector, action, body, now, own, values, balances, sources):
    from v5_server.business import h09_newbie_v3_projector as mode

    tx = mode.make_intent(projector, action, body, now, own, values, balances, sources)
    return tx, *_proof_for(tx, projector, own, values, balances, sources)


def _receipt_snapshot(proof):
    values = proof["values"]
    snapshot_values = {}
    for key, value in values.items():
        if key in ("newbie_final_role_task_owner", "newbie_final_published_task_owner"):
            snapshot_values[key] = deepcopy(value.tasks)
        else:
            snapshot_values[key] = deepcopy(value)
    return (
        deepcopy(proof["transaction"]),
        deepcopy(proof["before_projector"].__dict__),
        deepcopy(proof["after_projector"].__dict__),
        snapshot_values,
    )


class NewbieV3ReceiptTests(unittest.TestCase):
    def test_first_sign_hero_result_is_stored_under_one_permanent_sign_key(self):
        from v5_server.business import h09_newbie_v3_projector as mode

        projector, own, values, balances, sources, _, _ = _activated_fresh()
        values[-73] = _context(level=1, activation_stage=0)
        tx, proof, event_result = _claim_proof(
            projector, "claim_sign", {}, _NOW + 1, own, values, balances, sources,
        )

        specs = receipts.receipt_specs(tx, proof, event_result)

        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["family"], "newbie_v3_sign")
        self.assertEqual(specs[0]["key"], ["newbie-v3-sign-v1", _SAVE_ID, 1])
        self.assertEqual(specs[0]["input"], {
            "save_id": _SAVE_ID, "claim_id": 1,
            "revision": proof["after_projector"]._state["revision"],
        })
        self.assertEqual(event_result, [{"id": 1037, "num": 1}])
        self.assertEqual(specs[0]["result"], {"items": event_result})

    def test_duplicate_hero_receipt_records_actual_fragments(self):
        from v5_server.business import h09_newbie_v3_projector as mode

        values = _values(
            activation_stage=0, receipt_signs=(1, 2, 3, 4), fresh=False,
        )
        values[-73]["receipt_signs"] = [1, 2, 3, 4]
        values[59011] = {
            "completed_time": data.NOOB_END_TS,
            "trigger_time": _NOW - 10 * 86400,
            "max_phase": 1,
            "got_pt_id_list": [],
            "version_id": data.NEWBIE_VERSION,
            "newbie_sign": {
                "now_sign_times": 4,
                "last_sign_timestamp": _NOW - 86400,
            },
            "newbie_level_reward": {"received_level_list": []},
        }
        own = _own(hero_id=1011)
        balances, sources = {}, {}
        projector = mode.Projector(values)
        tx, proof, event_result = _claim_proof(
            projector, "claim_sign", {}, _NOW, own, values, balances, sources,
        )

        specs = receipts.receipt_specs(tx, proof, event_result)

        self.assertEqual(event_result, [{"id": 11011, "num": 18}])
        self.assertEqual(specs[0]["key"], ["newbie-v3-sign-v1", _SAVE_ID, 5])
        self.assertEqual(specs[0]["result"], {"items": [{"id": 11011, "num": 18}]})
        self.assertNotEqual(specs[0]["result"]["items"], [{"id": 1011, "num": 1}])

    def test_level_60_servant_uses_original_uid_and_level_key(self):
        projector, own, values, balances, sources, _, _ = _activated_fresh(level=60)
        values[-73] = _context(level=60, activation_stage=0)
        tx, proof, event_result = _claim_proof(
            projector, "claim_level", {"level": 60, "servant_uids": [_UID_NEW]},
            _NOW + 1, own, values, balances, sources,
        )

        specs = receipts.receipt_specs(tx, proof, event_result)

        self.assertEqual(event_result, [{"id": 2540999, "num": 1}])
        self.assertEqual(specs[0]["family"], "newbie_v3_level")
        self.assertEqual(specs[0]["key"], ["newbie-v3-level-v1", _SAVE_ID, 60])
        self.assertEqual(proof["after_projector"]._provider_updates[46011]["servant_list"][-1], {
            "uid": _UID_NEW, "id": 2540999, "stage": 1, "is_locked": 0,
        })

    def test_progress_claim_uses_the_frozen_task_owner_and_point_key(self):
        claimed_ids = data.MAIN_TASK_IDS[:10]
        ready_id = next(
            ident for ident in data.MAIN_TASK_IDS[10:]
            if course_tasks.TASK_RULES[ident][1] >= 2
        )
        offer_id = data.OFFER_TASK_IDS[0]
        values = _values(
            level=60, claimed_tasks=(*claimed_ids, offer_id), ready_tasks=(ready_id,),
        )
        projector, own, values, balances, sources, _, _ = _activated_fresh(
            level=60, values=values,
        )
        values[-73] = _context(
            level=60, activation_stage=0, tasks=(*claimed_ids, offer_id),
        )
        tx, proof, event_result = _claim_proof(
            projector, "claim_progress", {"id": 1}, _NOW + 1,
            own, values, balances, sources,
        )

        specs = receipts.receipt_specs(tx, proof, event_result)

        self.assertEqual(specs[0]["family"], "newbie_v3_point")
        self.assertEqual(specs[0]["key"], ["newbie-v3-point-v1", _SAVE_ID, 1])
        self.assertEqual(specs[0]["result"], {"items": event_result})
        self.assertNotIn(ready_id, values[-73]["main_claimed_ids"])
        self.assertEqual(values[-73]["offer_claimed_ids"], [offer_id])

        # The final owner checkpoints may include later accepted task progress
        # from this same batch, while the transaction proof stays at its own
        # actual before/after task snapshots.
        for field in ("newbie_final_role_task_owner", "newbie_final_published_task_owner"):
            proof["values"][field].tasks[ready_id]["progress"] += 1
        self.assertEqual(receipts.receipt_specs(tx, proof, event_result), specs)

    def test_activation_is_zero_item_and_zero_receipt(self):
        from v5_server.business import h09_newbie_v3_projector as mode

        values = _values(activation_stage=1030007)
        own, balances, sources = _own(), {}, {}
        projector = mode.Projector(values)
        tx = mode.make_intent(
            projector, "activate", {"stage_id": 1030007}, _NOW,
            own, values, balances, sources,
        )
        proof, event_result = _proof_for(tx, projector, own, values, balances, sources)

        self.assertEqual(tx["items"], [])
        self.assertEqual(event_result, [])
        self.assertEqual(receipts.receipt_specs(tx, proof, event_result), [])
        self.assertEqual(proof["values"]["newbie_before_tasks"], [])
        after_rows = proof["values"]["newbie_after_tasks"]
        self.assertEqual(
            {row["id"] for row in after_rows},
            set(data.MAIN_TASK_IDS) | {data.OFFER_TASK_IDS[0]},
        )

        missing = deepcopy(proof)
        missing["values"]["newbie_after_tasks"].pop()
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, missing, event_result)

        fake_claim = deepcopy(proof)
        fake_claim["values"]["newbie_after_tasks"][0]["complete_flag"] = 1
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, fake_claim, event_result)

        extra_progress = deepcopy(proof)
        row = next(row for row in extra_progress["values"]["newbie_after_tasks"]
                   if row["progress"] < course_tasks.TASK_RULES[row["id"]][1])
        row["progress"] += 1
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, extra_progress, event_result)

    def test_economic_effect_hash_and_item_proofs_reject_tampering(self):
        from v5_server.business import h09_newbie_v3_projector as mode

        projector, own, values, balances, sources, _, _ = _activated_fresh()
        values[-73] = _context(activation_stage=0)
        tx, proof, event_result = _claim_proof(
            projector, "claim_sign", {}, _NOW + 1, own, values, balances, sources,
        )

        for field, mutation in (
            ("newbie_after_own", lambda value: value["piece_list"].append({"id": 1037, "num": 1})),
            ("newbie_after_balances", lambda value: value.update({5: 1})),
            ("newbie_after_sources", lambda value: value.update({5: 15009})),
        ):
            with self.subTest(field=field):
                bad = deepcopy(proof)
                mutation(bad["values"][field])
                with self.assertRaises(ValueError):
                    receipts.receipt_specs(tx, bad, event_result)

        bad_transaction_proof = deepcopy(proof)
        bad_transaction_proof["transaction"]["items"][0]["num"] += 1
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_transaction_proof, event_result)

        missing_economy = deepcopy(proof)
        del missing_economy["values"]["newbie_before_sources"]
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, missing_economy, event_result)

        bad_result = deepcopy(event_result)
        bad_result[0]["num"] += 1
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, proof, bad_result)

        bad_hash_tx = deepcopy(tx)
        bad_hash_tx["request"]["after_sha256"] = "0" * 64
        bad_hash_proof = deepcopy(proof)
        bad_hash_proof["transaction"] = deepcopy(bad_hash_tx)
        with self.assertRaises(ValueError):
            receipts.receipt_specs(bad_hash_tx, bad_hash_proof, event_result)

        bad_items_tx = deepcopy(tx)
        bad_items_tx["items"] = [{"id": 1037, "num": 2}]
        bad_items_proof = deepcopy(proof)
        bad_items_proof["transaction"] = deepcopy(bad_items_tx)
        with self.assertRaises(ValueError):
            receipts.receipt_specs(bad_items_tx, bad_items_proof, event_result)

        bad_effect = deepcopy(proof)
        bad_effect["after_projector"]._effects["after_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_effect, event_result)

    def test_task_context_user_level_profile_and_task_owners_are_bound(self):
        from v5_server.business import h09_newbie_v3_projector as mode

        claimed_ids = data.MAIN_TASK_IDS[:10]
        values = _values(level=60, claimed_tasks=claimed_ids)
        projector, own, values, balances, sources, _, _ = _activated_fresh(
            level=60, values=values,
        )
        values[-73] = _context(level=60, activation_stage=0, tasks=claimed_ids)
        tx, proof, event_result = _claim_proof(
            projector, "claim_progress", {"id": 1}, _NOW + 1,
            own, values, balances, sources,
        )

        bad_tasks = deepcopy(proof)
        claimed_row = next(row for row in bad_tasks["values"]["newbie_before_tasks"]
                           if row["id"] in claimed_ids)
        claimed_row["complete_flag"] = 0
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_tasks, event_result)

        bad_level = deepcopy(proof)
        bad_level["values"]["newbie_before_user_level"] = 59
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_level, event_result)

        bad_profile = deepcopy(proof)
        bad_profile["values"]["newbie_after_profile"]["sign"] = "forged"
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_profile, event_result)

        bad_owner = deepcopy(proof)
        owner = bad_owner["values"]["newbie_final_published_task_owner"]
        first_id = claimed_ids[0]
        owner.tasks[first_id]["progress"] += 1
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, bad_owner, event_result)

        wrong_type = deepcopy(proof)
        wrong_type["values"]["newbie_final_published_task_owner"] = {}
        with self.assertRaises(ValueError):
            receipts.receipt_specs(tx, wrong_type, event_result)

    def test_receipt_extraction_keeps_transaction_snapshots_cold(self):
        projector, own, values, balances, sources, _, _ = _activated_fresh()
        values[-73] = _context(activation_stage=0)
        tx, proof, event_result = _claim_proof(
            projector, "claim_sign", {}, _NOW + 1, own, values, balances, sources,
        )
        before = _receipt_snapshot(proof)
        own_before, values_before = deepcopy(own), deepcopy(values)
        balances_before, sources_before = deepcopy(balances), deepcopy(sources)
        result_before = deepcopy(event_result)

        specs = receipts.receipt_specs(tx, proof, event_result)

        self.assertEqual(len(specs), 1)
        self.assertEqual(_receipt_snapshot(proof), before)
        self.assertEqual(own, own_before)
        self.assertEqual(values, values_before)
        self.assertEqual(balances, balances_before)
        self.assertEqual(sources, sources_before)
        self.assertEqual(event_result, result_before)


if __name__ == "__main__":
    unittest.main()
