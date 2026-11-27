"""Pinned normal-guide IDs recovered from the current CAB GuideBaseCfg."""
from __future__ import annotations

from hashlib import sha256
import json


SOURCE_SHA256 = {
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "GuideBaseCfg.lua": "d4c55011c101d3c0fb9207d52e59e4a460633c7e877293556ef94b7e13e8ce94",
    "GuideData.lua": "92789c6c55e668b568556d5ff3f349d1eec91fa9d708f637d2728edb3d4d7564",
    "GuideManager.lua": "1a98b3d1b1f45d92307f4652adaa6b56c3cf34588cca805aedb81ec1b37f462d",
    "NewPlayerGuideAction.lua": "64af1f26e01cc878d531e4dd9218745aa1ae85ae099c62dd7dbd14423d9f144f",
}

NORMAL_GUIDE_IDS = frozenset({
    11, 13, 21, 22, 27, 28, 29, 35, 36, 37, 41, 46,
    47, 48, 49, 50, 51, 52, 53, 54, 55, 61, 62, 63,
    64, 65, 66, 70, 71, 72, 73, 74, 75, 76, 83, 90,
    91, 92, 94, 95, 96, 97, 98, 99, 101, 102, 103, 104,
    114, 117, 119, 120, 127, 128, 129, 130, 131, 132, 133, 135,
    136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 146, 147,
    148, 149, 150, 151, 152, 153, 154, 155, 158, 159, 160, 161,
    162, 163, 164, 165, 166, 167, 168, 169, 170, 171, 172, 173,
    174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185,
    186, 187, 188, 189, 190, 191, 192, 197, 198, 199, 200, 201,
    202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213,
    214, 215, 216, 217, 218, 219, 220, 221, 222, 223, 224, 225,
    226, 227, 228, 229, 230, 231, 241, 242, 243, 244, 245, 246,
    247, 248, 249, 250, 251, 252, 253, 254, 255, 256, 257, 258,
    259, 260, 261, 262, 263, 264, 265, 266, 271, 272, 273, 274,
    275, 276, 277, 278, 279, 280, 281, 282, 283, 284, 285, 286,
    287, 288, 289, 290, 291, 292, 293, 294, 295, 296, 297, 298,
    299, 300, 301, 302, 303, 304, 305, 306, 307, 308, 309, 310,
    311, 312, 313, 314, 315, 316, 317, 318, 319, 320, 321, 322,
    323, 324, 350, 351, 352, 353, 354, 501, 502, 503, 504, 505,
    506, 507, 508, 509, 510, 511, 512, 513, 514, 515, 516, 517,
    518, 519, 520, 521, 522, 523, 524, 525, 526, 1101, 1301, 2201,
    2451, 2471, 2481, 2501, 3501, 3601, 4601, 6601,
})

RULES_DOCUMENT = {
    "format": 1,
    "source_sha256": SOURCE_SHA256,
    "normal_guide_ids": sorted(NORMAL_GUIDE_IDS),
    "provider_history_limit": 4096,
    "provider_command": 12011,
    "transaction_kind": "normal_guide_finish",
    "request": "p12_pb.cs_12012 {mod_guide_id:uint32}",
    "response": "p12_pb.sc_12013 {result:uint32}",
    "provider_effect": "append only configured completion IDs to mod_guide_list; preserve existing IDs",
    "side_effects": "no wallet, own-role, item, battle, task, reward, or provider-push effect",
    "duplicate": "success without a durable transaction when the seed or replayed provider already contains the ID",
    "client_side_bypasses": "SDK tutorial telemetry and GuideBaseCfg group cooldown remain client-local; the server does not replay them or persist a group timer",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def supports_guide_id(value: object) -> bool:
    return type(value) is int and value in NORMAL_GUIDE_IDS


__all__ = [
    "NORMAL_GUIDE_IDS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SOURCE_SHA256",
    "supports_guide_id",
]
