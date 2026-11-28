"""Own a manifest-bound SDK, region, local authentication, and initialization trial.

The controller uses only a generated local seed, bound local artifacts, and
synthetic fixtures. It never starts a client or forwards traffic upstream.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlencode


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.runtime.build_phase_manifest import build
from tools.lab import local_service_binding as source_admission
from v5_server.business import h05_tls_mix_login as token_login
from v5_server.business import h06_local_authentication as auth_login
from v5_server.business import h07_local_initialization as init_login
from v5_server.business import h07_daily_sign_rewards as _daily_sign
from v5_server.business import h07_continuous_rewards as _continuous_rewards
from v5_server.business import h07_role_transactions as _role_transactions
from v5_server.business.h07_initialization import load_initialization_plan as InitializationPlan
from v5_server.business import h06_local_voice_login as voice_login
from v5_server.business import h06_local_login as region_login
from v5_server.business.h06_session import SCHEMA_SHA256, SessionBroker, SessionError
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame, FrameDirection, IncrementalFrameDecoder, encode_client_frame
from v5_server.business import h05_tls_token_probe as token_probe
from v5_server.business import local_sdk_cache_seed as local_seed_module
from v5_server.business import local_mix_identity as local_mix_module


OUTPUT_ROOT = ROOT / "qa" / "h05" / "local-token-login-20261014-a"
REPARSE_POINT_FLAG = 0x400
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_CONFIG_BYTES = 4096
MAX_NAVIGATION_CATALOG_BYTES = 256 * 1024
MAX_PROGRESSION_CATALOG_BYTES = 256 * 1024
MAX_INITIALIZATION_ARTIFACT_BYTES = 4 * 1024 * 1024
MAX_HEALTH_BYTES = 4096
MAX_HTTP_REPLY_BYTES = 65536
MAX_TOKEN_RESPONSE_BYTES = token_login.MAX_TOKEN_RESPONSE_BYTES

MODULE_PATHS = {
    "v5_server": "v5_server/__init__.py",
    "v5_server.business": "v5_server/business/__init__.py",
    "v5_server.business.h06_session": "v5_server/business/h06_session.py",
    "v5_server.network": "v5_server/network/__init__.py",
    "v5_server.network.codec": "v5_server/network/codec.py",
    "v5_server.network.framing": "v5_server/network/framing.py",
    "v5_server.business.h05_tls_base_probe": "v5_server/business/h05_tls_base_probe.py",
    "v5_server.business.h05_tls_resources_probe": "v5_server/business/h05_tls_resources_probe.py",
    "v5_server.business.local_sdk_cache_seed": "v5_server/business/local_sdk_cache_seed.py",
    "v5_server.business.h05_tls_token_probe": "v5_server/business/h05_tls_token_probe.py",
    "v5_server.business.h05_tls_token_login": "v5_server/business/h05_tls_token_login.py",
    "v5_server.business.local_mix_identity": "v5_server/business/local_mix_identity.py",
    "v5_server.business.h05_tls_mix_login": "v5_server/business/h05_tls_mix_login.py",
    "v5_server.business.h06_local_login": "v5_server/business/h06_local_login.py",
    "v5_server.business.h06_local_voice_login": "v5_server/business/h06_local_voice_login.py",
    "v5_server.business.h06_local_authentication": "v5_server/business/h06_local_authentication.py",
    "v5_server.business.h07_initialization": "v5_server/business/h07_initialization.py",
    "v5_server.business.h07_progression": "v5_server/business/h07_progression.py",
    "v5_server.business.h07_account_snapshot": "v5_server/business/h07_account_snapshot.py",
    "v5_server.business.h07_local_initialization": "v5_server/business/h07_local_initialization.py",
    "v5_server.business.h07_daily_sign_rewards": "v5_server/business/h07_daily_sign_rewards.py",
    "v5_server.business.h07_continuous_rewards": "v5_server/business/h07_continuous_rewards.py",
    "v5_server.business.h07_settings_store": "v5_server/business/h07_settings_store.py",
    "v5_server.business.h07_navigation": "v5_server/business/h07_navigation.py",
    "v5_server.business.h07_archive_texts": "v5_server/business/h07_archive_texts.py",
    "v5_server.business.h07_trust_gifts": "v5_server/business/h07_trust_gifts.py",
    "v5_server.business.h07_role_transactions": "v5_server/business/h07_role_transactions.py",
    "v5_server.business.h07_favor_gifts": "v5_server/business/h07_favor_gifts.py",
    "v5_server.business.h07_role_stories": "v5_server/business/h07_role_stories.py",
    "v5_server.business.h07_role_collections": "v5_server/business/h07_role_collections.py",
    "v5_server.business.h07_role_archive_rules": "v5_server/business/h07_role_archive_rules.py",
    "v5_server.business.h07_task_rewards": "v5_server/business/h07_task_rewards.py",
    "v5_server.business.h07_local_resources": "v5_server/business/h07_local_resources.py",
    "v5_server.business.h07_station_shop": "v5_server/business/h07_station_shop.py",
    "v5_server.business.h07_character_growth": "v5_server/business/h07_character_growth.py",
    "v5_server.business.h07_character_growth_rules": "v5_server/business/h07_character_growth_rules.py",
    "v5_server.business.h07_passport": "v5_server/business/h07_passport.py",
    "v5_server.business.h07_mail_attachments": "v5_server/business/h07_mail_attachments.py",
    "v5_server.business.h07_client_guides": "v5_server/business/h07_client_guides.py",
    "v5_server.business.h07_equipment": "v5_server/business/h07_equipment.py",
    "v5_server.business.h07_equipment_rules": "v5_server/business/h07_equipment_rules.py",
    "v5_server.business.h07_servants": "v5_server/business/h07_servants.py",
    "v5_server.business.h07_servants_rules": "v5_server/business/h07_servants_rules.py",
    "v5_server.business.h07_gear_rpc": "v5_server/business/h07_gear_rpc.py",
    "v5_server.business.h07_station": "v5_server/business/h07_station.py",
    "v5_server.business.h07_station_rules": "v5_server/business/h07_station_rules.py",
    "v5_server.business.h07_equipment_enchant": "v5_server/business/h07_equipment_enchant.py",
    "v5_server.business.h07_equipment_enchant_rules": "v5_server/business/h07_equipment_enchant_rules.py",
    "v5_server.business.h07_chips": "v5_server/business/h07_chips.py",
    "v5_server.business.h07_chips_rules": "v5_server/business/h07_chips_rules.py",
    "v5_server.business.h07_astrolabe": "v5_server/business/h07_astrolabe.py",
    "v5_server.business.h07_astrolabe_rules": "v5_server/business/h07_astrolabe_rules.py",
    "v5_server.business.h07_mimir_plans": "v5_server/business/h07_mimir_plans.py",
    "v5_server.business.h07_equipment_plans": "v5_server/business/h07_equipment_plans.py",
    "v5_server.business.h07_formations": "v5_server/business/h07_formations.py",
    "v5_server.business.h07_formations_rules": "v5_server/business/h07_formations_rules.py",
    "v5_server.business.h07_battle_target": "v5_server/business/h07_battle_target.py",
    "v5_server.business.h08_seizure_rewards": "v5_server/business/h08_seizure_rewards.py",
    "v5_server.business.h08_seizure_rules": "v5_server/business/h08_seizure_rules.py",
    "v5_server.network.battle_wire": "v5_server/network/battle_wire.py",
    "v5_server.network.battle_report": "v5_server/network/battle_report.py",
    "v5_server.network.battle_channel": "v5_server/network/battle_channel.py",
    "v5_server.network.battle_endpoint": "v5_server/network/battle_endpoint.py",
    "v5_server.business.h08_battle_session": "v5_server/business/h08_battle_session.py",
    "v5_server.business.h08_battle_player": "v5_server/business/h08_battle_player.py",
    "v5_server.business.h08_seizure_battle": "v5_server/business/h08_seizure_battle.py",
    "v5_server.business.h08_story_rules": "v5_server/business/h08_story_rules.py",
    "v5_server.business.h08_story_replay": "v5_server/business/h08_story_replay.py",
    "v5_server.business.h08_prologue_rules": "v5_server/business/h08_prologue_rules.py",
    "v5_server.business.h08_expired_materials": "v5_server/business/h08_expired_materials.py",
    "v5_server.business.h08_chapter_rewards": "v5_server/business/h08_chapter_rewards.py",
    "v5_server.business.h08_battle_preferences": "v5_server/business/h08_battle_preferences.py",
    "v5_server.business.h08_resource_battles": "v5_server/business/h08_resource_battles.py",
    "v5_server.business.h08_resource_battle_rules": "v5_server/business/h08_resource_battle_rules.py",
    "v5_server.business.h08_resource_battle_rpc": "v5_server/business/h08_resource_battle_rpc.py",
    "v5_server.business.h08_captured_queries": "v5_server/business/h08_captured_queries.py",
    "v5_server.business.h08_captured_selections": "v5_server/business/h08_captured_selections.py",
    "v5_server.business.h08_equip_battle_rules": "v5_server/business/h08_equip_battle_rules.py",
    "v5_server.business.h08_equip_battles": "v5_server/business/h08_equip_battles.py",
    "v5_server.business.h08_joint_rotation": "v5_server/business/h08_joint_rotation.py",
    "v5_server.business.h08_profile": "v5_server/business/h08_profile.py",
    "v5_server.business.h08_gm": "v5_server/business/h08_gm.py",
    "v5_server.business.h08_story_chat": "v5_server/business/h08_story_chat.py",
    "v5_server.business.h08_hall_interaction": "v5_server/business/h08_hall_interaction.py",
    "v5_server.business.h08_mail_catalog": "v5_server/business/h08_mail_catalog.py",
    "v5_server.business.h08_item_use": "v5_server/business/h08_item_use.py",
    "v5_server.business.h08_draw_queries": "v5_server/business/h08_draw_queries.py",
    "v5_server.business.h08_achievement_rules": "v5_server/business/h08_achievement_rules.py",
    "v5_server.business.h08_achievement": "v5_server/business/h08_achievement.py",
    "v5_server.business.h08_weekly_mode_rules": "v5_server/business/h08_weekly_mode_rules.py",
    "v5_server.business.h08_weekly_modes": "v5_server/business/h08_weekly_modes.py",
    "v5_server.business.h08_daily_shop_rules": "v5_server/business/h08_daily_shop_rules.py",
    "v5_server.business.h08_daily_shop": "v5_server/business/h08_daily_shop.py",
    "v5_server.business.h08_configured_shop_rules": "v5_server/business/h08_configured_shop_rules.py",
    "v5_server.business.h08_configured_shop": "v5_server/business/h08_configured_shop.py",
    "v5_server.business.h08_item_grant_rules": "v5_server/business/h08_item_grant_rules.py",
    "v5_server.business.h08_item_grants": "v5_server/business/h08_item_grants.py",
    "v5_server.business.h08_polyhedron_redpoint": "v5_server/business/h08_polyhedron_redpoint.py",
    "v5_server.business.h07_hero_star_rules": "v5_server/business/h07_hero_star_rules.py",
    "v5_server.business.h08_hero_trial": "v5_server/business/h08_hero_trial.py",
    "v5_server.business.h07_hero_fragment_exchange": "v5_server/business/h07_hero_fragment_exchange.py",
    "v5_server.business.h07_trust_exchange": "v5_server/business/h07_trust_exchange.py",
    "v5_server.business.h07_weapon_modules": "v5_server/business/h07_weapon_modules.py",
    "v5_server.business.h07_servant_exchange": "v5_server/business/h07_servant_exchange.py",
    "v5_server.business.h08_shop_read_marks": "v5_server/business/h08_shop_read_marks.py",
    "v5_server.business.h08_transition": "v5_server/business/h08_transition.py",
    "v5_server.business.h08_transition_rules": "v5_server/business/h08_transition_rules.py",
    "v5_server.business.h08_dorm_preferences": "v5_server/business/h08_dorm_preferences.py",
    "v5_server.business.h08_item_exchange": "v5_server/business/h08_item_exchange.py",
    "v5_server.business.h08_race_collect": "v5_server/business/h08_race_collect.py",
    "v5_server.business.h08_race_collect_rules": "v5_server/business/h08_race_collect_rules.py",
    "v5_server.business.h08_dance_sequences": "v5_server/business/h08_dance_sequences.py",
    "v5_server.business.h08_rogue_collection": "v5_server/business/h08_rogue_collection.py",
    "v5_server.business.h08_letter_read_marks": "v5_server/business/h08_letter_read_marks.py",
    "v5_server.business.h08_accumulate_sign": "v5_server/business/h08_accumulate_sign.py",
    "v5_server.business.h08_month_card_tip": "v5_server/business/h08_month_card_tip.py",
    "v5_server.business.h08_equipment_decompose": "v5_server/business/h08_equipment_decompose.py",
    "v5_server.business.h08_equipment_decompose_rules": "v5_server/business/h08_equipment_decompose_rules.py",
    "v5_server.business.h08_recharge_rewards": "v5_server/business/h08_recharge_rewards.py",
    "v5_server.business.h08_recharge_rewards_rules": "v5_server/business/h08_recharge_rewards_rules.py",
    "v5_server.business.h08_weekly_read_marks": "v5_server/business/h08_weekly_read_marks.py",
    "v5_server.business.h08_diamond_exchange": "v5_server/business/h08_diamond_exchange.py",
    "v5_server.business.h08_relation_story_rewards": "v5_server/business/h08_relation_story_rewards.py",
    "v5_server.business.h08_relation_story_reward_rules": "v5_server/business/h08_relation_story_reward_rules.py",
    "v5_server.business.h08_loading_preferences": "v5_server/business/h08_loading_preferences.py",
    "v5_server.business.h08_combo_skill_upgrade": "v5_server/business/h08_combo_skill_upgrade.py",
    "v5_server.business.h08_combo_skill_upgrade_rules": "v5_server/business/h08_combo_skill_upgrade_rules.py",
    "v5_server.business.h08_newbie_level_rewards": "v5_server/business/h08_newbie_level_rewards.py",
    "v5_server.business.h08_newbie_level_reward_rules": "v5_server/business/h08_newbie_level_reward_rules.py",
    "v5_server.business.h08_activity_point_rewards": "v5_server/business/h08_activity_point_rewards.py",
    "v5_server.business.h08_activity_point_reward_rules": "v5_server/business/h08_activity_point_reward_rules.py",
    "v5_server.business.h08_skin_story_rewards": "v5_server/business/h08_skin_story_rewards.py",
    "v5_server.business.h08_skin_story_reward_rules": "v5_server/business/h08_skin_story_reward_rules.py",
    "v5_server.business.h08_oath_story_reads": "v5_server/business/h08_oath_story_reads.py",
    "v5_server.business.h08_oath_story_read_rules": "v5_server/business/h08_oath_story_read_rules.py",
    "v5_server.business.h08_backhome_details": "v5_server/business/h08_backhome_details.py",
    "v5_server.business.h08_draw_details_rules": "v5_server/business/h08_draw_details_rules.py",
    "v5_server.business.h08_hero_choice_rules": "v5_server/business/h08_hero_choice_rules.py",
    "v5_server.business.h08_hero_choice": "v5_server/business/h08_hero_choice.py",
    "v5_server.business.h08_unclaimed_tips": "v5_server/business/h08_unclaimed_tips.py",
    "v5_server.business.h08_dorm_layout": "v5_server/business/h08_dorm_layout.py",
    "v5_server.business.h08_sdk_images": "v5_server/business/h08_sdk_images.py",
    "v5_server.business.h08_idol_pve": "v5_server/business/h08_idol_pve.py",
    "v5_server.business.h08_idol_score": "v5_server/business/h08_idol_score.py",
    "v5_server.business.h08_canteen_claim": "v5_server/business/h08_canteen_claim.py",
    "v5_server.business.h08_canteen_claim_rules": "v5_server/business/h08_canteen_claim_rules.py",
    "v5_server.business.h08_canteen_dispatch_rules": "v5_server/business/h08_canteen_dispatch_rules.py",
    "v5_server.business.h08_normal_guides": "v5_server/business/h08_normal_guides.py",
    "v5_server.business.h08_normal_guides_rules": "v5_server/business/h08_normal_guides_rules.py",
    "v5_server.business.h08_canteen_business": "v5_server/business/h08_canteen_business.py",
    "v5_server.business.h08_canteen_business_rules": "v5_server/business/h08_canteen_business_rules.py",
    "v5_server.business.h09_history": "v5_server/business/h09_history.py",
    "v5_server.business.h09_sqlite_schema": "v5_server/business/h09_sqlite_schema.py",
    "v5_server.business.h09_sqlite_store": "v5_server/business/h09_sqlite_store.py",
    "v5_server.business.h09_state_schema": "v5_server/business/h09_state_schema.py",
    "v5_server.business.h09_state_codec": "v5_server/business/h09_state_codec.py",
    "v5_server.business.h09_state_parts": "v5_server/business/h09_state_parts.py",
    "v5_server.business.h09_runtime_state": "v5_server/business/h09_runtime_state.py",
    "v5_server.business.h09_settings_store": "v5_server/business/h09_settings_store.py",
    "v5_server.business.h09_receipts": "v5_server/business/h09_receipts.py",
    "v5_server.business.h09_confirmed_effects": "v5_server/business/h09_confirmed_effects.py",
    "v5_server.business.h09_actual_login": "v5_server/business/h09_actual_login.py",
    "v5_server.business.h09_draw_rules": "v5_server/business/h09_draw_rules.py",
    "v5_server.business.h08_chapter19_map": "v5_server/business/h08_chapter19_map.py",
    "v5_server.business.h08_chapter19_rules": "v5_server/business/h08_chapter19_rules.py",
    "v5_server.business.h08_chapter_v2_map": "v5_server/business/h08_chapter_v2_map.py",
    "v5_server.business.h08_chapter_v2_map_rules": "v5_server/business/h08_chapter_v2_map_rules.py",
    "v5_server.business.h09_hero_appearance": "v5_server/business/h09_hero_appearance.py",
    "v5_server.business.h09_hero_appearance_rules": "v5_server/business/h09_hero_appearance_rules.py",
    "v5_server.business.h09_resident_music": "v5_server/business/h09_resident_music.py",
    "v5_server.business.h09_resident_music_rules": "v5_server/business/h09_resident_music_rules.py",
    "v5_server.business.h09_dream_advance_rules": "v5_server/business/h09_dream_advance_rules.py",
    "v5_server.business.h09_dream_normal_data": "v5_server/business/h09_dream_normal_data.py",
    "v5_server.business.h09_dream_normal_rules": "v5_server/business/h09_dream_normal_rules.py",
    "v5_server.business.h09_mythic_normal_rules": "v5_server/business/h09_mythic_normal_rules.py",
    "v5_server.business.h09_newbie_sign": "v5_server/business/h09_newbie_sign.py",
    "v5_server.business.h09_warchess": "v5_server/business/h09_warchess.py",
    "v5_server.business.h09_warchess_rules": "v5_server/business/h09_warchess_rules.py",
    "v5_server.business.h09_warchess_hex_rules": "v5_server/business/h09_warchess_hex_rules.py",
    "v5_server.business.h09_warchess_data_rules": "v5_server/business/h09_warchess_data_rules.py",
    "v5_server.business.h09_warchess_data_maps_a": "v5_server/business/h09_warchess_data_maps_a.py",
    "v5_server.business.h09_warchess_data_maps_b": "v5_server/business/h09_warchess_data_maps_b.py",
    "v5_server.business.h09_warchess_adapter": "v5_server/business/h09_warchess_adapter.py",
    "v5_server.business.h09_warchess_battle": "v5_server/business/h09_warchess_battle.py",
    "v5_server.business.h09_backhome_skill_rules": "v5_server/business/h09_backhome_skill_rules.py",
    "v5_server.business.h09_backhome_skills": "v5_server/business/h09_backhome_skills.py",
    "v5_server.business.h09_canteen_human": "v5_server/business/h09_canteen_human.py",
    "v5_server.business.h09_canteen_staff": "v5_server/business/h09_canteen_staff.py",
    "v5_server.business.h09_polyhedron": "v5_server/business/h09_polyhedron.py",
    "v5_server.business.h09_polyhedron_rules": "v5_server/business/h09_polyhedron_rules.py",
    "v5_server.business.h09_polyhedron_data_contract": "v5_server/business/h09_polyhedron_data_contract.py",
    "v5_server.business.h09_polyhedron_data_cfg": "v5_server/business/h09_polyhedron_data_cfg.py",
    "v5_server.business.h09_polyhedron_data_catalog": "v5_server/business/h09_polyhedron_data_catalog.py",
    "v5_server.business.h09_polyhedron_data_trials": "v5_server/business/h09_polyhedron_data_trials.py",
    "v5_server.business.h09_polyhedron_projector": "v5_server/business/h09_polyhedron_projector.py",
    "v5_server.business.h09_polyhedron_adapter": "v5_server/business/h09_polyhedron_adapter.py",
    "v5_server.business.h09_polyhedron_receipts": "v5_server/business/h09_polyhedron_receipts.py",
    "v5_server.business.h09_polyhedron_battle": "v5_server/business/h09_polyhedron_battle.py",
    "v5_server.business.h09_polyhedron_task_rules": "v5_server/business/h09_polyhedron_task_rules.py",
    "v5_server.business.h09_pinball": "v5_server/business/h09_pinball.py",
    "v5_server.business.h09_ash": "v5_server/business/h09_ash.py",
    "v5_server.business.h09_newbie_task_data": "v5_server/business/h09_newbie_task_data.py",
    "v5_server.business.h09_newbie_lifecycle": "v5_server/business/h09_newbie_lifecycle.py",
    "v5_server.business.h09_ash_data": "v5_server/business/h09_ash_data.py",
    "v5_server.business.h09_ash_projector": "v5_server/business/h09_ash_projector.py",
    "v5_server.business.h09_ash_adapter": "v5_server/business/h09_ash_adapter.py",
    "v5_server.business.h09_ash_battle": "v5_server/business/h09_ash_battle.py",
    "v5_server.business.h09_ash_receipts": "v5_server/business/h09_ash_receipts.py",
    "v5_server.business.h09_ash_shared_progress": "v5_server/business/h09_ash_shared_progress.py",
    "v5_server.business.h09_skuld": "v5_server/business/h09_skuld.py",
    "v5_server.business.h09_skuld_data": "v5_server/business/h09_skuld_data.py",
    "v5_server.business.h09_skuld_projector": "v5_server/business/h09_skuld_projector.py",
    "v5_server.business.h09_skuld_adapter": "v5_server/business/h09_skuld_adapter.py",
    "v5_server.business.h09_skuld_battle": "v5_server/business/h09_skuld_battle.py",
    "v5_server.business.h09_skuld_receipts": "v5_server/business/h09_skuld_receipts.py",
    "v5_server.business.h09_skuld_shared_progress": "v5_server/business/h09_skuld_shared_progress.py",
    "v5_server.business.h09_osiris": "v5_server/business/h09_osiris.py",
    "v5_server.business.h09_osiris_data": "v5_server/business/h09_osiris_data.py",
    "v5_server.business.h09_osiris_seed": "v5_server/business/h09_osiris_seed.py",
    "v5_server.business.h09_osiris_projector": "v5_server/business/h09_osiris_projector.py",
    "v5_server.business.h09_osiris_adapter": "v5_server/business/h09_osiris_adapter.py",
    "v5_server.business.h09_osiris_battle": "v5_server/business/h09_osiris_battle.py",
    "v5_server.business.h09_osiris_receipts": "v5_server/business/h09_osiris_receipts.py",
    "v5_server.business.h09_osiris_shared_progress": "v5_server/business/h09_osiris_shared_progress.py",
    "v5_server.business.h09_newbie_v3": "v5_server/business/h09_newbie_v3.py",
    "v5_server.business.h09_newbie_v3_data": "v5_server/business/h09_newbie_v3_data.py",
    "v5_server.business.h09_newbie_v3_grants": "v5_server/business/h09_newbie_v3_grants.py",
    "v5_server.business.h09_newbie_v3_tasks": "v5_server/business/h09_newbie_v3_tasks.py",
    "v5_server.business.h09_newbie_v3_facts": "v5_server/business/h09_newbie_v3_facts.py",
    "v5_server.business.h09_newbie_v3_events": "v5_server/business/h09_newbie_v3_events.py",
    "v5_server.business.h09_newbie_v3_projector": "v5_server/business/h09_newbie_v3_projector.py",
    "v5_server.business.h09_newbie_v3_adapter": "v5_server/business/h09_newbie_v3_adapter.py",
    "v5_server.business.h09_newbie_v3_receipts": "v5_server/business/h09_newbie_v3_receipts.py",
    "v5_server.business.h09_newbie_v3_completion": "v5_server/business/h09_newbie_v3_completion.py",
    "v5_server.business.h09_hodur_data": "v5_server/business/h09_hodur_data.py",
    "v5_server.business.h09_hodur": "v5_server/business/h09_hodur.py",
    "v5_server.business.h09_hodur_projector": "v5_server/business/h09_hodur_projector.py",
    "v5_server.business.h09_hodur_tasks": "v5_server/business/h09_hodur_tasks.py",
    "v5_server.business.h09_hodur_adapter": "v5_server/business/h09_hodur_adapter.py",
    "v5_server.business.h09_hodur_battle": "v5_server/business/h09_hodur_battle.py",
    "v5_server.business.h09_hodur_receipts": "v5_server/business/h09_hodur_receipts.py",
    "v5_server.business.h09_tower_data": "v5_server/business/h09_tower_data.py",
    "v5_server.business.h09_tower": "v5_server/business/h09_tower.py",
    "v5_server.business.h09_tower_grants": "v5_server/business/h09_tower_grants.py",
    "v5_server.business.h09_tower_projector": "v5_server/business/h09_tower_projector.py",
    "v5_server.business.h09_tower_tasks": "v5_server/business/h09_tower_tasks.py",
    "v5_server.business.h09_tower_adapter": "v5_server/business/h09_tower_adapter.py",
    "v5_server.business.h09_tower_battle": "v5_server/business/h09_tower_battle.py",
    "v5_server.business.h09_tower_receipts": "v5_server/business/h09_tower_receipts.py",
    "v5_server.business.h09_teaching_data": "v5_server/business/h09_teaching_data.py",
    "v5_server.business.h09_teaching_player": "v5_server/business/h09_teaching_player.py",
    "v5_server.business.h09_teaching_progress": "v5_server/business/h09_teaching_progress.py",
    "v5_server.business.h09_teaching_owner": "v5_server/business/h09_teaching_owner.py",
    "v5_server.business.h09_teaching_tasks": "v5_server/business/h09_teaching_tasks.py",
    "v5_server.business.h09_teaching_adapter": "v5_server/business/h09_teaching_adapter.py",
    "v5_server.business.h09_teaching_battle": "v5_server/business/h09_teaching_battle.py",
    "v5_server.business.h09_teaching_receipts": "v5_server/business/h09_teaching_receipts.py",
    "v5_server.business.h09_birthday_rules": "v5_server/business/h09_birthday_rules.py",
    "v5_server.business.h09_profile_expiry": "v5_server/business/h09_profile_expiry.py",
    "v5_server.business.h09_core_verification_data": "v5_server/business/h09_core_verification_data.py",
    "v5_server.business.h09_core_verification_grants": "v5_server/business/h09_core_verification_grants.py",
    "v5_server.business.h09_core_normal": "v5_server/business/h09_core_normal.py",
    "v5_server.business.h09_core_normal_projector": "v5_server/business/h09_core_normal_projector.py",
    "v5_server.business.h09_core_normal_receipts": "v5_server/business/h09_core_normal_receipts.py",
    "v5_server.business.h09_core_normal_adapter": "v5_server/business/h09_core_normal_adapter.py",
    "v5_server.business.h09_core_normal_battle": "v5_server/business/h09_core_normal_battle.py",
    "v5_server.business.h09_core_verification_conditions": "v5_server/business/h09_core_verification_conditions.py",
    "v5_server.business.h09_core_challenge_scope": "v5_server/business/h09_core_challenge_scope.py",
    "v5_server.business.h09_core_challenge": "v5_server/business/h09_core_challenge.py",
    "v5_server.business.h09_core_challenge_projector": "v5_server/business/h09_core_challenge_projector.py",
    "v5_server.business.h09_core_challenge_adapter": "v5_server/business/h09_core_challenge_adapter.py",
    "v5_server.business.h09_core_challenge_battle": "v5_server/business/h09_core_challenge_battle.py",
    "v5_server.business.h09_pinball_rules": "v5_server/business/h09_pinball_rules.py",
    "v5_server.business.h09_pinball_projector": "v5_server/business/h09_pinball_projector.py",
    "v5_server.business.h09_pinball_adapter": "v5_server/business/h09_pinball_adapter.py",
    "v5_server.business.h09_pinball_receipts": "v5_server/business/h09_pinball_receipts.py",
    "v5_server.business.h09_pinball_task_rules": "v5_server/business/h09_pinball_task_rules.py",
    "v5_server.business.h09_dorm_skill_effects": "v5_server/business/h09_dorm_skill_effects.py",
    "v5_server.business.h09_pinball_battle_rules": "v5_server/business/h09_pinball_battle_rules.py",
    "v5_server.business.h09_pinball_battle": "v5_server/business/h09_pinball_battle.py",
    "v5_server.business.h09_chapter_empty_team": "v5_server/business/h09_chapter_empty_team.py",
    "v5_server.business.h09_canteen_human_receipts": "v5_server/business/h09_canteen_human_receipts.py",
    "v5_server.business.h09_rogueteam_activity_rules": "v5_server/business/h09_rogueteam_activity_rules.py",
    "v5_server.business.h09_rogueteam_intents": "v5_server/business/h09_rogueteam_intents.py",
    "v5_server.business.h09_rogueteam_outside": "v5_server/business/h09_rogueteam_outside.py",
    "v5_server.business.h09_rogueteam_point_rules": "v5_server/business/h09_rogueteam_point_rules.py",
    "v5_server.business.h09_rogueteam_progression": "v5_server/business/h09_rogueteam_progression.py",
    "v5_server.business.h09_rogueteam_progression_data": "v5_server/business/h09_rogueteam_progression_data.py",
    "v5_server.business.h09_rogueteam_projector": "v5_server/business/h09_rogueteam_projector.py",
    "v5_server.business.h09_rogueteam_random": "v5_server/business/h09_rogueteam_random.py",
    "v5_server.business.h09_rogueteam_receipts": "v5_server/business/h09_rogueteam_receipts.py",
    "v5_server.business.h09_rogueteam_adapter": "v5_server/business/h09_rogueteam_adapter.py",
    "v5_server.business.h09_rogueteam_rules": "v5_server/business/h09_rogueteam_rules.py",
    "v5_server.business.h09_rogueteam_data": "v5_server/business/h09_rogueteam_data.py",
    "v5_server.business.h09_rogueteam_event_data": "v5_server/business/h09_rogueteam_event_data.py",
    "v5_server.business.h09_rogueteam": "v5_server/business/h09_rogueteam.py",
    "v5_server.business.h09_rogueteam_events": "v5_server/business/h09_rogueteam_events.py",
    "v5_server.business.h09_rogueteam_pool301": "v5_server/business/h09_rogueteam_pool301.py",
    "v5_server.business.h09_rogueteam_heroes": "v5_server/business/h09_rogueteam_heroes.py",
    "v5_server.business.h09_rogueteam_trial_rules": "v5_server/business/h09_rogueteam_trial_rules.py",
    "v5_server.business.h09_rogueteam_controls": "v5_server/business/h09_rogueteam_controls.py",
    "v5_server.business.h09_rogueteam_preparation": "v5_server/business/h09_rogueteam_preparation.py",
    "v5_server.business.h09_rogueteam_tactics": "v5_server/business/h09_rogueteam_tactics.py",
    "v5_server.business.h09_rogueteam_tactic_bag": "v5_server/business/h09_rogueteam_tactic_bag.py",
    "v5_server.business.h09_rogueteam_task_data": "v5_server/business/h09_rogueteam_task_data.py",
    "v5_server.business.h09_rogueteam_task_rules": "v5_server/business/h09_rogueteam_task_rules.py",
    "v5_server.business.h09_rogueteam_active": "v5_server/business/h09_rogueteam_active.py",
    "v5_server.business.h09_rogueteam_run_state": "v5_server/business/h09_rogueteam_run_state.py",
    "v5_server.business.h09_rogueteam_run_actions": "v5_server/business/h09_rogueteam_run_actions.py",
    "v5_server.business.h09_rogueteam_shared_progress": "v5_server/business/h09_rogueteam_shared_progress.py",
    "v5_server.business.h09_rogueteam_run_facts": "v5_server/business/h09_rogueteam_run_facts.py",
    "v5_server.business.h09_rogueteam_presentation": "v5_server/business/h09_rogueteam_presentation.py",
    "v5_server.business.h09_rogueteam_battle_actions": "v5_server/business/h09_rogueteam_battle_actions.py",
    "v5_server.business.h09_rogueteam_window_actions": "v5_server/business/h09_rogueteam_window_actions.py",
    "v5_server.business.h09_rogueteam_player": "v5_server/business/h09_rogueteam_player.py",
    "v5_server.business.h09_rogueteam_battle": "v5_server/business/h09_rogueteam_battle.py",
    "v5_server.business.h09_rogueteam_room_actions": "v5_server/business/h09_rogueteam_room_actions.py",
    "v5_server.business.h09_birthday_mail": "v5_server/business/h09_birthday_mail.py",
    "v5_server.business.h09_vehicle_ball": "v5_server/business/h09_vehicle_ball.py",
    "v5_server.business.h09_vehicle_ball_adapter": "v5_server/business/h09_vehicle_ball_adapter.py",
    "v5_server.business.h09_vehicle_ball_data": "v5_server/business/h09_vehicle_ball_data.py",
    "v5_server.business.h09_vehicle_ball_projector": "v5_server/business/h09_vehicle_ball_projector.py",
    "v5_server.business.h09_vehicle_ball_receipts": "v5_server/business/h09_vehicle_ball_receipts.py",
    "v5_server.business.h09_vehicle_ball_rules": "v5_server/business/h09_vehicle_ball_rules.py",
    "v5_server.business.h09_vehicle_ball_task_rules": "v5_server/business/h09_vehicle_ball_task_rules.py",
    "v5_server.business.h09_summer_pub": "v5_server/business/h09_summer_pub.py",
    "v5_server.business.h09_summer_pub_adapter": "v5_server/business/h09_summer_pub_adapter.py",
    "v5_server.business.h09_summer_pub_battle": "v5_server/business/h09_summer_pub_battle.py",
    "v5_server.business.h09_summer_pub_data": "v5_server/business/h09_summer_pub_data.py",
    "v5_server.business.h09_summer_pub_projector": "v5_server/business/h09_summer_pub_projector.py",
    "v5_server.business.h09_summer_pub_receipts": "v5_server/business/h09_summer_pub_receipts.py",
    "v5_server.business.h09_summer_pub_tasks": "v5_server/business/h09_summer_pub_tasks.py",
    "v5_server.business.h09_summer_pub_teams": "v5_server/business/h09_summer_pub_teams.py",
    "v5_server.business.h08_ordinary_chapters": "v5_server/business/h08_ordinary_chapters.py",
    "v5_server.business.h08_chapter_eleven_rules": "v5_server/business/h08_chapter_eleven_rules.py",
    "v5_server.business.h09_kadas_adapter": "v5_server/business/h09_kadas_adapter.py",
    "v5_server.business.h09_kadas_data": "v5_server/business/h09_kadas_data.py",
    "v5_server.business.h09_kadas_projector": "v5_server/business/h09_kadas_projector.py",
    "v5_server.business.h09_kadas_race": "v5_server/business/h09_kadas_race.py",
    "v5_server.business.h09_kadas_task_rules": "v5_server/business/h09_kadas_task_rules.py",
    "v5_server.business.h09_autochess_adapter": "v5_server/business/h09_autochess_adapter.py",
    "v5_server.business.h09_autochess_battle": "v5_server/business/h09_autochess_battle.py",
    "v5_server.business.h09_autochess_combat": "v5_server/business/h09_autochess_combat.py",
    "v5_server.business.h09_autochess_combat_data": "v5_server/business/h09_autochess_combat_data.py",
    "v5_server.business.h09_autochess_enemy": "v5_server/business/h09_autochess_enemy.py",
    "v5_server.business.h09_autochess_enemy_data": "v5_server/business/h09_autochess_enemy_data.py",
    "v5_server.business.h09_autochess_positions": "v5_server/business/h09_autochess_positions.py",
    "v5_server.business.h09_autochess_preparation": "v5_server/business/h09_autochess_preparation.py",
    "v5_server.business.h09_autochess_progress": "v5_server/business/h09_autochess_progress.py",
    "v5_server.business.h09_autochess_progress_data": "v5_server/business/h09_autochess_progress_data.py",
    "v5_server.business.h09_autochess_projector": "v5_server/business/h09_autochess_projector.py",
    "v5_server.business.h09_autochess_props": "v5_server/business/h09_autochess_props.py",
    "v5_server.business.h09_autochess_receipts": "v5_server/business/h09_autochess_receipts.py",
    "v5_server.business.h09_autochess_round": "v5_server/business/h09_autochess_round.py",
    "v5_server.business.h09_autochess_session": "v5_server/business/h09_autochess_session.py",
    "v5_server.business.h09_autochess_shop": "v5_server/business/h09_autochess_shop.py",
    "v5_server.business.h09_autochess_shop_data": "v5_server/business/h09_autochess_shop_data.py",
    "v5_server.business.h09_summer_board_activity": "v5_server/business/h09_summer_board_activity.py",
    "v5_server.business.h09_summer_board_adapter": "v5_server/business/h09_summer_board_adapter.py",
    "v5_server.business.h09_summer_board_battle": "v5_server/business/h09_summer_board_battle.py",
    "v5_server.business.h09_summer_board_board": "v5_server/business/h09_summer_board_board.py",
    "v5_server.business.h09_summer_board_chance": "v5_server/business/h09_summer_board_chance.py",
    "v5_server.business.h09_summer_board_data": "v5_server/business/h09_summer_board_data.py",
    "v5_server.business.h09_summer_board_games": "v5_server/business/h09_summer_board_games.py",
    "v5_server.business.h09_summer_board_movement": "v5_server/business/h09_summer_board_movement.py",
    "v5_server.business.h09_summer_board_nested": "v5_server/business/h09_summer_board_nested.py",
    "v5_server.business.h09_summer_board_npc": "v5_server/business/h09_summer_board_npc.py",
    "v5_server.business.h09_summer_board_points": "v5_server/business/h09_summer_board_points.py",
    "v5_server.business.h09_summer_board_progress": "v5_server/business/h09_summer_board_progress.py",
    "v5_server.business.h09_summer_board_projector": "v5_server/business/h09_summer_board_projector.py",
    "v5_server.business.h09_summer_board_props": "v5_server/business/h09_summer_board_props.py",
    "v5_server.business.h09_summer_board_session": "v5_server/business/h09_summer_board_session.py",
    "v5_server.business.h09_summer_board_support": "v5_server/business/h09_summer_board_support.py",
    "v5_server.business.h09_quanzhou": "v5_server/business/h09_quanzhou.py",
    "v5_server.business.h09_quanzhou_contract_data": "v5_server/business/h09_quanzhou_contract_data.py",
    "v5_server.business.h09_quanzhou_adapter": "v5_server/business/h09_quanzhou_adapter.py",
    "v5_server.business.h09_quanzhou_battle": "v5_server/business/h09_quanzhou_battle.py",
    "v5_server.business.h09_quanzhou_data": "v5_server/business/h09_quanzhou_data.py",
    "v5_server.business.h09_quanzhou_projector": "v5_server/business/h09_quanzhou_projector.py",
    "v5_server.business.h09_quanzhou_receipts": "v5_server/business/h09_quanzhou_receipts.py",
    "v5_server.business.h08_return_rewards": "v5_server/business/h08_return_rewards.py",
    "v5_server.business.h08_return_rewards_rules": "v5_server/business/h08_return_rewards_rules.py",
    "v5_server.business.h09_pt_scroll": "v5_server/business/h09_pt_scroll.py",
    "v5_server.business.h09_pt_scroll_battle": "v5_server/business/h09_pt_scroll_battle.py",
    "v5_server.business.h09_pt_scroll_data": "v5_server/business/h09_pt_scroll_data.py",
    "v5_server.business.h09_pt_scroll_rules": "v5_server/business/h09_pt_scroll_rules.py",
    "v5_server.business.h08_idol_rank": "v5_server/business/h08_idol_rank.py",
    "v5_server.business.h08_idol_weekly": "v5_server/business/h08_idol_weekly.py",
    "v5_server.business.h09_rhythm_game": "v5_server/business/h09_rhythm_game.py",
    "v5_server.business.h09_limited_draw": "v5_server/business/h09_limited_draw.py",
    "v5_server.business.h09_limited_draw_data": "v5_server/business/h09_limited_draw_data.py",
    "v5_server.business.h09_sphero_adapter": "v5_server/business/h09_sphero_adapter.py",
    "v5_server.business.h09_sphero_battle": "v5_server/business/h09_sphero_battle.py",
    "v5_server.business.h09_sphero_data": "v5_server/business/h09_sphero_data.py",
    "v5_server.business.h09_sphero_leisure_data": "v5_server/business/h09_sphero_leisure_data.py",
    "v5_server.business.h09_sphero_projector": "v5_server/business/h09_sphero_projector.py",
    "v5_server.business.h09_sphero_receipts": "v5_server/business/h09_sphero_receipts.py",
    "v5_server.business.h09_profile_expiry_notices": "v5_server/business/h09_profile_expiry_notices.py",
    "v5_server.business.h09_rogue_card_adapter": "v5_server/business/h09_rogue_card_adapter.py",
    "v5_server.business.h09_rogue_card_data": "v5_server/business/h09_rogue_card_data.py",
    "v5_server.business.h09_rogue_card_projector": "v5_server/business/h09_rogue_card_projector.py",
    "v5_server.business.h09_rogue_card_receipts": "v5_server/business/h09_rogue_card_receipts.py",
    "v5_server.business.h09_rogue_card_rules": "v5_server/business/h09_rogue_card_rules.py",
    "v5_server.business.h09_rogue_card_task_rules": "v5_server/business/h09_rogue_card_task_rules.py",
    "v5_server.business.h09_quanzhou_trial_data": "v5_server/business/h09_quanzhou_trial_data.py",
    "v5_server.business.h09_cultivate_data": "v5_server/business/h09_cultivate_data.py",
    "v5_server.business.h09_cultivate_hero": "v5_server/business/h09_cultivate_hero.py",
    "v5_server.business.h09_cultivate_adapter": "v5_server/business/h09_cultivate_adapter.py",
    "v5_server.business.h09_canteen_manual_receipts": "v5_server/business/h09_canteen_manual_receipts.py",
    "v5_server.business.h09_draw_regression_tasks": "v5_server/business/h09_draw_regression_tasks.py",
    "v5_server.business.h09_local_orders": "v5_server/business/h09_local_orders.py",
}
SEIZURE_REWARD_HANDLERS = (35014,)
BATTLE_AUTHENTICATION_HANDLERS = (54030, 54032, 54300)
STORY_REPLAY_AUTHENTICATION_HANDLERS = (54034,)
EXPIRED_MATERIALS_AUTHENTICATION_HANDLERS = (17018,)
CAPTURED_AUTHENTICATION_HANDLERS = (54038, 15024, 19030, 32042, 56002)
CAPTURED_SELECTION_AUTHENTICATION_HANDLERS = (44016, 44024)
BATTLE_UDP_PORT_HANDLERS = (100, 123, 130, 132)
PROFILE_AUTHENTICATION_HANDLERS = (
    32012, 32014, 32032, 32034, 32114, 32116, 32120,
)
GM_AUTHENTICATION_HANDLERS = (32038, 32056, 19034)
STORY_CHAT_AUTHENTICATION_HANDLERS = (91002, 91006, 91014, 91016)
AUTHENTICATION_HANDLERS = tuple(init_login.STAGE_CONTRACT.authentication_handlers)


class ControllerError(RuntimeError):
    """A fixed, non-sensitive controller validation failure."""


def _lexists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _reject_reparse_path(path: Path) -> None:
    for candidate in (path, *path.parents):
        try:
            state = candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ControllerError("path-inspection-failed") from exc
        if stat.S_ISLNK(state.st_mode) or getattr(state, "st_file_attributes", 0) & REPARSE_POINT_FLAG:
            raise ControllerError("reparse-path")


def _stable_read(path: Path, max_bytes: int) -> bytes:
    try:
        initial = path.stat()
    except OSError as exc:
        raise ControllerError("input-unavailable") from exc
    if not stat.S_ISREG(initial.st_mode) or initial.st_size > max_bytes:
        raise ControllerError("input-size-or-type")

    chunks = []
    total = 0
    try:
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (initial.st_dev, initial.st_ino) != (opened.st_dev, opened.st_ino):
                raise ControllerError("input-changed")
            while chunk := stream.read(min(1024 * 1024, max_bytes + 1 - total)):
                total += len(chunk)
                if total > max_bytes:
                    raise ControllerError("input-size-or-type")
                chunks.append(chunk)
            after = os.fstat(stream.fileno())
        final = path.stat()
    except OSError as exc:
        raise ControllerError("input-unavailable") from exc

    def identity(value):
        return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns

    if (
        identity(initial) != identity(after)
        or identity(initial) != identity(final)
        or initial.st_ctime_ns != final.st_ctime_ns
        or opened.st_ctime_ns != after.st_ctime_ns
        or total != initial.st_size
    ):
        raise ControllerError("input-changed")
    return b"".join(chunks)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_new(path: Path, raw: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")


def _reject_json_constant(_value: str):
    raise ValueError("non-finite JSON number")


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _strict_json(raw: bytes, maximum=MAX_TOKEN_RESPONSE_BYTES):
    if type(raw) is not bytes or not raw or len(raw) > maximum:
        raise ControllerError("token-response-size")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ControllerError("token-response-bom")
    try:
        return json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (ValueError, UnicodeError, RecursionError):
        raise ControllerError("token-response-json") from None


VOICE_ROLES = ("voice_package_list", "voice_hash_ja", "voice_hash_zh")
VOICE_NAMES = ("voice_package_list_307_321.bytes", "voice_hash_ja_30700321.bytes", "voice_hash_zh_30700321.bytes")
VOICE_HASHES = (
    "91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9",
    "6546a6c6e405e22c9e5d068c30b2fe9d4bc543a060108a0900ab55086d4132ee",
    "c3785aa94114cbe0b8394fff74ed241136de84ce1bea869a72d62ee4958c3550",
)


def _validate_module_contract() -> None:
    contract = init_login.STAGE_CONTRACT
    if (
        len(MODULE_PATHS) != len(source_admission.CORE_SQLITE_MODULE_NAMES)
        or len(source_admission.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES) != 118
        or len(source_admission.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES) != 17
        or source_admission.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES != frozenset({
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
        or set(MODULE_PATHS) != source_admission.CORE_SQLITE_MODULE_NAMES
        or source_admission.PRE_REMAINING_CATALOG_MODULE_NAMES
        != source_admission.PRE_EVIDENCE_MODULE_NAMES - source_admission.CURRENT_REMAINING_CATALOG_MODULE_NAMES
        or source_admission.PRE_SAMPLE_COMPLETION_MODULE_NAMES
        != source_admission.PRE_REMAINING_CATALOG_MODULE_NAMES - source_admission.CURRENT_SAMPLE_COMPLETION_MODULE_NAMES
        or source_admission.PRE_CONTRACT_COMPLETION_MODULE_NAMES
        != (source_admission.PRE_TRUST_EXCHANGE_MODULE_NAMES
            | source_admission.CURRENT_TRUST_EXCHANGE_MODULE_NAMES)
        or source_admission.PRE_OFFLINE_COMPLETION_MODULE_NAMES
        != (source_admission.PRE_CONTRACT_COMPLETION_MODULE_NAMES
            | source_admission.CURRENT_CONTRACT_COMPLETION_MODULE_NAMES)
        or source_admission.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES
        != (source_admission.PRE_OFFLINE_COMPLETION_MODULE_NAMES
            | source_admission.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES)
        or source_admission.PRE_SAMPLE_INTEGRATION_MODULE_NAMES
        != (source_admission.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES
            | source_admission.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES)
        or source_admission.PRE_COLLECTED_INTEGRATION_MODULE_NAMES
        != (source_admission.PRE_SAMPLE_INTEGRATION_MODULE_NAMES
            | source_admission.CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES)
        or source_admission.PRE_SDK_IMAGES_MODULE_NAMES
        != (source_admission.PRE_COLLECTED_INTEGRATION_MODULE_NAMES
            | source_admission.CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES)
        or source_admission.PRE_SDK_PRODUCERS_MODULE_NAMES
        != (source_admission.PRE_SDK_IMAGES_MODULE_NAMES
            | source_admission.CURRENT_SDK_IMAGES_MODULE_NAMES)
        or len(source_admission.PRE_SDK_IMAGES_MODULE_NAMES) != 141
        or len(source_admission.PRE_SDK_PRODUCERS_MODULE_NAMES) != 142
        or source_admission.CURRENT_SDK_PRODUCERS_MODULE_NAMES != frozenset({
            "v5_server.business.h08_idol_pve",
            "v5_server.business.h08_idol_score",
            "v5_server.business.h08_canteen_claim",
            "v5_server.business.h08_canteen_claim_rules",
        })
        or source_admission.PRE_CANTEEN_DISPATCH_MODULE_NAMES != (source_admission.PRE_SDK_PRODUCERS_MODULE_NAMES
            | source_admission.CURRENT_SDK_PRODUCERS_MODULE_NAMES)
        or len(source_admission.PRE_CANTEEN_DISPATCH_MODULE_NAMES) != 146
        or len(source_admission.PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS) != 197
        or source_admission.PRE_CANTEEN_BUSINESS_MODULE_NAMES != (source_admission.PRE_CANTEEN_DISPATCH_MODULE_NAMES
            | {"v5_server.business.h08_canteen_dispatch_rules"}
            | source_admission.CURRENT_NORMAL_GUIDES_MODULE_NAMES)
        or source_admission.PRE_NORMAL_GUIDES_MODULE_NAMES
        != (source_admission.PRE_CANTEEN_DISPATCH_MODULE_NAMES
            | {"v5_server.business.h08_canteen_dispatch_rules"})
        or len(source_admission.PRE_NORMAL_GUIDES_MODULE_NAMES) != 147
        or len(source_admission.PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS) != 198
        or len(source_admission.PRE_CANTEEN_BUSINESS_MODULE_NAMES) != 149
        or len(source_admission.PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS) != 199
        or source_admission.CURRENT_CANTEEN_BUSINESS_MODULE_NAMES != frozenset({
            "v5_server.business.h08_canteen_business",
            "v5_server.business.h08_canteen_business_rules",
        })
        or source_admission.CURRENT_MODULE_NAMES != (source_admission.PRE_CANTEEN_BUSINESS_MODULE_NAMES
            | source_admission.CURRENT_CANTEEN_BUSINESS_MODULE_NAMES)
        or len(source_admission.CURRENT_MODULE_NAMES) != 151
        or source_admission.CURRENT_NORMAL_GUIDES_MODULE_NAMES != frozenset({
            "v5_server.business.h08_normal_guides",
            "v5_server.business.h08_normal_guides_rules",
        })
        or len(source_admission.PRE_SAMPLE_INTEGRATION_MODULE_NAMES) != 135
        or source_admission.CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES != frozenset({
            "v5_server.business.h08_backhome_details",
            "v5_server.business.h08_draw_details_rules",
        })
        or source_admission.PRE_BUSINESS_EXPANSION_MODULE_NAMES
        != source_admission.PRE_SAMPLE_COMPLETION_MODULE_NAMES - source_admission.CURRENT_BUSINESS_EXPANSION_MODULE_NAMES
        or any(
            path != (
                name.replace(".", "/") + "/__init__.py"
                if name in ("v5_server", "v5_server.business", "v5_server.network")
                else name.replace(".", "/") + ".py"
            )
            for name, path in MODULE_PATHS.items()
        )
        or MODULE_PATHS.get("v5_server.business.h08_chapter_rewards")
        != "v5_server/business/h08_chapter_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_battle_preferences")
        != "v5_server/business/h08_battle_preferences.py"
        or MODULE_PATHS.get("v5_server.business.h08_seizure_rewards")
        != "v5_server/business/h08_seizure_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_seizure_rules")
        != "v5_server/business/h08_seizure_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_story_rules")
        != "v5_server/business/h08_story_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_story_replay")
        != "v5_server/business/h08_story_replay.py"
        or MODULE_PATHS.get("v5_server.business.h08_prologue_rules")
        != "v5_server/business/h08_prologue_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_expired_materials")
        != "v5_server/business/h08_expired_materials.py"
        or MODULE_PATHS.get("v5_server.business.h08_resource_battles")
        != "v5_server/business/h08_resource_battles.py"
        or MODULE_PATHS.get("v5_server.business.h08_resource_battle_rules")
        != "v5_server/business/h08_resource_battle_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_resource_battle_rpc")
        != "v5_server/business/h08_resource_battle_rpc.py"
        or MODULE_PATHS.get("v5_server.business.h08_captured_queries")
        != "v5_server/business/h08_captured_queries.py"
        or MODULE_PATHS.get("v5_server.business.h08_captured_selections")
        != "v5_server/business/h08_captured_selections.py"
        or MODULE_PATHS.get("v5_server.business.h08_equip_battle_rules")
        != "v5_server/business/h08_equip_battle_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_equip_battles")
        != "v5_server/business/h08_equip_battles.py"
        or MODULE_PATHS.get("v5_server.business.h08_joint_rotation")
        != "v5_server/business/h08_joint_rotation.py"
        or MODULE_PATHS.get("v5_server.business.h08_gm")
        != "v5_server/business/h08_gm.py"
        or MODULE_PATHS.get("v5_server.business.h08_story_chat")
        != "v5_server/business/h08_story_chat.py"
        or MODULE_PATHS.get("v5_server.business.h08_mail_catalog")
        != "v5_server/business/h08_mail_catalog.py"
        or MODULE_PATHS.get("v5_server.business.h08_item_use")
        != "v5_server/business/h08_item_use.py"
        or MODULE_PATHS.get("v5_server.business.h08_hall_interaction")
        != "v5_server/business/h08_hall_interaction.py"
        or MODULE_PATHS.get("v5_server.business.h07_hero_star_rules")
        != "v5_server/business/h07_hero_star_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_hero_trial")
        != "v5_server/business/h08_hero_trial.py"
        or MODULE_PATHS.get("v5_server.business.h07_hero_fragment_exchange")
        != "v5_server/business/h07_hero_fragment_exchange.py"
        or MODULE_PATHS.get("v5_server.business.h07_trust_exchange")
        != "v5_server/business/h07_trust_exchange.py"
        or MODULE_PATHS.get("v5_server.business.h07_weapon_modules")
        != "v5_server/business/h07_weapon_modules.py"
        or MODULE_PATHS.get("v5_server.business.h07_servant_exchange")
        != "v5_server/business/h07_servant_exchange.py"
        or MODULE_PATHS.get("v5_server.business.h08_recharge_rewards")
        != "v5_server/business/h08_recharge_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_recharge_rewards_rules")
        != "v5_server/business/h08_recharge_rewards_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_weekly_read_marks")
        != "v5_server/business/h08_weekly_read_marks.py"
        or MODULE_PATHS.get("v5_server.business.h08_diamond_exchange")
        != "v5_server/business/h08_diamond_exchange.py"
        or MODULE_PATHS.get("v5_server.business.h08_relation_story_rewards")
        != "v5_server/business/h08_relation_story_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_relation_story_reward_rules")
        != "v5_server/business/h08_relation_story_reward_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_loading_preferences")
        != "v5_server/business/h08_loading_preferences.py"
        or MODULE_PATHS.get("v5_server.business.h08_combo_skill_upgrade")
        != "v5_server/business/h08_combo_skill_upgrade.py"
        or MODULE_PATHS.get("v5_server.business.h08_combo_skill_upgrade_rules")
        != "v5_server/business/h08_combo_skill_upgrade_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_newbie_level_rewards")
        != "v5_server/business/h08_newbie_level_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_newbie_level_reward_rules")
        != "v5_server/business/h08_newbie_level_reward_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_activity_point_rewards")
        != "v5_server/business/h08_activity_point_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_activity_point_reward_rules")
        != "v5_server/business/h08_activity_point_reward_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_skin_story_rewards")
        != "v5_server/business/h08_skin_story_rewards.py"
        or MODULE_PATHS.get("v5_server.business.h08_skin_story_reward_rules")
        != "v5_server/business/h08_skin_story_reward_rules.py"
        or MODULE_PATHS.get("v5_server.business.h08_oath_story_reads")
        != "v5_server/business/h08_oath_story_reads.py"
        or MODULE_PATHS.get("v5_server.business.h08_oath_story_read_rules")
        != "v5_server/business/h08_oath_story_read_rules.py"
        or SEIZURE_REWARD_HANDLERS != (35014,)
        or BATTLE_AUTHENTICATION_HANDLERS != (54030, 54032, 54300)
        or STORY_REPLAY_AUTHENTICATION_HANDLERS != (54034,)
        or EXPIRED_MATERIALS_AUTHENTICATION_HANDLERS != (17018,)
        or CAPTURED_AUTHENTICATION_HANDLERS != (54038, 15024, 19030, 32042, 56002)
        or CAPTURED_SELECTION_AUTHENTICATION_HANDLERS != (44016, 44024)
        or BATTLE_UDP_PORT_HANDLERS != (100, 123, 130, 132)
        or AUTHENTICATION_HANDLERS.count(32054) != 1
        or AUTHENTICATION_HANDLERS != tuple(contract.authentication_handlers)
        or len(AUTHENTICATION_HANDLERS) != len(source_admission.CORE_AUTHENTICATION_HANDLERS)
        or len(set(AUTHENTICATION_HANDLERS)) != len(source_admission.CORE_AUTHENTICATION_HANDLERS)
        or len(source_admission.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS) != 172
        or len(source_admission.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS) != 14
        or AUTHENTICATION_HANDLERS != source_admission.CORE_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[205:] != source_admission.CORE_BUSINESS_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[205:418] != source_admission.CURRENT_PRE_BUSINESS_INTEGRATION_BUSINESS_HANDLERS
        or AUTHENTICATION_HANDLERS[418:] != source_admission.BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS
        or len(AUTHENTICATION_HANDLERS) != 424
        or AUTHENTICATION_HANDLERS[:145] != source_admission.PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[:145][-47:-29]
        != (*SEIZURE_REWARD_HANDLERS, *BATTLE_AUTHENTICATION_HANDLERS,
            *STORY_REPLAY_AUTHENTICATION_HANDLERS,
            *EXPIRED_MATERIALS_AUTHENTICATION_HANDLERS, 24014, 13054,
            *CAPTURED_AUTHENTICATION_HANDLERS,
            *CAPTURED_SELECTION_AUTHENTICATION_HANDLERS, 42004, 42002, 69002)
        or AUTHENTICATION_HANDLERS[:144][-28:-21] != PROFILE_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[:144][-21:-18] != GM_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[:144][-18:-14] != STORY_CHAT_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[:144][-14:]
        != (16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030)
        or AUTHENTICATION_HANDLERS[144:147] != (18034, 16016, 16020)
        or AUTHENTICATION_HANDLERS[:147] != source_admission.PRE_EVIDENCE_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[147:152] != (14012, 30006, 50014, 13018, 14032)
        or AUTHENTICATION_HANDLERS[152:153] != (73010,)
        or AUTHENTICATION_HANDLERS[153:157] != (14118, 46032, 14116, 46030)
        or AUTHENTICATION_HANDLERS[157:172] != (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024)
        or AUTHENTICATION_HANDLERS[:157] != source_admission.PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS
        or source_admission.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS != (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024)
        or source_admission.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        != (source_admission.PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS
            + source_admission.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS)
        or AUTHENTICATION_HANDLERS[:172]
        != source_admission.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[172:186]
        != source_admission.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[:186]
        != source_admission.PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[186:189]
        != source_admission.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS
        or source_admission.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS
        != (58002, 58058, 63000)
        or AUTHENTICATION_HANDLERS[:189] != source_admission.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[189:194] != (58054, 12024, 58010, 58180, 58216)
        or AUTHENTICATION_HANDLERS[190:194] != (12024, 58010, 58180, 58216)
        or AUTHENTICATION_HANDLERS[:194]
        != source_admission.PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[194:197]
        != source_admission.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[194:197] != (58018, 58164, 58186)
        or AUTHENTICATION_HANDLERS[:197] != source_admission.PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[197:198] != (58102,)
        or AUTHENTICATION_HANDLERS[198:199] != (12012,)
        or AUTHENTICATION_HANDLERS[:199] != source_admission.PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[199:205] != (58104, 58114, 58106, 58100, 58012, 58138)
        or source_admission.CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS != (58104, 58114, 58106)
        or AUTHENTICATION_HANDLERS[:203] != source_admission.PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS
        or AUTHENTICATION_HANDLERS[203:205] != source_admission.CURRENT_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS
        or source_admission.CURRENT_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS != (58012, 58138)
        or source_admission.PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS
        != (*source_admission.PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS, 58102)
        or source_admission.CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS != (12012,)
        or AUTHENTICATION_HANDLERS[:198]
        != source_admission.PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS
        or source_admission.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        != (34012, 34118, 71116, 44014, 44032, 15020,
            73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510)
        or source_admission.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS
        != source_admission.PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS + (73010,)
        or AUTHENTICATION_HANDLERS[:153]
        != source_admission.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS
        or source_admission.CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS != (14118, 46032, 14116, 46030)
        or init_login.ENTRY != "v5_server.business.h07_local_initialization"
        or init_login.MODE != "tls-local-initialization"
        or tuple(init_login.ARTIFACT_ROLES[:len(voice_login.ARTIFACT_ROLES)]) != tuple(voice_login.ARTIFACT_ROLES)
        or tuple(init_login.HANDLERS) != (*voice_login.HANDLERS, *init_login.PUBLIC_QUERY_HANDLERS, *init_login.SDK_IMAGE_HANDLERS)
        or tuple(init_login.ARTIFACT_ROLES)
        != (*region_login.ARTIFACT_ROLES, *VOICE_ROLES, "content_config", "seed", "login_plan", "settings_store_config", "navigation_catalog", "progression_catalog")
        or tuple(init_login.HANDLERS)
        != (*region_login.HANDLERS, *(("GET /pc/resources/" + name) for name in VOICE_NAMES), *init_login.PUBLIC_QUERY_HANDLERS, *init_login.SDK_IMAGE_HANDLERS)
        or contract.mode != init_login.MODE
        or contract.entry != init_login.ENTRY
        or tuple(contract.artifact_roles) != tuple(init_login.ARTIFACT_ROLES)
        or tuple(contract.sdk_handlers) != tuple(init_login.HANDLERS)
        or contract.session_mode != init_login.MODE
        or contract.broker_mode != "authentication"
        or contract.phase != "initialization"
        or not _validate_digest(_daily_sign.SIGN_CFG_ASSET_SHA256)
        or tuple(contract.gateway_handlers) != (10038, 10050)
        or tuple(contract.authentication_handlers) != (
            10042, 10200, 10050, 32108, 12026, 14034, 32132, 19036, 27012,
            38014, 38016, 32054, 14042, 14102, 32044, 14046, 32016,
            30002, 30008, 30020, 30014, 30022, 14106, 14108,
            12002, 14104, 73020, 73016, 11010, 34024, 73012, 73014,
            14100, 52004, 52014, 71106, 71108, 71114,
            28010, 28014, 28016, 12046, 15016, 17012, 67012, 20012,
            30004, 14036, 46018, 14030, 14044, 34030, 34032, 34036,
            12112, 14014, 46016, 34034, 14120,
            13012, 13014, 13016, 13022, 13058, 46012, 46014, 46020, 46034,
            67002, 67004, 67006, 67008, 67010, 13028, 13030, 13032, 13034,
            13044, 13046, 13052, 13060, 50002, 50018, 14026, 14028, 14038, 14040, 50008, 50010, 50012, 13026, 13036, 13038, 13040, 63002, 63010, 43002, 43004, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054, 54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002, 32012, 32014, 32032, 32034, 32114, 32116, 32120, 32038, 32056, 19034, 91002, 91006, 91014, 91016, 16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016, 45204, 45106, 44028, 44030,
            18034, 16016, 16020, 14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030, 20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024,
            34012, 34118, 71116, 44014, 44032, 15020,
            73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510,
            58002, 58058, 63000, 58054, 12024, 58010, 58180, 58216,
            58018, 58164, 58186, 58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138,
            16010, 14016, 50006, 50016, 14512, 14514, 14516,
            58130, 58132, 58134, 58136, 58166, 44026,
            24030, 24032, 24034, 24036, 24038, 24062, 24064, 24066, 24068,
            14110, 14122, 34110, 34114, 11081, 61048, 61050,
            45108, 45110, 45004, 45006, 44010, 44012, 59002, 59006,
            49002, 49004, 49006, 49008, 49016, 49024,
            18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032,
            66000, 66002, 66004, 66034, 66036, 66038,
            12120, 89402, 89404, 88030, 88100, 88306, 88300, 88316, 88008, 88200, 88202, 88218,
            88004, 88024, 88102, 88222, 88224, 24052, 24054, 59012, 59014, 89422, 89424, 89426,
            75006, 75010, 75012,
            89018, 89030, 89434, 89804,
            89016, 89022, 89028, 89034, 89432, 89436, 89802, 89806,
            89014, 89026, 89036, 89038, 89438, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
            89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
            85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130, 79602, 28820, 28822, 28830, 28832, 28834, 32134, 13042,
            89602, 89604, 89606, 89608, 89610, 89612, 89616, 89618, 89620, 89622, 89624, 89626, 89628,
            32040, 32060, 32064, 32112, 32206, 32208,
            83003, 83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022, 59024, 58040, 58142, 58144, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154, 58154, 58192, 68152, 68186, 64078, 64084, 58116, 58108, 58120, 63006,
        )
    ):
        raise ControllerError("local-initialization-module-contract-mismatch")

def _validate_digest(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _prepare(args, parser, *, approved_runtime=None, output_root=None):
    output_root = OUTPUT_ROOT if output_root is None else output_root
    paths = (
        args.python,
        args.output,
        args.local_seed,
        args.certificate,
        args.private_key,
        args.base_response,
        args.open_certificate,
        args.open_private_key,
        args.update_response,
        args.resource_index,
        args.token_response,
        args.mix_identity,
        args.schema,
        args.session_config,
        args.voice_package_list,
        args.voice_hash_ja,
        args.voice_hash_zh,
        args.content_config,
        args.seed,
        args.login_plan,
        args.settings_store_config,
        args.navigation_catalog,
        args.progression_catalog,
        output_root,
        *(ROOT / value for value in MODULE_PATHS.values()),
    )
    if any(not path.is_absolute() or ".." in path.parts for path in paths):
        parser.error("absolute paths without parent traversal required")
    if not 1024 <= args.port <= 65535 or not 30 <= args.ttl <= 3600:
        parser.error("unprivileged integer port and bounded ttl required")

    digests = (
        args.python_sha256,
        args.certificate_der_sha256,
        args.open_certificate_der_sha256,
        args.base_response_sha256,
        args.update_response_sha256,
        args.resource_index_sha256,
        args.token_response_sha256,
        args.mix_identity_sha256,
        args.session_config_sha256,
        args.content_config_sha256,
        args.seed_sha256,
        args.login_plan_sha256,
        args.settings_store_config_sha256,
        args.navigation_catalog_sha256,
        args.progression_catalog_sha256,
    )
    if not all(_validate_digest(value) for value in digests):
        parser.error("lowercase SHA-256 bindings required")
    if args.mode != init_login.MODE:
        parser.error("local initialization mode is fixed")
    if (len({args.port,args.gateway_port,args.game_port,args.battle_udp_port}) != 4
            or any(type(p) is not int or not 1024 <= p <= 65535
                   for p in (args.port,args.gateway_port,args.game_port,args.battle_udp_port))):
        parser.error("distinct unprivileged listener ports required")

    for path in paths:
        _reject_reparse_path(path)
    try:
        root_resolved = output_root.resolve(strict=True)
        output_parent = args.output.parent.resolve(strict=True)
    except OSError:
        parser.error("reviewed output root must already exist")
    if (not output_root.is_dir() or output_root != root_resolved or output_parent != root_resolved or _lexists(args.output)
            or not args.output.name.startswith("initialization-login-")):
        parser.error("output must be a new initialization-login child of the reviewed private root")

    for path in paths:
        if path in (args.output, output_root):
            continue
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            parser.error("input path is unavailable")
        if resolved != path:
            parser.error("canonical input paths required")
        if not path.is_file():
            parser.error("regular input files required")

    seed_bytes = _stable_read(args.local_seed, local_seed_module.MAX_SEED_BYTES)
    try:
        seed = local_seed_module.parse_seed(seed_bytes)
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("local seed failed strict schema validation")
    seed_digest = _sha256(seed_bytes)

    mix_raw = _stable_read(args.mix_identity, local_mix_module.MAX_IDENTITY_BYTES)
    if _sha256(mix_raw) != args.mix_identity_sha256:
        parser.error("Mix identity hash binding mismatch")
    try:
        mix_identity = local_mix_module.parse_identity(
            mix_raw, expected_sdk_seed_id=seed.seed_id, expected_sdk_seed_sha256=seed_digest
        )
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("Mix identity failed local seed reference validation")

    token_response = _stable_read(args.token_response, MAX_TOKEN_RESPONSE_BYTES)
    token_response_digest = _sha256(token_response)
    if token_response_digest != args.token_response_sha256:
        parser.error("token response hash binding mismatch")
    try:
        generated_response_bytes = token_login.token_response_bytes(seed)
        generated_response = token_login.build_token_response(seed)
        actual_response_value = _strict_json(token_response)
        generated_response_value = _strict_json(generated_response_bytes)
        generated_profile = generated_response.get("data") if type(generated_response) is dict else None
        if (
            type(generated_response) is not dict
            or type(generated_response_bytes) is not bytes
            or type(generated_profile) is not dict
            or type(generated_profile.get("userId")) is not int
            or generated_profile.get("userId") != seed.sdk_user_id
            or generated_profile.get("token") != seed.sdk_token
            or _json_bytes(generated_response) != _json_bytes(generated_response_value)
            or _json_bytes(actual_response_value) != _json_bytes(generated_response)
        ):
            parser.error("token response does not semantically match generated local profile")
    except (TypeError, ValueError, UnicodeError, RecursionError, OverflowError, ControllerError):
        parser.error("token response failed local semantic binding")

    session_raw = _stable_read(args.session_config, 8192)
    session_digest = _sha256(session_raw)
    if session_digest != args.session_config_sha256:
        parser.error("session hash binding mismatch")
    try:
        session, local_session = region_login._parse_local_session_config(
            session_raw,
            expected_mode=init_login.MODE,
            broker_mode="authentication",
        )
    except (region_login.ProbeError, TypeError, ValueError, UnicodeError, RecursionError, OverflowError):
        parser.error("initialization session config failed strict schema validation")
    if (
        local_session.account != str(mix_identity.mix_user_id)
        or local_session.gateway_password != mix_identity.mix_token
        or local_session.game_port != args.game_port
        or session.get("local_mix_identity_sha256") != args.mix_identity_sha256
        or type(local_session.register_timestamp) is not int
        or local_session.register_timestamp == 0
        or type(local_session.uid_sign) is not str
        or re.fullmatch(r"[0-9a-f]{32}", local_session.uid_sign) is None
    ):
        parser.error("session local origin binding")
    schema_raw = _stable_read(args.schema, MAX_INPUT_BYTES)
    if _sha256(schema_raw) != SCHEMA_SHA256:
        parser.error("current schema hash mismatch")

    initialization_inputs = {
        "content_config": (args.content_config, args.content_config_sha256),
        "seed": (args.seed, args.seed_sha256),
        "login_plan": (args.login_plan, args.login_plan_sha256),
    }
    initialization_bytes = {}
    initialization_digests = {}
    for role, (path, expected_digest) in initialization_inputs.items():
        raw = _stable_read(path, MAX_INITIALIZATION_ARTIFACT_BYTES)
        digest = _sha256(raw)
        if not raw or digest != expected_digest:
            parser.error("initialization artifact hash binding mismatch")
        initialization_bytes[role] = raw
        initialization_digests[role] = digest
    settings_store_config_raw = _stable_read(args.settings_store_config, MAX_CONFIG_BYTES)
    if _sha256(settings_store_config_raw) != args.settings_store_config_sha256:
        parser.error("settings store config hash binding mismatch")
    try:
        settings_store_config = _strict_json(settings_store_config_raw, MAX_CONFIG_BYTES)
        settings_binding = settings_store_config.get("binding") if type(settings_store_config) is dict else None
        settings_path_text = settings_store_config.get("path") if type(settings_store_config) is dict else None
        settings_format = settings_store_config.get("format_version") if type(settings_store_config) is dict else None
        settings_policy = settings_store_config.get("archive_text_policy") if type(settings_store_config) is dict else None
        settings_navigation_digest = settings_store_config.get("navigation_catalog_sha256") if type(settings_store_config) is dict else None
        settings_progression_digest = settings_store_config.get("progression_catalog_sha256") if type(settings_store_config) is dict else None
        settings_daily_sign_digest = settings_store_config.get("daily_sign_asset_sha256") if type(settings_store_config) is dict else None
        settings_seven_day_digest = settings_store_config.get("seven_day_activity_asset_sha256") if type(settings_store_config) is dict else None
        settings_reward_capture_digest = settings_store_config.get("reward_capture_sha256") if type(settings_store_config) is dict else None
        settings_role_gift_rules_digest = settings_store_config.get("role_gift_rules_sha256") if type(settings_store_config) is dict else None
        if settings_format == 6:
            expected_settings_keys = {
                "format_version", "path", "binding", "archive_text_policy",
                "navigation_catalog_sha256", "progression_catalog_sha256", "daily_sign_asset_sha256",
                "seven_day_activity_asset_sha256", "reward_capture_sha256",
            }
        elif settings_format in (7, 8):
            expected_settings_keys = {
                "format_version", "path", "binding", "archive_text_policy",
                "navigation_catalog_sha256", "progression_catalog_sha256", "daily_sign_asset_sha256",
                "seven_day_activity_asset_sha256", "reward_capture_sha256", "role_gift_rules_sha256",
            }
            if settings_format == 8:
                expected_settings_keys |= {"storage_kind", "save_id"}
        else:
            expected_settings_keys = set()
        if (
            type(settings_store_config) is not dict
            or set(settings_store_config) != expected_settings_keys
            or type(settings_store_config.get("format_version")) is not int
            or settings_format not in (6, 7, 8)
            or (settings_format == 8 and (settings_store_config.get("storage_kind") != "sqlite-events-v1"
                or not source_admission._valid_uuid(settings_store_config.get("save_id"))
                or type(settings_path_text) is not str or Path(settings_path_text).suffix not in (".sqlite3", ".db")))
            or type(settings_binding) is not dict
            or set(settings_binding) != {"session_config_sha256", "seed_sha256", "content_config_sha256"}
            or settings_binding != {
                "session_config_sha256": session_digest,
                "seed_sha256": initialization_digests["seed"],
                "content_config_sha256": initialization_digests["content_config"],
            }
            or type(settings_path_text) is not str
            or not settings_path_text
        ):
            raise ValueError("settings store config shape or binding mismatch")
        if settings_format in (6, 7, 8):
            seed_value = _strict_json(initialization_bytes["seed"], MAX_INITIALIZATION_ARTIFACT_BYTES)
            generated = type(seed_value) is dict and seed_value.get("format_version") == 6
            source_fields = ({"initialization_policy_sha256", "preset_sha256"} if generated
                             else {"capture_sha256", "decoded_sha256"})
            policy_keys = {"format_version", "seed_sha256", "archives"} | source_fields
            policy_archives = settings_policy.get("archives") if type(settings_policy) is dict else None
            if (
                type(settings_policy) is not dict
                or set(settings_policy) != policy_keys
                or type(settings_policy.get("format_version")) is not int
                or settings_policy["format_version"] != (2 if generated else 1)
                or any(not _validate_digest(settings_policy.get(field)) for field in source_fields)
                or (generated and (seed_value.get("origin") != "generated-local-new-account"
                    or any(settings_policy.get(field) != seed_value.get(field) for field in source_fields)))
                or not _validate_digest(settings_policy.get("seed_sha256"))
                or settings_policy.get("seed_sha256") != initialization_digests["seed"]
                or type(policy_archives) is not dict
                or (not generated and not policy_archives)
                or len(policy_archives) > 4096
                or any(
                    type(archive_id) is not str
                    or re.fullmatch(r"[1-9][0-9]{0,9}", archive_id) is None
                    or int(archive_id) > 0xFFFFFFFF
                    or type(text_slots) is not list
                    or not text_slots
                    or any(type(slot) is not int or slot < 1 or slot > 5 for slot in text_slots)
                    or text_slots != sorted(set(text_slots))
                    for archive_id, text_slots in policy_archives.items()
                )
            ):
                raise ValueError("archive text policy shape or binding mismatch")
        role_rules_match = settings_role_gift_rules_digest == _role_transactions.RULES_SHA256
        if settings_format == 8 and not role_rules_match:
            from v5_server.business.h09_runtime_state import compatible_ruleset
            role_rules_match = compatible_ruleset(settings_role_gift_rules_digest, _role_transactions.RULES_SHA256)
        if (
            settings_format not in (6, 7, 8)
            or not _validate_digest(settings_navigation_digest)
            or settings_navigation_digest != args.navigation_catalog_sha256
            or not _validate_digest(settings_progression_digest)
            or settings_progression_digest != args.progression_catalog_sha256
            or not _validate_digest(settings_daily_sign_digest)
            or settings_daily_sign_digest != _daily_sign.SIGN_CFG_ASSET_SHA256
            or not _validate_digest(settings_seven_day_digest)
            or settings_seven_day_digest != _continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256
            or not _validate_digest(settings_reward_capture_digest)
            or settings_reward_capture_digest != _continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256
            or (settings_format in (7, 8) and (
                not _validate_digest(settings_role_gift_rules_digest)
                or not role_rules_match
            ))
        ):
            raise ValueError("settings bindings do not match navigation, progression, reward assets, and role gift rules")
        settings_store_path = Path(settings_path_text)
        if (
            not settings_store_path.is_absolute()
            or ".." in settings_store_path.parts
            or settings_store_path.name in ("", ".", "..")
            or str(settings_store_path) != settings_path_text
        ):
            raise ValueError("settings store path must be absolute and canonical")
        _reject_reparse_path(settings_store_path)
        settings_parent = settings_store_path.parent.resolve(strict=True)
        if settings_parent != settings_store_path.parent:
            raise ValueError("settings store parent must be canonical")
        if _lexists(settings_store_path):
            resolved_store = settings_store_path.resolve(strict=True)
            if resolved_store != settings_store_path or not settings_store_path.is_file():
                raise ValueError("settings store path must name a plain file")
    except (ControllerError, OSError, TypeError, ValueError, UnicodeError, RecursionError):
        parser.error("settings store config failed strict binding validation")
    navigation_catalog_raw = _stable_read(
        args.navigation_catalog, MAX_NAVIGATION_CATALOG_BYTES
    )
    navigation_catalog_digest = _sha256(navigation_catalog_raw)
    if not navigation_catalog_raw or navigation_catalog_digest != args.navigation_catalog_sha256:
        parser.error("navigation catalog hash binding mismatch")
    progression_catalog_raw = _stable_read(
        args.progression_catalog, MAX_PROGRESSION_CATALOG_BYTES
    )
    progression_catalog_digest = _sha256(progression_catalog_raw)
    if not progression_catalog_raw or progression_catalog_digest != args.progression_catalog_sha256:
        parser.error("progression catalog hash binding mismatch")
    try:
        initialization_plan = InitializationPlan(
            schema_raw,
            initialization_bytes["content_config"],
            initialization_bytes["seed"],
            initialization_bytes["login_plan"],
            session_config_sha256=session_digest,
        )
        initialization_plan.configure_progression(
            progression_catalog_raw, progression_catalog_digest
        )
    except SessionError:
        parser.error("initialization artifacts failed strict plan validation")

    voice_inputs = (args.voice_package_list,args.voice_hash_ja,args.voice_hash_zh)
    voice_bytes = {}
    for role,path,expected in zip(VOICE_ROLES,voice_inputs,VOICE_HASHES):
        raw = _stable_read(path,8*1024*1024)
        if _sha256(raw) != expected:
            parser.error("voice resource binding mismatch")
        voice_bytes[role] = raw

    source_hashes = {}
    source_paths = {}
    for name, relative_path in MODULE_PATHS.items():
        path = ROOT / relative_path
        raw = _stable_read(path, MAX_SOURCE_BYTES)
        source_hashes[name] = _sha256(raw)
        source_paths[name] = path.resolve(strict=True)

    resource_index = _stable_read(args.resource_index, token_probe._resources.MAX_RESOURCE_INDEX_BYTES)
    if not resource_index or _sha256(resource_index) != args.resource_index_sha256:
        parser.error("resource index hash binding mismatch")

    probe_config = {
        "format_version": 1,
        "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
        "mode": token_login.MODE,
        "base_certificate_der_sha256": args.certificate_der_sha256,
        "open_certificate_der_sha256": args.open_certificate_der_sha256,
        "base_response_sha256": args.base_response_sha256,
        "update_response_sha256": args.update_response_sha256,
        "resource_index_sha256": args.resource_index_sha256,
        "local_sdk_cache_seed_sha256": seed_digest,
        "sdk_token_response_sha256": token_response_digest,
        "local_mix_identity_sha256": args.mix_identity_sha256,
    }
    config_raw = _json_bytes(probe_config)
    if len(config_raw) > MAX_CONFIG_BYTES:
        parser.error("probe config exceeds module limit")
    try:
        token_login._startup_config(config_raw)
    except token_login.ProbeError:
        parser.error("token login config does not match entry contract")

    args.output.mkdir(parents=False, exist_ok=False)
    config_path = args.output / "sdk-probe-config.json"
    _write_new(config_path, config_raw)

    artifact_paths = {
        "sdk_probe_config": str(config_path),
        "base_tls_certificate_pem": str(args.certificate),
        "base_tls_private_key_pem": str(args.private_key),
        "open_tls_certificate_pem": str(args.open_certificate),
        "open_tls_private_key_pem": str(args.open_private_key),
        "sdk_base_response": str(args.base_response),
        "sdk_update_response": str(args.update_response),
        "sdk_resource_index": str(args.resource_index),
        "local_sdk_cache_seed": str(args.local_seed),
        "sdk_token_response": str(args.token_response),
        "local_mix_identity": str(args.mix_identity),
        "schema": str(args.schema),
        "local_session_config": str(args.session_config),
        **{role:str(path) for role,path in zip(VOICE_ROLES,voice_inputs)},
        "content_config": str(args.content_config),
        "seed": str(args.seed),
        "login_plan": str(args.login_plan),
        "settings_store_config": str(args.settings_store_config),
        "navigation_catalog": str(args.navigation_catalog),
        "progression_catalog": str(args.progression_catalog),
    }
    if tuple(artifact_paths) != init_login.ARTIFACT_ROLES:
        raise ControllerError("artifact-role-binding-mismatch")

    config = {
        "phase": "initialization",
        "entry": init_login.ENTRY,
        "modules": {name: str(path) for name, path in source_paths.items()},
        "artifacts": artifact_paths,
        "listeners": [
            {"capability":"sdk","address":"127.0.0.1","port":args.port},
            {"capability":"gateway","address":"127.0.0.1","port":args.gateway_port},
            {"capability":"authentication","address":"127.0.0.1","port":args.game_port},
            {"capability":"battle_udp","address":"127.0.0.1","port":args.battle_udp_port}],
        "handlers": {
            "sdk": list(init_login.HANDLERS),
            "gateway": list(init_login.STAGE_CONTRACT.gateway_handlers),
            "authentication": list(AUTHENTICATION_HANDLERS),
            "battle_udp": list(BATTLE_UDP_PORT_HANDLERS),
        },
    }
    binding, _environment = build(
        config,
        args.python,
        args.python_sha256,
        args.output / "binding",
        args.output,
        approved_runtime=approved_runtime,
    )
    manifest_raw = _stable_read(Path(binding["path"]), 16 * 1024 * 1024)
    if _sha256(manifest_raw) != binding["sha256"]:
        raise ControllerError("manifest-hash-mismatch")
    manifest = json.loads(manifest_raw)
    expected_listeners = [
        {"capability": "sdk", "address": "127.0.0.1", "port": args.port},
        {"capability": "gateway", "address": "127.0.0.1", "port": args.gateway_port},
        {"capability": "authentication", "address": "127.0.0.1", "port": args.game_port},
        {"capability": "battle_udp", "address": "127.0.0.1", "port": args.battle_udp_port},
    ]
    if (
        type(manifest.get("format_version")) is not int
        or manifest.get("format_version") != 3
        or manifest.get("phase") != "initialization"
        or manifest.get("enabled_phases") != ["sdk", "gateway", "authentication", "initialization"]
        or manifest.get("entry") != init_login.ENTRY
        or manifest.get("required_roles") != list(init_login.ARTIFACT_ROLES)
        or manifest.get("disabled_phases") != ["hall"]
        or manifest.get("listeners") != expected_listeners
        or manifest.get("handlers")
        != {
            "sdk": list(init_login.HANDLERS),
            "gateway": [10038, 10050],
            "authentication": list(AUTHENTICATION_HANDLERS),
            "battle_udp": list(BATTLE_UDP_PORT_HANDLERS),
        }
        or set(manifest.get("modules", {})) != set(MODULE_PATHS)
        or manifest.get("artifacts", {}).get("local_sdk_cache_seed", {}).get("sha256")
        != seed_digest
        or manifest.get("artifacts", {}).get("sdk_token_response", {}).get("sha256")
        != token_response_digest
        or manifest.get("artifacts", {}).get("local_mix_identity", {}).get("sha256")
        != args.mix_identity_sha256
        or manifest.get("artifacts", {}).get("sdk_probe_config", {}).get("sha256")
        != _sha256(config_raw)
        or manifest.get("artifacts", {}).get("content_config", {}).get("sha256")
        != initialization_digests["content_config"]
        or manifest.get("artifacts", {}).get("seed", {}).get("sha256")
        != initialization_digests["seed"]
        or manifest.get("artifacts", {}).get("login_plan", {}).get("sha256")
        != initialization_digests["login_plan"]
        or manifest.get("artifacts", {}).get("settings_store_config", {}).get("sha256")
        != args.settings_store_config_sha256
        or manifest.get("artifacts", {}).get("navigation_catalog", {}).get("sha256")
        != navigation_catalog_digest
        or manifest.get("artifacts", {}).get("progression_catalog", {}).get("sha256")
        != progression_catalog_digest
    ):
        raise ControllerError("manifest-source-or-artifact-binding-mismatch")
    for name, expected_path in source_paths.items():
        row = manifest["modules"][name]
        if row.get("path") != str(expected_path) or row.get("sha256") != source_hashes[name]:
            raise ControllerError("module-source-binding-mismatch")
    return {
        "seed": seed,
        "seed_digest": seed_digest,
        "resource_index": resource_index,
        "token_response": token_response,
        "token_response_value": actual_response_value,
        "token_response_digest": token_response_digest,
        "binding": binding,
        "manifest": manifest,
        "mix_identity": mix_identity,
        "local_session":local_session,
        "schema_raw":schema_raw,
        "session_digest":session_digest,
        "voice_bytes":voice_bytes,
        "initialization_plan":initialization_plan,
        "initialization_bytes":initialization_bytes,
        "initialization_digests":initialization_digests,
        "settings_store_config_digest": args.settings_store_config_sha256,
        "settings_store_config": settings_store_config,
        "navigation_catalog_digest": navigation_catalog_digest,
        "navigation_catalog_raw": navigation_catalog_raw,
        "progression_catalog_digest": progression_catalog_digest,
        "progression_catalog_raw": progression_catalog_raw,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-seed", required=True, type=Path)
    parser.add_argument("--token-response", required=True, type=Path)
    parser.add_argument("--token-response-sha256", required=True)
    parser.add_argument("--mix-identity", required=True, type=Path)
    parser.add_argument("--mix-identity-sha256", required=True)
    parser.add_argument("--port", type=int, default=18183)
    parser.add_argument("--gateway-port", type=int, default=18184)
    parser.add_argument("--game-port", type=int, default=18185)
    parser.add_argument("--battle-udp-port", type=int, required=True)
    parser.add_argument("--schema",required=True,type=Path)
    parser.add_argument("--session-config",required=True,type=Path)
    parser.add_argument("--session-config-sha256",required=True)
    parser.add_argument("--content-config", required=True, type=Path)
    parser.add_argument("--content-config-sha256", required=True)
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--seed-sha256", required=True)
    parser.add_argument("--login-plan", required=True, type=Path)
    parser.add_argument("--login-plan-sha256", required=True)
    parser.add_argument("--settings-store-config", required=True, type=Path)
    parser.add_argument("--settings-store-config-sha256", required=True)
    parser.add_argument("--navigation-catalog", required=True, type=Path)
    parser.add_argument("--navigation-catalog-sha256", required=True)
    parser.add_argument("--progression-catalog", required=True, type=Path)
    parser.add_argument("--progression-catalog-sha256", required=True)
    parser.add_argument("--voice-package-list",required=True,type=Path)
    parser.add_argument("--voice-hash-ja",required=True,type=Path)
    parser.add_argument("--voice-hash-zh",required=True,type=Path)
    parser.add_argument("--ttl", type=int, default=900)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--mode", choices=(init_login.MODE,), default=init_login.MODE)
    parser.add_argument("--certificate", required=True, type=Path)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--base-response", required=True, type=Path)
    parser.add_argument("--certificate-der-sha256", required=True)
    parser.add_argument("--base-response-sha256", required=True)
    parser.add_argument("--open-certificate", required=True, type=Path)
    parser.add_argument("--open-private-key", required=True, type=Path)
    parser.add_argument("--update-response", required=True, type=Path)
    parser.add_argument("--resource-index", required=True, type=Path)
    parser.add_argument("--open-certificate-der-sha256", required=True)
    parser.add_argument("--update-response-sha256", required=True)
    parser.add_argument("--resource-index-sha256", required=True)
    args = parser.parse_args()

    try:
        _validate_module_contract()
        prepared = _prepare(args, parser)
    except (ControllerError, SessionError, OSError, ValueError, subprocess.SubprocessError):
        print("Initialization probe preparation failed; no client was started.", file=sys.stderr)
        return 1

    instance = str(uuid.uuid4())
    binding = prepared["binding"]
    seed = prepared["seed"]
    seed_digest = prepared["seed_digest"]
    token_response_digest = prepared["token_response_digest"]
    manifest = prepared["manifest"]
    report = {
        "format_version": 1,
        "instance": instance,
        "manifest_sha256": binding["sha256"],
        "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": _sha256(_stable_read(Path(__file__).resolve(), MAX_SOURCE_BYTES)),
        "port": args.port,
        "ttl_seconds": args.ttl,
        "synthetic_self_test": args.self_test,
        "client_started": False,
        "sdk_passed": False,
        "business_passed": False,
        "business_acceptance": False,
        "hall_passed": False,
        "native_acceptance": False,
        "h07_passed": False,
        "synthetic_initialization_plan_passed": False,
        "synthetic_daily_sign_claim_passed": False,
        "synthetic_daily_sign_store_reopen_overlay_passed": False,
        "synthetic_continuous_rewards_claims_passed": False,
        "synthetic_continuous_reward_store_reopen_overlay_passed": False,
        "synthetic_10201_sent": False,
        "synthetic_heartbeat_passed": False,
        "forced_termination": False,
        "mode": init_login.MODE,
        "local_seed_id": seed.seed_id,
        "local_sdk_cache_seed_sha256": seed_digest,
        "sdk_token_response_sha256": token_response_digest,
        "local_mix_identity_sha256": args.mix_identity_sha256,
        "mix_passed": False,
        "h06_passed":False,
        "gateway_port":args.gateway_port,
        "game_port":args.game_port,
        "local_session_config_sha256":prepared["session_digest"],
        "schema_sha256":SCHEMA_SHA256,
        **{role+"_sha256":digest for role,digest in zip(VOICE_ROLES,VOICE_HASHES)},
        "content_config_sha256":prepared["initialization_digests"]["content_config"],
        "seed_sha256":prepared["initialization_digests"]["seed"],
        "login_plan_sha256":prepared["initialization_digests"]["login_plan"],
        "settings_store_config_sha256":prepared["settings_store_config_digest"],
        "navigation_catalog_sha256":prepared["navigation_catalog_digest"],
        "progression_catalog_sha256":prepared["progression_catalog_digest"],
    }

    stderr_path = args.output / "service-stderr.txt"
    journal_path = args.output / "service-events.jsonl"
    stderr = stderr_path.open("x", encoding="utf-8")
    journal = journal_path.open("x", encoding="utf-8")
    records = queue.Queue()
    commands = queue.Queue()
    process = None
    verified = False
    shutdown_requested = False

    def pump() -> None:
        for line in process.stdout:
            if len(line) > 8192:
                records.put({"event": "controller_invalid_record"})
                return
            journal.write(line)
            journal.flush()
            try:
                value = json.loads(line)
            except ValueError:
                value = {"event": "controller_invalid_record"}
            records.put(value if type(value) is dict else {"event": "controller_invalid_record"})

    def send(command: str) -> None:
        process.stdin.write(json.dumps({"command": command, "instance": instance}) + "\n")
        process.stdin.flush()

    def expect(event_name: str, timeout: float = 20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                value = records.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
            except queue.Empty:
                if process.poll() is not None:
                    raise RuntimeError("Probe exited before expected private lifecycle signal")
                continue
            if value.get("instance") != instance:
                raise RuntimeError("Private probe identity mismatch")
            if value.get("event") == event_name:
                if event_name in ("ready", "status") and (
                    value.get("manifest_sha256") != binding["sha256"]
                    or value.get("capabilities") != ["authentication","gateway","sdk"]
                    or value.get("mode") != init_login.MODE
                    or value.get("sdk_passed") is not False
                    or value.get("business_passed") is not False
                    or value.get("business_acceptance") is not False
                    or value.get("hall_passed") is not False
                ):
                    raise RuntimeError("Private probe phase mismatch")
                return value
        raise TimeoutError("Private probe signal deadline exceeded")

    def health() -> None:
        client = http.client.HTTPConnection("127.0.0.1", args.port, timeout=5)
        try:
            client.request(
                "GET",
                "/__ag_local_probe/status",
                headers={"X-AGLocal-Instance": instance},
            )
            response = client.getresponse()
            raw = response.read(MAX_HEALTH_BYTES + 1)
            if response.status != 200 or len(raw) > MAX_HEALTH_BYTES:
                raise RuntimeError("Health response rejected")
            value = _strict_json(raw)
            expected = {
                "instance": instance,
                "manifest_sha256": binding["sha256"],
                "mode": init_login.MODE,
                "sdk_passed": False,
                "business_passed": False,
                "business_acceptance": False,
                "hall_passed": False,
                "local_seed_id": seed.seed_id,
                "local_sdk_cache_seed_sha256": seed_digest,
                "sdk_token_response_sha256": token_response_digest,
                "local_mix_identity_sha256": args.mix_identity_sha256,
                "local_session_config_sha256":prepared["session_digest"],
                "schema_sha256":SCHEMA_SHA256,
                **{role+"_sha256":digest for role,digest in zip(VOICE_ROLES,VOICE_HASHES)},
                "content_config_sha256":prepared["initialization_digests"]["content_config"],
                "seed_sha256":prepared["initialization_digests"]["seed"],
                "login_plan_sha256":prepared["initialization_digests"]["login_plan"],
                "settings_store_config_sha256":prepared["settings_store_config_digest"],
                "navigation_catalog_sha256":prepared["navigation_catalog_digest"],
                "progression_catalog_sha256":prepared["progression_catalog_digest"],
            }
            if type(value) is not dict or value != expected or len(value) != 22:
                raise RuntimeError("Health identity mismatch")
        finally:
            client.close()

    def tls_request(
        role: str,
        method: str,
        target: str,
        extra_headers: tuple[tuple[str, str], ...] = (),
        body: bytes = b"",
    ) -> tuple[int, bytes]:
        if role == "base":
            host = token_probe._resources.BASE_HOST
            authority = token_probe._resources.BASE_AUTHORITY
            certificate = args.certificate
            expected_der = args.certificate_der_sha256
        elif role == "update":
            host = token_probe._resources.OPEN_HOST
            authority = token_probe._resources.OPEN_AUTHORITY
            certificate = args.open_certificate
            expected_der = args.open_certificate_der_sha256
        else:
            raise RuntimeError("Synthetic TLS role rejected")

        client = socket.create_connection(("127.0.0.1", args.port), timeout=5)
        try:
            request = f"CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n\r\n"
            client.sendall(request.encode("ascii"))
            connect_response = bytearray()
            while not connect_response.endswith(b"\r\n\r\n"):
                chunk = client.recv(1)
                if not chunk or len(connect_response) >= 4096:
                    raise RuntimeError("Synthetic CONNECT response bounds rejected")
                connect_response.extend(chunk)
            if bytes(connect_response) != token_probe._resources._base.CONNECT_RESPONSE:
                raise RuntimeError("Synthetic CONNECT response mismatch")

            tls_context = ssl.create_default_context(cadata=certificate.read_text(encoding="ascii"))
            with tls_context.wrap_socket(client, server_hostname=host) as secure:
                if _sha256(secure.getpeercert(binary_form=True)) != expected_der:
                    raise RuntimeError("Synthetic peer DER mismatch")
                headers = [("Host", host), *extra_headers]
                if method == "POST" and not any(name.casefold() == "content-length" for name, _ in headers):
                    headers.append(("Content-Length", str(len(body))))
                request_bytes = bytearray(f"{method} {target} HTTP/1.1\r\n".encode("ascii"))
                for name, value in headers:
                    request_bytes.extend(f"{name}: {value}\r\n".encode("ascii"))
                request_bytes.extend(b"\r\n")
                request_bytes.extend(body)
                secure.sendall(request_bytes)
                response = http.client.HTTPResponse(secure)
                response.begin()
                response_body = response.read(MAX_HTTP_REPLY_BYTES + 1)
                if len(response_body) > MAX_HTTP_REPLY_BYTES:
                    raise RuntimeError("Synthetic HTTP response size rejected")
                return response.status, response_body
        finally:
            try:
                client.close()
            except OSError:
                pass

    try:
        process = subprocess.Popen(
            [
                str(args.python),
                "-I",
                "-S",
                "-B",
                manifest["bootstrap"]["path"],
                "--manifest",
                binding["path"],
                "--manifest-sha256",
                binding["sha256"],
                "--instance-id",
                instance,
            ],
            env=manifest["environment"],
            cwd=manifest["cwd"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        record_thread = threading.Thread(target=pump, daemon=True)
        record_thread.start()
        expect("ready")
        send("status")
        expect("status")
        verified = True
        health()
        report["startup_admission_and_health_passed"] = True
        if args.self_test:
            fixtures = (
                (
                    "base",
                    args.certificate,
                    args.certificate_der_sha256,
                    "/skzy-activity/gateway/get?action=base&version=307",
                    args.base_response_sha256,
                ),
                (
                    "update",
                    args.open_certificate,
                    args.open_certificate_der_sha256,
                    "/mix-sdk-api/pass/game/updateversion/getLatest?platformType=pc&appId=bd2fc85f8ecd35fd13deec46560bb36a&timestamp=1791741600000&nonce=LOCALONLY123&channelId=9&signature="
                    + "0" * 32,
                    args.update_response_sha256,
                ),
            )
            for role, certificate, der_digest, target, response_digest in fixtures:
                status, body = tls_request(role, "GET", target)
                if status != 200 or len(body) > 16384 or _sha256(body) != response_digest:
                    raise RuntimeError("Synthetic two-role TLS response binding mismatch")
            report["synthetic_two_role_tls_gets_passed"] = True

            public_query = "appId=bd2fc85f8ecd35fd13deec46560bb36a&timestamp=1792200000000&nonce=LOCALONLY123&channelId=9&signature=" + "0" * 32
            public_cases = (
                ("/sdk-api/pass/gamecfg/getInfo", None),
                ("/sdk-api/pass/game/notice/getCurrent", {"errorCode": "0"}),
                ("/mix-sdk-api/pass/game/channelext/getAgeTip?" + public_query, {"errorCode": "0", "data": ""}),
                ("/mix-sdk-api/pass/game/notice/getCurrent?platformType=pc&" + public_query, {"errorCode": "0"}),
            )
            for target, expected in public_cases:
                status, body = tls_request("update", "GET", target)
                value = _strict_json(body)
                if status != 200 or (expected is not None and value != expected):
                    raise RuntimeError("Synthetic public SDK query mismatch")
                if expected is None and (set(value) != {"errorCode", "data"} or value["errorCode"] != "0"
                        or set(value["data"]) != {"privacyUrl", "infoCollectionListUrl", "thirdSdkPrivacyUrl", "userAgreementUrl", "childrenPrivacyUrl", "helpUrl", "regist"}
                        or value["data"]["regist"] != {"pc": False}):
                    raise RuntimeError("Synthetic public SDK config shape mismatch")
            status, body = tls_request("update", "GET", "/mix-sdk-api/pass/game/agreementupdate/getLatest?" + public_query)
            if status != 200 or _sha256(body) != "370e3c2e5086f42da70d22b75e8c9f337854349a7e6682a0050a759a589e6ec0":
                raise RuntimeError("Synthetic public agreement response mismatch")
            for target, _expected in public_cases[:2]:
                status, body = tls_request("update", "POST", target, (("Content-Type", "application/json"),), b'{"platform":"pc"}')
                if status != 200 or _strict_json(body).get("errorCode") != "0":
                    raise RuntimeError("Synthetic public SDK body compatibility mismatch")
            for method, target, headers, body in (
                ("PUT", public_cases[1][0], (), b""),
                ("GET", public_cases[2][0] + "&channelId=9", (), b""),
                ("POST", public_cases[1][0], (("Content-Type", "application/json"),), b"{{"),
            ):
                status, _body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic public SDK query admission mismatch")
            report["synthetic_public_sdk_query_count"] = len(public_cases) + 3
            report["synthetic_public_sdk_query_negative_count"] = 3

            resource_path = token_probe._resources.RESOURCE_PATH
            expected_index = prepared["resource_index"]

            def fetch_resource(target: str, extra_headers: dict[str, str] | None = None):
                client = http.client.HTTPConnection("127.0.0.1", args.port, timeout=15)
                try:
                    client.request(
                        "GET",
                        target,
                        headers={
                            "Host": "127.0.0.1:" + str(args.port),
                            **(extra_headers or {}),
                        },
                    )
                    response = client.getresponse()
                    body = response.read(token_probe._resources.MAX_RESOURCE_INDEX_BYTES + 1)
                    if len(body) > token_probe._resources.MAX_RESOURCE_INDEX_BYTES:
                        raise RuntimeError("Synthetic resource response size rejected")
                    return response.status, response.getheader("Content-Range"), body
                finally:
                    client.close()

            status, content_range, body = fetch_resource(resource_path)
            if status != 200 or content_range is not None or _sha256(body) != args.resource_index_sha256:
                raise RuntimeError("Complete index response binding rejected")
            if len(expected_index) < 2:
                raise RuntimeError("Synthetic index must contain at least two bytes")
            split = len(expected_index) // 2
            parts = []
            for start, end in ((0, split - 1), (split, len(expected_index) - 1)):
                status, content_range, chunk = fetch_resource(
                    "http://127.0.0.1:" + str(args.port) + resource_path,
                    {"Range": "bytes=" + str(start) + "-" + str(end)},
                )
                if (
                    status != 206
                    or content_range
                    != "bytes " + str(start) + "-" + str(end) + "/" + str(len(expected_index))
                ):
                    raise RuntimeError("Index range contract rejected")
                parts.append(chunk)
            if b"".join(parts) != expected_index:
                raise RuntimeError("Index range reassembly mismatch")
            for role,name,digest in zip(VOICE_ROLES,VOICE_NAMES,VOICE_HASHES):
                target = "/pc/resources/"+name
                status,content_range,body = fetch_resource(target)
                if status != 200 or content_range is not None or _sha256(body) != digest:
                    raise RuntimeError("Voice fixed resource binding rejected")
                status,content_range,part = fetch_resource("http://127.0.0.1:"+str(args.port)+target,{"Range":"bytes=0-16"})
                if status != 206 or part != prepared["voice_bytes"][role][:17] or content_range != "bytes 0-16/"+str(len(prepared["voice_bytes"][role])):
                    raise RuntimeError("Voice range response rejected")
            for name in ("voice_package_list_307_229.bytes","voice_hash_zh_30700311.bytes","voice_hash_ja_30700321_temp.bytes","unknown.ys"):
                status,_content_range,body=fetch_resource("/pc/resources/"+name)
                if status != 404 or body:raise RuntimeError("Unknown or legacy resource admitted")
            report["synthetic_full_and_range_index_hashes_passed"] = True
            report["current_voice_files_exact_200_and_206_passed"] = True
            report["unknown_and_legacy_voice_files_404_passed"] = True

            token = seed.sdk_token
            token_path = token_login.TOKEN_LOGIN_PATH
            mix_path = token_login.MIX_LOGIN_PATH
            app_id = "1" * 32
            timestamp = str(int(time.time() * 1000))
            nonce = "N0nC3x"
            signature = "0" * 32
            valid_fields = {
                "appId": app_id,
                "timestamp": timestamp,
                "nonce": nonce,
                "signature": signature,
                "token": token,
            }
            valid_form = urlencode(valid_fields).encode("ascii")
            form_headers = (("Content-Type", "application/x-www-form-urlencoded"),)
            status, login_body = tls_request("update", "POST", token_path, form_headers, valid_form)
            if (
                status != 200
                or _sha256(login_body) != token_response_digest
                or _json_bytes(_strict_json(login_body))
                != _json_bytes(prepared["token_response_value"])
            ):
                raise RuntimeError("Synthetic local token form response binding mismatch")
            report["synthetic_token_form_login_passed"] = True
            report["synthetic_token_response_sha256"] = _sha256(login_body)

            # Candidate fixed public configuration contract; native wire acceptance
            # remains an experiment. The response is derived from the bound profile.
            policy_path = token_login.POLICY_PATH
            policy_fields = {key: value for key, value in valid_fields.items() if key != "token"}
            policy_form = urlencode(policy_fields).encode("ascii")
            expected_policy = {"errorCode": "0", "data": prepared["token_response_value"]["data"]["indulgeLimitCfgInfo"]}
            status, policy_body = tls_request("update", "POST", policy_path, form_headers, policy_form)
            if status != 200 or _json_bytes(_strict_json(policy_body)) != _json_bytes(expected_policy):
                raise RuntimeError("Synthetic standalone policy response mismatch")
            for credential in (seed.sdk_token, str(seed.sdk_user_id), seed.phone, seed.password):
                if credential.encode("utf-8") in policy_body:
                    raise RuntimeError("Public policy response leaked a local identity")
            report["synthetic_public_policy_config_passed"] = True
            report["synthetic_public_policy_response_sha256"] = _sha256(policy_body)
            policy_expired = dict(policy_fields, timestamp=str(int(timestamp) - 301_000))
            policy_cases = (
                ("GET", policy_path, (), b""),
                ("POST", policy_path + "?x=1", form_headers, policy_form),
                ("POST", policy_path, (("Content-Type", "application/json"),), _json_bytes(policy_fields)),
                ("POST", policy_path, form_headers, policy_form + b"&extra=unknown"),
                ("POST", policy_path, form_headers, policy_form + b"&nonce=Dup123"),
                ("POST", policy_path, form_headers, urlencode(policy_expired).encode("ascii")),
                ("POST", policy_path, form_headers, urlencode(valid_fields).encode("ascii")),
            )
            for method, target, headers, body in policy_cases:
                status, _body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Invalid standalone policy request was accepted")
            report["synthetic_invalid_policy_requests_always_400"] = True
            report["synthetic_invalid_policy_request_count"] = len(policy_cases)

            foreign_token = ("0" if token[0] != "0" else "1") + token[1:]
            expired_fields = dict(valid_fields)
            expired_fields["timestamp"] = str(int(timestamp) - 301_000)
            malformed_app_fields = dict(valid_fields)
            malformed_app_fields["appId"] = "G" * 32
            bad_token_fields = dict(valid_fields)
            bad_token_fields["token"] = foreign_token
            malformed_form = valid_form.replace(
                ("nonce=" + nonce).encode("ascii"), b"nonce=%ZZ", 1
            )
            token_cases = (
                ("malformed-app-id", "POST", token_path, form_headers, urlencode(malformed_app_fields).encode("ascii")),
                ("foreign-token", "POST", token_path, form_headers, urlencode(bad_token_fields).encode("ascii")),
                ("expired-time", "POST", token_path, form_headers, urlencode(expired_fields).encode("ascii")),
                (
                    "json-body",
                    "POST",
                    token_path,
                    (("Content-Type", "application/json"),),
                    _json_bytes(valid_fields),
                ),
                ("query-string", "POST", token_path + "?x=1", form_headers, valid_form),
                ("get-method", "GET", token_path, (), b""),
                ("malformed-form", "POST", token_path, form_headers, malformed_form),
                (
                    "unsupported-content-type",
                    "POST",
                    token_path,
                    (("Content-Type", "application/octet-stream"),),
                    b"bounded-local-fixture",
                ),
            )
            for _name, method, target, headers, body in token_cases:
                status, _response_body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic invalid token request must be refused with HTTP 400")
            report["synthetic_invalid_token_request_count"] = len(token_cases)
            report["synthetic_invalid_token_requests_always_400"] = True

            channel = token_login.build_channel_response(seed)
            mix_fields = {
                "appId": "1" * 32, "channelId": "9", "nonce": "ABC123",
                "timestamp": valid_fields["timestamp"], "signature": "2" * 32,
                "channelLoginRespInfo": _json_bytes(channel).decode("ascii"),
            }
            mix_form = urlencode(mix_fields).encode("ascii")
            status, body = tls_request("update", "POST", mix_path, form_headers, mix_form)
            expected_mix = local_mix_module.build_mix_response(
                prepared["mix_identity"], seed, seed_digest
            )
            if status != 200 or _json_bytes(_strict_json(body)) != _json_bytes(expected_mix):
                raise RuntimeError("Synthetic local Mix response failed identity binding")
            report["synthetic_local_mix_profile_passed"] = True
            report["synthetic_local_mix_response_sha256"] = _sha256(body)
            report["local_mix_identity_sha256"] = args.mix_identity_sha256

            def mix_form_with(**changes):
                return urlencode(dict(mix_fields, **changes)).encode("ascii")

            foreign_token = json.loads(_json_bytes(channel))
            foreign_token["data"]["token"] = ("0" if seed.sdk_token[0] != "0" else "1") + seed.sdk_token[1:]
            foreign_uid = json.loads(_json_bytes(channel))
            foreign_uid["data"]["userId"] += 1
            bool_uid = json.loads(_json_bytes(channel))
            bool_uid["data"]["userId"] = True
            wrong_success = dict(channel, errorCode="1")
            extra_channel = dict(channel, extra=True)
            duplicate_channel = _json_bytes(channel)[:-1] + b',"errorCode":"0"}'
            mix_cases = (
                ("mix-get", "GET", mix_path, (), b""),
                ("mix-json", "POST", mix_path, (("Content-Type", "application/json"),), _json_bytes(mix_fields)),
                ("mix-query", "POST", mix_path + "?extra=1", form_headers, mix_form),
                ("mix-channel", "POST", mix_path, form_headers, mix_form_with(channelId="0")),
                ("mix-clock", "POST", mix_path, form_headers, mix_form_with(timestamp=str(int(valid_fields["timestamp"]) - 600000))),
                ("mix-missing", "POST", mix_path, form_headers, urlencode({k: v for k, v in mix_fields.items() if k != "channelLoginRespInfo"}).encode("ascii")),
                ("mix-foreign-token", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(foreign_token).decode("ascii"))),
                ("mix-foreign-uid", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(foreign_uid).decode("ascii"))),
                ("mix-uid-type", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(bool_uid).decode("ascii"))),
                ("mix-failed-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(wrong_success).decode("ascii"))),
                ("mix-extra-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=_json_bytes(extra_channel).decode("ascii"))),
                ("mix-duplicate-channel", "POST", mix_path, form_headers, mix_form_with(channelLoginRespInfo=duplicate_channel.decode("ascii"))),
                ("mix-extra-form", "POST", mix_path, form_headers, mix_form + b"&extra=1"),
                ("mix-duplicate-form", "POST", mix_path, form_headers, mix_form + b"&channelId=9"),
                ("mix-invalid-percent", "POST", mix_path, form_headers, b"channelLoginRespInfo=%GG"),
            )
            for _name, method, target, headers, body in mix_cases:
                status, _response_body = tls_request("update", method, target, headers, body)
                if status != 400:
                    raise RuntimeError("Synthetic invalid Mix request was not refused")
            report["synthetic_mix_login_request_count"] = len(mix_cases) + 1
            report["synthetic_invalid_mix_request_count"] = len(mix_cases)
            report["synthetic_invalid_mix_requests_always_400"] = True

            server_path = "/skzy-activity/gateway/get?action=server&version=307&mixId=" + str(prepared["mix_identity"].mix_user_id)
            status, body = tls_request("base", "GET", server_path)
            if status != 200:
                raise RuntimeError("Local region response unavailable")
            region = _strict_json(body)
            if (region.get("errorCode") != "0" or type(region.get("data")) is not list or len(region["data"]) != 1):
                raise RuntimeError("Region envelope mismatch")
            zone = region["data"][0]
            if zone["ip"] != "127.0.0.1" or zone["port"] != args.gateway_port or zone["serverId"] != str(prepared["local_session"].server_id):
                raise RuntimeError("Region endpoint mismatch")
            cases=[server_path+"&unknown=1",server_path+"&mixId=1",server_path.replace("version=307","version=306"),server_path.replace("mixId=","mixId=x"),server_path.replace("&mixId="+str(prepared["mix_identity"].mix_user_id),"")]
            for target in cases:
                status,_body=tls_request("base","GET",target)
                if status not in (400,404):raise RuntimeError("Invalid region request admitted")
            report["synthetic_region_200_and_invalid_refusal_passed"]=True
            report["synthetic_invalid_region_requests"]=len(cases)
            codec = Codec(prepared["schema_raw"], SCHEMA_SHA256)
            local = prepared["local_session"]
            test_start = int(time.time())
            request = {
                "account": local.account,
                "token": local.gateway_password,
                "channel_id": local.channel_id,
                "app_id": local.app_id,
                "platform_type": local.platform_type,
                "timestamp": test_start,
            }

            def make_client_frame(
                command: int,
                message: str,
                values: dict,
                *,
                index: int = 0,
                server_index: int = 0,
            ):
                return encode_client_frame(
                    ClientFrame(
                        command=command,
                        index=index,
                        server_index=server_index,
                        marker=8,
                        body=codec.encode(message, values),
                    )
                )

            def receive_exact(sock, decoder, expected_count: int, initial=()):
                received = list(initial)
                while len(received) < expected_count:
                    chunk = sock.recv(4096)
                    if not chunk:
                        decoder.finish()
                        raise RuntimeError("Synthetic local transport closed before response batch")
                    received.extend(decoder.feed(chunk))
                if len(received) != expected_count:
                    raise RuntimeError("Synthetic local transport response count mismatch")
                return received

            with socket.create_connection(("127.0.0.1", args.gateway_port), timeout=5) as gw:
                gw.settimeout(5)
                gateway_decoder = IncrementalFrameDecoder(FrameDirection.SERVER)
                gw.sendall(make_client_frame(10038, "p10_pb.cs_10038", request))
                gateway_frames = receive_exact(gw, gateway_decoder, 1)
                if gateway_frames[0].command != 10039 or gateway_frames[0].index != 0 or gateway_frames[0].server_index != 0:
                    raise RuntimeError("Synthetic gateway response header mismatch")
                ticket = codec.decode("p10_pb.sc_10039", gateway_frames[0].body)
                if (
                    type(ticket.get("result")) is not int
                    or ticket["result"] != 0
                    or ticket.get("ip") != "127.0.0.1"
                    or ticket.get("port") != args.game_port
                    or ticket.get("server_id") != local.server_id
                    or ticket.get("user_id") != local.user_id
                    or type(ticket.get("timestamp")) is not int
                    or ticket["timestamp"] < test_start
                    or ticket["timestamp"] > int(time.time()) + 2
                    or type(ticket.get("gstoken")) is not str
                    or not ticket["gstoken"]
                ):
                    raise RuntimeError("Synthetic gateway ticket mismatch")

                auth = {
                    "account": local.account,
                    "channel_id": local.channel_id,
                    "server_id": ticket["server_id"],
                    "user_id": ticket["user_id"],
                    "gstoken": ticket["gstoken"],
                    "timestamp": ticket["timestamp"],
                    "type": 0,
                    "client_vs": "307",
                    "resource_vs": "321",
                    "platform_type": local.platform_type,
                    "app_id": local.app_id,
                }
                with socket.create_connection(("127.0.0.1", args.game_port), timeout=5) as game:
                    game.settimeout(5)
                    game_decoder = IncrementalFrameDecoder(FrameDirection.SERVER)
                    game.sendall(make_client_frame(10042, "p10_pb.cs_10042", auth))
                    auth_frames = receive_exact(game, game_decoder, 1)
                    if auth_frames[0].command != 10043 or auth_frames[0].index != 0 or auth_frames[0].server_index != 0:
                        raise RuntimeError("Synthetic authentication response header mismatch")
                    authentication = codec.decode("p10_pb.sc_10043", auth_frames[0].body)
                    if (
                        type(authentication.get("result")) is not int
                        or authentication["result"] != 0
                        or authentication.get("register_timestamp") != local.register_timestamp
                        or authentication.get("uid_sign") != local.uid_sign
                        or type(authentication.get("timestamp")) is not int
                        or authentication["timestamp"] < test_start
                        or authentication["timestamp"] > int(time.time()) + 2
                        or authentication.get("verify_timestamp") != 316800
                    ):
                        raise RuntimeError("Synthetic 10043 identity or timestamp mismatch")

                    bound_initialization_plan = prepared["initialization_plan"]
                    initialization_seed = bound_initialization_plan._seed
                    if (bound_initialization_plan._content.get("format_version") != 5
                            or initialization_seed.get("format_version") != 5
                            or bound_initialization_plan._plan.get("format_version") != 5):
                        raise RuntimeError("Synthetic own-account initialization requires format 5")
                    initialization_plan_items = bound_initialization_plan._plan.get("items")
                    if (type(initialization_plan_items) is not list or not initialization_plan_items
                            or tuple((item["command"], item["provider"], item["message"])
                                     for item in initialization_plan_items)
                            != tuple(bound_initialization_plan._items)):
                        raise RuntimeError("Bound initialization plan items were unavailable")
                    initialization_commands = [item["command"] for item in initialization_plan_items]
                    initialization_messages = [item["message"] for item in initialization_plan_items]
                    initialization_count = len(initialization_plan_items)
                    content = bound_initialization_plan._content
                    starter = content["starter"]
                    starter_hero_id = starter["hero_id"]
                    starter_skin_id = starter["skin_id"]
                    starter_scene_id = starter["scene_id"]
                    starter_bgm_id = content["allowed_bgm"][0]

                    game.sendall(make_client_frame(10200, "p10_pb.cs_10200", {}))
                    initialization_frames = receive_exact(game, game_decoder, initialization_count)
                    if [frame.command for frame in initialization_frames] != initialization_commands:
                        raise RuntimeError("Synthetic initialization command sequence mismatch")
                    if any(
                        frame.index != 0 or frame.server_index != server_index
                        for server_index, frame in enumerate(initialization_frames, start=1)
                    ):
                        raise RuntimeError("Synthetic initialization response indexes mismatch")
                    decoded_initialization = [
                        codec.decode(message, frame.body)
                        for message, frame in zip(initialization_messages, initialization_frames, strict=True)
                    ]
                    decoded_by_command = {
                        command: decoded
                        for command, decoded in zip(initialization_commands, decoded_initialization, strict=True)
                    }
                    profile_position = next(
                        (index for index, command in enumerate(initialization_commands) if command == 32009),
                        None,
                    )
                    if profile_position is None:
                        raise RuntimeError("Own-account initialization plan omitted the required 32009 profile")
                    seed_profile = next(
                        (record["values"] for record in initialization_seed["records"]
                         if record["command"] == 32009),
                        None,
                    )
                    if seed_profile is None or decoded_initialization[profile_position] != seed_profile:
                        raise RuntimeError("Synthetic 32009 profile differed from the bound account snapshot")
                    clock_refresh = decoded_by_command[10503]
                    clock_initialize = decoded_by_command[10201]
                    init_now = clock_refresh.get("timestamp")
                    if (
                        type(init_now) is not int
                        or init_now < test_start
                        or init_now > int(time.time()) + 2
                        or clock_refresh.get("verify_timestamp") != 316800
                        or type(clock_refresh.get("next_refresh_time")) is not int
                        or clock_refresh["next_refresh_time"] <= init_now
                        or type(clock_refresh.get("next_weekly_refresh_time")) is not int
                        or clock_refresh["next_weekly_refresh_time"] <= init_now
                        or type(clock_refresh.get("next_monthly_refresh_time")) is not int
                        or clock_refresh["next_monthly_refresh_time"] <= init_now
                        or type(clock_initialize.get("timestamp")) is not int
                        or clock_initialize["timestamp"] < test_start
                        or clock_initialize["timestamp"] > int(time.time()) + 2
                        or clock_initialize.get("verify_timestamp") != 316800
                        or "result" in clock_initialize
                    ):
                        raise RuntimeError("Synthetic initialization clock freshness or shape mismatch")
                    task_position = next(
                        (index for index, command in enumerate(initialization_commands) if command == 28001),
                        None,
                    )
                    task_response = decoded_initialization[task_position] if task_position is not None else {}
                    task_rows = task_response.get("assignment_list", [])
                    if type(task_rows) is not list:
                        raise RuntimeError("Synthetic 28001 task rows were not a list")

                    expected_plan = InitializationPlan(
                        prepared["schema_raw"],
                        prepared["initialization_bytes"]["content_config"],
                        prepared["initialization_bytes"]["seed"],
                        prepared["initialization_bytes"]["login_plan"],
                        session_config_sha256=prepared["session_digest"],
                        clock=lambda: init_now,
                    )
                    expected_plan.configure_progression(
                        prepared["progression_catalog_raw"],
                        prepared["progression_catalog_digest"],
                    )
                    expected_plan.configure_navigation(
                        prepared["navigation_catalog_raw"],
                        prepared["navigation_catalog_digest"],
                    )
                    expected_settings_config = dict(prepared["settings_store_config"])
                    expected_settings_config["path"] = str(args.output / "expected-settings-store-v7.json")
                    expected_store_format = expected_settings_config["format_version"]
                    expected_plan.configure_settings(
                        json.dumps(expected_settings_config, separators=(",", ":"), allow_nan=False).encode("utf-8")
                    )
                    expected_broker = SessionBroker(
                        codec,
                        local,
                        clock=lambda: ticket["timestamp"],
                        token_factory=lambda: "expected-local-initialization-ticket",
                    )
                    expected_gateway = expected_plan.new_connection(expected_broker, "gateway")
                    expected_gateway_frames = expected_gateway.handle(
                        ClientFrame(10038, 0, 0, codec.encode("p10_pb.cs_10038", request), 8)
                    )
                    if len(expected_gateway_frames) != 1:
                        raise RuntimeError("Synthetic expected gateway ticket was missing")
                    expected_ticket = codec.decode("p10_pb.sc_10039", expected_gateway_frames[0].body)
                    expected_game = expected_plan.new_connection(expected_broker, "game")
                    expected_auth = {
                        **auth,
                        "server_id": expected_ticket["server_id"],
                        "user_id": expected_ticket["user_id"],
                        "gstoken": expected_ticket["gstoken"],
                        "timestamp": expected_ticket["timestamp"],
                    }
                    expected_game.handle(
                        ClientFrame(10042, 0, 0, codec.encode("p10_pb.cs_10042", expected_auth), 8)
                    )
                    expected_initialization_frames = expected_game.handle(
                        ClientFrame(10200, 0, 0, codec.encode("p10_pb.cs_10200", {}), 8)
                    )
                    if len(expected_initialization_frames) != initialization_count:
                        raise RuntimeError("Synthetic expected initialization plan was incomplete")
                    expected_decoded = [
                        codec.decode(message, frame.body)
                        for message, frame in zip(initialization_messages, expected_initialization_frames, strict=True)
                    ]
                    if decoded_initialization != expected_decoded:
                        raise RuntimeError("Synthetic initialization payload differs from validated plan")
                    expected_task_position = next(
                        (index for index, command in enumerate(initialization_commands) if command == 28001),
                        None,
                    )
                    expected_task_rows = (
                        expected_decoded[expected_task_position].get("assignment_list", [])
                        if expected_task_position is not None else []
                    )
                    if task_rows != expected_task_rows:
                        raise RuntimeError("Synthetic 28001 task rows differed from the bound initialization plan")

                    sign_seed = next(
                        (record["values"] for record in initialization_seed["records"]
                         if record["command"] == 11013),
                        None,
                    )
                    if type(sign_seed) is not dict:
                        raise RuntimeError("Synthetic daily-sign seed was unavailable")
                    try:
                        sign_seed_day = date(sign_seed["year"], sign_seed["month"], sign_seed["day"])
                    except (KeyError, TypeError, ValueError):
                        raise RuntimeError("Synthetic daily-sign seed date was invalid") from None
                    daily_sign_day = sign_seed_day + timedelta(days=1)
                    daily_sign_zone = timezone(
                        timedelta(minutes=content["clock"]["timezone_offset_minutes"])
                    )
                    daily_sign_now = int(datetime(
                        daily_sign_day.year,
                        daily_sign_day.month,
                        daily_sign_day.day,
                        hour=content["clock"]["daily_refresh_hour"] + 1,
                        tzinfo=daily_sign_zone,
                    ).timestamp())
                    expected_plan._clock = lambda: daily_sign_now
                    daily_sign_before = expected_plan._settings_store.snapshot()
                    logical_day, signed_days, balances, sources = expected_plan._daily_sign_snapshot(
                        daily_sign_now, daily_sign_before
                    )
                    if logical_day != daily_sign_day or logical_day.day in signed_days:
                        raise RuntimeError("Synthetic daily-sign controlled date was not claimable")
                    try:
                        reward_id, reward_num = _daily_sign.reward_for(
                            logical_day.month, len(signed_days) + 1
                        )
                    except ValueError:
                        raise RuntimeError("Synthetic daily-sign reward was unavailable") from None
                    if (reward_id not in sources or type(balances.get(reward_id)) is not int
                            or balances[reward_id] > 0xFFFFFFFF - reward_num):
                        raise RuntimeError("Synthetic daily-sign reward inventory was unavailable")
                    expected_balance = balances[reward_id] + reward_num
                    daily_sign_frames = expected_game.handle(ClientFrame(
                        11010,
                        1,
                        initialization_count,
                        codec.encode("p11_pb.cs_11010", {"activity_id": 3}),
                        8,
                    ))
                    if (len(daily_sign_frames) != 2
                            or [frame.command for frame in daily_sign_frames] != [17023, 11011]
                            or daily_sign_frames[0].index != 0
                            or daily_sign_frames[0].server_index != initialization_count + 1
                            or daily_sign_frames[1].index != 1
                            or daily_sign_frames[1].server_index != initialization_count + 2):
                        raise RuntimeError("Synthetic daily-sign response sequence mismatch")
                    inventory_response = codec.decode("p17_pb.sc_17023", daily_sign_frames[0].body)
                    claim_response = codec.decode("p11_pb.sc_11011", daily_sign_frames[1].body)
                    inventory_items = inventory_response.get("normal_items")
                    claim_items = claim_response.get("item_list")
                    if (type(inventory_items) is not list or len(inventory_items) != 1
                            or type(inventory_items[0]) is not dict
                            or type(inventory_items[0].get("id")) is not int
                            or type(inventory_items[0].get("num")) is not int
                            or inventory_items[0] != {"id": reward_id, "num": expected_balance}
                            or type(claim_response.get("result")) is not int
                            or claim_response["result"] != 0
                            or type(claim_items) is not list or len(claim_items) != 1
                            or type(claim_items[0]) is not dict
                            or type(claim_items[0].get("id")) is not int
                            or type(claim_items[0].get("num")) is not int
                            or claim_items[0] != {"id": reward_id, "num": reward_num}):
                        raise RuntimeError("Synthetic daily-sign typed payload mismatch")
                    daily_sign_after = expected_plan._settings_store.snapshot()
                    expected_claims = [{
                        "day": logical_day.isoformat(),
                        "reward_id": reward_id,
                        "reward_num": reward_num,
                    }]
                    if (daily_sign_after.get("format_version") != expected_store_format
                            or daily_sign_after.get("revision") != daily_sign_before.get("revision", 0) + 1
                            or daily_sign_after.get("daily_sign_claims") != expected_claims):
                        raise RuntimeError("Synthetic daily-sign claim was not persisted")

                    seven_day_before = daily_sign_after
                    seven_day_logical_day, _seven_signed_days, seven_balances, seven_sources = expected_plan._daily_sign_snapshot(
                        daily_sign_now, seven_day_before
                    )
                    seven_count, seven_last_time, _month_signed, _awarded = expected_plan._continuous_reward_state(
                        seven_day_logical_day, seven_day_before
                    )
                    if (seven_day_logical_day != logical_day
                            or seven_count >= 7
                            or (seven_last_time and expected_plan._logical_daily_sign_day(seven_last_time) == logical_day)):
                        raise RuntimeError("Synthetic seven-day-sign controlled date was not claimable")
                    seven_activity_id = _continuous_rewards.SEVEN_DAY_ACTIVITY_ID
                    if seven_activity_id != 4400101:
                        raise RuntimeError("Synthetic seven-day-sign activity binding mismatch")
                    try:
                        seven_reward_id, seven_reward_num = _continuous_rewards.reward_for_seven_day(
                            seven_activity_id, seven_count + 1
                        )
                    except ValueError:
                        raise RuntimeError("Synthetic seven-day-sign reward was unavailable") from None
                    if (seven_reward_id not in seven_sources
                            or type(seven_balances.get(seven_reward_id)) is not int
                            or seven_balances[seven_reward_id] > 0xFFFFFFFF - seven_reward_num):
                        raise RuntimeError("Synthetic seven-day-sign inventory was unavailable")
                    seven_expected_balance = seven_balances[seven_reward_id] + seven_reward_num
                    seven_day_frames = expected_game.handle(ClientFrame(
                        11010,
                        2,
                        initialization_count + 2,
                        codec.encode("p11_pb.cs_11010", {"activity_id": seven_activity_id}),
                        8,
                    ))
                    if (len(seven_day_frames) != 2
                            or [frame.command for frame in seven_day_frames] != [17023, 11011]
                            or seven_day_frames[0].index != 0
                            or seven_day_frames[0].server_index != initialization_count + 3
                            or seven_day_frames[1].index != 2
                            or seven_day_frames[1].server_index != initialization_count + 4):
                        raise RuntimeError("Synthetic seven-day-sign response sequence mismatch")
                    seven_inventory = codec.decode("p17_pb.sc_17023", seven_day_frames[0].body)
                    seven_claim = codec.decode("p11_pb.sc_11011", seven_day_frames[1].body)
                    seven_inventory_items = seven_inventory.get("normal_items")
                    seven_claim_items = seven_claim.get("item_list")
                    if (type(seven_inventory_items) is not list or len(seven_inventory_items) != 1
                            or seven_inventory_items[0] != {"id": seven_reward_id, "num": seven_expected_balance}
                            or type(seven_inventory_items[0].get("id")) is not int
                            or type(seven_inventory_items[0].get("num")) is not int
                            or type(seven_claim.get("result")) is not int
                            or seven_claim.get("result") != 0
                            or type(seven_claim_items) is not list or len(seven_claim_items) != 1
                            or seven_claim_items[0] != {"id": seven_reward_id, "num": seven_reward_num}
                            or type(seven_claim_items[0].get("id")) is not int
                            or type(seven_claim_items[0].get("num")) is not int):
                        raise RuntimeError("Synthetic seven-day-sign typed payload mismatch")
                    seven_day_after = expected_plan._settings_store.snapshot()
                    expected_seven_claims = [{
                        "day": logical_day.isoformat(),
                        "activity_id": seven_activity_id,
                        "reward_id": seven_reward_id,
                        "reward_num": seven_reward_num,
                    }]
                    if (seven_day_after.get("format_version") != expected_store_format
                            or seven_day_after.get("revision") != daily_sign_before.get("revision", 0) + 2
                            or seven_day_after.get("daily_sign_claims") != expected_claims
                            or seven_day_after.get("seven_day_sign_claims") != expected_seven_claims):
                        raise RuntimeError("Synthetic seven-day-sign claim was not persisted")

                    monthly_before = seven_day_after
                    monthly_logical_day, _monthly_signed_days, monthly_balances, monthly_sources = expected_plan._daily_sign_snapshot(
                        daily_sign_now, monthly_before
                    )
                    _seven_count, _seven_last_time, monthly_already_signed, _awarded = expected_plan._continuous_reward_state(
                        monthly_logical_day, monthly_before
                    )
                    monthly_reward_id, monthly_reward_num = _continuous_rewards.MONTHLY_CARD_REWARD
                    if (monthly_logical_day != logical_day
                            or monthly_already_signed
                            or expected_plan._month_card_seed["monthly_card_num"] == 0
                            or expected_plan._month_card_seed["monthly_card_timestamp"] < expected_plan._claim_day_start(logical_day)
                            or monthly_reward_id not in monthly_sources
                            or type(monthly_balances.get(monthly_reward_id)) is not int
                            or monthly_balances[monthly_reward_id] > 0xFFFFFFFF - monthly_reward_num):
                        raise RuntimeError("Synthetic monthly-card reward was unavailable")
                    monthly_expected_balance = monthly_balances[monthly_reward_id] + monthly_reward_num
                    monthly_frames = expected_game.handle(ClientFrame(
                        34024,
                        3,
                        initialization_count + 4,
                        codec.encode("p34_pb.cs_34024", {}),
                        8,
                    ))
                    if (len(monthly_frames) != 2
                            or [frame.command for frame in monthly_frames] != [17023, 34025]
                            or monthly_frames[0].index != 0
                            or monthly_frames[0].server_index != initialization_count + 5
                            or monthly_frames[1].index != 3
                            or monthly_frames[1].server_index != initialization_count + 6):
                        raise RuntimeError("Synthetic monthly-card response sequence mismatch")
                    monthly_inventory = codec.decode("p17_pb.sc_17023", monthly_frames[0].body)
                    monthly_claim = codec.decode("p34_pb.sc_34025", monthly_frames[1].body)
                    monthly_inventory_items = monthly_inventory.get("normal_items")
                    monthly_reward_items = monthly_claim.get("reward_list")
                    if (type(monthly_inventory_items) is not list or len(monthly_inventory_items) != 1
                            or monthly_inventory_items[0] != {"id": monthly_reward_id, "num": monthly_expected_balance}
                            or type(monthly_inventory_items[0].get("id")) is not int
                            or type(monthly_inventory_items[0].get("num")) is not int
                            or type(monthly_claim.get("result")) is not int
                            or monthly_claim.get("result") != 0
                            or type(monthly_claim.get("is_sign")) is not int
                            or monthly_claim.get("is_sign") != 1
                            or type(monthly_reward_items) is not list or len(monthly_reward_items) != 1
                            or monthly_reward_items[0] != {"id": monthly_reward_id, "num": monthly_reward_num}
                            or type(monthly_reward_items[0].get("id")) is not int
                            or type(monthly_reward_items[0].get("num")) is not int):
                        raise RuntimeError("Synthetic monthly-card typed payload mismatch")
                    rewards_after = expected_plan._settings_store.snapshot()
                    expected_monthly_claims = [{
                        "day": logical_day.isoformat(),
                        "reward_id": monthly_reward_id,
                        "reward_num": monthly_reward_num,
                    }]
                    if (rewards_after.get("format_version") != expected_store_format
                            or rewards_after.get("revision") != daily_sign_before.get("revision", 0) + 3
                            or rewards_after.get("daily_sign_claims") != expected_claims
                            or rewards_after.get("seven_day_sign_claims") != expected_seven_claims
                            or rewards_after.get("monthly_card_claims") != expected_monthly_claims):
                        raise RuntimeError("Synthetic continuous-reward claims were not persisted")
                    _reward_day, reward_signed_days, reward_balances, _reward_sources = expected_plan._daily_sign_snapshot(
                        daily_sign_now, rewards_after
                    )

                    expected_plan.close()
                    expected_plan = None
                    expected_plan = InitializationPlan(
                        prepared["schema_raw"],
                        prepared["initialization_bytes"]["content_config"],
                        prepared["initialization_bytes"]["seed"],
                        prepared["initialization_bytes"]["login_plan"],
                        session_config_sha256=prepared["session_digest"],
                        clock=lambda: daily_sign_now,
                    )
                    expected_plan.configure_progression(
                        prepared["progression_catalog_raw"],
                        prepared["progression_catalog_digest"],
                    )
                    expected_plan.configure_navigation(
                        prepared["navigation_catalog_raw"],
                        prepared["navigation_catalog_digest"],
                    )
                    expected_plan.configure_settings(
                        json.dumps(expected_settings_config, separators=(",", ":"), allow_nan=False).encode("utf-8")
                    )
                    reopened_state = expected_plan._settings_store.snapshot()
                    reopened_day, reopened_signed_days, reopened_balances, _ = expected_plan._daily_sign_snapshot(
                        daily_sign_now, reopened_state
                    )
                    if (reopened_state.get("format_version") != expected_store_format
                            or reopened_day != logical_day
                            or logical_day.day not in reopened_signed_days
                            or reopened_balances != reward_balances
                            or reopened_signed_days != reward_signed_days
                            or reopened_state.get("daily_sign_claims") != expected_claims
                            or reopened_state.get("seven_day_sign_claims") != expected_seven_claims
                            or reopened_state.get("monthly_card_claims") != expected_monthly_claims):
                        raise RuntimeError("Synthetic H07 reward claims did not persist and reopen")
                    expected_plan.close()
                    expected_plan = None

                    game.sendall(
                        make_client_frame(
                            32108,
                            "p32_pb.cs_32108",
                            {"poster_background_id": starter_scene_id},
                            index=1,
                            server_index=initialization_count,
                        )
                    )
                    postinitialization_rpc = receive_exact(game, game_decoder, 1)
                    if (
                        postinitialization_rpc[0].command != 32109
                        or postinitialization_rpc[0].index != 1
                        or postinitialization_rpc[0].server_index != initialization_count + 1
                        or codec.decode("p32_pb.sc_32109", postinitialization_rpc[0].body)
                        != {"result": 0}
                    ):
                        raise RuntimeError("Synthetic post-initialization RPC response mismatch")

                    game.sendall(
                        make_client_frame(
                            12026,
                            "p12_pb.cs_12026",
                            {"id": starter_bgm_id},
                            index=2,
                            server_index=initialization_count + 1,
                        )
                    )
                    starter_bgm_rpc = receive_exact(game, game_decoder, 1)
                    if (
                        starter_bgm_rpc[0].command != 12027
                        or starter_bgm_rpc[0].index != 2
                        or starter_bgm_rpc[0].server_index != initialization_count + 2
                        or codec.decode("p12_pb.sc_12027", starter_bgm_rpc[0].body)
                        != {"result": 0}
                    ):
                        raise RuntimeError("Synthetic own-account BGM RPC response mismatch")

                    game.sendall(make_client_frame(
                        14034, "p14_pb.cs_14034", {"hero_id": starter_hero_id, "skin_id": starter_skin_id},
                        index=3, server_index=initialization_count + 2,
                    ) + make_client_frame(
                        32132, "p32_pb.cs_32132", {"background_id": starter_scene_id, "hero_id": starter_hero_id},
                        server_index=initialization_count + 2,
                    ))
                    starter_skin_rpc = receive_exact(game, game_decoder, 1)
                    if (
                        starter_skin_rpc[0].command != 14035
                        or starter_skin_rpc[0].index != 3
                        or starter_skin_rpc[0].server_index != initialization_count + 3
                        or codec.decode("p14_pb.sc_14035", starter_skin_rpc[0].body) != {"result": 0}
                    ):
                        raise RuntimeError("Synthetic own-account skin RPC response mismatch")

                    game.sendall(make_client_frame(
                        27012, "p27_pb.cs_27012", {"operation": 1},
                        server_index=initialization_count + 3,
                    ))
                    chat_room_responses = receive_exact(game, game_decoder, 2)
                    if (
                        [frame.command for frame in chat_room_responses] != [27013, 27005]
                        or [(frame.index, frame.server_index) for frame in chat_room_responses]
                        != [(0, initialization_count + 4), (0, initialization_count + 5)]
                        or codec.decode("p27_pb.sc_27013", chat_room_responses[0].body) != {"result": 0}
                        or codec.decode("p27_pb.sc_27005", chat_room_responses[1].body) != {"room_id": 1}
                    ):
                        raise RuntimeError("Synthetic own-account chat room response mismatch")

                    poster_touch_index = 4
                    poster_touch_server_index = initialization_count + 5
                    game.sendall(make_client_frame(
                        32054, "p32_pb.cs_32054", {},
                        index=poster_touch_index, server_index=poster_touch_server_index,
                    ))
                    poster_touch_rpc = receive_exact(game, game_decoder, 1)
                    if (
                        poster_touch_rpc[0].command != 32055
                        or poster_touch_rpc[0].index != poster_touch_index
                        or poster_touch_rpc[0].server_index != poster_touch_server_index + 1
                        or codec.decode("p32_pb.sc_32055", poster_touch_rpc[0].body)
                        != {"result": 0}
                    ):
                        raise RuntimeError("Synthetic own-account poster-touch RPC response mismatch")

                    hero_info_index = poster_touch_index + 1
                    hero_info_server_index = poster_touch_server_index + 1
                    game.sendall(make_client_frame(
                        14042, "p14_pb.cs_14042", {"hero_id": starter_hero_id},
                        index=hero_info_index, server_index=hero_info_server_index,
                    ))
                    hero_info_rpc = receive_exact(game, game_decoder, 1)
                    if (
                        hero_info_rpc[0].command != 14043
                        or hero_info_rpc[0].index != hero_info_index
                        or hero_info_rpc[0].server_index != hero_info_server_index + 1
                        or codec.decode("p14_pb.sc_14043", hero_info_rpc[0].body) != {"result": 0}
                    ):
                        raise RuntimeError("Synthetic account hero-info query response mismatch")

                    archive_text_policy = prepared["settings_store_config"].get("archive_text_policy")
                    archive_policy = archive_text_policy.get("archives") if type(archive_text_policy) is dict else None
                    if type(archive_policy) is not dict or not archive_policy:
                        raise RuntimeError("Synthetic archive text policy was unavailable")
                    selected_archive_id = min(archive_policy, key=int)
                    selected_text_slot = archive_policy[selected_archive_id][0]
                    local_page_rpcs = [
                        (14102, "p14_pb.cs_14102", {"archive_id": int(selected_archive_id), "text_list": [selected_text_slot]}, "p14_pb.sc_14103", 14103),
                        (32044, "p32_pb.cs_32044", {"role_id": starter_hero_id}, "p32_pb.sc_32045", 32045),
                        (14046, "p14_pb.cs_14046", {"hero_id": starter_hero_id, "skin_id": starter_skin_id}, "p14_pb.sc_14047", 14047),
                        (32016, "p32_pb.cs_32016", {"poster_girl": starter_hero_id}, "p32_pb.sc_32017", 32017),
                    ]
                    local_page_server_index = hero_info_server_index + 1
                    local_page_index = hero_info_index + 1
                    for command, message, values, response_message, response_command in local_page_rpcs:
                        game.sendall(make_client_frame(
                            command, message, values,
                            index=local_page_index, server_index=local_page_server_index,
                        ))
                        page_reply = receive_exact(game, game_decoder, 1)[0]
                        if (
                            page_reply.command != response_command
                            or page_reply.index != local_page_index
                            or page_reply.server_index != local_page_server_index + 1
                            or codec.decode(response_message, page_reply.body) != {"result": 0}
                        ):
                            raise RuntimeError("Synthetic local page RPC response mismatch")
                        local_page_server_index += 1
                        local_page_index += 1

                    navigation_catalog = _strict_json(prepared["navigation_catalog_raw"])
                    mail_ids = [int(row["id"]) for row in navigation_catalog["inbox"]["mail_list"]]
                    if not mail_ids or len(mail_ids) != len(set(mail_ids)):
                        raise RuntimeError("Synthetic navigation catalog mail identifiers were invalid")
                    first_mail_id = mail_ids[0]
                    expected_mail_detail = next(
                        (row for row in navigation_catalog["details"] if row["id"] == first_mail_id), None
                    )
                    expected_collect_detail = next(
                        (row for row in navigation_catalog["collect_details"] if row["id"] == first_mail_id), None
                    )
                    if expected_mail_detail is None or expected_collect_detail is None:
                        raise RuntimeError("Synthetic navigation catalog omitted a selected detail")
                    navigation_rpcs = [
                        (30002, "p30_pb.cs_30002", {}, "p30_pb.sc_30003", 30003),
                        (30008, "p30_pb.cs_30008", {"id": first_mail_id}, "p30_pb.sc_30009", 30009),
                        (30020, "p30_pb.cs_30020", {}, "p30_pb.sc_30021", 30021),
                        (30014, "p30_pb.cs_30014", {"mail_id": first_mail_id, "opt": 1}, "p30_pb.sc_30015", 30015),
                        (30022, "p30_pb.cs_30022", {"mail_id": first_mail_id}, "p30_pb.sc_30023", 30023),
                        (14106, "p14_pb.cs_14106", {"hero_id": starter_hero_id}, "p14_pb.sc_14107", 14107),
                        (14108, "p14_pb.cs_14108", {"hero_id": starter_hero_id}, "p14_pb.sc_14109", 14109),
                        (30020, "p30_pb.cs_30020", {}, "p30_pb.sc_30021", 30021),
                        (30014, "p30_pb.cs_30014", {"mail_id": first_mail_id, "opt": 0}, "p30_pb.sc_30015", 30015),
                        (30020, "p30_pb.cs_30020", {}, "p30_pb.sc_30021", 30021),
                    ]
                    navigation_rpc_replies = []
                    for command, message, values, response_message, response_command in navigation_rpcs:
                        game.sendall(make_client_frame(
                            command, message, values,
                            index=local_page_index, server_index=local_page_server_index,
                        ))
                        nav_reply = receive_exact(game, game_decoder, 1)[0]
                        nav_values = codec.decode(response_message, nav_reply.body)
                        if (
                            nav_reply.command != response_command
                            or nav_reply.index != local_page_index
                            or nav_reply.server_index != local_page_server_index + 1
                        ):
                            raise RuntimeError("Synthetic navigation RPC response header mismatch")
                        navigation_rpc_replies.append(nav_values)
                        local_page_index += 1
                        local_page_server_index += 1

                    inbox_values = navigation_rpc_replies[0]
                    initial_collection = navigation_rpc_replies[2]
                    collect_reply = navigation_rpc_replies[3]
                    collection_after_add = navigation_rpc_replies[7]
                    uncollect_reply = navigation_rpc_replies[8]
                    collection_after_cancel = navigation_rpc_replies[9]
                    if (
                        inbox_values.get("total_num") != len(mail_ids)
                        or [row.get("id") for row in inbox_values.get("mail_list", [])] != mail_ids
                        or any(row.get("read_flag") != 2 for row in inbox_values.get("mail_list", []))
                        or navigation_rpc_replies[1].get("result") != 0
                        or navigation_rpc_replies[1].get("detail_info") != expected_mail_detail
                        or initial_collection.get("collect_total_num") != 0
                        or initial_collection.get("collect_mail_list", []) != []
                        or collect_reply.get("result") != 0
                        or collect_reply.get("collect_mail", {}).get("id") != first_mail_id
                        or navigation_rpc_replies[4].get("result") != 0
                        or navigation_rpc_replies[4].get("detail_info") != expected_collect_detail
                        or navigation_rpc_replies[5].get("result") != 0
                        or navigation_rpc_replies[6].get("result") != 0
                        or collection_after_add.get("collect_total_num") != 1
                        or [row.get("id") for row in collection_after_add.get("collect_mail_list", [])] != [first_mail_id]
                        or uncollect_reply.get("result") != 0
                        or collection_after_cancel.get("collect_total_num") != 0
                        or collection_after_cancel.get("collect_mail_list", []) != []
                    ):
                        raise RuntimeError("Synthetic navigation mail or favorite response semantics mismatch")

                    progression_catalog = _strict_json(prepared["progression_catalog_raw"])
                    selected_story = progression_catalog["normal_stories"][0]
                    seed_own = decoded_by_command[14009]
                    archive_exp = {row["archive_id"]: row["exp"] for row in seed_own["archives"]}
                    seed_heroes = {row["hero_base_info"]["id"]: row for row in seed_own["hero_info_list"]}
                    trust_gates = {row["hero_id"]: row for row in progression_catalog["trust_heroes"]}
                    eligible_nodes = [
                        row for row in progression_catalog["relations"]
                        if row["tier"] == 1 and row["groups"]
                        and row["hero_id"] in trust_gates
                        and seed_heroes[row["hero_id"]]["trust"]["level"] == 0
                        and archive_exp[trust_gates[row["hero_id"]]["archive_id"]]
                        >= trust_gates[row["hero_id"]]["minimum_exp"]
                    ]
                    if not eligible_nodes or selected_story["story_id"] in decoded_by_command[12001]["story_list"]:
                        raise RuntimeError("Synthetic progression requires a fresh supported story and eligible trust node")
                    selected_node = eligible_nodes[0]
                    trust_hero = selected_node["hero_id"]
                    story_request = {"story_id": selected_story["story_id"]}
                    relation_request = {"id": selected_node["node_id"], "group_index": selected_node["groups"][0]}
                    progression_rpcs = [
                        (12002, "p12_pb.cs_12002", story_request, "p12_pb.sc_12003", 12003, "local_story_completed"),
                        (14104, "p14_pb.cs_14104", {"archive_id": selected_story["archive_id"], "video_list": [selected_story["story_id"]]}, "p14_pb.sc_14105", 14105, "local_archive_story_read"),
                        (73020, "p73_pb.cs_73020", {"hero_id": trust_hero}, "p73_pb.sc_73021", 73021, "local_trust_unlocked"),
                        (73020, "p73_pb.cs_73020", {"hero_id": trust_hero}, "p73_pb.sc_73021", 73021, "local_trust_unlocked"),
                        (73016, "p73_pb.cs_73016", relation_request, "p73_pb.sc_73017", 73017, "local_relation_unlocked"),
                        (73016, "p73_pb.cs_73016", relation_request, "p73_pb.sc_73017", 73017, "local_relation_unlocked"),
                        (12002, "p12_pb.cs_12002", story_request, "p12_pb.sc_12003", 12003, "local_story_completed"),
                    ]
                    old_pictures = {row["id"] for row in decoded_by_command[52001].get("inbetweening_info", [])}
                    fresh_pictures = sorted(set(selected_story["picture_ids"]) - old_pictures)
                    story_notifications = [(52027, "p52_pb.sc_52027", {"plot_info": [{"id": selected_story["story_id"], "is_view": 1}]})]
                    if fresh_pictures:
                        story_notifications.append((52011, "p52_pb.sc_52011", {"inbetweening_info": [
                            {"id": picture_id, "is_receive": 0, "is_view": 0} for picture_id in fresh_pictures
                        ]}))
                    progression_request_headers = []
                    progression_response_headers = []
                    progression_mood = None
                    store_path = Path(prepared["settings_store_config"]["path"])
                    progression_before = _strict_json(store_path.read_bytes())
                    for position, (command, message, values, response_message, response_command, _) in enumerate(progression_rpcs):
                        progression_request_headers.append((command, local_page_index, local_page_server_index))
                        game.sendall(make_client_frame(command, message, values, index=local_page_index, server_index=local_page_server_index))
                        notifications = story_notifications if position == 0 else []
                        replies = receive_exact(game, game_decoder, len(notifications) + 1)
                        for offset, (push_command, push_message, push_values) in enumerate(notifications, 1):
                            push = replies[offset - 1]
                            expected_header = (push_command, 0, local_page_server_index + offset)
                            if (push.command, push.index, push.server_index) != expected_header or codec.decode(push_message, push.body) != push_values:
                                raise RuntimeError("Synthetic progression notification mismatch")
                            progression_response_headers.append(expected_header)
                        reply = replies[-1]
                        expected_header = (response_command, local_page_index, local_page_server_index + len(replies))
                        reply_values = codec.decode(response_message, reply.body)
                        if (reply.command, reply.index, reply.server_index) != expected_header or reply_values.get("result") != 0:
                            raise RuntimeError("Synthetic progression RPC response mismatch")
                        if command == 73020:
                            if reply_values.get("mood") not in (1, 2, 3) or (progression_mood is not None and reply_values["mood"] != progression_mood):
                                raise RuntimeError("Synthetic trust mood was invalid or changed on retry")
                            progression_mood = reply_values["mood"]
                        progression_response_headers.append(expected_header)
                        local_page_index += 1
                        local_page_server_index += len(replies)
                    progression_after = _strict_json(store_path.read_bytes())
                    if (progression_after["format_version"] != expected_store_format
                            or progression_after["revision"] != progression_before["revision"] + 3
                            or progression_after["story_completions"] != [selected_story["story_id"]]
                            or progression_after["trust_unlocks"] != {str(trust_hero): progression_mood}
                            or progression_after["relation_unlocks"] != {str(selected_node["node_id"]): selected_node["groups"][:1]}
                            or any(progression_before[key] != progression_after[key] for key in progression_before
                                   if key not in {"revision", "story_completions", "trust_unlocks", "relation_unlocks"})):
                        raise RuntimeError("Synthetic progression persistence or idempotency mismatch")

                    # Operation 2 and the neighboring auxiliary pushes are one-way.
                    # The following heartbeat is the barrier: any phantom reply fails it.
                    post_room_server_index = local_page_server_index
                    auxiliary_frames = [
                        make_client_frame(27012, "p27_pb.cs_27012", {"operation": 2}, server_index=post_room_server_index),
                        make_client_frame(19036, "p19_pb.cs_19036", {"msg_id_list": [], "channel": 2}, server_index=post_room_server_index),
                        make_client_frame(38014, "p38_pb.cs_38014", {"log_list": [{
                            "event_name": "local-synthetic-event",
                            "attribute_json": '{"synthetic":true}',
                        }]}, server_index=post_room_server_index),
                        make_client_frame(38016, "p38_pb.cs_38016", {"log_list": [{
                            "id": "local-synthetic-page", "time": 60,
                        }]}, server_index=post_room_server_index),
                    ]
                    game.sendall(b"".join(auxiliary_frames) + make_client_frame(
                        10050, "p10_pb.cs_10050", {"need_request": 1}, server_index=post_room_server_index,
                    ))
                    game_heartbeat = receive_exact(game, game_decoder, 1)
                    if (game_heartbeat[0].command != 10051 or game_heartbeat[0].index != 0
                            or game_heartbeat[0].server_index != post_room_server_index + 1):
                        raise RuntimeError("Synthetic game heartbeat response header mismatch")
                    game_heartbeat_values = codec.decode("p10_pb.sc_10051", game_heartbeat[0].body)
                    if (
                        game_heartbeat_values.get("state") != 0
                        or type(game_heartbeat_values.get("timestamp")) is not int
                        or game_heartbeat_values["timestamp"] < test_start
                        or game_heartbeat_values["timestamp"] > int(time.time()) + 2
                        or game_heartbeat_values.get("verify_timestamp") != 316800
                    ):
                        raise RuntimeError("Synthetic game heartbeat freshness mismatch")

                gw.sendall(make_client_frame(10050, "p10_pb.cs_10050", {"need_request": 1}, server_index=0))
                gateway_heartbeat = receive_exact(gw, gateway_decoder, 1)
                if gateway_heartbeat[0].command != 10051 or gateway_heartbeat[0].index != 0 or gateway_heartbeat[0].server_index != 1:
                    raise RuntimeError("Synthetic gateway heartbeat response header mismatch")
                gateway_heartbeat_values = codec.decode("p10_pb.sc_10051", gateway_heartbeat[0].body)
                if (
                    gateway_heartbeat_values.get("state") != 0
                    or type(gateway_heartbeat_values.get("timestamp")) is not int
                    or gateway_heartbeat_values["timestamp"] < test_start
                    or gateway_heartbeat_values["timestamp"] > int(time.time()) + 2
                    or gateway_heartbeat_values.get("verify_timestamp") != 316800
                ):
                    raise RuntimeError("Synthetic gateway heartbeat freshness mismatch")

            report["synthetic_10038_10039_10042_10043_10200_passed"] = True
            report["synthetic_10043_sent"] = True
            report["synthetic_10200_observed"] = True
            report["synthetic_initialization_plan_passed"] = True
            report["synthetic_daily_sign_claim_passed"] = True
            report["synthetic_daily_sign_store_reopen_overlay_passed"] = True
            report["synthetic_continuous_rewards_claims_passed"] = True
            report["synthetic_continuous_reward_store_reopen_overlay_passed"] = True
            report["synthetic_10201_sent"] = True
            report["synthetic_initialization_response_count"] = len(initialization_frames)
            report["synthetic_initialization_task_row_count"] = len(task_rows)
            report["synthetic_postinitialization_rpc_passed"] = True
            report["synthetic_32109_sent"] = True
            report["synthetic_account_home_scene_selection_passed"] = True
            report["synthetic_account_home_bgm_selection_passed"] = True
            report["synthetic_account_skin_selection_passed"] = True
            report["synthetic_account_chat_room_creation_passed"] = True
            report["synthetic_poster_touch_passed"] = True
            report["synthetic_account_hero_info_query_passed"] = True
            report["synthetic_archive_text_read_passed"] = True
            report["synthetic_owned_voice_check_passed"] = True
            report["synthetic_owned_battle_skin_selection_passed"] = True
            report["synthetic_owned_poster_selection_passed"] = True
            report["synthetic_mail_list_and_detail_passed"] = True
            report["synthetic_mail_collection_add_cancel_passed"] = True
            report["synthetic_owned_hero_favorite_toggle_passed"] = True
            report["synthetic_four_progression_rpcs_passed"] = True
            report["synthetic_progression_retries_idempotent"] = True
            report["synthetic_progression_store_writes"] = 3
            report["synthetic_progression_notification_count"] = len(story_notifications)
            report["synthetic_32055_sent"] = True
            report["synthetic_auxiliary_oneway_batch_passed"] = True
            report["synthetic_own_account_profile_snapshot_passed"] = True
            report["synthetic_heartbeat_passed"] = True
            report["synthetic_heartbeat_response_count"] = 2

        else:
            print(
                json.dumps(
                    {
                        "event": "controller_ready",
                        "instance": instance,
                        "manifest_sha256": binding["sha256"],
                        "port": args.port,
                        "output": str(args.output),
                        "ttl_seconds": args.ttl,
                        "mode": init_login.MODE,
                        "local_seed_id": seed.seed_id,
                        "local_sdk_cache_seed_sha256": seed_digest,
                    },
                    separators=(",", ":"),
                ),
                flush=True,
            )

            def stdin_pump() -> None:
                for line in sys.stdin:
                    commands.put(line.strip())
                commands.put("shutdown")

            threading.Thread(target=stdin_pump, daemon=True).start()
            deadline = time.monotonic() + args.ttl
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Probe exited before controlled shutdown")
                try:
                    command = commands.get(timeout=max(0.001, min(0.5, deadline - time.monotonic())))
                except queue.Empty:
                    continue
                if command == "shutdown":
                    break
                if command == "status":
                    send("status")
                    print(json.dumps(expect("status", timeout=5)), flush=True)
                else:
                    print(json.dumps({"event": "controller_command_rejected"}), flush=True)

        send("status")
        expect("status", timeout=5)
        send("shutdown")
        shutdown_requested = True
        expect("stopped", timeout=10)
        code = process.wait(timeout=5)
        if code != 0:
            raise RuntimeError("Verified shutdown exited unsuccessfully")
        record_thread.join(timeout=2)
        if record_thread.is_alive():
            raise RuntimeError("Private service log pump did not reach EOF")
        report["graceful_shutdown_exit_code"] = code
        for capability, released_port in (
            ("sdk", args.port), ("gateway", args.gateway_port),
            ("authentication", args.game_port), ("battle_udp", args.battle_udp_port),
        ):
            socket_type = socket.SOCK_DGRAM if capability == "battle_udp" else socket.SOCK_STREAM
            with socket.socket(socket.AF_INET, socket_type) as released:
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
                    released.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                released.bind(("127.0.0.1",released_port))
        report["listener_closed_by_exclusive_bind"] = True
        report["service_stderr_bytes"] = stderr_path.stat().st_size
        if report["service_stderr_bytes"]:
            raise RuntimeError("Service stderr was not empty")
        if args.self_test:
            event_rows = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines()]
            if not any(
                row.get("command") == 10042
                and row.get("phase") == "authentication"
                and row.get("code") == "local_auth_accepted"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic authentication request was not validated")
            if not any(
                row.get("command") == 10200
                and row.get("phase") == "initialization_boundary"
                and row.get("code") == "boundary_10200"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic 10200 boundary was not recorded")
            if not any(
                row.get("command") == 10200
                and row.get("phase") == "initialization"
                and row.get("code") == "initialization_batch_ready"
                for row in event_rows
            ):
                raise RuntimeError("Synthetic initialization batch was not recorded")
            if sum(
                row.get("command") == 10050
                and row.get("phase") in {"gateway", "initialization"}
                and row.get("code") == "heartbeat_replied"
                for row in event_rows
            ) != 2:
                raise RuntimeError("Synthetic gateway/game heartbeats were not recorded")

            phase_responses = [
                row for row in event_rows if row.get("event") == "phase_response_sent"
            ]
            gateway_responses = [
                row for row in phase_responses if row.get("capability") == "gateway"
            ]
            game_responses = [
                row for row in phase_responses if row.get("capability") == "authentication"
            ]
            if ([row.get("command") for row in gateway_responses] != [10039, 10051]
                    or [row.get("command") for row in game_responses]
                    != [10043, *initialization_commands, 32109, 12027, 14035, 27013, 27005, 32055, 14043, 14103, 32045, 14047, 32017, 30003, 30009, 30021, 30015, 30023, 14107, 14109, 30021, 30015, 30021, *[row[0] for row in progression_response_headers], 10051]
                    or any(row.get("command") == 10200 for row in phase_responses)):
                raise RuntimeError("Initialization response event sequence mismatch")
            if ([(row.get("index"), row.get("server_index")) for row in gateway_responses] != [(0, 0), (0, 1)]
                    or [(row.get("index"), row.get("server_index")) for row in game_responses]
                    != [(0, 0), *[(0, index) for index in range(1, initialization_count + 1)],
                        (1, initialization_count + 1), (2, initialization_count + 2),
                        (3, initialization_count + 3), (0, initialization_count + 4),
                        (0, initialization_count + 5), (4, initialization_count + 6),
                        (5, initialization_count + 7), (6, initialization_count + 8),
                        (7, initialization_count + 9), (8, initialization_count + 10),
                        (9, initialization_count + 11),
                        (10, initialization_count + 12), (11, initialization_count + 13),
                        (12, initialization_count + 14), (13, initialization_count + 15),
                        (14, initialization_count + 16), (15, initialization_count + 17),
                        (16, initialization_count + 18), (17, initialization_count + 19),
                        (18, initialization_count + 20), (19, initialization_count + 21),
                        *[(row[1], row[2]) for row in progression_response_headers],
                        (0, post_room_server_index + 1)]):
                raise RuntimeError("Initialization response event indexes mismatch")
            response_event_keys = {
                "event", "instance", "capability", "connection_id", "command", "index", "server_index",
            }
            if any(set(row) != response_event_keys for row in phase_responses):
                raise RuntimeError("Synthetic response event exposed unexpected fields")
            phase_requests = [row for row in event_rows if row.get("event") == "phase_request"]
            observed_phase_requests = [
                (row.get("capability"), row.get("phase"), row.get("command"), row.get("code"))
                for row in phase_requests
            ]
            phase_request_keys = {
                "event", "instance", "capability", "connection_id", "phase", "command", "code",
            }
            if any(set(row) != phase_request_keys for row in phase_requests):
                raise RuntimeError("Synthetic request event exposed unexpected fields")
            if observed_phase_requests != [
                ("gateway", "gateway", 10038, "gateway_ticket_issued"),
                ("gateway", "gateway", 10038, "new_session_ticket_issued"),
                ("authentication", "authentication", 10042, "local_auth_accepted"),
                ("authentication", "initialization_boundary", 10200, "boundary_10200"),
                ("authentication", "initialization", 10200, "initialization_batch_ready"),
                ("authentication", "initialization", 32108, "owned_home_scene_confirmed"),
                ("authentication", "initialization", 12026, "owned_home_bgm_selected"),
                ("authentication", "initialization", 14034, "owned_skin_selected"),
                ("authentication", "initialization", 32132, "owned_poster_selection_confirmed"),
                ("authentication", "initialization", 27012, "local_chat_room_created"),
                ("authentication", "initialization", 32054, "local_poster_touch_acknowledged"),
                ("authentication", "initialization", 14042, "local_hero_info_acknowledged"),
                ("authentication", "initialization", 14102, "archive_texts_read"),
                ("authentication", "initialization", 32044, "owned_voice_check_acknowledged"),
                ("authentication", "initialization", 14046, "owned_battle_skin_selected"),
                ("authentication", "initialization", 32016, "owned_poster_selected"),
                ("authentication", "initialization", 30002, "local_mail_list_served"),
                ("authentication", "initialization", 30008, "local_mail_detail_read"),
                ("authentication", "initialization", 30020, "local_collect_mail_list_served"),
                ("authentication", "initialization", 30014, "local_mail_collected"),
                ("authentication", "initialization", 30022, "local_collect_mail_detail_served"),
                ("authentication", "initialization", 14106, "owned_hero_favorited"),
                ("authentication", "initialization", 14108, "owned_hero_unfavorited"),
                ("authentication", "initialization", 30020, "local_collect_mail_list_served"),
                ("authentication", "initialization", 30014, "local_mail_uncollected"),
                ("authentication", "initialization", 30020, "local_collect_mail_list_served"),
                *[("authentication", "initialization", row[0], row[5]) for row in progression_rpcs],
                ("authentication", "initialization", 27012, "chat_ui_notification_local_accepted"),
                ("authentication", "initialization", 19036, "empty_chat_receipt_accepted"),
                ("authentication", "initialization", 38014, "local_telemetry_discarded"),
                ("authentication", "initialization", 38016, "local_stay_time_discarded"),
                ("authentication", "initialization", 10050, "heartbeat_replied"),
                ("gateway", "gateway", 10050, "heartbeat_replied"),
            ]:
                raise RuntimeError("Initialization phase request event sequence mismatch")
            if any(row.get("command") == 10201 for row in phase_requests):
                raise RuntimeError("Synthetic 10201 was incorrectly recorded as a request")

            observed_frames = [row for row in event_rows if row.get("event") == "frame_observed"]
            expected_observed = [
                ("gateway", "gateway", 10038),
                ("authentication", "game", 10042),
                ("authentication", "game", 10200),
                ("authentication", "game", 32108),
                ("authentication", "game", 12026),
                ("authentication", "game", 14034),
                ("authentication", "game", 32132),
                ("authentication", "game", 27012),
                ("authentication", "game", 32054),
                ("authentication", "game", 14042),
                ("authentication", "game", 14102),
                ("authentication", "game", 32044),
                ("authentication", "game", 14046),
                ("authentication", "game", 32016),
                ("authentication", "game", 30002),
                ("authentication", "game", 30008),
                ("authentication", "game", 30020),
                ("authentication", "game", 30014),
                ("authentication", "game", 30022),
                ("authentication", "game", 14106),
                ("authentication", "game", 14108),
                ("authentication", "game", 30020),
                ("authentication", "game", 30014),
                ("authentication", "game", 30020),
                *[("authentication", "game", row[0]) for row in progression_rpcs],
                ("authentication", "game", 27012),
                ("authentication", "game", 19036),
                ("authentication", "game", 38014),
                ("authentication", "game", 38016),
                ("authentication", "game", 10050),
                ("gateway", "gateway", 10050),
            ]
            if len(observed_frames) != len(expected_observed):
                raise RuntimeError("Synthetic transport observation count mismatch")
            frame_event_keys = {
                "event", "instance", "capability", "connection_id", "kind", "command",
                "marker", "index", "server_index", "body_bytes",
            }
            expected_observed_indices = [0, 0, 0, 1, 2, 3, 0, 0, 4, 5, 6, 7, 8, 9,
                                         10, 11, 12, 13, 14, 15, 16, 17, 18, 19,
                                         *[row[1] for row in progression_request_headers],
                                         0, 0, 0, 0, 0, 0]
            for observed_position, (row, (capability, kind, command)) in enumerate(
                zip(observed_frames, expected_observed, strict=True)
            ):
                if (set(row) != frame_event_keys or row.get("capability") != capability
                        or row.get("kind") != kind or row.get("command") != command
                        or type(row.get("connection_id")) is not int
                        or type(row.get("body_bytes")) is not int
                        or (command in (10200, 32054, 30002, 30020) and row["body_bytes"] != 0)
                        or (command not in (10200, 32054, 30002, 30020) and row["body_bytes"] <= 0)
                        or row.get("marker") != 8
                        or row.get("index") != expected_observed_indices[observed_position]):
                    raise RuntimeError("Synthetic transport observation exposed unexpected fields")
            if ([row.get("server_index") for row in observed_frames if row.get("command") == 10050] != [post_room_server_index, 0]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 32108] != [initialization_count]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 12026] != [initialization_count + 1]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14034] != [initialization_count + 2]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 32132] != [initialization_count + 2]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 32054] != [initialization_count + 5]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14042] != [initialization_count + 6]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14102] != [initialization_count + 7]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 32044] != [initialization_count + 8]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14046] != [initialization_count + 9]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 32016] != [initialization_count + 10]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 30002] != [initialization_count + 11]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 30008] != [initialization_count + 12]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 30020] != [initialization_count + 13, initialization_count + 18, initialization_count + 20]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 30014] != [initialization_count + 14, initialization_count + 19]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 30022] != [initialization_count + 15]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14106] != [initialization_count + 16]
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 14108] != [initialization_count + 17]
                    or post_room_server_index != initialization_count + 21 + len(progression_response_headers)
                    or [(row["command"], row["index"], row["server_index"]) for row in observed_frames if row["command"] in {12002, 14104, 73020, 73016}] != progression_request_headers
                    or [row.get("server_index") for row in observed_frames if row.get("command") == 27012] != [initialization_count + 3, post_room_server_index]
                    or [row.get("server_index") for row in observed_frames if row.get("command") in (19036, 38014, 38016)] != [post_room_server_index] * 3
                    or any(row.get("command") == 10201 for row in observed_frames)):
                raise RuntimeError("Synthetic transport observation header mismatch")
            token_shape_rows = [row for row in event_rows if row.get("event") == "sdk_token_request_shape"]
            mix_shape_rows = [row for row in event_rows if row.get("event") == "sdk_mix_login_request_shape"]
            policy_shape_rows = [row for row in event_rows if row.get("event") == "sdk_policy_request_shape"]
            policy_reply_rows = [row for row in event_rows if row.get("event") == "extension_response_sent" and row.get("request_kind") == "policy-config"]
            if len(policy_shape_rows) != len(policy_cases) + 1 or len(policy_reply_rows) != len(policy_cases) + 1:
                raise RuntimeError("Public policy metadata event count mismatch")
            if (sum(row.get("http_status") == 200 for row in policy_reply_rows) != 1
                    or sum(row.get("http_status") == 400 for row in policy_reply_rows) != len(policy_cases)):
                raise RuntimeError("Public policy metadata response mismatch")
            token_reply_rows = [
                row
                for row in event_rows
                if row.get("event") == "extension_response_sent" and row.get("request_kind") == "token-login"
            ]
            mix_reply_rows = [
                row
                for row in event_rows
                if row.get("event") == "extension_response_sent" and row.get("request_kind") == "mix-login"
            ]
            if (
                len(token_shape_rows) != len(token_cases) + 1
                or len(mix_shape_rows) != len(mix_cases) + 1
                or len(token_reply_rows) != len(token_cases) + 1
                or len(mix_reply_rows) != len(mix_cases) + 1
            ):
                raise RuntimeError("Synthetic token/Mix metadata event count mismatch")
            if (
                sum(row.get("http_status") == 200 for row in token_reply_rows) != 1
                or sum(row.get("http_status") == 400 for row in token_reply_rows) != len(token_cases)
                or sum(row.get("http_status") == 200 for row in mix_reply_rows) != 1
                or sum(row.get("http_status") == 400 for row in mix_reply_rows) != len(mix_cases)
            ):
                raise RuntimeError("Synthetic token/Mix response log status mismatch")
            if (
                token_shape_rows[0].get("request_contract_matched") is not True
                or token_shape_rows[0].get("local_seed_token_matched") is not True
                or token_shape_rows[0].get("app_id_authenticated") is not False
                or token_shape_rows[0].get("signature_authenticated") is not False
                or token_shape_rows[0].get("sdk_app_id_sha256") != _sha256(("1" * 32).encode("ascii"))
                or any(
                    row.get("app_id_authenticated") is not False
                    or row.get("signature_authenticated") is not False
                    or row.get("request_contract_matched") is not False
                    for row in token_shape_rows
                    if row is not token_shape_rows[0]
                )
            ):
                raise RuntimeError("Synthetic token authentication claims exceeded this stage")
            token_event_keys = {
                "event",
                "instance",
                "connection",
                "role",
                "method",
                "body_format",
                "body_bytes",
                "query_fields",
                "body_fields",
                "unknown_field_count",
                "observation_state",
                "local_seed_token_matched",
                "request_contract_matched",
                "contract_rejection_reason",
                "app_id_authenticated",
                "signature_authenticated",
                "response_kind",
                "sdk_app_id_sha256",
            }
            mix_event_keys = {
                "event",
                "instance",
                "connection",
                "role",
                "method",
                "body_format",
                "body_bytes",
                "observation_state",
                "local_seed_token_matched",
                "local_sdk_user_id_matched",
                "request_contract_matched",
                "contract_rejection_reason",
                "app_id_authenticated",
                "signature_authenticated",
                "response_kind",
            }
            if any(set(row) - token_event_keys for row in token_shape_rows) or any(
                set(row) != mix_event_keys for row in mix_shape_rows
            ):
                raise RuntimeError("Login event exposed fields beyond safe metadata")
            policy_event_keys = (token_event_keys - {"local_seed_token_matched", "sdk_app_id_sha256"}) | {"public_configuration"}
            if any(set(row) != policy_event_keys or row.get("public_configuration") is not True
                   or row.get("app_id_authenticated") is not False or row.get("signature_authenticated") is not False
                   for row in policy_shape_rows):
                raise RuntimeError("Public policy metadata exceeded its non-authentication scope")
            allowed_metadata_keys = {"name", "value_type", "length"}
            for row in (*token_shape_rows, *mix_shape_rows, *policy_shape_rows):
                for field_row in (*row.get("query_fields", []), *row.get("body_fields", [])):
                    if set(field_row) - allowed_metadata_keys:
                        raise RuntimeError("Login log field metadata contains an unexpected value")
            event_log = journal_path.read_bytes()
            for secret in (
                seed.sdk_token,
                str(seed.sdk_user_id),
                seed.phone,
                seed.password,
                prepared["mix_identity"].mix_token,
                str(prepared["mix_identity"].mix_user_id),
                prepared["local_session"].uid_sign,
                str(prepared["local_session"].user_id),
                ticket["gstoken"],
                next(
                    record["values"]["nick"]
                    for record in initialization_seed["records"]
                    if record["command"] == 23009
                ),
            ):
                if secret.encode("utf-8") in event_log:
                    raise RuntimeError("Synthetic token log contains a local credential")
            report["token_logs_contain_metadata_only"] = True
            if (mix_shape_rows[0].get("request_contract_matched") is not True
                    or mix_shape_rows[0].get("local_seed_token_matched") is not True
                    or mix_shape_rows[0].get("local_sdk_user_id_matched") is not True
                    or any(row.get("request_contract_matched") is not False for row in mix_shape_rows[1:])
                    or any(row.get("app_id_authenticated") is not False or row.get("signature_authenticated") is not False
                           for row in mix_shape_rows)):
                raise RuntimeError("Mix metadata claimed unsupported authentication or identity")
            for row in mix_shape_rows:
                if (type(row.get("contract_rejection_reason")) is not str
                        or re.fullmatch(r"[a-z0-9-]{1,48}", row["contract_rejection_reason"]) is None):
                    raise RuntimeError("Mix rejection reason is not fixed metadata")
            report["mix_logs_contain_metadata_only"] = True
        report["passed"] = True
    except Exception as error:
        report["passed"] = False
        report["failure_class"] = type(error).__name__
        if process is not None and process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process is not None:
            try:
                report["failure_exit_code"] = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                report["owned_probe_not_exited"] = True
    finally:
        if "expected_plan" in locals() and expected_plan is not None:
            expected_plan.close()
        report["private_identity_verified"] = verified
        report["shutdown_requested"] = shutdown_requested
        if process is not None and process.poll() is not None:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
            if "record_thread" in locals():
                record_thread.join(timeout=2)
            if process.stdout is not None:
                process.stdout.close()
        stderr.close()
        journal.close()
        report_path = args.output / "controller-report.json"
        _write_new(report_path, json.dumps(report, indent=2).encode("utf-8") + b"\n")

    print(json.dumps({"event": "controller_complete", **report}, separators=(",", ":")), flush=True)
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
