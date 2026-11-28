"""Safely bind an already prepared local initialization manifest to client DATA.

This module deliberately uses only the standard library. It does not import
the service or client implementation and never opens a settings store for
writing.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import uuid


MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_CONFIG_BYTES = 4096
MAX_PLAN_BYTES = 64 * 1024
MAX_SAVE_BYTES = 256 * 1024
MAX_GUARD_BYTES = 32 * 1024 * 1024
MAX_JSON_DEPTH = 64
REPARSE_POINT_FLAG = 0x400
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z",
    re.ASCII,
)

CURRENT_MODULE_NAMES = frozenset(
    """
    v5_server v5_server.business v5_server.business.h06_session v5_server.network
    v5_server.network.codec v5_server.network.framing
    v5_server.business.h05_tls_base_probe v5_server.business.h05_tls_resources_probe
    v5_server.business.local_sdk_cache_seed v5_server.business.h05_tls_token_probe
    v5_server.business.h05_tls_token_login v5_server.business.h05_tls_mix_login
    v5_server.business.local_mix_identity v5_server.business.h06_local_login
    v5_server.business.h06_local_voice_login v5_server.business.h06_local_authentication
    v5_server.business.h07_initialization v5_server.business.h07_progression
    v5_server.business.h07_account_snapshot v5_server.business.h07_local_initialization
    v5_server.business.h07_daily_sign_rewards v5_server.business.h07_continuous_rewards
    v5_server.business.h07_settings_store v5_server.business.h07_navigation
    v5_server.business.h07_archive_texts v5_server.business.h07_trust_gifts
    v5_server.business.h07_role_transactions v5_server.business.h07_favor_gifts
    v5_server.business.h07_role_stories v5_server.business.h07_role_collections
    v5_server.business.h07_role_archive_rules v5_server.business.h07_task_rewards
    v5_server.business.h07_local_resources v5_server.business.h07_station_shop
    v5_server.business.h07_character_growth v5_server.business.h07_character_growth_rules
    v5_server.business.h07_passport v5_server.business.h07_mail_attachments
    v5_server.business.h07_client_guides
    v5_server.business.h07_equipment v5_server.business.h07_equipment_rules
    v5_server.business.h07_servants v5_server.business.h07_servants_rules
    v5_server.business.h07_gear_rpc
    v5_server.business.h07_station v5_server.business.h07_station_rules
    v5_server.business.h07_equipment_enchant v5_server.business.h07_equipment_enchant_rules
    v5_server.business.h07_chips v5_server.business.h07_chips_rules
    v5_server.business.h07_astrolabe v5_server.business.h07_astrolabe_rules v5_server.business.h07_mimir_plans v5_server.business.h07_equipment_plans v5_server.business.h07_formations v5_server.business.h07_formations_rules v5_server.business.h07_battle_target
    """.split()
)
PRE_SEIZURE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_MODULE_NAMES = PRE_SEIZURE_MODULE_NAMES | frozenset(
    {
        "v5_server.business.h08_seizure_rewards",
        "v5_server.business.h08_seizure_rules",
    }
)
PRE_BATTLE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_BATTLE_MODULE_NAMES = frozenset(
    {
        "v5_server.network.battle_wire",
        "v5_server.network.battle_report",
        "v5_server.network.battle_channel",
        "v5_server.network.battle_endpoint",
        "v5_server.business.h08_battle_session",
        "v5_server.business.h08_battle_player",
        "v5_server.business.h08_seizure_battle",
    }
)
CURRENT_MODULE_NAMES = PRE_BATTLE_MODULE_NAMES | CURRENT_BATTLE_MODULE_NAMES
PRE_STORY_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_STORY_MODULE_NAMES = frozenset(
    {
        "v5_server.business.h08_story_rules",
        "v5_server.business.h08_story_replay",
    }
)
PRE_PROLOGUE_MODULE_NAMES = PRE_STORY_MODULE_NAMES | CURRENT_STORY_MODULE_NAMES
CURRENT_PROLOGUE_MODULE_NAMES = frozenset(
    {"v5_server.business.h08_prologue_rules"}
)
PRE_EXPIRED_MODULE_NAMES = PRE_PROLOGUE_MODULE_NAMES | CURRENT_PROLOGUE_MODULE_NAMES
CURRENT_EXPIRED_MATERIALS_MODULE_NAMES = frozenset(
    {"v5_server.business.h08_expired_materials"}
)
CURRENT_MODULE_NAMES = PRE_EXPIRED_MODULE_NAMES | CURRENT_EXPIRED_MATERIALS_MODULE_NAMES
PRE_MAINLINE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_MAINLINE_MODULE_NAMES = frozenset({
    "v5_server.business.h08_chapter_rewards", "v5_server.business.h08_battle_preferences",
})
CURRENT_MODULE_NAMES = PRE_MAINLINE_MODULE_NAMES | CURRENT_MAINLINE_MODULE_NAMES
PRE_CAPTURED_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_CAPTURED_MODULE_NAMES = frozenset({
    "v5_server.business.h08_resource_battles",
    "v5_server.business.h08_resource_battle_rules",
    "v5_server.business.h08_resource_battle_rpc",
    "v5_server.business.h08_captured_queries",
})
CURRENT_SELECTION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_captured_selections",
})
CURRENT_MODULE_NAMES = (
    PRE_CAPTURED_MODULE_NAMES | CURRENT_CAPTURED_MODULE_NAMES | CURRENT_SELECTION_MODULE_NAMES
)
PRE_RANDOM_COMPAT_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_RANDOM_COMPAT_MODULE_NAMES = frozenset(
    {
        "v5_server.business.h08_equip_battle_rules",
        "v5_server.business.h08_equip_battles",
        "v5_server.business.h08_joint_rotation",
    }
)
CURRENT_MODULE_NAMES = PRE_RANDOM_COMPAT_MODULE_NAMES | CURRENT_RANDOM_COMPAT_MODULE_NAMES
PRE_PROFILE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_PROFILE_MODULE_NAMES = frozenset({
    "v5_server.business.h08_profile",
})
CURRENT_MODULE_NAMES = PRE_PROFILE_MODULE_NAMES | CURRENT_PROFILE_MODULE_NAMES
PRE_GM_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_GM_MODULE_NAMES = frozenset({
    "v5_server.business.h08_gm",
})
CURRENT_MODULE_NAMES = PRE_GM_MODULE_NAMES | CURRENT_GM_MODULE_NAMES
PRE_STORY_CHAT_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_STORY_CHAT_MODULE_NAMES = frozenset({
    "v5_server.business.h08_story_chat",
})
CURRENT_MODULE_NAMES = PRE_STORY_CHAT_MODULE_NAMES | CURRENT_STORY_CHAT_MODULE_NAMES
PRE_HALL_INTERACTION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_HALL_INTERACTION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_hall_interaction",
})
CURRENT_MODULE_NAMES = PRE_HALL_INTERACTION_MODULE_NAMES | CURRENT_HALL_INTERACTION_MODULE_NAMES
PRE_MAIL_CATALOG_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_MAIL_CATALOG_MODULE_NAMES = frozenset({
    "v5_server.business.h08_mail_catalog",
})
CURRENT_MODULE_NAMES = PRE_MAIL_CATALOG_MODULE_NAMES | CURRENT_MAIL_CATALOG_MODULE_NAMES
PRE_ITEM_USE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_ITEM_USE_MODULE_NAMES = frozenset({
    "v5_server.business.h08_item_use",
})
CURRENT_MODULE_NAMES = PRE_ITEM_USE_MODULE_NAMES | CURRENT_ITEM_USE_MODULE_NAMES
PRE_BUSINESS_EXPANSION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_BUSINESS_EXPANSION_MODULE_NAMES = frozenset(
    {
        "v5_server.business.h08_draw_queries",
        "v5_server.business.h08_achievement_rules",
        "v5_server.business.h08_achievement",
        "v5_server.business.h08_weekly_mode_rules",
        "v5_server.business.h08_weekly_modes",
        "v5_server.business.h08_daily_shop_rules",
        "v5_server.business.h08_daily_shop",
    }
)
CURRENT_MODULE_NAMES = PRE_BUSINESS_EXPANSION_MODULE_NAMES | CURRENT_BUSINESS_EXPANSION_MODULE_NAMES
PRE_SAMPLE_COMPLETION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_SAMPLE_COMPLETION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_configured_shop_rules",
    "v5_server.business.h08_configured_shop",
    "v5_server.business.h08_item_grant_rules",
    "v5_server.business.h08_item_grants",
})
CURRENT_MODULE_NAMES = PRE_SAMPLE_COMPLETION_MODULE_NAMES | CURRENT_SAMPLE_COMPLETION_MODULE_NAMES
PRE_REMAINING_CATALOG_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_REMAINING_CATALOG_MODULE_NAMES = frozenset({
    "v5_server.business.h08_polyhedron_redpoint",
})
CURRENT_MODULE_NAMES = PRE_REMAINING_CATALOG_MODULE_NAMES | CURRENT_REMAINING_CATALOG_MODULE_NAMES
CURRENT_AUTHENTICATION_HANDLERS = (
    10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012, 38014,
    38016, 32054, 14042, 14102, 32044, 14046, 32016, 30002, 30008, 30020,
    30014, 30022, 14106, 14108, 12002, 14104, 73020, 73016, 11010, 34024,
    73012, 73014, 14100, 52004, 52014, 71106, 71108, 71114, 28010, 28014,
    28016, 12046, 15016, 17012, 67012, 20012, 30004, 14036, 46018, 14030,
    14044, 34030, 34032, 34036, 12112, 14014, 46016, 34034, 14120,
    13012, 13014, 13016, 13022, 13058, 46012, 46014, 46020, 46034,
    67002, 67004, 67006, 67008, 67010, 13028, 13030, 13032, 13034,
    13044, 13046, 13052, 13060, 50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004,
)
PRE_SEIZURE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_SEIZURE_AUTHENTICATION_HANDLERS, 35014)
PRE_BATTLE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_BATTLE_AUTHENTICATION_HANDLERS,
    54030,
    54032,
    54300,
)
PRE_STORY_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_STORY_AUTHENTICATION_HANDLERS, 54034)
PRE_PROLOGUE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
PRE_EXPIRED_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_EXPIRED_AUTHENTICATION_HANDLERS, 17018)
PRE_MAINLINE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_MAINLINE_AUTHENTICATION_HANDLERS, 24014, 13054)
PRE_CAPTURED_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CAPTURED_AUTHENTICATION_HANDLERS = (54038, 15024, 19030, 32042, 56002)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_CAPTURED_AUTHENTICATION_HANDLERS,
    *CAPTURED_AUTHENTICATION_HANDLERS,
)
CAPTURED_SELECTION_AUTHENTICATION_HANDLERS = (44016, 44024)
CURRENT_AUTHENTICATION_HANDLERS = (
    *CURRENT_AUTHENTICATION_HANDLERS,
    *CAPTURED_SELECTION_AUTHENTICATION_HANDLERS,
)
PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS,
    42004,
    42002,
)
PRE_RANK_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_RANK_AUTHENTICATION_HANDLERS, 69002)
PRE_PROFILE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
PROFILE_AUTHENTICATION_HANDLERS = (
    32012, 32014, 32032, 32034, 32114, 32116, 32120,
)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_PROFILE_AUTHENTICATION_HANDLERS,
    *PROFILE_AUTHENTICATION_HANDLERS,
)
PRE_GM_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
GM_AUTHENTICATION_HANDLERS = (32038, 32056, 19034)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_GM_AUTHENTICATION_HANDLERS,
    *GM_AUTHENTICATION_HANDLERS,
)
PRE_STORY_CHAT_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
STORY_CHAT_AUTHENTICATION_HANDLERS = (91002, 91006, 91014, 91016)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_STORY_CHAT_AUTHENTICATION_HANDLERS,
    *STORY_CHAT_AUTHENTICATION_HANDLERS,
)
PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS = (
    16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016,
)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS,
    *CURRENT_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS,
)
PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS,
    45204,
    45106,
)
PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS,
    44028,
    44030,
)
PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS, 18034)
PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
DRAW_SELECTION_AUTHENTICATION_HANDLERS = (16016, 16020)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS,
    *DRAW_SELECTION_AUTHENTICATION_HANDLERS,
)
PRE_EVIDENCE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_MODULE_NAMES = PRE_EVIDENCE_MODULE_NAMES | frozenset({
    "v5_server.business.h07_hero_star_rules", "v5_server.business.h08_hero_trial",
    "v5_server.business.h07_hero_fragment_exchange",
})
PRE_TRUST_EXCHANGE_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_TRUST_EXCHANGE_MODULE_NAMES = frozenset({
    "v5_server.business.h07_trust_exchange",
})
CURRENT_MODULE_NAMES = PRE_TRUST_EXCHANGE_MODULE_NAMES | CURRENT_TRUST_EXCHANGE_MODULE_NAMES
PRE_CONTRACT_COMPLETION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_CONTRACT_COMPLETION_MODULE_NAMES = frozenset({
    "v5_server.business.h07_weapon_modules",
    "v5_server.business.h07_servant_exchange",
})
CURRENT_MODULE_NAMES = PRE_CONTRACT_COMPLETION_MODULE_NAMES | CURRENT_CONTRACT_COMPLETION_MODULE_NAMES
PRE_EVIDENCE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
EVIDENCE_AUTHENTICATION_HANDLERS = (14012, 30006, 50014, 13018, 14032)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_EVIDENCE_AUTHENTICATION_HANDLERS, *EVIDENCE_AUTHENTICATION_HANDLERS,
)
PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
TRUST_EXCHANGE_AUTHENTICATION_HANDLERS = (73010,)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS, *TRUST_EXCHANGE_AUTHENTICATION_HANDLERS,
)
PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS = (14118, 46032, 14116, 46030)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
    *CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
)
PRE_OFFLINE_COMPLETION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_OFFLINE_COMPLETION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_shop_read_marks",
    "v5_server.business.h08_transition",
    "v5_server.business.h08_transition_rules",
    "v5_server.business.h08_dorm_preferences",
    "v5_server.business.h08_item_exchange",
    "v5_server.business.h08_race_collect",
    "v5_server.business.h08_race_collect_rules",
    "v5_server.business.h08_dance_sequences",
    "v5_server.business.h08_rogue_collection",
    "v5_server.business.h08_letter_read_marks",
    "v5_server.business.h08_accumulate_sign",
    "v5_server.business.h08_month_card_tip",
    "v5_server.business.h08_equipment_decompose",
    "v5_server.business.h08_equipment_decompose_rules",
})
CURRENT_MODULE_NAMES = PRE_OFFLINE_COMPLETION_MODULE_NAMES | CURRENT_OFFLINE_COMPLETION_MODULE_NAMES
PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS = (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS,
    *CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS,
)
PRE_CONTRACT_EXHAUSTION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_recharge_rewards",
    "v5_server.business.h08_recharge_rewards_rules",
    "v5_server.business.h08_weekly_read_marks",
    "v5_server.business.h08_diamond_exchange",
    "v5_server.business.h08_relation_story_rewards",
    "v5_server.business.h08_relation_story_reward_rules",
    "v5_server.business.h08_loading_preferences",
    "v5_server.business.h08_combo_skill_upgrade",
    "v5_server.business.h08_combo_skill_upgrade_rules",
    "v5_server.business.h08_newbie_level_rewards",
    "v5_server.business.h08_newbie_level_reward_rules",
    "v5_server.business.h08_activity_point_rewards",
    "v5_server.business.h08_activity_point_reward_rules",
    "v5_server.business.h08_skin_story_rewards",
    "v5_server.business.h08_skin_story_reward_rules",
    "v5_server.business.h08_oath_story_reads",
    "v5_server.business.h08_oath_story_read_rules",
})
CURRENT_MODULE_NAMES = (
    PRE_CONTRACT_EXHAUSTION_MODULE_NAMES | CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES
)
PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS = (
    34012, 34118, 71116, 44014, 44032, 15020,
    73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510,
)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
    *CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
)
PRE_SAMPLE_INTEGRATION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_backhome_details",
    "v5_server.business.h08_draw_details_rules",
})
CURRENT_MODULE_NAMES = PRE_SAMPLE_INTEGRATION_MODULE_NAMES | CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES
PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS = (58002, 58058, 63000)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS,
    *CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS,
)
PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS, 58054)
PRE_COLLECTED_INTEGRATION_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES = frozenset({
    "v5_server.business.h08_hero_choice_rules",
    "v5_server.business.h08_hero_choice",
    "v5_server.business.h08_unclaimed_tips",
    "v5_server.business.h08_dorm_layout",
})
CURRENT_MODULE_NAMES = PRE_COLLECTED_INTEGRATION_MODULE_NAMES | CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES
PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS, 12024, 58010, 58180, 58216)
PRE_SDK_IMAGES_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_SDK_IMAGES_MODULE_NAMES = frozenset({"v5_server.business.h08_sdk_images"})
CURRENT_MODULE_NAMES = PRE_SDK_IMAGES_MODULE_NAMES | CURRENT_SDK_IMAGES_MODULE_NAMES
PRE_SDK_IMAGES_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
PRE_SDK_PRODUCERS_MODULE_NAMES = CURRENT_MODULE_NAMES
CURRENT_SDK_PRODUCERS_MODULE_NAMES = frozenset({
    "v5_server.business.h08_idol_pve",
    "v5_server.business.h08_idol_score",
    "v5_server.business.h08_canteen_claim",
    "v5_server.business.h08_canteen_claim_rules",
})
CURRENT_MODULE_NAMES = PRE_SDK_PRODUCERS_MODULE_NAMES | CURRENT_SDK_PRODUCERS_MODULE_NAMES
PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS = (58018, 58164, 58186)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS,
    *CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS,
)
PRE_CANTEEN_DISPATCH_MODULE_NAMES = CURRENT_MODULE_NAMES
PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_MODULE_NAMES = PRE_CANTEEN_DISPATCH_MODULE_NAMES | frozenset({
    "v5_server.business.h08_canteen_dispatch_rules",
})
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS, 58102)
PRE_NORMAL_GUIDES_MODULE_NAMES = CURRENT_MODULE_NAMES
PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_NORMAL_GUIDES_MODULE_NAMES = frozenset({
    "v5_server.business.h08_normal_guides",
    "v5_server.business.h08_normal_guides_rules",
})
CURRENT_MODULE_NAMES = PRE_NORMAL_GUIDES_MODULE_NAMES | CURRENT_NORMAL_GUIDES_MODULE_NAMES
CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS = (12012,)
CURRENT_AUTHENTICATION_HANDLERS = (
    *PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS,
    *CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS,
)
PRE_CANTEEN_BUSINESS_MODULE_NAMES = CURRENT_MODULE_NAMES
PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_CANTEEN_BUSINESS_MODULE_NAMES = frozenset({
    "v5_server.business.h08_canteen_business",
    "v5_server.business.h08_canteen_business_rules",
})
CURRENT_MODULE_NAMES = PRE_CANTEEN_BUSINESS_MODULE_NAMES | CURRENT_CANTEEN_BUSINESS_MODULE_NAMES
PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES = CURRENT_MODULE_NAMES | frozenset(
    "v5_server.business." + name for name in (
        "h09_history", "h09_sqlite_schema", "h09_sqlite_store", "h09_state_schema",
        "h09_state_codec", "h09_state_parts", "h09_runtime_state", "h09_settings_store", "h09_receipts",
        "h09_confirmed_effects"))
CURRENT_SQLITE_MODULE_NAMES = PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES | frozenset({'v5_server.business.h09_actual_login'})
CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS = (58104, 58114, 58106)
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS,
                                   *CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS, 58100)
PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS = CURRENT_AUTHENTICATION_HANDLERS
CURRENT_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS = (58012, 58138)
CURRENT_AUTHENTICATION_HANDLERS = (*PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS,
                                   *CURRENT_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS)
# Published 151/161/162-module and 205-command contracts above remain frozen.
# Current PC business additions are a separate, exact paired contract.
CORE_BUSINESS_MODULE_NAMES = frozenset('v5_server.business.' + name for name in (
    'h09_draw_rules', 'h08_chapter19_map', 'h08_chapter19_rules',
    'h08_chapter_v2_map', 'h08_chapter_v2_map_rules',
    'h09_hero_appearance', 'h09_hero_appearance_rules',
    'h09_resident_music', 'h09_resident_music_rules',
    'h09_newbie_task_data', 'h09_newbie_lifecycle',
    'h09_ash', 'h09_ash_data', 'h09_ash_projector', 'h09_ash_adapter',
    'h09_ash_battle', 'h09_ash_receipts', 'h09_ash_shared_progress',
    'h09_skuld', 'h09_skuld_data', 'h09_skuld_projector', 'h09_skuld_adapter',
    'h09_skuld_battle', 'h09_skuld_receipts', 'h09_skuld_shared_progress',
    'h09_osiris', 'h09_osiris_data', 'h09_osiris_seed', 'h09_osiris_projector', 'h09_osiris_adapter', 'h09_osiris_battle', 'h09_osiris_receipts', 'h09_osiris_shared_progress',
    'h09_newbie_v3', 'h09_newbie_v3_data', 'h09_newbie_v3_grants', 'h09_newbie_v3_tasks', 'h09_newbie_v3_facts', 'h09_newbie_v3_events', 'h09_newbie_v3_projector', 'h09_newbie_v3_adapter', 'h09_newbie_v3_receipts',
    'h09_newbie_v3_completion',
    'h09_hodur_data', 'h09_hodur', 'h09_hodur_projector', 'h09_hodur_tasks', 'h09_hodur_adapter', 'h09_hodur_battle', 'h09_hodur_receipts',
    'h09_tower_data', 'h09_tower', 'h09_tower_grants', 'h09_tower_projector', 'h09_tower_tasks', 'h09_tower_adapter', 'h09_tower_battle', 'h09_tower_receipts',
    'h09_teaching_data', 'h09_teaching_player', 'h09_teaching_progress', 'h09_teaching_owner', 'h09_teaching_tasks', 'h09_teaching_adapter', 'h09_teaching_battle', 'h09_teaching_receipts',
    'h09_birthday_rules',
    'h09_profile_expiry',
    'h09_core_verification_data', 'h09_core_verification_grants', 'h09_core_normal',
    'h09_core_normal_projector', 'h09_core_normal_receipts', 'h09_core_normal_adapter', 'h09_core_normal_battle',
    'h09_core_verification_conditions', 'h09_core_challenge_scope', 'h09_core_challenge',
    'h09_core_challenge_projector', 'h09_core_challenge_adapter', 'h09_core_challenge_battle',
    'h09_dream_advance_rules', 'h09_dream_normal_data', 'h09_dream_normal_rules', 'h09_mythic_normal_rules', 'h09_newbie_sign',
    'h09_warchess', 'h09_warchess_rules', 'h09_warchess_hex_rules', 'h09_warchess_data_rules',
    'h09_warchess_data_maps_a', 'h09_warchess_data_maps_b',
    'h09_warchess_adapter', 'h09_warchess_battle',
    'h09_backhome_skill_rules', 'h09_backhome_skills', 'h09_canteen_human', 'h09_canteen_staff', 'h09_canteen_human_receipts',
    'h09_polyhedron', 'h09_polyhedron_rules', 'h09_polyhedron_data_contract',
    'h09_polyhedron_data_cfg', 'h09_polyhedron_data_catalog', 'h09_polyhedron_data_trials',
    'h09_polyhedron_projector', 'h09_polyhedron_adapter', 'h09_polyhedron_receipts', 'h09_polyhedron_battle',
    'h09_polyhedron_task_rules', 'h09_pinball', 'h09_pinball_rules',
    'h09_pinball_projector', 'h09_pinball_adapter', 'h09_pinball_receipts', 'h09_pinball_task_rules',
    'h09_dorm_skill_effects', 'h09_pinball_battle_rules', 'h09_pinball_battle', 'h09_chapter_empty_team',
    'h09_rogueteam_activity_rules', 'h09_rogueteam_intents',
    'h09_rogueteam_outside', 'h09_rogueteam_point_rules',
    'h09_rogueteam_progression', 'h09_rogueteam_progression_data',
    'h09_rogueteam_projector', 'h09_rogueteam_random',
    'h09_rogueteam_receipts', 'h09_rogueteam_adapter',
    'h09_rogueteam_rules', 'h09_rogueteam_data', 'h09_rogueteam_event_data',
    'h09_rogueteam', 'h09_rogueteam_events', 'h09_rogueteam_pool301',
    'h09_rogueteam_heroes', 'h09_rogueteam_trial_rules', 'h09_rogueteam_controls',
    'h09_rogueteam_preparation', 'h09_rogueteam_tactics', 'h09_rogueteam_tactic_bag',
    'h09_rogueteam_task_data', 'h09_rogueteam_task_rules', 'h09_rogueteam_active',
    'h09_rogueteam_run_state', 'h09_rogueteam_run_actions', 'h09_rogueteam_shared_progress',
    'h09_rogueteam_run_facts', 'h09_rogueteam_presentation', 'h09_rogueteam_battle_actions',
    'h09_rogueteam_window_actions', 'h09_rogueteam_player', 'h09_rogueteam_battle',
    'h09_rogueteam_room_actions', 'h09_birthday_mail',
    'h09_vehicle_ball', 'h09_vehicle_ball_adapter', 'h09_vehicle_ball_data',
    'h09_vehicle_ball_projector', 'h09_vehicle_ball_receipts', 'h09_vehicle_ball_rules', 'h09_vehicle_ball_task_rules',
    'h09_summer_pub', 'h09_summer_pub_adapter', 'h09_summer_pub_battle', 'h09_summer_pub_data',
    'h09_summer_pub_projector', 'h09_summer_pub_receipts', 'h09_summer_pub_tasks', 'h09_summer_pub_teams',
    'h08_chapter_eleven_rules', 'h08_ordinary_chapters',
    'h09_kadas_adapter', 'h09_kadas_data', 'h09_kadas_projector', 'h09_kadas_race', 'h09_kadas_task_rules',
    'h09_autochess_adapter', 'h09_autochess_battle', 'h09_autochess_combat',
    'h09_autochess_combat_data', 'h09_autochess_enemy', 'h09_autochess_enemy_data',
    'h09_autochess_positions', 'h09_autochess_preparation', 'h09_autochess_progress',
    'h09_autochess_progress_data', 'h09_autochess_projector', 'h09_autochess_props',
    'h09_autochess_receipts', 'h09_autochess_round', 'h09_autochess_session',
    'h09_autochess_shop', 'h09_autochess_shop_data',
    'h09_summer_board_activity', 'h09_summer_board_adapter', 'h09_summer_board_battle',
    'h09_summer_board_board', 'h09_summer_board_chance', 'h09_summer_board_data',
    'h09_summer_board_games', 'h09_summer_board_movement', 'h09_summer_board_nested',
    'h09_summer_board_npc', 'h09_summer_board_points', 'h09_summer_board_progress',
    'h09_summer_board_projector', 'h09_summer_board_props', 'h09_summer_board_session',
    'h09_summer_board_support', 'h09_quanzhou', 'h09_quanzhou_contract_data', 'h09_quanzhou_adapter',
    'h09_quanzhou_battle', 'h09_quanzhou_data', 'h09_quanzhou_projector', 'h09_quanzhou_receipts', 'h09_quanzhou_trial_data',
    'h09_rogue_card_adapter', 'h09_rogue_card_data', 'h09_rogue_card_projector',
    'h09_rogue_card_receipts', 'h09_rogue_card_rules', 'h09_rogue_card_task_rules',
    'h09_profile_expiry_notices',
    'h09_sphero_adapter', 'h09_sphero_battle', 'h09_sphero_data',
    'h09_sphero_leisure_data', 'h09_sphero_projector', 'h09_sphero_receipts',
    'h08_return_rewards', 'h08_return_rewards_rules',
    'h09_pt_scroll', 'h09_pt_scroll_battle', 'h09_pt_scroll_data', 'h09_pt_scroll_rules', 'h08_idol_rank', 'h08_idol_weekly', 'h09_rhythm_game', 'h09_limited_draw', 'h09_limited_draw_data',
    'h09_cultivate_data', 'h09_cultivate_hero', 'h09_cultivate_adapter',
    'h09_canteen_manual_receipts', 'h09_draw_regression_tasks', 'h09_local_orders'))
CORE_SQLITE_MODULE_NAMES = CURRENT_SQLITE_MODULE_NAMES | CORE_BUSINESS_MODULE_NAMES
BUSINESS_INTEGRATION_MODULE_NAMES = frozenset({
    'v5_server.business.h09_cultivate_data',
    'v5_server.business.h09_cultivate_hero',
    'v5_server.business.h09_cultivate_adapter',
    'v5_server.business.h09_canteen_manual_receipts',
})
PRE_ORDER_SQLITE_MODULE_NAMES = CORE_SQLITE_MODULE_NAMES - {'v5_server.business.h09_local_orders'}
PRE_DRAW_TASK_SQLITE_MODULE_NAMES = PRE_ORDER_SQLITE_MODULE_NAMES - {'v5_server.business.h09_draw_regression_tasks'}
PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES = PRE_DRAW_TASK_SQLITE_MODULE_NAMES - BUSINESS_INTEGRATION_MODULE_NAMES
PRE_CULTIVATE_SQLITE_MODULE_NAMES = PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES
PRE_ORDINARY_CHAPTER_MODULES = PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES - {'v5_server.business.h08_ordinary_chapters'}
PRE_IDOL_WEEKLY_MODULES = PRE_ORDINARY_CHAPTER_MODULES - {'v5_server.business.h08_idol_rank', 'v5_server.business.h08_idol_weekly', 'v5_server.business.h09_rhythm_game', 'v5_server.business.h09_limited_draw', 'v5_server.business.h09_limited_draw_data'}
PRE_PT_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_IDOL_WEEKLY_MODULES if not n.startswith('v5_server.business.h09_pt_scroll'))
PRE_RETURN_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_PT_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h08_return_rewards'))
PRE_SPHERO_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_RETURN_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_sphero_'))
PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES = PRE_SPHERO_SQLITE_MODULE_NAMES - {'v5_server.business.h09_profile_expiry_notices'}
PRE_ROGUE_CARD_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_rogue_card_'))
PRE_QUANZHOU_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_ROGUE_CARD_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_quanzhou'))
PRE_BOARD_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_QUANZHOU_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_summer_board_'))
PRE_AUTOCHESS_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_BOARD_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_autochess_'))
PRE_KADAS_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_AUTOCHESS_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_kadas'))
PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES = PRE_KADAS_SQLITE_MODULE_NAMES - {'v5_server.business.h08_chapter_eleven_rules'}
PRE_SUMMER_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_summer_pub'))
PRE_VEHICLE_SQLITE_MODULE_NAMES = frozenset(n for n in PRE_SUMMER_SQLITE_MODULE_NAMES if not n.startswith('v5_server.business.h09_vehicle_ball'))
PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES = PRE_VEHICLE_SQLITE_MODULE_NAMES - {'v5_server.business.h09_birthday_mail'}
PRE_BIRTHDAY_SQLITE_MODULE_NAMES = PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES - {'v5_server.business.h09_birthday_rules'}
PRE_CORE_SEASON_TIP_BUSINESS_HANDLERS = (
    16010, 14016, 50006, 50016, 14512, 14514, 14516,
    58130, 58132, 58134, 58136, 58166, 44026,
    24030, 24032, 24034, 24036, 24038, 24062, 24064, 24066, 24068,
    14110, 14122, 34110, 11081, 61048, 61050,
    45108, 45110, 45004, 45006, 44010, 44012, 59002, 59006,
    49002, 49004, 49006, 49008, 49016, 49024,
    18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032,
    66000, 66002, 66004, 66034, 66036, 66038,
    12120, 89402, 89404, 88030, 88100, 88306, 88300, 88316, 88008, 88200, 88202, 88218,
    88004, 88024, 88102, 88222, 88224, 24052, 24054, 59012, 59014, 89422, 89424, 89426,
    75006, 75010, 75012,
    89018, 89030, 89434, 89804,
    89016, 89022, 89028, 89034, 89432, 89436, 89802, 89806,
    89014, 89026,
)
PRE_CORE_SEASON_TIP_AUTHENTICATION_HANDLERS = (
    *CURRENT_AUTHENTICATION_HANDLERS, *PRE_CORE_SEASON_TIP_BUSINESS_HANDLERS,
)
PRE_ROGUE_DISCARD_BUSINESS_HANDLERS = (*PRE_CORE_SEASON_TIP_BUSINESS_HANDLERS, 89036, 89038, 89438)
PRE_ROGUE_DISCARD_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *PRE_ROGUE_DISCARD_BUSINESS_HANDLERS)
PRE_BIRTHDAY_AUTHENTICATION_HANDLERS = (*PRE_ROGUE_DISCARD_AUTHENTICATION_HANDLERS, 88212, 23012)
PRE_CORE_HANDLER_CONTRACTS = (PRE_CORE_SEASON_TIP_AUTHENTICATION_HANDLERS, PRE_ROGUE_DISCARD_AUTHENTICATION_HANDLERS,
                              PRE_BIRTHDAY_AUTHENTICATION_HANDLERS)
PRE_VEHICLE_AUTHENTICATION_HANDLERS = (*PRE_BIRTHDAY_AUTHENTICATION_HANDLERS, 12030)
PRE_SUMMER_AUTHENTICATION_HANDLERS = (*PRE_VEHICLE_AUTHENTICATION_HANDLERS, 89702, 89704, 89706, 89708)
PRE_KADAS_AUTHENTICATION_HANDLERS = (*PRE_SUMMER_AUTHENTICATION_HANDLERS, 89002, 89004, 89006, 89008)
PRE_AUTOCHESS_AUTHENTICATION_HANDLERS = (*PRE_KADAS_AUTHENTICATION_HANDLERS, 84332, 84334)
PRE_BOARD_AUTHENTICATION_HANDLERS = (*PRE_AUTOCHESS_AUTHENTICATION_HANDLERS, 89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148)
_BUSINESS_BEFORE_DANCE_SAVE = (*PRE_ROGUE_DISCARD_BUSINESS_HANDLERS, 88212, 23012, 12030,
                                         89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
                                         89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
                                         85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038)
PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_BUSINESS_BEFORE_DANCE_SAVE)
PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS = (*PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS, 58198)
PRE_LOBBY_AUTHENTICATION_HANDLERS = (*PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS, 32058)
PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS = (*PRE_LOBBY_AUTHENTICATION_HANDLERS, 32068, 32070)
_PRE_QUANZHOU_BUSINESS = (*_BUSINESS_BEFORE_DANCE_SAVE, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130)
PRE_QUANZHOU_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_PRE_QUANZHOU_BUSINESS)
_SPECIAL_VIEW_PREVIOUS_BUSINESS = (*_PRE_QUANZHOU_BUSINESS, 79602, 28820, 28822, 28830, 28832, 28834)
PRE_SPECIAL_VIEW_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_SPECIAL_VIEW_PREVIOUS_BUSINESS)
_COMMON_PLAN_PREVIOUS_BUSINESS = (*_SPECIAL_VIEW_PREVIOUS_BUSINESS, 32134)
PRE_COMMON_PLAN_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_COMMON_PLAN_PREVIOUS_BUSINESS)
_ROGUE_CARD_PREVIOUS_BUSINESS = (*_COMMON_PLAN_PREVIOUS_BUSINESS, 13042)
PRE_ROGUE_CARD_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_ROGUE_CARD_PREVIOUS_BUSINESS)
_EXPIRY_NOTICE_PREVIOUS_BUSINESS = (*_ROGUE_CARD_PREVIOUS_BUSINESS,
    89602, 89604, 89606, 89608, 89610, 89612, 89616, 89618, 89620, 89622, 89624, 89626, 89628)
PRE_EXPIRY_NOTICE_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_EXPIRY_NOTICE_PREVIOUS_BUSINESS)
_SPHERO_PREVIOUS_BUSINESS = (*_EXPIRY_NOTICE_PREVIOUS_BUSINESS, 32040, 32060, 32064, 32112, 32206, 32208)
PRE_SPHERO_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_SPHERO_PREVIOUS_BUSINESS)
_DORM_TEMPLATES_PREVIOUS_BUSINESS = (*_SPHERO_PREVIOUS_BUSINESS, 83003, 83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022, 59024)
PRE_DORM_TEMPLATES_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_DORM_TEMPLATES_PREVIOUS_BUSINESS)
_ROOM_POSITIONS_PREVIOUS_BUSINESS = (*_DORM_TEMPLATES_PREVIOUS_BUSINESS, 58040, 58142, 58144)
PRE_ROOM_POSITIONS_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_ROOM_POSITIONS_PREVIOUS_BUSINESS)
_IDOL_CAMP_PREVIOUS_BUSINESS = (*_ROOM_POSITIONS_PREVIOUS_BUSINESS, 58146)
PRE_IDOL_CAMP_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_IDOL_CAMP_PREVIOUS_BUSINESS)
_CANTEEN_SLOT_PREVIOUS_BUSINESS = (*_IDOL_CAMP_PREVIOUS_BUSINESS, 58174)
PRE_CANTEEN_SLOT_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_CANTEEN_SLOT_PREVIOUS_BUSINESS)
_RETURN_PREVIOUS_BUSINESS = (*_CANTEEN_SLOT_PREVIOUS_BUSINESS, 58024)
PRE_RETURN_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_RETURN_PREVIOUS_BUSINESS)
_RETURN_POPUP_PREVIOUS_BUSINESS = (*_RETURN_PREVIOUS_BUSINESS, 62012, 62016)
PRE_RETURN_POPUP_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_RETURN_POPUP_PREVIOUS_BUSINESS)
_PT_PREVIOUS_BUSINESS = (*_RETURN_POPUP_PREVIOUS_BUSINESS, 62020)
PRE_PT_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_PT_PREVIOUS_BUSINESS)
_PRE_IDOL_WEEKLY_BUSINESS = (*_PT_PREVIOUS_BUSINESS, 76152, 76154)
PRE_IDOL_WEEKLY_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *_PRE_IDOL_WEEKLY_BUSINESS)
_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS = (*_PRE_IDOL_WEEKLY_BUSINESS, 58154, 58192, 68152, 68186)
PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS = _PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS
PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS = (
    *CURRENT_AUTHENTICATION_HANDLERS, *PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS,
)
_BIG_MONTH_CARD_INSERT_INDEX = PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS.index(34110) + 1
CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS = (
    *PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS[:_BIG_MONTH_CARD_INSERT_INDEX],
    34114,
    *PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS[_BIG_MONTH_CARD_INSERT_INDEX:],
)
CURRENT_PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS = (
    *CURRENT_AUTHENTICATION_HANDLERS, *CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS,
)
BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS = (64078, 64084, 58116, 58108, 58120, 63006)
CORE_BUSINESS_AUTHENTICATION_HANDLERS = (
    *CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS, *BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS,
)
CORE_AUTHENTICATION_HANDLERS = (*CURRENT_AUTHENTICATION_HANDLERS, *CORE_BUSINESS_AUTHENTICATION_HANDLERS)
PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS = tuple(
    handler for handler in CORE_AUTHENTICATION_HANDLERS if handler != 34114
)
CURRENT_BATTLE_UDP_HANDLERS = (100, 123, 130, 132)
PRE_LOADOUT_MODULE_NAMES = PRE_SEIZURE_MODULE_NAMES - {
    "v5_server.business.h07_astrolabe",
    "v5_server.business.h07_astrolabe_rules",
    "v5_server.business.h07_mimir_plans",
    "v5_server.business.h07_equipment_plans",
    "v5_server.business.h07_formations",
    "v5_server.business.h07_formations_rules",
    "v5_server.business.h07_battle_target",
}
PRE_LOADOUT_AUTHENTICATION_HANDLERS = PRE_SEIZURE_AUTHENTICATION_HANDLERS[:83]
PRE_CHIP_MODULE_NAMES = PRE_LOADOUT_MODULE_NAMES - {
    "v5_server.business.h07_chips", "v5_server.business.h07_chips_rules",
}
PRE_CHIP_AUTHENTICATION_HANDLERS = PRE_SEIZURE_AUTHENTICATION_HANDLERS[:81]
PRE_INSTALL_AUTHENTICATION_HANDLERS = PRE_SEIZURE_AUTHENTICATION_HANDLERS[:82]

PLAN_NAME = "sdk-initialization-login.json"
MANIFEST_NAME = "sdk-initialization-login-phase-manifest.json"
SDK_CONFIG_NAME = "sdk-initialization-login-config.json"
SETTINGS_CONFIG_NAME = "h07-settings-store-config-v7.json"
DATA_BINDING_NAMES = (PLAN_NAME, MANIFEST_NAME, SDK_CONFIG_NAME, SETTINGS_CONFIG_NAME)

PLAN_DYNAMIC_FIELDS = frozenset(
    {"instance_id", "manifest_sha256", "settings_store_config_sha256"}
)
# A reviewed catalog can add test mail while retaining the same account seed.
# Both sides are independently checked against their hash-bound manifests in
# install_client_binding; no other template identity field may change.
PLAN_REBINDABLE_ARTIFACT_FIELDS = frozenset({"navigation_catalog_sha256"})
PLAN_FIELDS = frozenset(
    """
    format_version tuple address port instance_id manifest_sha256 prior_run_id
    prior_summary_sha256 probe_mode certificate_thumbprint certificate_der_sha256
    trust_ownership_sha256 base_response_sha256 trust_tool_sha256
    open_certificate_thumbprint open_certificate_der_sha256
    open_trust_ownership_sha256 open_trust_tool_sha256 update_response_sha256
    resource_index_sha256 local_sdk_cache_seed_sha256 local_seed_id
    cache_initializer_sha256 sdk_token_response_sha256 local_mix_identity_sha256
    local_session_config_sha256 schema_sha256 voice_package_list_sha256
    voice_hash_ja_sha256 voice_hash_zh_sha256 gateway_port game_port
    content_config_sha256 seed_sha256 login_plan_sha256
    settings_store_config_sha256 navigation_catalog_sha256
    progression_catalog_sha256
    """.split()
)

ROLE_HEALTH = {
    "local_sdk_cache_seed": "local_sdk_cache_seed_sha256",
    "sdk_token_response": "sdk_token_response_sha256",
    "local_mix_identity": "local_mix_identity_sha256",
    "local_session_config": "local_session_config_sha256",
    "schema": "schema_sha256",
    "voice_package_list": "voice_package_list_sha256",
    "voice_hash_ja": "voice_hash_ja_sha256",
    "voice_hash_zh": "voice_hash_zh_sha256",
    "content_config": "content_config_sha256",
    "seed": "seed_sha256",
    "login_plan": "login_plan_sha256",
    "settings_store_config": "settings_store_config_sha256",
    "navigation_catalog": "navigation_catalog_sha256",
    "progression_catalog": "progression_catalog_sha256",
}
GUARD_NAMES = frozenset(
    {
        "SDK-cache-ownership.json",
        "local-sdk-cache-seed.json",
        "local-initialization-session.json",
        "local-hall-seed-v5.json",
        "h07-content-config-v5.json",
        "sdk-initialization-login-config.json",
    }
)
GUARD_PLAN_FIELDS = {
    "local-sdk-cache-seed.json": "local_sdk_cache_seed_sha256",
    "local-initialization-session.json": "local_session_config_sha256",
    "local-hall-seed-v5.json": "seed_sha256",
    "h07-content-config-v5.json": "content_config_sha256",
}
SETTINGS_CONFIG_FIELDS = frozenset(
    {
        "format_version",
        "path",
        "binding",
        "archive_text_policy",
        "navigation_catalog_sha256",
        "progression_catalog_sha256",
        "daily_sign_asset_sha256",
        "seven_day_activity_asset_sha256",
        "reward_capture_sha256",
        "role_gift_rules_sha256",
    }
)
SETTINGS_BINDING_ROLES = {
    "session_config_sha256": "local_session_config",
    "seed_sha256": "seed",
    "content_config_sha256": "content_config",
}
MANIFEST_PHASES = ["sdk", "gateway", "authentication", "initialization"]
LEGACY_MANIFEST_FORMAT_VERSION = 2
CURRENT_MANIFEST_FORMAT_VERSION = 3
LEGACY_LISTENER_CAPABILITIES = ("sdk", "gateway", "authentication")
CURRENT_LISTENER_CAPABILITIES = (*LEGACY_LISTENER_CAPABILITIES, "battle_udp")


class BindingError(RuntimeError):
    """A fixed, non-sensitive binding failure code."""

    def __init__(self, code: str):
        if type(code) is not str or re.fullmatch(r"[a-z0-9-]{1,64}", code, re.ASCII) is None:
            code = "binding-failed"
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise BindingError(code)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_sha(value: object) -> bool:
    return type(value) is str and SHA256_RE.fullmatch(value) is not None


def _path_equal(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.normpath(os.fspath(left))) == os.path.normcase(
        os.path.normpath(os.fspath(right))
    )


def _reject_reparse_path(path: Path) -> None:
    try:
        absolute = Path(os.path.abspath(os.fspath(path)))
        if not path.is_absolute() or not _path_equal(path, absolute) or ".." in path.parts:
            _fail("path-not-absolute-canonical")
        for candidate in (path, *path.parents):
            try:
                state = candidate.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(state.st_mode) or (
                getattr(state, "st_file_attributes", 0) & REPARSE_POINT_FLAG
            ):
                _fail("reparse-path")
    except BindingError:
        raise
    except (OSError, TypeError, ValueError):
        _fail("path-inspection-failed")


def _check_path_text(value: object, *, must_exist: str | None = None) -> Path:
    if type(value) is not str or not value or "\x00" in value:
        _fail("invalid-manifest-path")
    try:
        path = Path(value)
    except (OSError, TypeError, ValueError):
        _fail("invalid-manifest-path")
    _reject_reparse_path(path)
    if str(path) != value:
        _fail("path-not-absolute-canonical")
    if must_exist == "file":
        _check_regular_file(path, MAX_MANIFEST_BYTES)
    elif must_exist == "directory":
        _check_directory(path)
    return path


def _check_directory(path: Path) -> None:
    _reject_reparse_path(path)
    try:
        state = path.stat()
    except OSError:
        _fail("directory-unavailable")
    if not stat.S_ISDIR(state.st_mode):
        _fail("directory-unavailable")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        _fail("directory-unavailable")
    if not _path_equal(path, resolved):
        _fail("path-not-canonical")


def _check_regular_file(path: Path, max_bytes: int) -> os.stat_result:
    _reject_reparse_path(path)
    try:
        state = path.stat()
    except OSError:
        _fail("file-unavailable")
    if not stat.S_ISREG(state.st_mode) or state.st_size < 0 or state.st_size > max_bytes:
        _fail("file-size-or-type")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        _fail("file-unavailable")
    if not _path_equal(path, resolved):
        _fail("path-not-canonical")
    return state


def _stable_read(path: Path, max_bytes: int) -> bytes:
    initial = _check_regular_file(path, max_bytes)
    chunks: list[bytes] = []
    total = 0
    try:
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
                _fail("file-changed-during-read")
            while True:
                chunk = stream.read(min(1024 * 1024, max_bytes + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    _fail("file-size-or-type")
                chunks.append(chunk)
            after = os.fstat(stream.fileno())
        final = path.stat()
    except BindingError:
        raise
    except OSError:
        _fail("file-unavailable")

    def identity(value: os.stat_result) -> tuple[int, int, int, int]:
        return (
            value.st_dev,
            value.st_ino,
            value.st_size,
            getattr(value, "st_mtime_ns", int(value.st_mtime * 1_000_000_000)),
        )

    if identity(initial) != identity(after) or identity(initial) != identity(final) or total != initial.st_size:
        _fail("file-changed-during-read")
    return b"".join(chunks)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate-key")
        result[key] = value
    return result


def _reject_constant(_value: str):
    raise ValueError("non-finite-number")


def _parse_integer(text: str) -> int:
    digits = text[1:] if text.startswith("-") else text
    if len(digits) > 19:
        raise ValueError("integer-out-of-range")
    value = int(text)
    if value < -(2**63) or value > (2**63 - 1):
        raise ValueError("integer-out-of-range")
    return value


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite-number")
    return value


def _check_json_value(value: object, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        _fail("json-depth-limit")
    if value is None or type(value) in (str, bool):
        return
    if type(value) is int:
        if value < -(2**63) or value > (2**63 - 1):
            _fail("json-integer-limit")
        return
    if type(value) is float:
        if not math.isfinite(value):
            _fail("json-number-invalid")
        return
    if type(value) is list:
        for item in value:
            _check_json_value(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                _fail("json-key-invalid")
            _check_json_value(item, depth + 1)
        return
    _fail("json-value-invalid")


def _strict_json(raw: bytes, max_bytes: int, code: str) -> object:
    if type(raw) is not bytes or not raw or len(raw) > max_bytes:
        _fail(code)
    try:
        value = json.loads(
            raw.decode("utf-8-sig", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_int=_parse_integer,
            parse_float=_parse_float,
        )
        _check_json_value(value)
        return value
    except BindingError:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        _fail(code)


def _json_bytes(value: object) -> bytes:
    _check_json_value(value)
    try:
        return json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        _fail("json-value-invalid")


def _same_json(left: object, right: object) -> bool:
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(
            _same_json(left[key], right[key]) for key in left
        )
    if type(left) is list:
        return len(left) == len(right) and all(
            _same_json(a, b) for a, b in zip(left, right)
        )
    return left == right


def _validate_sha_row(row: object, code: str) -> None:
    if type(row) is not dict or set(row) != {"path", "sha256"} or not _is_sha(row.get("sha256")):
        _fail(code)
    _check_path_text(row.get("path"))


def _manifest_shape(manifest: object, *, previous_binding: bool = False) -> None:
    if type(manifest) is not dict:
        _fail("manifest-invalid")
    _check_json_value(manifest)
    if len(_json_bytes(manifest)) > MAX_MANIFEST_BYTES:
        _fail("manifest-size-limit")
    format_version = manifest.get("format_version")
    if (
        type(format_version) is not int
        or format_version not in (
            (LEGACY_MANIFEST_FORMAT_VERSION, CURRENT_MANIFEST_FORMAT_VERSION)
            if previous_binding else (CURRENT_MANIFEST_FORMAT_VERSION,)
        )
        or manifest.get("phase") != "initialization"
        or manifest.get("enabled_phases") != MANIFEST_PHASES
        or manifest.get("disabled_phases") != ["hall"]
        or manifest.get("entry") != "v5_server.business.h07_local_initialization"
    ):
        _fail("manifest-phase-invalid")
    roles = manifest.get("required_roles")
    artifacts = manifest.get("artifacts")
    modules = manifest.get("modules")
    core_modules = CORE_SQLITE_MODULE_NAMES
    core_auth = CORE_AUTHENTICATION_HANDLERS
    if previous_binding and type(modules) is dict and set(modules) == PRE_ORDER_SQLITE_MODULE_NAMES:
        core_modules = PRE_ORDER_SQLITE_MODULE_NAMES
    elif previous_binding and type(modules) is dict and set(modules) == PRE_DRAW_TASK_SQLITE_MODULE_NAMES:
        core_modules = PRE_DRAW_TASK_SQLITE_MODULE_NAMES
    elif previous_binding and type(modules) is dict and set(modules) == PRE_ORDINARY_CHAPTER_MODULES:
        core_modules = PRE_ORDINARY_CHAPTER_MODULES
        core_auth = PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS
    elif previous_binding and type(modules) is dict and set(modules) == PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES:
        core_modules = PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES
        core_auth = PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS
    elif previous_binding and type(modules) is dict and set(modules) == PRE_IDOL_WEEKLY_MODULES:
        core_modules, core_auth = PRE_IDOL_WEEKLY_MODULES, PRE_IDOL_WEEKLY_HANDLERS
    elif (previous_binding and type(modules) is dict and set(modules) == PRE_PT_SQLITE_MODULE_NAMES
            and type(manifest.get('handlers')) is dict):
        core_modules = PRE_PT_SQLITE_MODULE_NAMES
        core_auth = PRE_PT_AUTHENTICATION_HANDLERS
        if manifest['handlers'].get('authentication') == list(PRE_RETURN_POPUP_AUTHENTICATION_HANDLERS):
            core_auth = PRE_RETURN_POPUP_AUTHENTICATION_HANDLERS
    elif (previous_binding and type(modules) is dict and set(modules) == PRE_RETURN_SQLITE_MODULE_NAMES
            and type(manifest.get('handlers')) is dict):
        core_modules = PRE_RETURN_SQLITE_MODULE_NAMES
        core_auth = PRE_RETURN_AUTHENTICATION_HANDLERS
        for historical in (PRE_DORM_TEMPLATES_AUTHENTICATION_HANDLERS, PRE_ROOM_POSITIONS_AUTHENTICATION_HANDLERS,
                           PRE_IDOL_CAMP_AUTHENTICATION_HANDLERS, PRE_CANTEEN_SLOT_AUTHENTICATION_HANDLERS):
            if manifest['handlers'].get('authentication') == list(historical):
                core_auth = historical
                break
    elif previous_binding and type(modules) is dict and set(modules) == PRE_SPHERO_SQLITE_MODULE_NAMES:
        core_modules = PRE_SPHERO_SQLITE_MODULE_NAMES
        core_auth = PRE_SPHERO_AUTHENTICATION_HANDLERS
    elif previous_binding and type(modules) is dict and set(modules) == PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES:
        core_modules = PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES
        core_auth = PRE_EXPIRY_NOTICE_AUTHENTICATION_HANDLERS
    elif previous_binding and type(modules) is dict and set(modules) == PRE_QUANZHOU_SQLITE_MODULE_NAMES:
        core_modules = PRE_QUANZHOU_SQLITE_MODULE_NAMES
        core_auth = PRE_QUANZHOU_AUTHENTICATION_HANDLERS
    elif (previous_binding and type(modules) is dict and set(modules) == PRE_ROGUE_CARD_SQLITE_MODULE_NAMES
          and type(manifest.get('handlers')) is dict):
        core_modules = PRE_ROGUE_CARD_SQLITE_MODULE_NAMES
        core_auth = PRE_ROGUE_CARD_AUTHENTICATION_HANDLERS
        for historical in (PRE_SPECIAL_VIEW_AUTHENTICATION_HANDLERS, PRE_COMMON_PLAN_AUTHENTICATION_HANDLERS):
            if manifest['handlers'].get('authentication') == list(historical):
                core_auth = historical
                break
    allowed_previous_module_counts = (
        32, 33, 34, 38, 39, 44, 48, 50,
        len(PRE_SEIZURE_MODULE_NAMES), len(PRE_BATTLE_MODULE_NAMES),
        len(PRE_STORY_MODULE_NAMES), len(PRE_PROLOGUE_MODULE_NAMES),
        len(PRE_EXPIRED_MODULE_NAMES), len(PRE_MAINLINE_MODULE_NAMES),
        len(PRE_CAPTURED_MODULE_NAMES), len(CURRENT_MODULE_NAMES),
        len(PRE_RANDOM_COMPAT_MODULE_NAMES), len(PRE_PROFILE_MODULE_NAMES),
        len(PRE_GM_MODULE_NAMES), len(PRE_STORY_CHAT_MODULE_NAMES),
        len(PRE_HALL_INTERACTION_MODULE_NAMES), len(PRE_MAIL_CATALOG_MODULE_NAMES),
        len(PRE_ITEM_USE_MODULE_NAMES), len(PRE_BUSINESS_EXPANSION_MODULE_NAMES),
        len(PRE_SAMPLE_COMPLETION_MODULE_NAMES), len(PRE_REMAINING_CATALOG_MODULE_NAMES),
        len(PRE_EVIDENCE_MODULE_NAMES), len(PRE_TRUST_EXCHANGE_MODULE_NAMES),
        len(PRE_CONTRACT_COMPLETION_MODULE_NAMES),
        len(PRE_OFFLINE_COMPLETION_MODULE_NAMES),
        len(PRE_CONTRACT_EXHAUSTION_MODULE_NAMES),
        len(PRE_SAMPLE_INTEGRATION_MODULE_NAMES), len(PRE_COLLECTED_INTEGRATION_MODULE_NAMES),
        len(PRE_SDK_IMAGES_MODULE_NAMES), len(PRE_SDK_PRODUCERS_MODULE_NAMES),
        len(PRE_CANTEEN_DISPATCH_MODULE_NAMES), len(PRE_NORMAL_GUIDES_MODULE_NAMES),
        len(PRE_CANTEEN_BUSINESS_MODULE_NAMES),
        len(CURRENT_SQLITE_MODULE_NAMES),
        len(PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES),
        len(PRE_BIRTHDAY_SQLITE_MODULE_NAMES), len(PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES), len(PRE_VEHICLE_SQLITE_MODULE_NAMES), len(PRE_SUMMER_SQLITE_MODULE_NAMES),
        len(PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES), len(PRE_KADAS_SQLITE_MODULE_NAMES), len(PRE_AUTOCHESS_SQLITE_MODULE_NAMES), len(PRE_BOARD_SQLITE_MODULE_NAMES), len(core_modules),
    )
    if (
        type(roles) is not list
        or len(roles) != 22
        or any(type(role) is not str for role in roles)
        or len(set(roles)) != 22
        or type(artifacts) is not dict
        or len(artifacts) != 22
        or set(roles) != set(artifacts)
        or type(modules) is not dict
        or len(modules) not in (
            allowed_previous_module_counts if previous_binding
            else (len(CURRENT_MODULE_NAMES), len(PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES), len(CURRENT_SQLITE_MODULE_NAMES), len(core_modules))
        )
        or (not previous_binding and set(modules) not in (CURRENT_MODULE_NAMES, PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES, CURRENT_SQLITE_MODULE_NAMES, core_modules))
        or (previous_binding and len(modules) == len(PRE_BOARD_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_BOARD_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) != PRE_BOARD_AUTHENTICATION_HANDLERS))
        or (previous_binding and len(modules) == len(PRE_AUTOCHESS_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_AUTOCHESS_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) != PRE_AUTOCHESS_AUTHENTICATION_HANDLERS))
        or (previous_binding and len(modules) in (len(PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES), len(PRE_KADAS_SQLITE_MODULE_NAMES))
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES, PRE_KADAS_SQLITE_MODULE_NAMES)
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) != PRE_KADAS_AUTHENTICATION_HANDLERS))
        or (len(modules) == len(core_modules)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) not in (
                     (core_auth, PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS,
                      PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS, PRE_LOBBY_AUTHENTICATION_HANDLERS,
                      PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS, PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS,
                      PRE_BOARD_AUTHENTICATION_HANDLERS, PRE_AUTOCHESS_AUTHENTICATION_HANDLERS,
                      PRE_KADAS_AUTHENTICATION_HANDLERS, PRE_SUMMER_AUTHENTICATION_HANDLERS,
                      PRE_VEHICLE_AUTHENTICATION_HANDLERS, *PRE_CORE_HANDLER_CONTRACTS)
                     if previous_binding else (core_auth,))))
        or (previous_binding and len(modules) == len(PRE_BIRTHDAY_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_BIRTHDAY_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) not in PRE_CORE_HANDLER_CONTRACTS))
        or (previous_binding and len(modules) == len(PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) != PRE_VEHICLE_AUTHENTICATION_HANDLERS))
        or (previous_binding and len(modules) == len(PRE_SUMMER_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_SUMMER_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) not in (
                     PRE_SUMMER_AUTHENTICATION_HANDLERS, PRE_VEHICLE_AUTHENTICATION_HANDLERS, *PRE_CORE_HANDLER_CONTRACTS)))
        or (previous_binding and len(modules) == len(PRE_VEHICLE_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_VEHICLE_SQLITE_MODULE_NAMES
                 or type(manifest.get('handlers')) is not dict
                 or tuple(manifest['handlers'].get('authentication', ())) not in (
                     PRE_VEHICLE_AUTHENTICATION_HANDLERS, *PRE_CORE_HANDLER_CONTRACTS)))
        or (previous_binding and len(modules) == len(PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or tuple(manifest["handlers"].get("authentication", ())) != CURRENT_AUTHENTICATION_HANDLERS))
        or (previous_binding and len(modules) == len(CURRENT_SQLITE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != CURRENT_SQLITE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or tuple(manifest["handlers"].get("authentication", ())) != CURRENT_AUTHENTICATION_HANDLERS))
        or (previous_binding and len(modules) == len(PRE_BATTLE_MODULE_NAMES)
            and (format_version != LEGACY_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_BATTLE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_BATTLE_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(CURRENT_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != CURRENT_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in
                    (list(PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS),
                     list(CURRENT_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == len(PRE_NORMAL_GUIDES_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_NORMAL_GUIDES_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_CANTEEN_BUSINESS_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_CANTEEN_BUSINESS_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_CANTEEN_DISPATCH_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_CANTEEN_DISPATCH_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_SDK_IMAGES_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_SDK_IMAGES_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_SDK_IMAGES_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_SDK_PRODUCERS_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_SDK_PRODUCERS_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_COLLECTED_INTEGRATION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_COLLECTED_INTEGRATION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in (
                     list(PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS),
                     list(PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == len(PRE_SAMPLE_INTEGRATION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_SAMPLE_INTEGRATION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_CONTRACT_EXHAUSTION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_CONTRACT_EXHAUSTION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_OFFLINE_COMPLETION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_OFFLINE_COMPLETION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_CONTRACT_COMPLETION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_CONTRACT_COMPLETION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_EVIDENCE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_EVIDENCE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in
                    (list(PRE_EVIDENCE_AUTHENTICATION_HANDLERS),
                     list(PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == len(PRE_TRUST_EXCHANGE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_TRUST_EXCHANGE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_REMAINING_CATALOG_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_REMAINING_CATALOG_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_SAMPLE_COMPLETION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_SAMPLE_COMPLETION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in
                    (list(PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS),
                     list(PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS),
                     list(PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == len(PRE_BUSINESS_EXPANSION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_BUSINESS_EXPANSION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_ITEM_USE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_ITEM_USE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_MAIL_CATALOG_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_MAIL_CATALOG_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_GM_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_GM_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_GM_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_STORY_CHAT_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_STORY_CHAT_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_STORY_CHAT_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_HALL_INTERACTION_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_HALL_INTERACTION_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_PROFILE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_PROFILE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in
                    (list(PRE_PROFILE_AUTHENTICATION_HANDLERS),
                     list(PRE_RANK_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == len(PRE_RANDOM_COMPAT_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_RANDOM_COMPAT_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_MAINLINE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_MAINLINE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_MAINLINE_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_CAPTURED_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_CAPTURED_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_CAPTURED_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_EXPIRED_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_EXPIRED_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_EXPIRED_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_PROLOGUE_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_PROLOGUE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_PROLOGUE_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_STORY_MODULE_NAMES)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != PRE_STORY_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_STORY_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == len(PRE_SEIZURE_MODULE_NAMES)
            and (set(modules) != PRE_SEIZURE_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication")
                    != list(PRE_SEIZURE_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == 50
            and (set(modules) != PRE_LOADOUT_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") not in
                    (list(PRE_INSTALL_AUTHENTICATION_HANDLERS), list(PRE_LOADOUT_AUTHENTICATION_HANDLERS))))
        or (previous_binding and len(modules) == 44
            and set(modules) != PRE_CHIP_MODULE_NAMES - {
                "v5_server.business.h07_station",
                "v5_server.business.h07_station_rules",
                "v5_server.business.h07_equipment_enchant",
                "v5_server.business.h07_equipment_enchant_rules",
            })
        or (previous_binding and len(modules) == 48
            and (set(modules) != PRE_CHIP_MODULE_NAMES
                 or type(manifest.get("handlers")) is not dict
                 or manifest["handlers"].get("authentication") != list(PRE_CHIP_AUTHENTICATION_HANDLERS)))
        or (previous_binding and len(modules) == 44
            and (type(manifest.get("handlers")) is not dict
                 or type(manifest["handlers"].get("authentication")) is not list
                 or len(manifest["handlers"]["authentication"]) not in (80, 81)))
    ):
        _fail("manifest-role-count-invalid")
    for row in artifacts.values():
        _validate_sha_row(row, "manifest-artifact-invalid")
    for row in modules.values():
        _validate_sha_row(row, "manifest-module-invalid")
    listeners = manifest.get("listeners")
    handlers = manifest.get("handlers")
    expected_listener_capabilities = (
        LEGACY_LISTENER_CAPABILITIES
        if previous_binding and format_version == LEGACY_MANIFEST_FORMAT_VERSION
        else CURRENT_LISTENER_CAPABILITIES
    )
    expected_handler_groups = set(expected_listener_capabilities)
    if (
        type(listeners) is not list
        or len(listeners) != len(expected_listener_capabilities)
        or type(handlers) is not dict
        or set(handlers) != expected_handler_groups
        or any(type(handlers.get(key)) is not list for key in handlers)
        # Only a hash-bound replacement source may use historical contracts.
        # Current runs bind the exact implemented module and handler contracts.
        or len(handlers["authentication"]) not in (
            (39, 41, 45, 46, 54, 57, 58, 59, 80, 81, 82, 83,
             len(PRE_SEIZURE_AUTHENTICATION_HANDLERS), len(PRE_BATTLE_AUTHENTICATION_HANDLERS),
             len(PRE_STORY_AUTHENTICATION_HANDLERS),
             len(PRE_EXPIRED_AUTHENTICATION_HANDLERS), len(PRE_MAINLINE_AUTHENTICATION_HANDLERS),
             len(PRE_CAPTURED_AUTHENTICATION_HANDLERS),
             len(PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS),
             len(PRE_RANK_AUTHENTICATION_HANDLERS),
             len(PRE_PROFILE_AUTHENTICATION_HANDLERS),
             len(PRE_GM_AUTHENTICATION_HANDLERS),
             len(PRE_STORY_CHAT_AUTHENTICATION_HANDLERS),
             len(PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS),
             len(PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS),
             len(PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS),
             len(PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS),
             len(PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS),
             len(PRE_EVIDENCE_AUTHENTICATION_HANDLERS),
             len(PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS),
             len(PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS),
             len(PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS),
             len(PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS),
             len(PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS),
             len(PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS),
             len(PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS),
             len(PRE_SDK_IMAGES_AUTHENTICATION_HANDLERS),
             len(PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS),
             len(PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS),
             len(PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS),
             len(PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS),
             len(PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS),
             len(CURRENT_AUTHENTICATION_HANDLERS), len(PRE_VEHICLE_AUTHENTICATION_HANDLERS), len(PRE_SUMMER_AUTHENTICATION_HANDLERS), len(PRE_KADAS_AUTHENTICATION_HANDLERS), len(PRE_AUTOCHESS_AUTHENTICATION_HANDLERS), len(PRE_BOARD_AUTHENTICATION_HANDLERS), len(PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS), len(PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS), len(PRE_LOBBY_AUTHENTICATION_HANDLERS), len(PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS), len(PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS), *(len(handlers) for handlers in PRE_CORE_HANDLER_CONTRACTS),
             len(core_auth))
            if previous_binding else (len(CURRENT_AUTHENTICATION_HANDLERS), len(core_auth))
        )
        or any(type(handler) is not int for handler in handlers["authentication"])
        or (not previous_binding and tuple(handlers['authentication']) != (
            core_auth if set(modules) == core_modules else CURRENT_AUTHENTICATION_HANDLERS))
        or (len(handlers['authentication']) == len(core_auth)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or tuple(handlers['authentication']) != core_auth
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or tuple(handlers['authentication']) != PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_LOBBY_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or tuple(handlers['authentication']) != PRE_LOBBY_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or tuple(handlers['authentication']) != PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) != core_modules
                 or tuple(handlers['authentication']) != PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_BOARD_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_BOARD_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) != PRE_BOARD_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_AUTOCHESS_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_AUTOCHESS_SQLITE_MODULE_NAMES, PRE_BOARD_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) != PRE_AUTOCHESS_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_KADAS_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES, PRE_KADAS_SQLITE_MODULE_NAMES, PRE_AUTOCHESS_SQLITE_MODULE_NAMES, PRE_BOARD_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) != PRE_KADAS_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_SUMMER_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_SUMMER_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) != PRE_SUMMER_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers['authentication']) == len(PRE_VEHICLE_AUTHENTICATION_HANDLERS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, PRE_VEHICLE_SQLITE_MODULE_NAMES, PRE_SUMMER_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) != PRE_VEHICLE_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and any(len(handlers['authentication']) == len(contract) for contract in PRE_CORE_HANDLER_CONTRACTS)
            and (format_version != CURRENT_MANIFEST_FORMAT_VERSION
                 or set(modules) not in (PRE_BIRTHDAY_SQLITE_MODULE_NAMES, PRE_VEHICLE_SQLITE_MODULE_NAMES, PRE_SUMMER_SQLITE_MODULE_NAMES, core_modules)
                 or tuple(handlers['authentication']) not in PRE_CORE_HANDLER_CONTRACTS
                 or tuple(handlers.get('battle_udp', ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == LEGACY_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_BATTLE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_BATTLE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_BATTLE_MODULE_NAMES))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_SAMPLE_COMPLETION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS)
            and set(modules) == PRE_SAMPLE_COMPLETION_MODULE_NAMES
            and (tuple(handlers["authentication"]) != PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS)
            and set(modules) in (PRE_REMAINING_CATALOG_MODULE_NAMES, PRE_SAMPLE_COMPLETION_MODULE_NAMES)
            and (tuple(handlers["authentication"]) != PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_EVIDENCE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_EVIDENCE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_EVIDENCE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_EVIDENCE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_TRUST_EXCHANGE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_OFFLINE_COMPLETION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_CONTRACT_COMPLETION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS
                 or set(modules) != CURRENT_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(CURRENT_AUTHENTICATION_HANDLERS)
            and set(modules) == CURRENT_MODULE_NAMES
            and (tuple(handlers["authentication"]) != CURRENT_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS)
            and set(modules) == PRE_NORMAL_GUIDES_MODULE_NAMES
            and (tuple(handlers["authentication"]) != PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS)
            and set(modules) == PRE_CANTEEN_BUSINESS_MODULE_NAMES
            and (tuple(handlers["authentication"]) != PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_COLLECTED_INTEGRATION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_COLLECTED_INTEGRATION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_SAMPLE_INTEGRATION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"])
                    != PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_CONTRACT_EXHAUSTION_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_GM_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_GM_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_GM_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_STORY_CHAT_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_STORY_CHAT_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_STORY_CHAT_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS)
            and set(modules) == PRE_HALL_INTERACTION_MODULE_NAMES
            and (tuple(handlers["authentication"]) != PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_RANK_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_RANK_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_PROFILE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_PROFILE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_PROFILE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_PROFILE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_RANDOM_COMPAT_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_MAINLINE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_MAINLINE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_MAINLINE_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_CAPTURED_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_CAPTURED_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_CAPTURED_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_EXPIRED_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_EXPIRED_AUTHENTICATION_HANDLERS
                 or set(modules) not in (PRE_EXPIRED_MODULE_NAMES, PRE_PROLOGUE_MODULE_NAMES)
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and len(handlers["authentication"]) == len(PRE_STORY_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_STORY_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_STORY_MODULE_NAMES
                 or tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS))
        or (previous_binding and len(handlers["authentication"]) == len(PRE_SEIZURE_AUTHENTICATION_HANDLERS)
            and (tuple(handlers["authentication"]) != PRE_SEIZURE_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_SEIZURE_MODULE_NAMES))
        or (previous_binding and len(handlers["authentication"]) == 80
            and tuple(handlers["authentication"]) != CURRENT_AUTHENTICATION_HANDLERS[:80])
        or (previous_binding and len(handlers["authentication"]) == 81
            and tuple(handlers["authentication"]) != PRE_CHIP_AUTHENTICATION_HANDLERS)
        or (previous_binding and len(handlers["authentication"]) == 82
            and (tuple(handlers["authentication"]) != PRE_INSTALL_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_LOADOUT_MODULE_NAMES))
        or (previous_binding and len(handlers["authentication"]) == 83
            and (tuple(handlers["authentication"]) != PRE_LOADOUT_AUTHENTICATION_HANDLERS
                 or set(modules) != PRE_LOADOUT_MODULE_NAMES))
        or len(handlers["gateway"]) != 2
        or (format_version == CURRENT_MANIFEST_FORMAT_VERSION
            and tuple(handlers.get("battle_udp", ())) != CURRENT_BATTLE_UDP_HANDLERS)
    ):
        _fail("manifest-handler-count-invalid")
    for listener in listeners:
        if (
            type(listener) is not dict
            or set(listener) != {"capability", "address", "port"}
            or type(listener.get("capability")) is not str
            or listener.get("address") != "127.0.0.1"
            or type(listener.get("port")) is not int
            or not 1 <= listener["port"] <= 65535
        ):
            _fail("manifest-listener-invalid")

    if (
        tuple(listener["capability"] for listener in listeners)
        != expected_listener_capabilities
        or len({listener["port"] for listener in listeners}) != len(listeners)
    ):
        _fail("manifest-listener-invalid")

    cwd = _check_path_text(manifest.get("cwd"), must_exist="directory")
    runtime = manifest.get("runtime")
    environment = manifest.get("environment")
    bootstrap = manifest.get("bootstrap")
    if (
        type(runtime) is not dict
        or set(runtime) != {"executable", "base_prefix", "search_paths", "files", "lock"}
        or type(environment) is not dict
        or type(bootstrap) is not dict
    ):
        _fail("manifest-runtime-invalid")
    _validate_sha_row(runtime.get("executable"), "manifest-runtime-invalid")
    _check_path_text(runtime.get("base_prefix"))
    search_paths = runtime.get("search_paths")
    runtime_files = runtime.get("files")
    if (
        type(search_paths) is not list
        or not search_paths
        or any(type(path) is not str for path in search_paths)
        or type(runtime_files) is not list
        or not runtime_files
    ):
        _fail("manifest-runtime-invalid")
    for path in search_paths:
        _check_path_text(path)
    for row in runtime_files:
        _validate_sha_row(row, "manifest-runtime-invalid")
    _validate_sha_row(runtime.get("lock"), "manifest-runtime-invalid")
    _validate_sha_row(bootstrap, "manifest-bootstrap-invalid")
    if "TEMP" not in environment or "TMP" not in environment:
        _fail("manifest-environment-invalid")
    for name in ("TEMP", "TMP"):
        _check_path_text(environment.get(name))
    for name in ("SYSTEMROOT", "WINDIR"):
        if name in environment:
            _check_path_text(environment[name])
    probe = artifacts.get("sdk_probe_config")
    if type(probe) is not dict:
        _fail("manifest-probe-invalid")
    _check_path_text(probe.get("path"))
    _ = cwd


def _manifest_run_paths(manifest: dict) -> None:
    cwd = Path(manifest["cwd"])
    binding = cwd / "binding"
    temp = binding / "temp"
    runtime_lock = binding / "runtime-lock.json"
    sdk_config = cwd / "sdk-probe-config.json"
    if (
        manifest["runtime"]["lock"]["path"] != str(runtime_lock)
        or manifest["environment"]["TEMP"] != str(temp)
        or manifest["environment"]["TMP"] != str(temp)
        or manifest["artifacts"]["sdk_probe_config"]["path"] != str(sdk_config)
    ):
        _fail("manifest-run-path-invalid")
    _check_path_text(str(temp), must_exist="directory")
    _check_path_text(str(runtime_lock), must_exist="file")
    _check_path_text(str(sdk_config), must_exist="file")
    lock_raw = _stable_read(runtime_lock, MAX_CONFIG_BYTES)
    sdk_raw = _stable_read(sdk_config, MAX_CONFIG_BYTES)
    if _sha256(lock_raw) != manifest["runtime"]["lock"]["sha256"]:
        _fail("manifest-lock-hash-invalid")
    if _sha256(sdk_raw) != manifest["artifacts"]["sdk_probe_config"]["sha256"]:
        _fail("manifest-probe-hash-invalid")
    if type(_strict_json(lock_raw, MAX_CONFIG_BYTES, "manifest-lock-json-invalid")) is not dict:
        _fail("manifest-lock-json-invalid")
    if type(_strict_json(sdk_raw, MAX_CONFIG_BYTES, "manifest-probe-json-invalid")) is not dict:
        _fail("manifest-probe-json-invalid")


def validate_prepared_manifest(actual: dict, approved: dict) -> None:
    """Require a prepared manifest to match the approved r26 snapshot.

    Only cwd, runtime lock path, TEMP/TMP, and SDK probe config path may vary.
    Their replacement locations must match the isolated run's exact layout.
    """
    _manifest_shape(actual)
    _manifest_shape(approved)
    _manifest_run_paths(actual)
    _manifest_run_paths(approved)
    if _path_equal(Path(actual["cwd"]), Path(approved["cwd"])):
        _fail("manifest-cwd-not-isolated")

    actual_copy = json.loads(json.dumps(actual, ensure_ascii=True, allow_nan=False))
    approved_copy = json.loads(json.dumps(approved, ensure_ascii=True, allow_nan=False))
    actual_copy["cwd"] = approved_copy["cwd"]
    actual_copy["runtime"]["lock"]["path"] = approved_copy["runtime"]["lock"]["path"]
    for name in ("TEMP", "TMP"):
        actual_copy["environment"][name] = approved_copy["environment"][name]
    actual_copy["artifacts"]["sdk_probe_config"]["path"] = approved_copy["artifacts"]["sdk_probe_config"]["path"]
    if not _same_json(actual_copy, approved_copy):
        _fail("manifest-drift")


def _valid_uuid(value: object) -> bool:
    if type(value) is not str or UUID_RE.fullmatch(value) is None:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def _validate_plan(value: object, code: str) -> dict:
    if type(value) is not dict or set(value) != PLAN_FIELDS:
        _fail(code)
    if (
        type(value.get("format_version")) is not int
        or type(value.get("tuple")) is not dict
        or type(value.get("address")) is not str
        or type(value.get("port")) is not int
        or type(value.get("gateway_port")) is not int
        or type(value.get("game_port")) is not int
        or not _valid_uuid(value.get("local_seed_id"))
        or not _valid_uuid(value.get("instance_id"))
        or not _is_sha(value.get("manifest_sha256"))
        or not _is_sha(value.get("settings_store_config_sha256"))
    ):
        _fail(code)
    for field, item in value.items():
        if field.endswith("sha256") and not _is_sha(item):
            _fail(code)
    return value


def _validate_plan_matches_manifest(plan: dict, manifest: dict, code: str) -> None:
    artifacts = manifest["artifacts"]
    for role, field in ROLE_HEALTH.items():
        row = artifacts.get(role)
        if type(row) is not dict or plan.get(field) != row.get("sha256"):
            _fail(code)


def _validate_settings_config(config: object, expected_path: Path, manifest: dict, code: str) -> dict:
    sqlite = type(config) is dict and config.get("format_version") == 8
    if (
        type(config) is not dict
        or set(config) != (SETTINGS_CONFIG_FIELDS | {"storage_kind", "save_id"} if sqlite else SETTINGS_CONFIG_FIELDS)
        or type(config.get("format_version")) is not int
        or config.get("format_version") != (8 if sqlite else 7)
        or (sqlite and (config.get("storage_kind") != "sqlite-events-v1"
                        or type(config.get("save_id")) is not str
                        or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", config["save_id"])
                        or expected_path.suffix not in (".sqlite3", ".db")
                        or set(manifest.get("modules", {})) not in (PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES, CURRENT_SQLITE_MODULE_NAMES, PRE_CULTIVATE_SQLITE_MODULE_NAMES, PRE_ORDINARY_CHAPTER_MODULES, PRE_BIRTHDAY_SQLITE_MODULE_NAMES, PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, PRE_VEHICLE_SQLITE_MODULE_NAMES, PRE_SUMMER_SQLITE_MODULE_NAMES, PRE_CHAPTER_ELEVEN_SQLITE_MODULE_NAMES, PRE_KADAS_SQLITE_MODULE_NAMES, PRE_AUTOCHESS_SQLITE_MODULE_NAMES, PRE_BOARD_SQLITE_MODULE_NAMES, PRE_QUANZHOU_SQLITE_MODULE_NAMES, PRE_ROGUE_CARD_SQLITE_MODULE_NAMES, PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES, PRE_SPHERO_SQLITE_MODULE_NAMES, PRE_CULTIVATE_SQLITE_MODULE_NAMES, PRE_DRAW_TASK_SQLITE_MODULE_NAMES, PRE_ORDER_SQLITE_MODULE_NAMES, CORE_SQLITE_MODULE_NAMES)))
    ):
        _fail(code)
    config_path = _check_path_text(config.get("path"), must_exist=None if sqlite else "file")
    if sqlite:
        _check_regular_file(config_path, 2**63 - 1)
    if not _path_equal(config_path, expected_path):
        _fail(code)
    artifacts = manifest["artifacts"]
    binding = config.get("binding")
    expected_binding = {
        field: artifacts[role]["sha256"] for field, role in SETTINGS_BINDING_ROLES.items()
    }
    if (
        type(binding) is not dict
        or set(binding) != set(SETTINGS_BINDING_ROLES)
        or any(not _is_sha(value) for value in binding.values())
        or binding != expected_binding
        or config.get("navigation_catalog_sha256") != artifacts["navigation_catalog"]["sha256"]
        or config.get("progression_catalog_sha256") != artifacts["progression_catalog"]["sha256"]
    ):
        _fail(code)
    for field in (
        "navigation_catalog_sha256",
        "progression_catalog_sha256",
        "daily_sign_asset_sha256",
        "seven_day_activity_asset_sha256",
        "reward_capture_sha256",
        "role_gift_rules_sha256",
    ):
        if not _is_sha(config.get(field)):
            _fail(code)
    policy = config.get("archive_text_policy")
    generated = type(policy) is dict and policy.get("format_version") == 2
    source_fields = ({"initialization_policy_sha256", "preset_sha256"} if generated
                     else {"capture_sha256", "decoded_sha256"})
    if generated:
        seed_spec = artifacts["seed"]
        seed_raw = _stable_read(_check_path_text(seed_spec["path"], must_exist="file"), MAX_GUARD_BYTES)
        if _sha256(seed_raw) != seed_spec["sha256"]:
            _fail(code)
        seed = _strict_json(seed_raw, MAX_GUARD_BYTES, code)
        if (type(seed) is not dict or seed.get("format_version") != 6
                or seed.get("origin") != "generated-local-new-account"
                or any(policy.get(field) != seed.get(field) for field in source_fields)):
            _fail(code)
    if (
        type(policy) is not dict
        or set(policy) != {"format_version", "seed_sha256", "archives"} | source_fields
        or type(policy.get("format_version")) is not int
        or policy.get("format_version") != (2 if generated else 1)
        or any(not _is_sha(policy.get(field)) for field in source_fields)
        or policy.get("seed_sha256") != expected_binding["seed_sha256"]
        or type(policy.get("archives")) is not dict
        or (not generated and not policy["archives"])
        or len(policy["archives"]) > 4096
    ):
        _fail(code)
    for archive_id, slots in policy["archives"].items():
        if (
            type(archive_id) is not str
            or re.fullmatch(r"[1-9][0-9]{0,9}", archive_id, re.ASCII) is None
            or int(archive_id) > 0xFFFFFFFF
            or type(slots) is not list
            or not slots
            or any(type(slot) is not int or slot < 1 or slot > 5 for slot in slots)
            or slots != sorted(set(slots))
        ):
            _fail(code)
    return config


def _validate_guard_map(guard_hashes: object) -> dict[str, str]:
    if type(guard_hashes) is not dict or set(guard_hashes) != GUARD_NAMES:
        _fail("guard-map-invalid")
    for name, digest in guard_hashes.items():
        if (
            type(name) is not str
            or Path(name).is_absolute()
            or Path(name).name != name
            or name in ("", ".", "..")
            or ".." in Path(name).parts
            or not _is_sha(digest)
        ):
            _fail("guard-map-invalid")
    return dict(guard_hashes)


def _read_guards(data_root: Path, guard_hashes: dict[str, str]) -> dict[str, bytes]:
    raw_by_name = {}
    for name, digest in guard_hashes.items():
        path = data_root / name
        raw = _stable_read(path, MAX_GUARD_BYTES)
        if _sha256(raw) != digest:
            _fail("guard-hash-mismatch")
        raw_by_name[name] = raw

    seed = _strict_json(raw_by_name["local-sdk-cache-seed.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    owner = _strict_json(raw_by_name["SDK-cache-ownership.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    session = _strict_json(raw_by_name["local-initialization-session.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    hall_seed = _strict_json(raw_by_name["local-hall-seed-v5.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    content_config = _strict_json(raw_by_name["h07-content-config-v5.json"], MAX_GUARD_BYTES, "guard-json-invalid")
    sdk_config = _strict_json(raw_by_name[SDK_CONFIG_NAME], MAX_CONFIG_BYTES, "guard-json-invalid")
    if (
        type(seed) is not dict
        or type(seed.get("seed_id")) is not str
        or not _valid_uuid(seed.get("seed_id"))
        or type(owner) is not dict
        or owner.get("sdk_acceptance_confirmed") is not False
        or owner.get("seed_sha256") != guard_hashes["local-sdk-cache-seed.json"]
        or owner.get("seed_id") != seed.get("seed_id")
        or type(session) is not dict
        or session.get("mode") != "tls-local-initialization"
        or type(hall_seed) is not dict
        or type(content_config) is not dict
        or type(sdk_config) is not dict
    ):
        _fail("guard-binding-invalid")
    return raw_by_name


def _write_exclusive(path: Path, raw: bytes) -> None:
    try:
        with path.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        _fail("output-already-exists")
    except BindingError:
        raise
    except OSError:
        _fail("write-failed")


def _serialised_json(value: object, *, pretty: bool = True) -> bytes:
    _check_json_value(value)
    try:
        text = json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            indent=2 if pretty else None,
            separators=None if pretty else (",", ":"),
        )
        return (text + "\n").encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        _fail("json-value-invalid")


def _temporary_path(target: Path, label: str) -> Path:
    return target.with_name(f"{target.name}.client-binding-{label}-{uuid.uuid4().hex}.tmp")


def _write_temp(target: Path, raw: bytes, label: str) -> Path:
    temp = _temporary_path(target, label)
    _write_exclusive(temp, raw)
    return temp


def _read_hash(path: Path, max_bytes: int) -> str:
    return _sha256(_stable_read(path, max_bytes))


def _rollback_targets(
    targets: tuple[Path, ...],
    old_raw: dict[Path, bytes],
    old_hashes: dict[Path, str],
    new_hashes: dict[Path, str],
) -> None:
    for target in reversed(targets):
        try:
            current_hash = _read_hash(target, max(len(old_raw[target]), MAX_MANIFEST_BYTES))
            if current_hash == old_hashes[target]:
                continue
            if current_hash != new_hashes[target]:
                continue
            temp = _write_temp(target, old_raw[target], "rollback")
            if _read_hash(target, max(len(old_raw[target]), MAX_MANIFEST_BYTES)) != new_hashes[target]:
                try:
                    temp.unlink()
                except OSError:
                    pass
                continue
            os.replace(temp, target)
        except (BindingError, OSError):
            continue


def _write_failure_record(cwd: Path, code: str) -> None:
    try:
        path = cwd / f"client-binding-failure-{uuid.uuid4().hex}.json"
        _write_exclusive(
            path,
            _serialised_json({"format_version": 1, "status": "failed", "code": code}),
        )
    except (BindingError, OSError):
        return


def _validate_manifest_raw(manifest: dict, manifest_raw: bytes) -> str:
    parsed = _strict_json(manifest_raw, MAX_MANIFEST_BYTES, "manifest-json-invalid")
    _manifest_shape(parsed)
    if not _same_json(parsed, manifest):
        _fail("manifest-raw-mismatch")
    digest = _sha256(manifest_raw)
    _manifest_run_paths(manifest)
    disk_path = Path(manifest["cwd"]) / "binding" / "phase-manifest.json"
    if _sha256(_stable_read(disk_path, MAX_MANIFEST_BYTES)) != digest:
        _fail("manifest-drift")
    return digest


def _plan_matches_template(plan: dict, template: dict) -> None:
    if set(plan) != set(template) or set(plan) != PLAN_FIELDS:
        _fail("plan-template-invalid")
    for field in PLAN_FIELDS - PLAN_DYNAMIC_FIELDS - PLAN_REBINDABLE_ARTIFACT_FIELDS:
        if not _same_json(plan[field], template[field]):
            _fail("plan-template-drift")


def install_client_binding(
    data_root: Path,
    manifest: dict,
    manifest_raw: bytes,
    instance: str,
    template_raw: bytes,
    guard_hashes: dict[str, str],
    store_path: Path,
    *,
    _sqlite_reader=None,
    _sqlite_save_id=None,
) -> dict:
    """CAS-install a prepared manifest and its format-7 config into DATA.

    Save bytes are read for a bounded backup and checked unchanged, never
    instantiated or written. DATA rollback only replaces files still carrying
    this call's own new hash.
    """
    if not isinstance(data_root, Path) or not isinstance(store_path, Path):
        _fail("path-input-invalid")
    _check_directory(data_root)
    _check_path_text(str(data_root), must_exist="directory")
    # The legacy rebinding transaction snapshots raw JSON and is not a SQLite backup.
    sqlite = _sqlite_reader is not None
    if store_path.suffix in (".sqlite3", ".db") and not sqlite:
        _fail("sqlite-binding-upgrade-unsupported")
    if sqlite:
        if (not callable(_sqlite_reader) or not _valid_uuid(_sqlite_save_id)
                or store_path.suffix not in (".sqlite3", ".db")):
            _fail("sqlite-binding-invalid")
        _check_path_text(str(store_path), must_exist="file")
    else:
        _check_regular_file(store_path, MAX_SAVE_BYTES)
    if not _valid_uuid(instance):
        _fail("instance-invalid")
    guard_map = _validate_guard_map(guard_hashes)

    template = _validate_plan(
        _strict_json(template_raw, MAX_PLAN_BYTES, "template-json-invalid"),
        "plan-template-invalid",
    )
    for name, field in GUARD_PLAN_FIELDS.items():
        if guard_map[name] != template[field]:
            _fail("guard-template-mismatch")

    manifest_hash = _validate_manifest_raw(manifest, manifest_raw)
    config_row = manifest["artifacts"].get("settings_store_config")
    _validate_sha_row(config_row, "manifest-settings-config-invalid")
    master_config_path = _check_path_text(config_row["path"], must_exist="file")
    master_config_raw = _stable_read(master_config_path, MAX_CONFIG_BYTES)
    settings_config_hash = _sha256(master_config_raw)
    if settings_config_hash != config_row["sha256"]:
        _fail("manifest-settings-config-drift")
    master_config = _strict_json(master_config_raw, MAX_CONFIG_BYTES, "settings-config-json-invalid")
    _validate_settings_config(master_config, store_path, manifest, "settings-config-invalid")
    if sqlite and (master_config.get("format_version") != 8 or master_config.get("save_id") != _sqlite_save_id):
        _fail("sqlite-binding-invalid")
    new_plan = dict(template)
    new_plan.update(
        {
            "instance_id": instance,
            "manifest_sha256": manifest_hash,
            "settings_store_config_sha256": settings_config_hash,
        }
    )
    _validate_plan(new_plan, "plan-template-invalid")
    _validate_plan_matches_manifest(new_plan, manifest, "plan-artifact-mismatch")
    plan_raw = _serialised_json(new_plan)
    plan_hash = _sha256(plan_raw)

    data_paths = {name: data_root / name for name in DATA_BINDING_NAMES}
    raw_by_name = {
        PLAN_NAME: _stable_read(data_paths[PLAN_NAME], MAX_PLAN_BYTES),
        MANIFEST_NAME: _stable_read(data_paths[MANIFEST_NAME], MAX_MANIFEST_BYTES),
        SDK_CONFIG_NAME: _stable_read(data_paths[SDK_CONFIG_NAME], MAX_CONFIG_BYTES),
        SETTINGS_CONFIG_NAME: _stable_read(data_paths[SETTINGS_CONFIG_NAME], MAX_CONFIG_BYTES),
    }
    if type(_strict_json(raw_by_name[SDK_CONFIG_NAME], MAX_CONFIG_BYTES, "current-sdk-config-invalid")) is not dict:
        _fail("current-sdk-config-invalid")
    old_hashes_by_name = {name: _sha256(raw) for name, raw in raw_by_name.items()}
    if old_hashes_by_name[SDK_CONFIG_NAME] != guard_map[SDK_CONFIG_NAME]:
        _fail("guard-hash-mismatch")
    old_plan = _validate_plan(
        _strict_json(raw_by_name[PLAN_NAME], MAX_PLAN_BYTES, "current-plan-invalid"),
        "current-plan-invalid",
    )
    _plan_matches_template(old_plan, template)
    if old_plan["instance_id"] == instance and old_plan["manifest_sha256"] == manifest_hash:
        _fail("instance-already-bound")

    old_manifest_hash = old_plan["manifest_sha256"]
    if old_hashes_by_name[MANIFEST_NAME] != old_manifest_hash:
        _fail("current-manifest-drift")
    current_manifest = _strict_json(
        raw_by_name[MANIFEST_NAME], MAX_MANIFEST_BYTES, "current-manifest-invalid"
    )
    _manifest_shape(current_manifest, previous_binding=True)
    _manifest_run_paths(current_manifest)
    previous_manifest_path = Path(current_manifest["cwd"]) / "binding" / "phase-manifest.json"
    if _read_hash(previous_manifest_path, MAX_MANIFEST_BYTES) != old_manifest_hash:
        _fail("current-manifest-drift")
    old_settings_hash = old_plan["settings_store_config_sha256"]
    if old_hashes_by_name[SETTINGS_CONFIG_NAME] != old_settings_hash:
        _fail("current-settings-config-drift")
    current_settings = _strict_json(
        raw_by_name[SETTINGS_CONFIG_NAME], MAX_CONFIG_BYTES, "current-settings-config-invalid"
    )
    _validate_settings_config(
        current_settings, store_path, current_manifest, "current-settings-config-invalid"
    )
    if sqlite and (current_settings.get("format_version") != 8
                   or current_settings.get("save_id") != _sqlite_save_id
                   or current_settings.get("binding") != master_config.get("binding")):
        _fail("sqlite-binding-invalid")
    if current_manifest["artifacts"]["settings_store_config"]["sha256"] != old_settings_hash:
        _fail("current-settings-config-drift")
    _validate_plan_matches_manifest(old_plan, current_manifest, "current-plan-artifact-mismatch")
    for name, field in GUARD_PLAN_FIELDS.items():
        if guard_map[name] != old_plan[field]:
            _fail("guard-current-plan-mismatch")

    guard_raw_before = _read_guards(data_root, guard_map)
    guard_hashes_before = {name: _sha256(raw) for name, raw in guard_raw_before.items()}
    seed_value = _strict_json(
        guard_raw_before["local-sdk-cache-seed.json"], MAX_GUARD_BYTES, "guard-json-invalid"
    )
    if type(seed_value) is not dict or seed_value.get("seed_id") != template.get("local_seed_id"):
        _fail("guard-template-mismatch")
    if sqlite:
        try:
            save_value = _sqlite_reader(store_path, master_config["binding"], _sqlite_save_id)
        except Exception:
            _fail("sqlite-save-invalid")
        if (type(save_value) is not dict or type(save_value.get("revision")) is not int
                or save_value["revision"] < 0 or type(save_value.get("commit_id")) is not str):
            _fail("sqlite-save-invalid")
        save_raw, save_hash = None, None
    else:
        save_raw = _stable_read(store_path, MAX_SAVE_BYTES)
        save_value = _strict_json(save_raw, MAX_SAVE_BYTES, "save-json-invalid")
        if (type(save_value) is not dict or type(save_value.get("format_version")) is not int
                or save_value.get("format_version") != 7 or type(save_value.get("revision")) is not int
                or save_value.get("revision") < 0):
            _fail("save-schema-invalid")
        save_hash = _sha256(save_raw)

    cwd = Path(manifest["cwd"])
    backup_dir = cwd / "previous-client-binding"
    receipt_path = cwd / "client-binding-receipt.json"
    _reject_reparse_path(backup_dir)
    _reject_reparse_path(receipt_path)
    if backup_dir.exists() or receipt_path.exists():
        _fail("binding-output-exists")

    payloads = {
        data_paths[MANIFEST_NAME]: manifest_raw,
        data_paths[SETTINGS_CONFIG_NAME]: master_config_raw,
        data_paths[PLAN_NAME]: plan_raw,
    }
    old_raw_by_path = {data_paths[name]: raw_by_name[name] for name in DATA_BINDING_NAMES}
    old_hash_by_path = {data_paths[name]: old_hashes_by_name[name] for name in DATA_BINDING_NAMES}
    new_hash_by_path = {path: _sha256(raw) for path, raw in payloads.items()}
    replace_order = tuple(payloads)
    created_backup = False
    temp_paths: dict[Path, Path] = {}
    replaced: list[Path] = []

    try:
        backup_dir.mkdir(parents=False, exist_ok=False)
        created_backup = True
        backup_payload = dict(raw_by_name)
        if not sqlite:
            backup_payload[f"save-{store_path.name}"] = save_raw
        for name, raw in backup_payload.items():
            backup_file = backup_dir / name
            _write_exclusive(backup_file, raw)
            if _read_hash(backup_file, max(len(raw), 1)) != _sha256(raw):
                _fail("backup-verification-failed")

        for target, raw in payloads.items():
            temp_paths[target] = _write_temp(target, raw, "install")

        # Recheck the prepared run's source files after the DATA snapshot and
        # temp writes, immediately before the first compare-and-swap.
        if _read_hash(Path(manifest["cwd"]) / "binding" / "phase-manifest.json", MAX_MANIFEST_BYTES) != manifest_hash:
            _fail("manifest-drift")
        if _read_hash(master_config_path, MAX_CONFIG_BYTES) != settings_config_hash:
            _fail("manifest-settings-config-drift")

        for target in replace_order:
            current_hash = _read_hash(target, max(len(old_raw_by_path[target]), MAX_MANIFEST_BYTES))
            if current_hash == new_hash_by_path[target]:
                continue
            if current_hash != old_hash_by_path[target]:
                _fail("data-cas-mismatch")
            os.replace(temp_paths[target], target)
            temp_paths.pop(target, None)
            replaced.append(target)

        for temp in temp_paths.values():
            temp.unlink()
        temp_paths.clear()

        for target, expected in new_hash_by_path.items():
            if _read_hash(target, max(len(payloads[target]), MAX_MANIFEST_BYTES)) != expected:
                _fail("post-install-data-mismatch")
        if _read_hash(data_paths[SDK_CONFIG_NAME], MAX_CONFIG_BYTES) != old_hashes_by_name[SDK_CONFIG_NAME]:
            _fail("sdk-config-changed")

        guard_raw_after = _read_guards(data_root, guard_map)
        guard_hashes_after = {name: _sha256(raw) for name, raw in guard_raw_after.items()}
        if guard_hashes_after != guard_hashes_before:
            _fail("guard-changed-during-install")
        if sqlite:
            try:
                after_save = _sqlite_reader(store_path, master_config["binding"], _sqlite_save_id)
            except Exception:
                _fail("sqlite-save-invalid")
            if (after_save.get("revision"), after_save.get("commit_id")) != (save_value["revision"], save_value["commit_id"]):
                _fail("save-changed-during-install")
        elif _read_hash(store_path, MAX_SAVE_BYTES) != save_hash:
            _fail("save-changed-during-install")

        installed_plan_raw = _stable_read(data_paths[PLAN_NAME], MAX_PLAN_BYTES)
        installed_plan = _strict_json(installed_plan_raw, MAX_PLAN_BYTES, "post-install-plan-invalid")
        if not _same_json(installed_plan, new_plan):
            _fail("post-install-plan-mismatch")

        receipt = {
            "format_version": 1,
            "status": "manual-client-binding-installed",
            "instance": instance,
            "manifest_sha256": manifest_hash,
            "plan_sha256": plan_hash,
            "settings_store_config_sha256": settings_config_hash,
            "old_binding_hashes": old_hashes_by_name,
            "guard_hashes": guard_map,
            "save_sha256": save_hash,
            "save_revision": save_value["revision"],
            "backup_directory": str(backup_dir),
            "module_count": len(manifest["modules"]),
            "authentication_handler_count": len(manifest["handlers"]["authentication"]),
            "save_unchanged": True,
        }
        if sqlite:
            receipt.update(format_version=2, save_kind="sqlite-events-v1", save_commit_id=save_value["commit_id"])
            del receipt["save_sha256"]
        _write_exclusive(receipt_path, _serialised_json(receipt))
        result = {
            "instance": instance,
            "manifest_sha256": manifest_hash,
            "plan_sha256": plan_hash,
            "settings_store_config_sha256": settings_config_hash,
            "old_binding_hashes": old_hashes_by_name,
            "guard_hashes": guard_map,
            "save_sha256": save_hash,
            "save_revision": save_value["revision"],
            "backup_directory": str(backup_dir),
            "module_count": len(manifest["modules"]),
            "authentication_handler_count": len(manifest["handlers"]["authentication"]),
            "save_unchanged": True,
        }
        if sqlite:
            result.update(save_kind="sqlite-events-v1", save_commit_id=save_value["commit_id"])
            del result["save_sha256"]
        return result
    except BindingError as exc:
        _rollback_targets(tuple(replaced), old_raw_by_path, old_hash_by_path, new_hash_by_path)
        for temp in temp_paths.values():
            try:
                temp.unlink()
            except OSError:
                pass
        if created_backup:
            _write_failure_record(cwd, exc.code)
        raise
    except BaseException as exc:
        _rollback_targets(tuple(replaced), old_raw_by_path, old_hash_by_path, new_hash_by_path)
        for temp in temp_paths.values():
            try:
                temp.unlink()
            except OSError:
                pass
        if created_backup:
            _write_failure_record(cwd, "install-failed")
        if not isinstance(exc, Exception):
            raise
        _fail("install-failed")


def install_sqlite_client_binding(data_root, manifest, manifest_raw, instance, template_raw,
                                  guard_hashes, store_path, *, save_id, read_header):
    """CAS-install immutable controls after bounded identity/commit checks; never copy the DB."""
    return install_client_binding(data_root, manifest, manifest_raw, instance, template_raw,
                                  guard_hashes, store_path, _sqlite_reader=read_header,
                                  _sqlite_save_id=save_id)


__all__ = [
    "BindingError",
    "install_client_binding",
    "install_sqlite_client_binding",
    "validate_prepared_manifest",
]
