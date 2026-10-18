"""Build the bounded H07 candidate from pinned current-client literal tables.

No Lua is executed and no account or captured protobuf payload is consumed.
The output is a static candidate for a native trial, never hall acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.research.current_config_tables import plain, read_constant_return

BUNDLE = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
TUPLE = {"app": 307, "resource": 321, "version": "5.3.1"}
ASSETS = {
    "HeroCfg.lua": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "SkinCfg.lua": "e29292d1d3511d95e979c4aaea327b142da778da68d1a8bf6fb0af9e44a1fa6e",
    "HeroStarCfg.lua": "21f73325a9622577d2dc20a48e2edaf45319c5226be50dd8226b9b0155a56f3d",
    "GuideBaseCfg.lua": "d4c55011c101d3c0fb9207d52e59e4a460633c7e877293556ef94b7e13e8ce94",
}
TASK_ASSETS = {
    "AssignmentCfg.lua": "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612",
    "AssignmentCfg2.lua": "476f74d0321b9e45fc905b0c0496430ae32db128cc9e8c6c734ad815e35881fb",
    "ActivityConst.lua": "37a1a164f94c758ed31b76b441545dbb034cf644045d96bbb5509ec523a6de2a",
    "ChapterClientCfg.lua": "36cf7522d91b6213ca291b3a0c89a7e8999f97804eaf24a6a598c8127065b281",
}
TASK_GROUPS = (
    ("ACTIVITY_WULO_VEHICLE_BALL_MAIN", 4243101, 50101001, 4),
)
QWORLD_ASSETS = {
    "QWorldData.lua": "4b0b75876d9505677e5ad64caa44bddf99f2389f781b72ba9dc1b9190ec1814a",
    "QWorldAction.lua": "d37146ac5107407a41607dc3bd68b2955009488e55bd0fd247200283c890135d",
    "GuideTool.lua": "3038cbdf2a100312e804833761500d4d9a5fb4d04e0d2529656ec3253c167174",
}
PROFILE_ASSETS = {
    "PlayerData.lua": "92a08572c3e413bc7ffa539489ceca92ea35a7a8c12503e2d66180510b6f9d4c",
    "PlayerAction.lua": "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834",
    "MainHomeView.lua": "b3ed5b4d0a7f3385aa076d4ec36d3e5a434284ff50ace5f0795c4465cd8c1149",
}
ITEMS = (
    (10503, "p10_pb.sc_10503", "clock.refresh", "Establish current server clock and the next refresh boundaries before consumers initialize."),
    (23009, "p23_pb.sc_23009", "seed.player", "Supply generated local nickname, one hero and zero experience/progression."),
    (12009, "p12_pb.sc_12009", "seed.level", "Replace PlayerData userLevel default 10 with the generated level 1."),
    (12001, "p12_pb.sc_12001", "seed.story", "Initialize an empty story list without claiming story completion."),
    (12011, "p12_pb.sc_12011", "seed.guides", "Suppress only unconditional guide 501, whose first step enters tutorial stage 1030001."),
    (12111, "p12_pb.sc_12111", "seed.weak_guides", "Initialize an empty weak guide list without marking unrelated guides finished."),
    (15009, "p15_pb.sc_15009", "seed.currency", "Initialize empty currency holdings with a current recovery timestamp; no resource grant."),
    (14009, "p14_pb.sc_14009", "seed.hero", "Initialize the single current-config starter hero and its base skill/skin/trust structure."),
    (10201, "p10_pb.sc_10201", "clock.initialize", "Release OnRequestGameData only after the preceding providers have encoded successfully."),
)
CONSUMERS = {
    10503: "PlayerAction.lua proto123 Bind @17973,FNEW @17977 -> proto3 clock initialization",
    23009: "PlayerAction.lua proto123 Bind @18221,FNEW @18225 -> proto14 player state",
    12009: "PlayerAction.lua proto123 Bind @18333,FNEW @18337 -> proto18 user level",
    12001: "PlayerAction.lua proto123 Bind @18277,FNEW @18281 -> proto16 story state",
    12011: "NewPlayerGuideAction.lua proto7 Bind @877,FNEW @881 -> proto0 guide state",
    12111: "NewPlayerGuideAction.lua proto7 Bind @905,FNEW @909 -> proto1 weak guide state",
    15009: "CurrencyAction.lua proto17 Bind @2160,FNEW @2164 -> proto2 currency state",
    14009: "HeroAction.lua proto95 Bind @18499,FNEW @18503 -> proto1 hero initialization",
    10201: "LoginAction.lua proto19 expected10201 @8203,callback @8211 -> proto20 timestamp @8349,home @8645,LateInitData @8657",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")


def load_assets(root, *, version=1):
    expected = {**ASSETS, **(TASK_ASSETS if version >= 2 else {})}
    code_assets = {**(QWORLD_ASSETS if version >= 3 else {}), **(PROFILE_ASSETS if version >= 4 else {})}
    result, references = {}, {}
    for manifest_path in sorted(root.glob("current-assets-*/manifest.json")):
        if manifest_path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("asset manifest limit")
        manifest = json.loads(manifest_path.read_bytes())
        if manifest.get("source_sha256") != BUNDLE or manifest.get("lua_executed") is not False:
            raise ValueError("asset extraction origin")
        for row in manifest["assets"]:
            if not row["found"]:
                continue
            name = row["name"]
            if name not in (*expected, *code_assets, "GuideStepCfg.lua"):
                continue
            path = manifest_path.parent / (name + ".bytes")
            if path.stat().st_size > 16 * 1024 * 1024:
                raise ValueError("asset byte limit")
            raw = path.read_bytes()
            digest = sha(raw)
            pinned = expected.get(name, code_assets.get(name))
            if digest != row["sha256"] or (pinned is not None and digest != pinned):
                raise ValueError("asset content hash")
            if name in references and references[name]["sha256"] != digest:
                raise ValueError("inconsistent asset copies")
            if name not in code_assets:
                result[name] = plain(read_constant_return(name, raw))
            references[name] = {key: row[key] for key in ("sha256", "bytes", "entry_name", "path_id", "object_byte_start")}
    if set(result) != {*expected, "GuideStepCfg.lua"}:
        raise ValueError("required current configuration assets missing")
    if not set(code_assets).issubset(references):
        raise ValueError("required current consumer assets missing")
    return result, references


def build(root, session_digest, *, version=1):
    if type(version) is not int or version not in (1, 2, 3, 4):
        raise ValueError("candidate version")
    if re.fullmatch(r"[0-9a-f]{64}", session_digest) is None:
        raise ValueError("session digest")
    tables, references = load_assets(root, version=version)
    hero = tables["HeroCfg.lua"]["1084"]
    skin = tables["SkinCfg.lua"]["1084"]
    star = tables["HeroStarCfg.lua"]["100"]
    settings = tables["GameSetting.lua"]
    guide = tables["GuideBaseCfg.lua"]["501"]
    steps = tables["GuideStepCfg.lua"]
    if (hero["id"] != 1084 or hero["unlock_star"] != 100 or hero["rare"] != 1
            or skin["hero"] != 1084 or skin["skin_level"] != 0
            or star["star"] != 1 or star["phase"] != 0):
        raise ValueError("starter current configuration mismatch")
    skills = hero["skills"]
    if skills != [1084101, 1084201, 1084202, 1084203, 1084209, 1084305]:
        raise ValueError("starter skills mismatch")
    if (501 not in tables["GuideBaseCfg.lua"]["all"] or guide["open_condition"] != {}
            or guide["is_no_home"] is not True or guide["skip_condition"] != [["stage", 1030001]]
            or guide["steps"] != [50101, 50102]
            or steps["50101"]["type"] != "EnterStage" or steps["50101"]["params"] != [1030001]
            or steps["50102"]["type"] != "WaitBattleResult"):
        raise ValueError("minimal guide necessity mismatch")
    if settings["refresh_time1"]["value"] != [[5, 0, 0]] or settings["home_sence_default"]["value"] != [6000, 6100]:
        raise ValueError("clock or default scene mismatch")
    hypotheses = [
        "One generated local hero 1084 is sufficient for the first hall trial; this is not an official entitlement snapshot.",
        "Only guide 501 is marked complete to prevent an unconditional tutorial battle; no stage clear, story or activity completion is granted.",
        "Empty optional collections and current client defaults are adequate until a native failure proves another provider necessary.",
        "UTC+8 refresh scheduling at 05:00 follows current GameSetting; weekly/monthly rollover remains a native-trial hypothesis.",
    ]
    content = {
        "format_version": 1, "tuple": TUPLE,
        "source": {"bundle_sha256": BUNDLE, "assets": {name: row["sha256"] for name, row in references.items()}},
        "starter": {"hero_id": 1084, "skin_id": 1084, "star": 100, "scene_id": 6000,
                    "skill_ids": skills, "trust": {"level": 0, "exp": 0, "mood": 1}},
        "guide_policy": {"completed": [501], "weak_completed": []},
        "clock": {"timezone_offset_minutes": 480, "daily_refresh_hour": 5}, "hypotheses": hypotheses,
    }
    seed = {
        "format_version": 1, "tuple": TUPLE, "origin": "generated-local-minimal-hall-seed",
        "session_config_sha256": session_digest,
        "player": {"nick": "AGLocalLab", "total_exp": 0, "plot_progress": 0, "original_level": 1},
        "hero_id": 1084, "completed_guides": [501], "weak_completed_guides": [], "story_list": [], "currency_list": [],
    }
    selected_items = list(ITEMS)
    if version >= 2:
        constants = tables["ActivityConst.lua"]
        assignments = tables["AssignmentCfg.lua"]
        assignment_extension = tables["AssignmentCfg2.lua"]
        chapters = tables["ChapterClientCfg.lua"]
        resident_children = {chapters[str(cid)]["activity_id"] for cid in chapters["get_id_list_by_toggle"]["8"]}
        task_ids = []
        for name, activity, first, count in TASK_GROUPS:
            expected = list(range(first, first + count))
            if (constants[name] != activity or activity not in resident_children
                    or assignments["get_id_list_by_activity_id"][str(activity)] != expected
                    or any((assignments.get(str(task_id)) or assignment_extension.get(str(task_id), {})).get("activity_id") != activity for task_id in expected)
                    or any((assignments.get(str(task_id)) or assignment_extension.get(str(task_id), {})).get("need", 0) <= 0 for task_id in expected)):
                raise ValueError("resident task dependency mismatch")
            task_ids.extend(expected)
        if len(task_ids) != 4 or task_ids != sorted(set(task_ids)):
            raise ValueError("resident task dependency scope")
        content["format_version"] = seed["format_version"] = 2
        content["resident_tasks"] = {"activity_ids": [row[1] for row in TASK_GROUPS], "task_ids": task_ids}
        seed["task_list"] = [{"id": task_id, "progress": 0, "complete_flag": 0, "expired_timestamp": 0} for task_id in task_ids]
        hypotheses.append("Only the four Wulo vehicle-ball tasks dereferenced without a nil guard by GetResidentActFinishState are initialized; every task remains at zero progress and uncompleted.")
        selected_items[2] = (12009, "p12_pb.sc_12009", "seed.level", "Set originalLevel to 1; displayed userLevel is derived from the preceding zero total_exp.")
        selected_items.insert(-1, (28001, "p28_pb.sc_28001", "seed.resident_tasks", "Populate the four current Wulo vehicle-ball task records required by the observed LateInitData nil dereference, without completion or reward grants."))
    if version >= 3:
        qworld_guide = tables["GuideBaseCfg.lua"]["117"]
        if (qworld_guide["steps"] != [11701, 11702, 11703]
                or ["qworldFunction", 111010101] not in qworld_guide["open_condition"]):
            raise ValueError("qworld guide dependency mismatch")
        content["format_version"] = seed["format_version"] = 3
        content["qworld_functions"] = {"unlocked_ids": []}
        seed["qworld_unlocked_functions"] = []
        hypotheses.append("An empty 28837 sys_id_list initializes the QWorld function collection read during guide checks; it unlocks no function and its native acceptance remains unconfirmed.")
        selected_items.insert(-1, (28837, "p28_pb.sc_28837", "seed.qworld_functions", "Initialize the empty unlocked-function collection required by the observed GuideTool qworldFunction nil dereference; unlock no function and complete no additional guide."))
    if version == 4:
        current_defaults = {
            "avatar_id": ("profile_avatar_default", 2110841),
            "avatar_frame_id": ("profile_avatar_frame_default", 2001),
            "sticker_background_id": ("sticker_background_default", 4002),
            "card_background_id": ("profile_business_card_default", 8001),
            "chat_bubble_id": ("profile_chat_bubble_default", 9001),
        }
        for _key, (setting, value) in current_defaults.items():
            if settings[setting]["value"] != [value]:
                raise ValueError("profile current defaults mismatch")
        if settings["pure_mode_entry_time"]["value"] != [60, 180, 600]:
            raise ValueError("pure mode timer defaults mismatch")
        defaults = {key: value for key, (_setting, value) in current_defaults.items()}
        defaults["table_setting"] = {"pattern_id": 0, "pattern_scope": 1, "switch_frequency": 1, "entry_time": 1}
        content["format_version"] = seed["format_version"] = 4
        content["profile_defaults"] = defaults
        profile = {name: [] for name in (
            "icon_list", "icon_frame_list", "sticker_show_info", "all_background_list",
            "all_sticker_list", "poster_background_list", "info_list", "today_send_like",
            "information_background_list", "tag_info_list", "used_tag_list", "chat_bubble_list",
            "random_info", "all_foreground_list", "admitted_suit_reaward_list", "game_icon",
            "table_setting_module",
        )}
        profile.update(sign="", heroes=[1084], poster_girl=1084,
                       icon=defaults["avatar_id"], icon_frame=defaults["avatar_frame_id"],
                       sticker_background=defaults["sticker_background_id"], poster_background_id=6000,
                       likes=0, information_background_id=defaults["card_background_id"],
                       chat_bubble=defaults["chat_bubble_id"], table_setting=dict(defaults["table_setting"]))
        seed["profile"] = profile
        hypotheses.append("32009 initializes current default profile, pure-mode tables and selected default scene before MainHomeView; no official profile or additional entitlement is imported.")
        selected_items.insert(8, (32009, "p32_pb.sc_32009", "seed.profile", "Initialize the current player-card and pure-mode data dereferenced before skin selection in MainHomeView, using current GameSetting defaults and one existing starter only."))
    consumers = {**CONSUMERS, 28001: "TaskAction.lua proto19 TaskNetHandler TDUP @5771; proto3 TaskInit @382,assignment_list @386; TaskData2.GetTask proto23 @3960; ChapterResidentTools proto13 .complete_flag @5127",
                 28837: "QWorldAction.lua proto8 Bind28837 @2236,FNEW @2240 -> proto2 InitUnlockFunction @421,CALL @429; QWorldData.lua proto2 sys_id_list @607,unLockFunctionIdList_ @623; proto29 IsUnlockFunction @2135..2151; GuideTool.lua proto6 qworldFunction @3722..3750",
                 32009: "PlayerAction proto123 Bind32009 @18361 -> proto19 -> PlayerCardInit proto67 -> PlayerData proto16 @2863..2891; SetPureModeData proto180 / GetPureModeData proto181; MainHomeView proto46 @16134 and proto59 @20747"}
    items = []
    for command, message, provider, necessity in selected_items:
        item_id = "init-" + str(command)
        items.append({
            "id": item_id, "command": command, "message": message, "trigger": "after_cs_10200",
            "preconditions": ["authenticated", "local_seed_bound"], "after": [row["id"] for row in items],
            "provider": provider, "necessity": necessity,
            "evidence": ["current bundle " + BUNDLE, "current schema 917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
                         consumers[command],
                         "Order is a conservative serial provider order, not proof of necessity; all seed providers must precede OnRequestGameData."],
            "failure": "abort_connection", "fixture": "tests/network/test_h07_initialization.py::test_game_handshake_waits_for_10200_then_returns_complete_ordered_batch",
            "verified_scope": "static_candidate",
        })
    plan = {"format_version": version, "tuple": TUPLE, "plan_id": "531-minimal-hall-probe-v" + str(version),
            "trigger": {"phase": "initialization", "command": 10200, "message": "p10_pb.cs_10200"}, "items": items}
    evidence = {"format_version": 1, "tuple": TUPLE, "bundle_sha256": BUNDLE, "assets": references,
                "builder_sha256": sha(Path(__file__).read_bytes()),
                "literal_reader_sha256": sha((ROOT / "tools/research/current_config_tables.py").read_bytes()),
                "guide_exception": {"id": 501, "reason": "unconditional EnterStage 1030001 then WaitBattleResult",
                                    "stage_clear_granted": False, "completed_unrelated_guides": False},
                "hypotheses": hypotheses, "candidate_version": version,
                "resident_tasks_count": 4 if version >= 2 else 0,
                "lua_executed": False, "captured_payload_replayed": False,
                "official_identity_read": False, "native_trial_passed": False, "hall_passed": False}
    suffix = str(version)
    return {"h07-content-config-v" + suffix + ".json": content, "local-hall-seed-v" + suffix + ".json": seed,
            "h07-login-plan-v" + suffix + ".json": plan, "candidate-provenance-v" + suffix + ".json": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets-root", required=True, type=Path)
    parser.add_argument("--session-config-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--candidate-version", type=int, choices=(1, 2, 3, 4), default=1)
    args = parser.parse_args()
    outputs = build(args.assets_root, args.session_config_sha256, version=args.candidate_version)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, value in outputs.items():
        with (args.output / name).open("xb") as stream:
            stream.write(encode(value))
    print(json.dumps({"static_candidate_created": True, "files": {name: sha(encode(value)) for name, value in outputs.items()}, "hall_passed": False}))


if __name__ == "__main__":
    main()
