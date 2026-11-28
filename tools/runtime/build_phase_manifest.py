"""Snapshot an explicitly selected stdlib-only trial into a new pinned manifest.

The generated manifest is a reviewable declaration, not business acceptance.
The trusted phase_runtime entry rechecks it before importing the selected code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
LEGACY_PHASES = {"sdk", "gateway", "authentication"}
INITIALIZATION_PHASE = "initialization"
INITIALIZATION_ENABLED_PHASES = ["sdk", "gateway", "authentication", "initialization"]
INITIALIZATION_LISTENERS = {"sdk", "gateway", "authentication"}
INITIALIZATION_REQUIRED_ROLES = {"schema", "login_plan", "seed", "content_config"}
H09_RUNTIME_MODULES = frozenset("v5_server.business." + name for name in (
    "h09_history", "h09_sqlite_schema", "h09_sqlite_store", "h09_state_schema", "h09_state_codec",
    "h09_state_parts", "h09_runtime_state", "h09_settings_store", "h09_receipts", "h09_confirmed_effects", "h09_actual_login"))
CORE_H09_RUNTIME_MODULES = H09_RUNTIME_MODULES | frozenset('v5_server.business.' + name for name in (
    'h09_draw_rules', 'h09_hero_appearance', 'h09_hero_appearance_rules',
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
    'h09_backhome_skill_rules', 'h09_backhome_skills', 'h09_canteen_human',
    'h09_canteen_human_receipts', 'h09_canteen_staff',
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
    'h09_summer_board_support',
    'h09_quanzhou', 'h09_quanzhou_adapter', 'h09_quanzhou_battle', 'h09_quanzhou_data',
    'h09_quanzhou_projector', 'h09_quanzhou_receipts', 'h09_quanzhou_trial_data',
    'h09_quanzhou_contract_data',
    'h09_rogue_card_adapter', 'h09_rogue_card_data', 'h09_rogue_card_projector',
    'h09_rogue_card_receipts', 'h09_rogue_card_rules', 'h09_rogue_card_task_rules', 'h09_profile_expiry_notices',
    'h09_sphero_adapter', 'h09_sphero_battle', 'h09_sphero_data',
    'h09_sphero_leisure_data', 'h09_sphero_projector', 'h09_sphero_receipts',
    'h09_pt_scroll', 'h09_pt_scroll_battle', 'h09_pt_scroll_data', 'h09_pt_scroll_rules', 'h09_rhythm_game', 'h09_limited_draw', 'h09_limited_draw_data',
    'h09_cultivate_data', 'h09_cultivate_hero', 'h09_cultivate_adapter',
    'h09_canteen_manual_receipts', 'h09_draw_regression_tasks', 'h09_local_orders'))
PRE_ACTUAL_LOGIN_H09_MODULES = H09_RUNTIME_MODULES - {'v5_server.business.h09_actual_login'}
PRE_ORDER_H09_MODULES = CORE_H09_RUNTIME_MODULES - {'v5_server.business.h09_local_orders'}
PRE_DRAW_TASK_H09_MODULES = PRE_ORDER_H09_MODULES - {'v5_server.business.h09_draw_regression_tasks'}
PRE_CULTIVATE_H09_MODULES = PRE_DRAW_TASK_H09_MODULES - {
    'v5_server.business.h09_cultivate_data',
    'v5_server.business.h09_cultivate_hero',
    'v5_server.business.h09_cultivate_adapter',
    'v5_server.business.h09_canteen_manual_receipts',
}
PRE_RHYTHM_H09_MODULES = PRE_CULTIVATE_H09_MODULES - {'v5_server.business.h09_rhythm_game', 'v5_server.business.h09_limited_draw', 'v5_server.business.h09_limited_draw_data'}
PRE_PT_H09_MODULES = frozenset(n for n in PRE_RHYTHM_H09_MODULES if not n.startswith('v5_server.business.h09_pt_scroll'))
PRE_SPHERO_H09_MODULES = frozenset(n for n in PRE_PT_H09_MODULES if not n.startswith('v5_server.business.h09_sphero_'))
PRE_EXPIRY_NOTICE_H09_MODULES = PRE_SPHERO_H09_MODULES - {'v5_server.business.h09_profile_expiry_notices'}
PRE_ROGUE_CARD_H09_MODULES = frozenset(n for n in PRE_EXPIRY_NOTICE_H09_MODULES if not n.startswith('v5_server.business.h09_rogue_card_'))
PRE_QUANZHOU_H09_MODULES = frozenset(n for n in PRE_ROGUE_CARD_H09_MODULES if not n.startswith('v5_server.business.h09_quanzhou'))
PRE_BOARD_H09_MODULES = frozenset(n for n in PRE_QUANZHOU_H09_MODULES if not n.startswith('v5_server.business.h09_summer_board_'))
PRE_AUTOCHESS_H09_MODULES = frozenset(n for n in PRE_BOARD_H09_MODULES if not n.startswith('v5_server.business.h09_autochess_'))
PRE_KADAS_H09_MODULES = frozenset(n for n in PRE_AUTOCHESS_H09_MODULES if not n.startswith('v5_server.business.h09_kadas'))
PRE_SUMMER_H09_MODULES = frozenset(n for n in PRE_KADAS_H09_MODULES if not n.startswith('v5_server.business.h09_summer_pub'))
PRE_VEHICLE_H09_MODULES = frozenset(n for n in PRE_SUMMER_H09_MODULES if not n.startswith('v5_server.business.h09_vehicle_ball'))
PRE_BIRTHDAY_MAIL_H09_MODULES = PRE_VEHICLE_H09_MODULES - {'v5_server.business.h09_birthday_mail'}
PRE_BIRTHDAY_H09_MODULES = PRE_BIRTHDAY_MAIL_H09_MODULES - {'v5_server.business.h09_birthday_rules'}



def file_spec(path):
    path = Path(path).resolve(strict=True)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": str(path), "sha256": digest.hexdigest()}


def _validate_initialization_config(config):
    modules = config["modules"]
    if type(modules) is not dict or any(type(name) is not str for name in modules):
        raise ValueError("initialization modules invalid")
    h09_modules = {name for name in modules if name.startswith("v5_server.business.h09_")}
    if h09_modules and h09_modules not in (PRE_ACTUAL_LOGIN_H09_MODULES, H09_RUNTIME_MODULES,
                                           PRE_BIRTHDAY_H09_MODULES, PRE_BIRTHDAY_MAIL_H09_MODULES, PRE_VEHICLE_H09_MODULES, PRE_SUMMER_H09_MODULES, PRE_KADAS_H09_MODULES, PRE_AUTOCHESS_H09_MODULES, PRE_BOARD_H09_MODULES, PRE_QUANZHOU_H09_MODULES,
                                           PRE_ROGUE_CARD_H09_MODULES, PRE_EXPIRY_NOTICE_H09_MODULES, PRE_SPHERO_H09_MODULES, PRE_PT_H09_MODULES, PRE_RHYTHM_H09_MODULES, PRE_CULTIVATE_H09_MODULES, PRE_DRAW_TASK_H09_MODULES, PRE_ORDER_H09_MODULES, CORE_H09_RUNTIME_MODULES):
        raise ValueError("initialization h09 module set invalid")
    listeners = config["listeners"]
    if not isinstance(listeners, list) or len(listeners) not in (3, 4):
        raise ValueError("initialization requires three TCP groups and optional battle_udp")
    expected = INITIALIZATION_LISTENERS | ({"battle_udp"} if len(listeners) == 4 else set())
    capabilities = []
    ports = []
    for row in listeners:
        if not isinstance(row, dict) or set(row) != {"capability", "address", "port"}:
            raise ValueError("invalid initialization listener declaration")
        capability = row["capability"]
        port = row["port"]
        if (not isinstance(capability, str) or row["address"] != "127.0.0.1"
                or type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("initialization listeners must use unique loopback ports")
        capabilities.append(capability)
        ports.append(port)
    if set(capabilities) != expected or len(set(capabilities)) != len(capabilities):
        raise ValueError("initialization listener capabilities must be sdk, gateway, and authentication")
    if len(set(ports)) != len(ports):
        raise ValueError("initialization listener ports must be unique")
    handlers = config["handlers"]
    if (not isinstance(handlers, dict) or set(handlers) != expected
            or any(not isinstance(value, list) or not value for value in handlers.values())):
        raise ValueError("initialization handlers must match the three listener groups")
    artifacts = config["artifacts"]
    if not isinstance(artifacts, dict) or not INITIALIZATION_REQUIRED_ROLES <= set(artifacts):
        raise ValueError("initialization requires schema, login_plan, seed, and content_config roles")


def _runtime_spec_shape(spec):
    return (type(spec) is dict and set(spec) == {"path", "sha256"}
            and type(spec["path"]) is str and Path(spec["path"]).is_absolute()
            and type(spec["sha256"]) is str and len(spec["sha256"]) == 64
            and all(character in "0123456789abcdef" for character in spec["sha256"]))


def _read_approved_lock(spec):
    if not _runtime_spec_shape(spec):
        raise ValueError("approved runtime lock declaration invalid")
    path = Path(spec["path"])
    if ".." in path.parts or path.resolve(strict=True) != path:
        raise ValueError("approved runtime lock path invalid")
    for item in (path, *path.parents):
        metadata = item.lstat()
        if item.is_symlink() or getattr(metadata, "st_file_attributes", 0) & 0x400:
            raise ValueError("approved runtime lock reparse point")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
    if len(raw) > 65536 or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("approved runtime lock size or drift invalid")
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("approved runtime lock hash mismatch")

    def unique_pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ValueError("approved runtime lock duplicate key")
            result[key] = value
        return result

    try:
        lock = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                          parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()))
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as error:
        raise ValueError("approved runtime lock structure invalid") from error
    if (type(lock) is not dict
            or set(lock) != {"format_version", "implementation", "python", "installed_dependencies", "site_enabled"}
            or type(lock["format_version"]) is not int or lock["format_version"] != 1
            or type(lock["implementation"]) is not str or not lock["implementation"]
            or type(lock["python"]) is not str or not lock["python"]
            or lock["installed_dependencies"] != [] or type(lock["installed_dependencies"]) is not list
            or lock["site_enabled"] is not False):
        raise ValueError("approved runtime lock structure invalid")
    return raw


def _approved_runtime_snapshot(runtime, executable):
    required = {"executable", "base_prefix", "search_paths", "files", "lock"}
    if type(runtime) is not dict or set(runtime) != required:
        raise ValueError("approved runtime declaration invalid")
    if not _runtime_spec_shape(runtime["executable"]) or runtime["executable"] != executable:
        raise ValueError("approved interpreter declaration mismatch")
    base_prefix = runtime["base_prefix"]
    if type(base_prefix) is not str or not Path(base_prefix).is_absolute() or ".." in Path(base_prefix).parts:
        raise ValueError("approved runtime base prefix invalid")
    base = Path(base_prefix)
    if str(base) != base_prefix or base.resolve(strict=True) != base or not base.is_dir():
        raise ValueError("approved runtime base prefix invalid")

    search_paths = runtime["search_paths"]
    if (type(search_paths) is not list or not search_paths
            or any(type(path) is not str or not Path(path).is_absolute()
                   or ".." in Path(path).parts or str(Path(path)) != path
                   or not Path(path).is_relative_to(base)
                   for path in search_paths)
            or len(set(search_paths)) != len(search_paths)):
        raise ValueError("approved runtime search paths invalid")

    files = runtime["files"]
    if type(files) is not list or not files:
        raise ValueError("approved runtime file list invalid")
    file_paths = []
    for row in files:
        if not _runtime_spec_shape(row):
            raise ValueError("approved runtime file declaration invalid")
        path = Path(row["path"])
        if ".." in path.parts or str(path) != row["path"] or not path.is_relative_to(base):
            raise ValueError("approved runtime file path invalid")
        file_paths.append(row["path"])
    if file_paths != sorted(file_paths) or len(set(file_paths)) != len(file_paths):
        raise ValueError("approved runtime file list order invalid")

    lock_raw = _read_approved_lock(runtime["lock"])
    return base_prefix, list(search_paths), [dict(row) for row in files], lock_raw


def build(config: dict, interpreter: Path, expected_interpreter_sha256: str,
          output: Path, cwd: Path, *, approved_runtime=None):
    if set(config) != {"phase", "entry", "modules", "artifacts", "listeners", "handlers"}:
        raise ValueError("config requires exact phase, entry, modules, artifacts, listeners, handlers")
    phase = config["phase"]
    if phase not in LEGACY_PHASES | {INITIALIZATION_PHASE}:
        raise ValueError("phase is not implemented by this contract version")
    if phase == INITIALIZATION_PHASE:
        _validate_initialization_config(config)
    executable = file_spec(interpreter)
    if executable["sha256"] != expected_interpreter_sha256:
        raise ValueError("interpreter hash mismatch")
    if approved_runtime is not None:
        base_prefix, search_paths, runtime_files, lock_raw = _approved_runtime_snapshot(
            approved_runtime, executable)
    if output.exists() or not cwd.is_dir():
        raise ValueError("output must be new and cwd must exist")
    cwd = cwd.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=False)
    temp = output / "temp"
    temp.mkdir()
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    environment.update(TEMP=str(temp.resolve()), TMP=str(temp.resolve()))
    if approved_runtime is None:
        query = ('import sys,platform,json; print(json.dumps({"base":sys.base_prefix,"paths":sys.path,'
                 '"python":platform.python_version(),"implementation":platform.python_implementation()}))')
        # This read-only probe must not inherit a controller's private input pipe.
        # On Windows a concurrent stdin reader can otherwise block its child startup.
        probe = subprocess.run([executable["path"], "-I", "-S", "-B", "-c", query], stdin=subprocess.DEVNULL, env=environment,
                               cwd=cwd, capture_output=True, text=True, check=True, timeout=20)
        observed = json.loads(probe.stdout)
        base = Path(observed["base"]).resolve(strict=True)
        base_prefix = str(base)
        search_paths = observed["paths"]
        lock = {"format_version": 1, "implementation": observed["implementation"],
                "python": observed["python"], "installed_dependencies": [], "site_enabled": False}
        lock_text = json.dumps(lock, indent=2) + "\n"
        lock_raw = lock_text.replace("\n", os.linesep).encode("utf-8")
    else:
        base = Path(base_prefix)
    lock_path = output / "runtime-lock.json"
    lock_path.write_bytes(lock_raw)
    enabled = {row["capability"] for row in config["listeners"]}
    if phase != INITIALIZATION_PHASE and phase not in enabled:
        raise ValueError("selected phase has no declared listener")
    if approved_runtime is None:
        runtime_files = []
        def traversal_error(error):
            raise error
        for directory, dirs, files in os.walk(base, followlinks=False, onerror=traversal_error):
            for child in [*dirs, *files]:
                path = Path(directory) / child
                if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
                    raise ValueError("runtime reparse point")
            runtime_files.extend(file_spec(Path(directory) / child) for child in files)
    manifest = {
        "format_version": (3 if "battle_udp" in enabled else 2) if phase == INITIALIZATION_PHASE else 1, "phase": phase,
        "disabled_phases": (["hall"] if phase == INITIALIZATION_PHASE else
                            [p for p in ("sdk", "gateway", "authentication", "initialization", "hall") if p not in enabled]),
        "listeners": config["listeners"], "handlers": config["handlers"], "entry": config["entry"],
        "required_roles": list(config["artifacts"]),
        "artifacts": {name: file_spec(path) for name, path in config["artifacts"].items()},
        "modules": {name: file_spec(path) for name, path in config["modules"].items()},
        "runtime": {"executable": executable, "base_prefix": base_prefix,
                    "search_paths": search_paths, "files": sorted(runtime_files, key=lambda r: r["path"]),
                    "lock": file_spec(lock_path)},
        "environment": environment, "cwd": str(cwd),
        "bootstrap": file_spec(ROOT / "v5_server/bootstrap/phase_runtime.py")}
    if phase == INITIALIZATION_PHASE:
        manifest["enabled_phases"] = INITIALIZATION_ENABLED_PHASES
    manifest_path = output / "phase-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return file_spec(manifest_path), environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cwd", required=True, type=Path)
    args = parser.parse_args()
    if any(not p.is_absolute() for p in (args.config, args.python, args.output, args.cwd)):
        parser.error("all paths must be absolute")
    try:
        config = json.loads(args.config.read_bytes())
        manifest, _ = build(config, args.python, args.python_sha256, args.output, args.cwd)
        print(json.dumps(manifest))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError):
        print("Phase snapshot failed; no service was started.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
