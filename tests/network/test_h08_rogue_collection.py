from copy import deepcopy
from pathlib import Path
import unittest

from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_rogue_collection as rogue


def _eligible_id():
    return min(rogue._RELIC_ITEM_IDS_BY_TEMP[1])


def _values(*, viewed=None, unlocked=None, current=None):
    ident = _eligible_id()
    return {
        88305: {
            "template_id": 100001,
            "collection_list": [{
                "type": 3,
                "item_list": [ident + 1] if current is None else current,
            }],
            "unlock_collection": [ident] if unlocked is None else unlocked,
            "view_collection": [] if viewed is None else viewed,
            "progress": {"floor": 4, "keep": True},
            "unknown_metadata": ["preserve"],
        },
    }


def _transaction(ident=None):
    if ident is None:
        ident = _eligible_id()
    return {
        "kind": "rogue_collection_view", "target_id": 100001, "items": [],
        "timestamp": 100,
        "request": {"template_id": 100001, "colllection_id": [ident], "type": 3},
    }


class RogueCollectionViewContractTests(unittest.TestCase):
    def test_wire_frozen_template_and_relic_allowlists_match_constant_tables(self):
        root = Path(__file__).resolve().parents[2]
        asset_dir = (root / "qa/h08-offline-completion-20261028/modes"
                     / "candidate-rogue-config-assets")
        team_table = plain(read_constant_return(
            "RogueTeamCfg.lua", (asset_dir / "RogueTeamCfg.lua.bytes").read_bytes(),
        ))
        item_table = plain(read_constant_return(
            "RogueTeamItemCfg.lua", (asset_dir / "RogueTeamItemCfg.lua.bytes").read_bytes(),
        ))
        supported_templates = {
            int(template_id): team_table[str(template_id)]["item_temp"]
            for template_id in team_table["all"]
        }
        relics_by_temp = {
            item_temp: frozenset(
                int(row["id"]) for row in item_table.values()
                if type(row) is dict and row.get("item_temp") == item_temp
                and row.get("type") == 3
            )
            for item_temp in set(supported_templates.values())
        }
        self.assertEqual(supported_templates, rogue._TEMPLATE_ITEM_TEMP)
        self.assertEqual(relics_by_temp, rogue._RELIC_ITEM_IDS_BY_TEMP)
        self.assertEqual(rogue.RULES_DOCUMENT["frozen_allowlist"]["template_item_temp"], {
            str(key): value for key, value in supported_templates.items()
        })
        self.assertEqual(rogue.RULES_DOCUMENT["frozen_allowlist"]["relic_item_ids_by_item_temp"], {
            str(key): sorted(value) for key, value in relics_by_temp.items()
        })
        self.assertEqual(rogue.RPC_SPECS[88312], (
            "rogue_collection_view", "p88_pb.cs_88312", "p88_pb.sc_88313",
            {"template_id", "colllection_id", "type"}, {"colllection_id"},
        ))
        self.assertEqual(rogue.RULES_DOCUMENT["wire"]["cs_88312"], [
            "template_id:uint32 required", "colllection_id:uint32 repeated",
            "type:uint32 required",
        ])

    def test_ui_eligible_unlocked_relic_outside_current_run_collection_is_markable(self):
        ident = _eligible_id()
        self.assertEqual(len(rogue._RELIC_ITEM_IDS_BY_TEMP[1]), 64)
        values = _values(current=[next(
            candidate for candidate in rogue._RELIC_ITEM_IDS_BY_TEMP[1]
            if candidate != ident
        )])
        self.assertNotIn(ident, values[88305]["collection_list"][0]["item_list"])
        self.assertEqual(rogue.make_transaction_from_seed(
            88312, {"template_id": 100001, "colllection_id": [ident], "type": 3},
            100, values,
        ), _transaction(ident))
        projector = rogue.Projector(values)
        self.assertEqual(projector.apply(_transaction(ident), {}, values, {}, {}), [])
        result = projector.render_into(deepcopy(values))
        self.assertEqual(result[88305]["view_collection"], [ident])
        self.assertEqual(result[88305]["collection_list"], values[88305]["collection_list"])
        self.assertEqual(result[88305]["unlock_collection"], values[88305]["unlock_collection"])
        self.assertEqual(result[88305]["progress"], values[88305]["progress"])
        self.assertEqual(result[88305]["unknown_metadata"], ["preserve"])
        self.assertFalse(rogue.NOTIFY_PROVIDER)
        self.assertTrue(rogue.RESULT_ONLY_RESPONSE)
        self.assertTrue(rogue.NO_TASK_EFFECT)

    def test_viewed_duplicate_is_successful_noop_and_invalid_qualification_fails(self):
        ident = _eligible_id()
        already_viewed = _values(viewed=[ident])
        transaction = _transaction(ident)
        projector = rogue.Projector(already_viewed)
        before = deepcopy(projector.__dict__)
        projector.apply(transaction, {}, already_viewed, {}, {})
        self.assertEqual(projector.__dict__, before)
        self.assertEqual(projector.render_into(deepcopy(already_viewed)), already_viewed)

        for request in (
            {"template_id": 999999, "colllection_id": [ident], "type": 3},
            {"template_id": 100001, "colllection_id": [ident], "type": 2},
            {"template_id": 100001, "colllection_id": [ident] * 65, "type": 3},
        ):
            self.assertIsNone(rogue.make_transaction(88312, request, 100))
        self.assertIsNone(rogue.make_transaction_from_seed(
            88312, {"template_id": 100001, "colllection_id": [999999], "type": 3},
            100, _values(unlocked=[999999]),
        ))
        self.assertIsNone(rogue.make_transaction_from_seed(
            88312, {"template_id": 100001, "colllection_id": [ident], "type": 3},
            100, _values(unlocked=[]),
        ))

    def test_replay_uses_new_top_level_provider_and_preserves_seed_provider(self):
        values = _values()
        projector = rogue.Projector(values)
        projector.apply(_transaction(), {}, values, {}, {})
        replay_values = deepcopy(values)
        borrowed_provider = replay_values[88305]
        expected_provider = deepcopy(borrowed_provider)
        expected_provider["view_collection"] = [_eligible_id()]
        replayed = projector.replay_into(replay_values)
        self.assertEqual(replayed[88305], expected_provider)
        self.assertIsNot(replayed[88305], borrowed_provider)
        self.assertEqual(borrowed_provider, values[88305])
        cold = rogue.Projector(values)
        cold.apply(_transaction(), {}, values, {}, {})
        self.assertEqual(cold.render_into(deepcopy(values)), replayed)

    def test_malformed_and_oversized_provider_lists_reject(self):
        ident = _eligible_id()
        malformed = _values()
        malformed[88305]["unlock_collection"] = None
        self.assertIsNone(rogue.make_transaction_from_seed(
            88312, {"template_id": 100001, "colllection_id": [ident], "type": 3},
            100, malformed,
        ))
        oversized = _values()
        oversized[88305]["view_collection"] = list(range(1, 4098))
        self.assertIsNone(rogue.make_transaction_from_seed(
            88312, {"template_id": 100001, "colllection_id": [ident], "type": 3},
            100, oversized,
        ))


if __name__ == "__main__":
    unittest.main()
