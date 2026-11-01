"""Bounded local compatibility for frozen weapon-module operations.

14116 and 14118 are bounded local compatibility handlers derived from frozen
client bytecode, provider routes and literal tables. No successful official
capture exists for either command.
"""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_character_growth as growth


PROVIDER_COMMAND = 14009
REPLAY_KEY = "weapon_modules"
DEPENDENCY_PROVIDER_COMMANDS = (17009, 15009, 24009, 51001)
TRANSACTION_KINDS = frozenset({"module_material_resolve", "weapon_module_upgrade"})
TASK_TRANSACTION_KINDS = frozenset({"weapon_module_upgrade"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_HERO = False
NOTIFY_PROVIDER = False
RPC_SPECS = {
    14116: (
        "weapon_module_upgrade", "p14_pb.cs_14116", "p14_pb.sc_14117",
        {"hero_id"}, set(),
    ),
    14118: (
        "module_material_resolve", "p14_pb.cs_14118", "p14_pb.sc_14119",
        {"item_list"}, {"item_list"},
    ),
}

UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_INPUT_ITEM_IDS = frozenset({
    81011, 81013, 81015, 81016, 81017, 81019, 81024, 81026, 81027, 81028,
    81032, 81033, 81035, 81037, 81038, 81039, 81041, 81042, 81048, 81050,
    81052, 81055, 81056, 81058, 81059, 81060, 81066, 81067, 81068, 81070,
    81071, 81072, 81080, 81081, 81084, 81093, 81094, 81096, 81097, 81099,
    81111, 81119, 81127, 81132, 81138, 81139, 81148, 81150, 81156, 81158,
    81184, 81199, 81284,
})
_MODULE_UPGRADE_ROWS = {1011: ((((40504, 24), (2, 40000), (41501, 10), (81011, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81011, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81011, 15))),
        ((50001, 50002, 51011), (), (50003,))),
 1013: ((((40504, 30), (2, 50000), (41501, 10), (81013, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81013, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81013, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1015: ((((40504, 30), (2, 50000), (41501, 10), (81015, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81015, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81015, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1016: ((((40504, 24), (2, 40000), (41501, 10), (81016, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81016, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81016, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1017: ((((40504, 24), (2, 40000), (41501, 10), (81017, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81017, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81017, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1019: ((((40504, 24), (2, 40000), (41501, 10), (81019, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81019, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81019, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1024: ((((40504, 30), (2, 50000), (41501, 10), (81024, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81024, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81024, 15))),
        ((50001, 50002, 51024), (), (50003,))),
 1026: ((((40504, 24), (2, 40000), (41501, 10), (81026, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81026, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81026, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1027: ((((40504, 24), (2, 40000), (41501, 10), (81027, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81027, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81027, 15))),
        ((50001, 50002, 51027), (), (50003,))),
 1028: ((((40504, 30), (2, 50000), (41501, 10), (81028, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81028, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81028, 15))),
        ((50001, 50002, 51028), (), (50003,))),
 1032: ((((40504, 30), (2, 50000), (41501, 10), (81032, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81032, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81032, 15))),
        ((50001, 50002, 51032), (), (50003,))),
 1033: ((((40504, 24), (2, 40000), (41501, 10), (81033, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81033, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81033, 15))),
        ((50001, 50002, 51033), (), (50003,))),
 1035: ((((40504, 24), (2, 40000), (41501, 10), (81035, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81035, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81035, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1037: ((((40504, 24), (2, 40000), (41501, 10), (81037, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81037, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81037, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1038: ((((40504, 24), (2, 40000), (41501, 10), (81038, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81038, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81038, 15))),
        ((50001, 50002, 51038), (), (50003,))),
 1039: ((((40504, 24), (2, 40000), (41501, 10), (81039, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81039, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81039, 15))),
        ((50001, 50002, 51039), (), (50003,))),
 1041: ((((40504, 30), (2, 50000), (41501, 10), (81041, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81041, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81041, 15))),
        ((50001, 50002, 51041), (), (50003,))),
 1042: ((((40504, 30), (2, 50000), (41501, 10), (81042, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81042, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81042, 15))),
        ((50001, 50002, 51042), (), (50003,))),
 1048: ((((40504, 24), (2, 40000), (41501, 10), (81048, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81048, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81048, 15))),
        ((50001, 50002, 51048), (), (50003,))),
 1050: ((((40504, 24), (2, 40000), (41501, 10), (81050, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81050, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81050, 15))),
        ((50001, 50002, 51050), (), (50003,))),
 1052: ((((40504, 30), (2, 50000), (41501, 10), (81052, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81052, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81052, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1055: ((((40504, 30), (2, 50000), (41501, 10), (81055, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81055, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81055, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1056: ((((40504, 24), (2, 40000), (41501, 10), (81056, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81056, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81056, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1058: ((((40504, 30), (2, 50000), (41501, 10), (81058, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81058, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81058, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1059: ((((40504, 24), (2, 40000), (41501, 10), (81059, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81059, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81059, 15))),
        ((50001, 50002, 51059), (), (50003,))),
 1060: ((((40504, 30), (2, 50000), (41501, 10), (81060, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81060, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81060, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1066: ((((40504, 30), (2, 50000), (41501, 10), (81066, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81066, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81066, 15))),
        ((50001, 50002, 51066), (), (50003,))),
 1067: ((((40504, 30), (2, 50000), (41501, 10), (81067, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81067, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81067, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1068: ((((40504, 24), (2, 40000), (41501, 10), (81068, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81068, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81068, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1070: ((((40504, 30), (2, 50000), (41501, 10), (81070, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81070, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81070, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1071: ((((40504, 30), (2, 50000), (41501, 10), (81071, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81071, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81071, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1072: ((((40504, 30), (2, 50000), (41501, 10), (81072, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81072, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81072, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1080: ((((40504, 24), (2, 40000), (41501, 10), (81080, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81080, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81080, 15))),
        ((50001, 50002, 51080), (), (50003,))),
 1081: ((((40504, 30), (2, 50000), (41501, 10), (81081, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81081, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81081, 15))),
        ((50001, 50002, 51081), (50101,), (50003,))),
 1084: ((((40504, 24), (2, 40000), (41501, 10), (81084, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81084, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81084, 15))),
        ((50001, 50002, 51084), (), (50003,))),
 1093: ((((40504, 30), (2, 50000), (41501, 10), (81093, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81093, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81093, 15))),
        ((50001, 50002, 51093), (50102,), (50003,))),
 1094: ((((40504, 30), (2, 50000), (41501, 10), (81094, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81094, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81094, 15))),
        ((50001, 50002, 51094), (), (50003,))),
 1096: ((((40504, 24), (2, 40000), (41501, 10), (81096, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81096, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81096, 15))),
        ((50001, 50002, 51096), (), (50003,))),
 1097: ((((40504, 24), (2, 40000), (41501, 10), (81097, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81097, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81097, 15))),
        ((50001, 50002, 51097), (), (50003,))),
 1099: ((((40504, 24), (2, 40000), (41501, 10), (81099, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81099, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81099, 15))),
        ((50001, 50002, 51099), (), (50003,))),
 1111: ((((40504, 30), (2, 50000), (41501, 10), (81111, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81111, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81111, 15))),
        ((50001, 50002, 51111), (), (50003,))),
 1119: ((((40504, 30), (2, 50000), (41501, 10), (81119, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81119, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81119, 15))),
        ((50001, 50002, 51119), (), (50003,))),
 1127: ((((40504, 30), (2, 50000), (41501, 10), (81127, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81127, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81127, 15))),
        ((50001, 50002, 51127), (), (50003,))),
 1132: ((((40504, 30), (2, 50000), (41501, 10), (81132, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81132, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81132, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1138: ((((40504, 30), (2, 50000), (41501, 10), (81138, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81138, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81138, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1139: ((((40504, 30), (2, 50000), (41501, 10), (81139, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81139, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81139, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1148: ((((40504, 24), (2, 40000), (41501, 10), (81148, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81148, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81148, 15))),
        ((50001, 50002, 51148), (), (50003,))),
 1150: ((((40504, 30), (2, 50000), (41501, 10), (81150, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81150, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81150, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1156: ((((40504, 30), (2, 50000), (41501, 10), (81156, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81156, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81156, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1158: ((((40504, 30), (2, 50000), (41501, 10), (81158, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81158, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81158, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1184: ((((40504, 24), (2, 40000), (41501, 10), (81184, 5)),
         ((40203, 24), (2, 120000), (41501, 20), (81184, 10)),
         ((40203, 40), (2, 160000), (41501, 30), (81184, 15))),
        ((50001, 50002, 50004), (), (50003,))),
 1199: ((((40504, 30), (2, 50000), (41501, 10), (81199, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81199, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81199, 15))),
        ((50001, 50002, 51199), (), (50003,))),
 1284: ((((40504, 30), (2, 50000), (41501, 10), (81284, 5)),
         ((40203, 30), (2, 150000), (41501, 20), (81284, 10)),
         ((40203, 50), (2, 200000), (41501, 30), (81284, 15))),
        ((50001, 50002, 50004), (), (50003,)))}
_MODULE_CONDITION_RULES = {50001: (1001, (80,)),
 50002: (1007, (60,)),
 50003: (1003, (4,)),
 50004: (1004, (100,)),
 50101: (5001, (1081,)),
 50102: (5001, (1093,)),
 51011: (5002, (5210117,)),
 51024: (5001, (1024,)),
 51027: (5001, (1027,)),
 51028: (5001, (1028,)),
 51032: (5002, (5080113,)),
 51033: (5001, (1033,)),
 51038: (5001, (1038,)),
 51039: (5001, (1039,)),
 51041: (5001, (1041,)),
 51042: (5001, (1042,)),
 51048: (5003, (1048, 0, 1)),
 51050: (1011, (1010910,)),
 51059: (5001, (1059,)),
 51066: (5001, (1066,)),
 51080: (5001, (1080,)),
 51081: (5002, (5030108,)),
 51084: (5001, (1084,)),
 51093: (1011, (1011616,)),
 51094: (5001, (1094,)),
 51096: (5001, (1096,)),
 51097: (1011, (1011116,)),
 51099: (5001, (1099,)),
 51111: (1011, (1011224,)),
 51119: (5001, (1019,)),
 51127: (5002, (5030118,)),
 51148: (5001, (1048,)),
 51199: (1011, (1010910,))}
_ONTOLOGY_PLOT_IDS = {1019: (210190101, 210190102, 210190103, 210190104),
 1024: (210240101, 210240102, 210240103, 210240104),
 1027: (210270101, 210270201, 210270301, 210270401),
 1028: (210280101, 210280102, 210280103, 210280104),
 1033: (210330101, 210330102, 210330103, 210330104),
 1038: (210380101, 210380102, 210380103, 210380104),
 1039: (210390101, 210390102, 210390103, 210390104),
 1041: (210410101, 210410102, 210410103, 210410104),
 1042: (210420101, 210420201, 210420301, 210420401),
 1048: (211480101, 211480102, 211480103, 211480104),
 1059: (210590101, 210590102, 210590103, 210590104),
 1066: (210660101, 210660102, 210660103, 210660104),
 1080: (210800101, 210800102, 210800103, 210800104),
 1081: (210810101, 210810201, 210810301, 210810401),
 1084: (210840101, 210840102, 210840103, 210840104),
 1093: (210930101, 210930201, 210930301, 210930401),
 1094: (210940101, 210940201, 210940301, 210940401),
 1096: (210960101, 210960201, 210960301, 210960401),
 1099: (211990101, 211990102, 211990103, 211990104)}
_OUTPUT_ITEM_ID = 41601
_REFUND_PER_INPUT = 4
_INPUT_FIELDS = frozenset({"id", "num"})
_MATERIAL_FIELDS = frozenset({"id", "num"})
_MATERIAL_FIELDS_WITH_EXPIRY = frozenset({"id", "num", "time_valid"})
_ALLOWED_WALLET_SOURCES = frozenset({15009, 17009, 58001})

_SOURCES = {
    "GameSetting.lua": {
        "asset_sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
        "trace_sha256": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    },
    "BaseHeroDataTemplate.lua": {
        "asset_sha256": "1027a4fc539d0ebf88075e772bfe52fdb2327cdc402e892e060f34c1a9b9c1c1",
        "trace_sha256": "c23f1f45f7fa8e38c4921bdd2397086d8a759289cdf66ecd42fe890def48d1d6",
    },
    "DefalutHeroDataTemplate.lua": {
        "asset_sha256": "504b85dbc87e0d4fd2ca28fcfe0d86241b0783ae2528238d027192397c11c998",
        "trace_sha256": "fa3423b414f442acc1731be6e9fa52720849853449bc6d4930df2461560235b0",
    },
    "HeroAction.lua": {
        "asset_sha256": "39b1f8e4659478213aa6cbc6efcf4ab4b75d6892d139c41168a4e2d18cbcef8f",
        "trace_sha256": "d6b3be6f8882b0424317c98513513c79506c655295b3415b1947c6c2c7bec6e2",
    },
    "HeroData.lua": {
        "asset_sha256": "d18ac9a3f7856a31fb1cf9dfb3f0ace3ee5de7c3a030b4b2941b0e1dcee4a507",
        "trace_sha256": "d39a516817e6df6b8a6d2db305e9146bc17e0557ab60d2546ff4edc56e54aecc",
    },
    "HeroDataTemplateInclude.lua": {
        "asset_sha256": "d930182c43b945aa01fb255c9ff644057a4baf6c5ea36cd383bba3ffda3f1909",
        "trace_sha256": "bff70c68b447f995241b7de42b2ad3c7b999cb75a8a0793024e66bb15bf2a367",
    },
    "HeroTools.lua": {
        "asset_sha256": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
        "trace_sha256": "3bf311a7ce9d03239ae7e48a6c2fc12a66500b83622b91b35ab3c6eba6e5b18f",
    },
    "ItemCfg.lua": {
        "asset_sha256": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
        "trace_sha256": "f032fe139b1a71262f502964673f594dbc7bf1195cfe4e1b87216b5aef8aa44d",
    },
    "ItemCfg2.lua": {
        "asset_sha256": "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6",
        "trace_sha256": "b7eb8f8430a7ee039d73289d915a8c55b5fbaffaf5c004c47639e386cc0fb241",
    },
    "ItemConst.lua": {
        "asset_sha256": "449c5aab363719bcca904d5495e74657825aad29ee1d8a77ffb7ed242cf05240",
        "trace_sha256": "d3c3940ddfb9d0cd3f894dca2f18b978d9f1161d955c97d3413fd3e4bfb2dcf8",
    },
    "ItemTools.lua": {
        "asset_sha256": "354d824f8c91338d3abdb0849db02de6701f0274a0bf3238361bb2609268ae8a",
        "trace_sha256": "7ccfb7a67cfa0cfe0017e9cab0c5eeefbeb804a1117fd50dde379303af4b934b",
    },
    "ModuleItemResolveView.lua": {
        "asset_sha256": "aeb192b0398685414da186ac4c9c3681a5c661ce94648df19103fad62c5a8bc5",
        "trace_sha256": "bd8983efd8a3fc457ea1725b2f294db3800e1960fa49159dd89abfac4479730b",
    },
    "WeaponModuleCfg.lua": {
        "asset_sha256": "2379e8756f9e89e3db9cf4ef988b8de23bbf36b8164b372f731084ede4ec453c",
        "trace_sha256": "8c656935748cc1cbf3cde6514d6595115a401a99c4ed1a420ca8ed96fa47473d",
    },
    "WeaponModuleLevelUpView.lua": {
        "asset_sha256": "df0a84862e3fd6bed2526cb8d2abf2e871a9a920950720f60e1ef306bd9763e3",
        "trace_sha256": "553c25540be9269f3e3df4e674396fcb6a43fc4456f2b330fd1bf0820f876e65",
    },
}
_TABLE_SHA256 = {
    "supported_module_piece_rows": "1ee4c7b4d281368f3fd3e212cf51dfb391f29a4ddc2b792074ca2d15412b5cad",
    "module_piece_ids": "f4da67a5d66e1ce9908b71b01119fbacdd3ca5bf145d9ed979aad32f7b2bcecc",
    "weapon_module_numeric_rows": "2f9d94998e7ea1e401cec8e3a3f21a44b21380e7c1eae943b0afe6257e273857",
    "module_break_return": "a123d6c80e2c62383de60fd8591ab50975462605f190e2fec6ff3368b32ca966",
}
_EVIDENCE_JSON_SHA256 = "efa042aba6b857b366defb5c5c18a7b55830fd7e285353241c1efa6a2bb8ccf2"
_SCHEMA_SOURCE_SHA256 = "4631a03f9a8961284ef96f3db430e7a7f31874e17b50dbcc033e6bfad3fbe2d7"

RULES_DOCUMENT = {
    "scope": "Bounded local compatibility derived from frozen client bytecode, provider routes and literal tables; no official successful capture for either command.",
    "provider_command": PROVIDER_COMMAND,
    "replay_key": REPLAY_KEY,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "rpc": {
        "request_command": 14118,
        "request_message": "p14_pb.cs_14118",
        "request_fields": ["item_list"],
        "response_command": 14119,
        "response_message": "p14_pb.sc_14119",
        "response_fields": ["result"],
        "response_source_sha256": _SCHEMA_SOURCE_SHA256,
        "result_only": True,
        "notifications": [],
        "notify_hero": False,
        "notify_provider": False,
        "task_effect": False,
        "additional_requests": {
            14116: {
                "request_message": "p14_pb.cs_14116",
                "request_fields": ["hero_id"],
                "response_command": 14117,
                "response_message": "p14_pb.sc_14117",
                "response_fields": ["result"],
                "result_only": True,
                "notifications": [],
                "notify_hero": False,
                "notify_provider": False,
            },
        },
    },
    "module_upgrade": {
        "kind": "weapon_module_upgrade",
        "request_command": 14116,
        "request_message": "p14_pb.cs_14116",
        "request_fields": ["hero_id"],
        "response_command": 14117,
        "response_message": "p14_pb.sc_14117",
        "response_fields": ["result"],
        "intent": "target_id is hero_id; items is []; timestamp is a positive uint32 replay clock",
        "hero_rows": 53,
        "cost_rows_per_hero": 3,
        "cost_lookup": "WeaponModuleCfg[hero_id].cost[current module level + 1] (Lua one-based)",
        "python_cost_index": "cost[current module level] (zero-based)",
        "module_level_source": "14009 hero_info_list[].hero_base_info.weapon_module_level -> moduleLevel; missing field defaults to 0",
        "maximum_module_level": 3,
        "qualification": [
            "hero row exists and unlock == 1",
            "hero row weapon_module_assignment > 0",
            "every condition id in Lua WeaponModuleCfg[hero_id].condition[current module level + 1] is satisfied; Python uses the static tuple at [current_module_level]",
        ],
        "configuration_indexing": "Lua config arrays are one-based; Python static cost/condition tuples are zero-based, so module level 0 reads Lua row 1 and Python row 0",
        "condition_semantics": {
            "1001": "hero_base_info.level >= params[1]",
            "1003": "hero_base_info.star / 100 >= params[1]",
            "1004": "min(hero_row.clear_times, GameSetting.mastery_level_max.value[1]) >= params[1] (cap 100)",
            "1007": "growth._weapon_level(hero_base_info.weapon.exp) >= params[1]",
            "5001": "all HeroRecordCfg[params[1]].plot_id entries are read in archive[params[1]].video_list",
            "1011": "BattleStageData.GetStageData()[params[1]].clear_times >= 1",
            "5002": "BattleStageData.GetStageData()[params[1]].clear_times >= 1",
            "5003": "HistoryData.GetHistoryData(ConditionCfg[condition_id].id) or 0 >= params[3]",
        },
        "provider_sources": {"hero": 14009, "stage": 24009, "history": 51001},
        "apply": "atomically update one hero module level and spend the configured 15009/17009 costs; no 6013 task overlay",
        "client_success_callback": "14117 success handler increments ModuleLevelUp once; do not pre-increment client callback state",
        "response_policy": "result-only; no hero/provider notifications",
        "task_transaction_kind": True,
        "official_success_capture": False,
    },
    "condition_evidence": {
        "condition_map_sha256": "e5c6233a57c203299f5450d0fb0a1b9b7c0a4ddb69e14d23e08e0ac1ef1e67b8",
        "condition_map_sources": {
            "WeaponModuleCfg.lua.bytes": "2379e8756f9e89e3db9cf4ef988b8de23bbf36b8164b372f731084ede4ec453c",
            "ConditionCfg.lua.bytes": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
            "HeroRecordCfg.lua.bytes": "d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c",
        },
        "growth_rules_dependency": {
            "module": "v5_server.business.h07_character_growth._weapon_level",
            "growth_rules_sha256": growth.RULES_SHA256,
            "base_growth_rules_sha256": growth.BASE_RULES_SHA256,
            "meaning": "type 1007 converts hero_base_info.weapon.exp to weapon_info.level using frozen growth rules before comparing with the threshold",
        },
        "raw_condition_consumer_sha256": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
        "raw_condition_trace_sha256": "4b3d785c1bef1e1dd3fd9b81ab24aa6ea96363972ff6b69a503e055fe7004127",
        "condition_consumer_branches_sha256": "feac9b34abe6ef963d7b7c3b71ab1bf4724a26921250487343ee81bbe8acc1ec",
        "condition_type_5003_branch_sha256": "41d5416ceb436dd58e43a27dad69c90ddafbd3db2bc5ee0b213fea75fb5bb072",
        "provider_method_trace_sha256": "010bf68403fbce614b62d17810408c0719ee9a05d97768aaed9992eb91566a97",
        "stage_history_provider_route_sha256": "f125ca356b87bc72bcebc21cbd732eb9742484b86b3a672a744e2f86fbb32493",
        "provider_raw_sha256": {
            "BattleStageData.lua": "b3ad597edaed3b159f42d938b29a9aba2ee9fe15b645d0abea312e7d379bcf13",
            "BattleStageAction.lua": "193d41e8e261386ef747e092fed1e9215eaf4572f7344abe4807f48f1242416c",
            "p24_pb.lua": "876963c9c9705692884fd5cfe2359e19c6fa413afbf74ae42214b8eb99e8b517",
            "HistoryData.lua": "dae555c9060ee9e03f40465a6a9abe70185d3ededb1d3115692df00701770a34",
            "HistoryAction.lua": "ac8eca166eff541028dbfea67ae79068f71340affc33c4a4435e0fd900863350",
            "p51_pb.lua": "12a771c555ed57656049494e4b047f7b60bd5816e24b90640ba7826dff543d22",
        },
        "provider_trace_sha256": {
            "BattleStageData.lua": "f7fef96284171a3cd8a21d70950c76c72dcc1596a66bb0ee2ac76c2be4d7ecb2",
            "BattleStageAction.lua": "053a6e35eb287ce138bd0b16feb56a6bae2573fe0718c4a9cb98ecf6f26c0d46",
            "p24_pb.lua": "d1ca9174f47153f3e3e92cbe26f30fca144c39c4061c57dc33c8dc461bc12769",
            "HistoryData.lua": "1a5a6401f5bad69f81e771f4252f255ffc1acd8fce05eaa169d0da9d01db0e1c",
            "HistoryAction.lua": "98c49200a92699bbacc56123391bcb07591fc2d2698e71393ba89f69ec008176",
        },
    },
    "input_rules": {
        "item_type": 6,
        "item_sub_type": 617,
        "item_sub_type_constant": "ItemConst.ITEM_SUB_TYPE.MODULE_PIECE",
        "item_ids": sorted(_INPUT_ITEM_IDS),
        "provider_command": 17009,
        "provider_field": "material_list[{id,num,time_valid?}]",
        "quantity_policy": "positive-uint32-stack-count",
        "canonical_policy": "unique item IDs sorted ascending",
        "timed_materials_rejected": True,
        "equipped_or_locked_item_policy": "unsupported UID/lock path; only fungible material_list stacks are accepted",
    },
    "refund": {
        "item_id": _OUTPUT_ITEM_ID,
        "units_per_input": _REFUND_PER_INPUT,
        "formula": "sum(validated input num) * 4",
        "client_reward_accepted": False,
        "client_reward_persisted": False,
        "overflow_checked": True,
    },
    "intent": {
        "kind": "module_material_resolve",
        "target_id": _TARGET_ID,
        "items": "canonical sorted consumed module material rows [{id,num}]",
        "timestamp": "positive uint32 replay clock",
        "reward_is_not_persisted": True,
    },
    "atomicity": {
        "preview_does_not_mutate_callers": True,
        "apply_mutates_wallet_only_after_all_checks": True,
        "scope": "module_material_resolve and weapon_module_upgrade",
        "module_material_resolve_own_state_mutation": False,
        "weapon_module_upgrade_own_state_mutation": "increment the target hero weapon_module_level once after all qualification, provider, source and balance checks pass",
        "consumed_inventory_source": 17009,
        "refund_inventory_source": 17009,
        "timed_input_or_output_rejected": True,
        "source_conflicts_rejected": True,
        "provider_stock_must_match_wallet": True,
        "uint32_bounds_checked": True,
        "resolve_does_not_overwrite_own_provider": True,
    },
    "opcode_evidence": {
        "HeroAction.lua": {
            "proto83_pc4_9": "KSHORT 14118; TDUP; TSETS item_list; KSHORT 14119; FNEW callback; CALL",
            "proto82_pc10_11": "MOV r6,r0 response; TGETS r7,r1.item_list request; callback receives response and original request.item_list",
            "proto81_pc4_9": "14116 request carries hero_id; callback command 14117",
            "proto80_pc5_20": "14117 success handler looks up cost by heroID and current level + 1, then calls ModuleLevelUp(heroID)",
            "proto80_pc48_54": "emits HERO_DATA_MODIFY after the local module-level increment",
        },
        "ModuleItemResolveView.lua": {
            "proto4_pc35_56": "ItemCfg.get_id_list_by_sub_type(ItemConst.ITEM_SUB_TYPE.MODULE_PIECE); getItemNum(id)>0; creates id/number/index picker rows",
            "proto6_pc16_34": "selected positive counts become item_list rows {id,num}; calls HeroAction.ResolveModuleItem",
            "proto19_pc0_17": "sums selected num then multiplies by GameSetting.weapon_module_break_return.value[2] for preview quantity",
            "proto20_pc11_26": "builds displayed reward {id=value[1],num=getNum_}; calls getReward and ShowTips only",
        },
        "HeroTools.lua": {
            "proto167_pc298_300": "CheckModulePieceCanEnter bound to child proto137",
            "proto137_pc0_18": "same module-piece subtype; returns true on first getItemNum(id)>0",
        },
        "ItemConst.lua": {
            "proto0_pc3": "TDUP d=3; reverse-GC index 30 of 34; ITEM_SUB_TYPE.MODULE_PIECE=617",
        },
        "WeaponModuleLevelUpView.lua": {
            "proto4_pc14_25": "each selected next-level condition is checked by IsConditionAchieved(condition,{heroId}) and failure returns before request",
            "proto4_pc29_41": "next cost row is WeaponModuleCfg[heroID].cost[GetCurModuleLevel(heroID)+1]",
            "proto11_pc33_53": "refreshes next-level condition and condition_source arrays",
        },
        "HeroData.lua": {
            "proto44_pc4_9": "GetCurModuleLevel reads hero_base_info.moduleLevel; absent value returns 0",
            "proto45_pc0_4": "GetModuleMaxLevel is #WeaponModuleCfg[hero_id].cost",
            "proto46_pc4_10": "successful ModuleLevelUp increments moduleLevel exactly once",
            "proto47_pc4_16": "GetModuleAssignmentIsFinish reads moduleAssignment > 0",
        },
        "BaseHeroDataTemplate.lua": {
            "proto0_pc68_71": "default moduleLevel=0 and moduleAssignment=0",
        },
        "DefalutHeroDataTemplate.lua": {
            "proto1_pc47_48": "copies hero_base_info.weapon_module_level to moduleLevel",
        },
    },
    "table_sha256": _TABLE_SHA256,
    "evidence_json_sha256": _EVIDENCE_JSON_SHA256,
    "sources": _SOURCES,
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(reason: str) -> None:
    raise ValueError(f"weapon-module-{reason}")


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= UINT32_MAX


def _normalize_items(rows: object, *, require_sorted: bool) -> list[dict[str, int]]:
    if type(rows) is not list or not 1 <= len(rows) <= len(_INPUT_ITEM_IDS):
        _fail("input-list-invalid")
    result: list[dict[str, int]] = []
    seen: set[int] = set()
    total = 0
    for row in rows:
        if (type(row) is not dict or set(row) != _INPUT_FIELDS
                or not _uint(row.get("id"), minimum=1)
                or row["id"] not in _INPUT_ITEM_IDS
                or row["id"] == _OUTPUT_ITEM_ID
                or not _uint(row.get("num"), minimum=1)
                or row["id"] in seen):
            _fail("input-row-invalid")
        seen.add(row["id"])
        total += row["num"]
        if total > UINT32_MAX:
            _fail("input-total-overflow")
        result.append({"id": row["id"], "num": row["num"]})
    canonical = sorted(result, key=lambda item: item["id"])
    if require_sorted and result != canonical:
        _fail("input-list-not-canonical")
    return canonical


def _refund_amount(items: list[dict[str, int]]) -> int:
    total = sum(row["num"] for row in items)
    if total > UINT32_MAX // _REFUND_PER_INPUT:
        _fail("refund-overflow")
    amount = total * _REFUND_PER_INPUT
    if not _uint(amount, minimum=1):
        _fail("refund-quantity-invalid")
    return amount


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp"}
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), minimum=1)
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    if transaction["kind"] == "module_material_resolve":
        if transaction["target_id"] != _TARGET_ID:
            _fail("intent-target-invalid")
        items = _normalize_items(transaction.get("items"), require_sorted=True)
        if items != transaction["items"]:
            _fail("intent-items-noncanonical")
        _refund_amount(items)
        return
    if transaction["target_id"] not in _MODULE_UPGRADE_ROWS:
        _fail("upgrade-hero-unknown")
    if type(transaction.get("items")) is not list or transaction["items"] != []:
        _fail("upgrade-items-invalid")


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if type(command) is not int or type(request) is not dict or not _uint(now, minimum=1):
        return None
    try:
        if command == 14118:
            if set(request) != {"item_list"}:
                return None
            items = _normalize_items(request["item_list"], require_sorted=False)
            _refund_amount(items)
            transaction = {
                "kind": "module_material_resolve",
                "target_id": _TARGET_ID,
                "items": items,
                "timestamp": now,
            }
        elif command == 14116:
            if (set(request) != {"hero_id"}
                    or not _uint(request.get("hero_id"), minimum=1)
                    or request["hero_id"] not in _MODULE_UPGRADE_ROWS):
                return None
            transaction = {
                "kind": "weapon_module_upgrade",
                "target_id": request["hero_id"],
                "items": [],
                "timestamp": now,
            }
        else:
            return None
        validate_intent(transaction)
        return transaction
    except (ValueError, OverflowError):
        return None


def _read_materials(values: object) -> tuple[dict, list[dict], dict[int, dict]]:
    provider = values.get(17009) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("material-provider-missing-or-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict
                or set(row) not in (_MATERIAL_FIELDS, _MATERIAL_FIELDS_WITH_EXPIRY)
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or row["id"] in by_id):
            _fail("material-row-invalid")
        by_id[row["id"]] = row
    return provider, rows, by_id


def _read_permanent_material(by_id: dict[int, dict], item_id: int) -> dict:
    row = by_id.get(item_id)
    if type(row) is not dict:
        _fail("material-missing")
    if "time_valid" in row and row["time_valid"] != 0:
        _fail("material-timed")
    return row


def _read_currencies(values: object) -> tuple[dict, list[dict], dict[int, dict]]:
    provider = values.get(15009) if type(values) is dict else None
    rows = provider.get("currency_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("currency-provider-missing-or-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict or set(row) != _MATERIAL_FIELDS
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or row["id"] in by_id):
            _fail("currency-row-invalid")
        by_id[row["id"]] = row
    return provider, rows, by_id


def _module_hero_rows(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("hero-list-invalid")
    rows: dict[int, dict] = {}
    for row in own["hero_info_list"]:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, minimum=1) or hero_id in rows:
            _fail("hero-state-invalid")
        rows[hero_id] = row
    return rows


def _module_costs(hero_id: int, current_level: int) -> dict[int, int]:
    rows = _MODULE_UPGRADE_ROWS.get(hero_id)
    if rows is None or not _uint(current_level) or current_level > 2:
        _fail("upgrade-config-or-level-invalid")
    costs: dict[int, int] = {}
    for row in rows[0][current_level]:
        if (type(row) not in (tuple, list) or len(row) != 2
                or not _uint(row[0], minimum=1) or not _uint(row[1], minimum=1)):
            _fail("upgrade-cost-config-invalid")
        item_id, amount = row
        total = costs.get(item_id, 0) + amount
        if total > UINT32_MAX:
            _fail("upgrade-cost-overflow")
        costs[item_id] = total
    return costs


def _read_stage_clear_times(values: object) -> dict[int, int]:
    provider = values.get(24009) if type(values) is dict else None
    rows = provider.get("user_chapter_list", []) if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("stage-provider-missing-or-invalid")
    by_id: dict[int, int] = {}
    for row in rows:
        if type(row) is not dict or not _uint(row.get("id"), minimum=1):
            _fail("stage-row-invalid")
        stage_id = row["id"]
        clear_times = row.get("clear_times", 0)
        if not _uint(clear_times) or stage_id in by_id:
            _fail("stage-row-invalid")
        by_id[stage_id] = clear_times
    return by_id


def _read_history_values(values: object) -> dict[int, int]:
    provider = values.get(51001) if type(values) is dict else None
    rows = provider.get("data_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("history-provider-missing-or-invalid")
    by_id: dict[int, int] = {}
    uint64_max = 0xFFFFFFFFFFFFFFFF
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), minimum=1)
                or type(row.get("data")) is not int
                or not 0 <= row["data"] <= uint64_max
                or row["id"] in by_id):
            _fail("history-row-invalid")
        by_id[row["id"]] = row["data"]
    return by_id


def _condition_reached(
    condition_id: int,
    hero_row: dict,
    base: dict,
    own: dict,
    values: dict,
) -> bool:
    configured = _MODULE_CONDITION_RULES.get(condition_id)
    if configured is None:
        _fail("upgrade-condition-config-missing")
    condition_type, params = configured
    if condition_type == 1001:
        level = base.get("level")
        if not _uint(level, minimum=1):
            _fail("condition-hero-level-invalid")
        return level >= params[0]
    if condition_type == 1003:
        star = base.get("star")
        if not _uint(star):
            _fail("condition-hero-star-invalid")
        return star >= params[0] * 100
    if condition_type == 1004:
        clear_times = hero_row.get("clear_times", 0)
        if not _uint(clear_times):
            _fail("condition-proficiency-invalid")
        return min(clear_times, 100) >= params[0]
    if condition_type == 1007:
        weapon = base.get("weapon")
        if type(weapon) is not dict:
            _fail("condition-weapon-missing")
        try:
            level = growth._weapon_level(weapon.get("exp"))
        except ValueError:
            _fail("condition-weapon-exp-invalid")
        return level >= params[0]
    if condition_type == 5001:
        ontology_id = params[0]
        plot_ids = _ONTOLOGY_PLOT_IDS.get(ontology_id)
        archives = own.get("archives")
        if plot_ids is None:
            _fail("condition-ontology-config-missing")
        if archives is None:
            return False
        if type(archives) is not list or len(archives) > 100000:
            _fail("condition-archive-provider-invalid")
        archive_rows: dict[int, dict] = {}
        for row in archives:
            archive_id = row.get("archive_id") if type(row) is dict else None
            if not _uint(archive_id, minimum=1) or archive_id in archive_rows:
                _fail("condition-archive-row-invalid")
            archive_rows[archive_id] = row
        archive = archive_rows.get(ontology_id)
        if archive is None:
            return False
        video_list = archive.get("video_list", [])
        if type(video_list) is not list or any(not _uint(item, minimum=1) for item in video_list):
            _fail("condition-archive-video-list-invalid")
        return set(plot_ids).issubset(video_list)
    if condition_type in {1011, 5002}:
        stage_clear_times = _read_stage_clear_times(values)
        return stage_clear_times.get(params[0], 0) >= 1
    if condition_type == 5003:
        history_values = _read_history_values(values)
        required = params[2]
        # P08Support reads HistoryData by ConditionCfg.id, not params[1].
        return history_values.get(condition_id, 0) >= required
    _fail("upgrade-condition-type-unsupported")


def _preview_upgrade(
    projector: "Projector",
    transaction: object,
    own: object,
    values: object,
    *,
    task_only: bool = False,
) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
    validate_intent(transaction)
    if transaction["kind"] != "weapon_module_upgrade":
        _fail("upgrade-intent-kind-invalid")
    if type(own) is not dict or type(values) is not dict:
        _fail("upgrade-projection-invalid")
    hero_id = transaction["target_id"]
    hero_row = _module_hero_rows(own).get(hero_id)
    if hero_row is None or type(hero_row.get("unlock")) is not int or hero_row["unlock"] != 1:
        _fail("upgrade-hero-not-owned")
    assignment = hero_row.get("weapon_module_assignment", 0)
    if not _uint(assignment) or assignment <= 0:
        _fail("upgrade-assignment-required")
    base = hero_row.get("hero_base_info")
    if type(base) is not dict or base.get("id") != hero_id:
        _fail("upgrade-hero-base-invalid")
    current_level = base.get("weapon_module_level", 0)
    if not _uint(current_level) or current_level > 3:
        _fail("upgrade-module-level-invalid")
    if current_level >= 3:
        _fail("upgrade-module-level-cap")
    if not task_only:
        condition_ids = _MODULE_UPGRADE_ROWS[hero_id][1][current_level]
        for condition_id in condition_ids:
            if not _condition_reached(condition_id, hero_row, base, own, values):
                _fail("upgrade-condition-not-met")
    costs = _module_costs(hero_id, current_level)
    candidate_own = deepcopy(own)
    candidate_hero = _module_hero_rows(candidate_own)[hero_id]
    candidate_hero["hero_base_info"]["weapon_module_level"] = current_level + 1
    return copy(projector), candidate_own, costs, {}


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets: dict[str, set[int]] = {}
    try:
        if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
            return {}
        _read_materials(values)
        targets["module_material_resolve"] = {_TARGET_ID}
    except (ValueError, OverflowError, OSError):
        pass
    try:
        if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
            return targets
        heroes = _module_hero_rows(values[PROVIDER_COMMAND])
        # Capability is tied to a configured hero row's presence. Runtime
        # unlock, assignment, level and condition gates are checked on apply.
        eligible = set(heroes).intersection(_MODULE_UPGRADE_ROWS)
        if eligible:
            targets["weapon_module_upgrade"] = eligible
    except (ValueError, OverflowError, OSError):
        pass
    return targets


def _preview(projector: "Projector", transaction: object, own: object,
             values: object) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict:
        _fail("projection-invalid")
    _provider, _rows, material_by_id = _read_materials(values)
    refund = _refund_amount(transaction["items"])
    costs: dict[int, int] = {}
    for item in transaction["items"]:
        row = _read_permanent_material(material_by_id, item["id"])
        if row["num"] < item["num"]:
            _fail("input-insufficient")
        costs[item["id"]] = item["num"]
    output = material_by_id.get(_OUTPUT_ITEM_ID)
    if output is not None and "time_valid" in output and output["time_valid"] != 0:
        _fail("output-material-timed")
    return copy(projector), deepcopy(own), costs, {_OUTPUT_ITEM_ID: refund}


class Projector:
    """Stateless replay projector for module resolve and upgrade intents."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object | None = None):
        # HeroData (14009) is not owned by this transaction; keep an explicit
        # empty overlay so neither render path can shadow the provider.
        self._provider = None

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        if (type(transaction) is dict
                and transaction.get("kind") == "weapon_module_upgrade"):
            return _preview_upgrade(self, transaction, own, values)
        return _preview(self, transaction, own, values)

    def preview_for_tasks(
        self,
        transaction: object,
        own: object,
        values: object,
        *,
        shared: bool = True,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        if (type(transaction) is dict
                and transaction.get("kind") == "weapon_module_upgrade"):
            return _preview_upgrade(self, transaction, own, values, task_only=True)
        return _preview(self, transaction, own, values)

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("wallet-invalid")
        if (type(transaction) is dict
                and transaction.get("kind") == "weapon_module_upgrade"):
            _trial, candidate_own, costs, _rewards = _preview_upgrade(
                self, transaction, own, values,
            )
            _material_provider, _material_rows, material_by_id = _read_materials(values)
            _currency_provider, _currency_rows, currency_by_id = _read_currencies(values)
            next_balances, next_sources = dict(balances), dict(sources)
            for item_id, current in next_balances.items():
                if (not _uint(item_id, minimum=1) or not _uint(current)
                        or type(next_sources[item_id]) is not int
                        or next_sources[item_id] not in _ALLOWED_WALLET_SOURCES):
                    _fail("wallet-invalid")
            for item_id in sorted(costs):
                provider_id = 15009 if item_id == 2 else 17009
                provider_rows = currency_by_id if provider_id == 15009 else material_by_id
                has_balance, has_source = item_id in next_balances, item_id in next_sources
                if has_balance != has_source:
                    _fail("upgrade-wallet-item-source-missing")
                if has_source and next_sources[item_id] != provider_id:
                    _fail("upgrade-wallet-item-source-conflict")
                provider_row = provider_rows.get(item_id)
                if provider_row is not None:
                    if provider_id == 17009 and "time_valid" in provider_row and provider_row["time_valid"] != 0:
                        _fail("upgrade-material-timed")
                    if has_balance and next_balances[item_id] != provider_row["num"]:
                        _fail("upgrade-wallet-provider-conflict")
                    if not has_balance and provider_row["num"] != 0:
                        _fail("upgrade-wallet-item-source-missing")
                elif has_balance and next_balances[item_id] != 0:
                    _fail("upgrade-wallet-provider-missing")
                current = next_balances.get(item_id, 0)
                if not _uint(current) or current < costs[item_id]:
                    _fail("upgrade-cost-insufficient")
                next_balances[item_id] = current - costs[item_id]
                next_sources[item_id] = provider_id
            # Commit detached hero state and both wallet maps only after every
            # condition, provider row, source and balance has been validated.
            own.clear()
            own.update(candidate_own)
            balances.clear()
            balances.update(next_balances)
            sources.clear()
            sources.update(next_sources)
            return []
        _trial, _candidate_own, costs, rewards = _preview(self, transaction, own, values)
        _provider, _rows, material_by_id = _read_materials(values)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, current in next_balances.items():
            if (not _uint(item_id, minimum=1) or not _uint(current)
                    or type(next_sources[item_id]) is not int
                    or next_sources[item_id] not in _ALLOWED_WALLET_SOURCES):
                _fail("wallet-invalid")

        touched = set(costs) | set(rewards)
        for item_id in touched:
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("wallet-item-source-missing")
            if has_source and next_sources[item_id] != 17009:
                _fail("wallet-item-source-conflict")
            provider_row = material_by_id.get(item_id)
            if provider_row is not None:
                if "time_valid" in provider_row and provider_row["time_valid"] != 0:
                    _fail("material-timed")
                if has_balance and next_balances[item_id] != provider_row["num"]:
                    _fail("wallet-item-provider-conflict")
                if not has_balance and provider_row["num"] != 0:
                    _fail("wallet-item-source-missing")
            elif has_balance and next_balances[item_id] != 0:
                _fail("wallet-item-provider-missing")

        for item_id, amount in sorted(costs.items()):
            if item_id not in next_balances or item_id not in next_sources:
                _fail("wallet-input-missing")
            if next_sources[item_id] != 17009:
                _fail("wallet-input-source-conflict")
            _read_permanent_material(material_by_id, item_id)
            if next_balances[item_id] < amount:
                _fail("wallet-input-insufficient")
            next_balances[item_id] -= amount

        for item_id, amount in sorted(rewards.items()):
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("wallet-output-source-missing")
            if has_source and next_sources[item_id] != 17009:
                _fail("wallet-output-source-conflict")
            provider_row = material_by_id.get(item_id)
            if provider_row is not None:
                if "time_valid" in provider_row and provider_row["time_valid"] != 0:
                    _fail("output-material-timed")
                if has_balance and next_balances[item_id] != provider_row["num"]:
                    _fail("wallet-output-provider-conflict")
                if not has_balance and provider_row["num"] != 0:
                    _fail("wallet-output-source-missing")
            elif has_balance and next_balances[item_id] != 0:
                _fail("wallet-output-provider-missing")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or amount > UINT32_MAX - current:
                _fail("wallet-output-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = 17009

        reward_rows = [
            {"id": item_id, "num": amount} for item_id, amount in sorted(rewards.items())
        ]
        # All validation is complete; publish only wallet maps. The own hero
        # provider, provider overlay, transaction projector and input values
        # remain untouched.
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_rows

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "NO_TASK_EFFECT", "NOTIFY_HERO",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "REPLAY_KEY", "RESULT_ONLY_RESPONSE",
    "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256", "TASK_TRANSACTION_KINDS",
    "TRANSACTION_KINDS",
    "Projector", "allowed_targets", "make_transaction", "validate_intent",
]
