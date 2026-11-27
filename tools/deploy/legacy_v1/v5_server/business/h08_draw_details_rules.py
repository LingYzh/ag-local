"""Read-only 16018/16019 pool-detail rules from the pinned client config."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from hashlib import sha256
import json
from types import MappingProxyType
from typing import Any


POOL_IDS = (5030601, 5030301, 3000801, 4080101, 10002, 3200901)
POOL_PROBABILITIES = MappingProxyType({
    5030601: (55, 90),
    5030301: (50, 90),
    3000801: (100, 90),
    4080101: (50, 90),
    10002: (0, 0),
    3200901: (100, 90),
})
SOURCE_SHA256 = MappingProxyType({
    "client_bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "DrawPoolCfg.lua.bytes": "bfb46f52b2926b3fe66cf556f10a0c541dc806ab76820de3e5426add8e136639",
    "DrawItemCfg.lua.bytes": "f61d13cf542d2cfde3f6d6055aa92ec81f547aaf28d719195370fcc3674afbc4",
    "schema.json": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "native_capture.pcapng": "a15fb95003dc4442fe44c94f6d3b5d508d182aab0aab36cf1c2229466c5c75bb",
    "native_game_streams.pcapng": "583edb9e0fe52fd85bc7728b3fa45d25fc21a89801918b92acee64dc4c3043d7",
    "native_decoded.json": "6fe9e7c3119e9e4fa18d6bf9b24f6f59407f162f1aaa21fdcf75e1dd70bc39d2",
})


# DrawItemCfg item_id order determines returned item-list order. optional_detail
# is the selectable candidate order; map by item_id instead of assuming equality.
# Starts refer to the corresponding DrawItemCfg.id ranges.
_POOL_ITEM_LAYOUTS = {
    5030601: (2034, 26),
    5030301: (2034, 26),
    3000801: (6001, 7),
    4080101: (1001, 33),
    3200901: (7000, 42),
}
_POOL_DRAW_ITEM_GROUPS = {
    5030601: 102,
    5030301: 102,
    3000801: 103,
    4080101: 101,
    10002: 1001,
    3200901: 104,
}
_DRAW_ITEM_ITEM_IDS_BY_GROUP = {
    101: (1066, 1093, 1058, 1139, 1013, 1032, 1119, 1067, 1024, 1127, 1071,
          1072, 1070, 1199, 1111, 1094, 1138, 1081, 1042, 1041, 1052, 1028,
          1132, 1075, 1076, 1074, 1055, 1049, 1158, 1060, 1061, 1150, 1015),
    102: (1095, 1284, 1197, 1022, 1021, 1020, 1156, 1089, 1248, 1133, 1034,
          1012, 1085, 1073, 1211, 1047, 1083, 1044, 1043, 1194, 1137, 1053,
          1054, 1170, 1077, 1166),
    103: (1199, 1111, 1094, 1041, 1067, 1071, 1028),
    104: (1066, 1093, 1094, 1199, 1058, 1139, 1138, 1013, 1111, 1032, 1041,
          1042, 1119, 1067, 1024, 1028, 1052, 1127, 1132, 1071, 1072, 1070,
          1081, 1074, 1075, 1076, 1158, 1049, 1055, 1060, 1061, 1150, 1015,
          1095, 1284, 1197, 1022, 1021, 1020, 1156, 1089, 1248),
}
_STANDARD_A_ITEM_IDS = tuple(range(3001, 3021))
_STANDARD_B_ITEM_IDS = (*range(5019, 5025), 4001, 4002)
_STANDARD_S_ITEM_IDS = (2510000, 2520000, 2530000, 2540000, 2550000, 2590000)
_STANDARD_S_ITEM_CFG_IDS = tuple(range(5001, 5007))
_STANDARD_A_SELECTION_START = 5007
_STANDARD_B_ONLY_ITEM_IDS = tuple(range(5019, 5025))


def build_response_values(pool_id: object, current_up: object,
                          candidate_ids: object) -> dict | None:
    """Build the successful 16019 values for a known projected UP selection.

    ``candidate_ids`` must be the existing DrawPoolCfg optional_detail sequence
    supplied by h08_draw_queries. Unknown or zero UP semantics stay unavailable.
    """
    if type(pool_id) is not int or pool_id not in POOL_PROBABILITIES:
        return None
    if (type(candidate_ids) is not tuple or not candidate_ids
            or any(type(item_id) is not int or item_id <= 0 for item_id in candidate_ids)
            or len(set(candidate_ids)) != len(candidate_ids)):
        return None
    if type(current_up) is not int or current_up <= 0:
        return None
    if current_up not in candidate_ids:
        return None

    s_up_probability, a_up_probability = POOL_PROBABILITIES[pool_id]
    details = {
        "s_up_probability": s_up_probability,
        "a_up_probability": a_up_probability,
    }
    if pool_id == 10002:
        if (len(candidate_ids) != len(_STANDARD_S_ITEM_IDS)
                or set(candidate_ids) != set(_STANDARD_S_ITEM_IDS)):
            return None
        # This pool uses optional_detail to select its S item and paired A items.
        # Native 16019 has no s_up_item field here, including its observed valid UP.
        selection_index = candidate_ids.index(current_up)
        item_config_index = _STANDARD_S_ITEM_IDS.index(current_up)
        details["s_other_item"] = [_STANDARD_S_ITEM_CFG_IDS[item_config_index]]
        a_start = _STANDARD_A_SELECTION_START + selection_index * 2
        details["a_other_item"] = [a_start, a_start + 1]
        details["b_item"] = list(_STANDARD_B_ONLY_ITEM_IDS)
    else:
        start, count = _POOL_ITEM_LAYOUTS[pool_id]
        group_items = _DRAW_ITEM_ITEM_IDS_BY_GROUP[_POOL_DRAW_ITEM_GROUPS[pool_id]]
        if (len(candidate_ids) != count or len(group_items) != count
                or set(candidate_ids) != set(group_items)):
            return None
        selected_index = group_items.index(current_up)
        selected_item = start + selected_index
        details["s_up_item"] = [selected_item]
        details["s_other_item"] = [
            item_id for item_id in range(start, start + count)
            if item_id != selected_item
        ]
        details["a_other_item"] = list(_STANDARD_A_ITEM_IDS)
        details["b_item"] = list(_STANDARD_B_ITEM_IDS)
    return {"result": 0, "pool_details": details}


def verify_native_exact_codec_bodies(codec: Any,
                                     cases: Iterable[tuple[int, int, Sequence[int], bytes]]) -> list[dict]:
    """Check six captured 16019 protobuf bodies against generated local values.

    Cases are ``(pool_id, current_up, optional_detail, captured_codec_body)``.
    Returned rows contain only public IDs, probabilities, list fingerprints and
    source-body hashes; the captured body itself is never returned.
    """
    if getattr(codec, "schema_sha256", None) != SOURCE_SHA256["schema.json"]:
        raise ValueError("draw-details-schema-hash-mismatch")
    rows = list(cases)
    if len(rows) != len(POOL_IDS) or tuple(row[0] for row in rows) != POOL_IDS:
        raise ValueError("draw-details-native-cases-incomplete")

    report = []
    for pool_id, current_up, candidate_ids, body in rows:
        if type(body) is not bytes:
            raise ValueError("draw-details-native-body-invalid")
        values = build_response_values(pool_id, current_up, tuple(candidate_ids))
        if values is None:
            raise ValueError("draw-details-native-selection-unsupported")
        decoded = codec.decode("p16_pb.sc_16019", body)
        encoded = codec.encode("p16_pb.sc_16019", values)
        if decoded != values or encoded != body:
            raise ValueError("draw-details-native-codec-body-mismatch")

        details = values["pool_details"]
        item_lists = {}
        for field in ("s_up_item", "s_other_item", "a_other_item", "b_item"):
            if field not in details:
                item_lists[field] = {"present": False}
                continue
            item_values = details[field]
            item_lists[field] = {
                "present": True,
                "count": len(item_values),
                "sha256": sha256(json.dumps(
                    item_values, separators=(",", ":"), ensure_ascii=True,
                ).encode("ascii")).hexdigest(),
            }
        report.append({
            "pool_id": pool_id,
            "result": 0,
            "probabilities": {
                "s_up_probability": details["s_up_probability"],
                "a_up_probability": details["a_up_probability"],
            },
            "detail_fields": list(details),
            "item_lists": item_lists,
            "codec_body_bytes": len(body),
            "codec_body_sha256": sha256(body).hexdigest(),
            "exact_codec_body_match": True,
        })
    return report


__all__ = [
    "POOL_IDS", "POOL_PROBABILITIES", "SOURCE_SHA256",
    "build_response_values", "verify_native_exact_codec_bodies",
]
