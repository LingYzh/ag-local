from __future__ import annotations

import hashlib
import json
import copy
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from tools.lab import local_service_binding as binding


ARTIFACT_ROLES = (
    "sdk_probe_config",
    "base_tls_certificate_pem",
    "base_tls_private_key_pem",
    "open_tls_certificate_pem",
    "open_tls_private_key_pem",
    "sdk_base_response",
    "sdk_update_response",
    "sdk_resource_index",
    "local_sdk_cache_seed",
    "sdk_token_response",
    "local_mix_identity",
    "schema",
    "local_session_config",
    "voice_package_list",
    "voice_hash_ja",
    "voice_hash_zh",
    "content_config",
    "seed",
    "login_plan",
    "settings_store_config",
    "navigation_catalog",
    "progression_catalog",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_raw(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def json_raw(value: object, *, pretty: bool = True) -> bytes:
    if pretty:
        return (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


class LocalServiceBindingTests(unittest.TestCase):
    def test_core_closure_requires_exact_paired_commands_and_preserves_published_contracts(self):
        for index,name in enumerate(sorted(binding.CORE_SQLITE_MODULE_NAMES-set(self.module_paths))):
            path=self.root/'modules'/f'core_{index}.py'
            write_raw(path,f'# reviewed extra {index}\n'.encode('ascii'))
            self.module_paths[name]=path
        manifest,_raw=self.make_run('core-closure')
        manifest['handlers']['authentication']=list(binding.CORE_AUTHENTICATION_HANDLERS)
        def check(candidate):
            binding._manifest_shape(candidate)
            binding._manifest_shape(candidate,previous_binding=True)
        check(manifest)
        prior_orders = deepcopy(manifest)
        del prior_orders['modules']['v5_server.business.h09_local_orders']
        binding._manifest_shape(prior_orders, previous_binding=True)
        prior_draw = deepcopy(prior_orders)
        del prior_draw['modules']['v5_server.business.h09_draw_regression_tasks']
        binding._manifest_shape(prior_draw, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(prior_draw)
        for historical_modules in (binding.PRE_BUSINESS_INTEGRATION_SQLITE_MODULE_NAMES,
                                  binding.PRE_ORDINARY_CHAPTER_MODULES):
            historical = deepcopy(manifest)
            historical['modules'] = {name: row for name, row in historical['modules'].items()
                                     if name in historical_modules}
            historical['handlers']['authentication'] = list(
                binding.PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS
            )
            binding._manifest_shape(historical, previous_binding=True)
            for bad_handlers in (binding.CORE_AUTHENTICATION_HANDLERS,
                                 binding.PRE_BUSINESS_INTEGRATION_AUTHENTICATION_HANDLERS[:-1]):
                crossed = deepcopy(historical)
                crossed['handlers']['authentication'] = list(bad_handlers)
                with self.subTest(modules=len(historical_modules), handlers=len(bad_handlers)), self.assertRaises(binding.BindingError):
                    binding._manifest_shape(crossed, previous_binding=True)
        previous_core = deepcopy(manifest)
        previous_core['handlers']['authentication'] = list(binding.PRE_CORE_SEASON_TIP_AUTHENTICATION_HANDLERS)
        binding._manifest_shape(previous_core, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous_core)
        invalid_previous_core = deepcopy(previous_core)
        invalid_previous_core['handlers']['authentication'][-1] = 89036
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid_previous_core, previous_binding=True)
        for names in (binding.CURRENT_MODULE_NAMES,binding.PRE_ACTUAL_LOGIN_SQLITE_MODULE_NAMES,binding.CURRENT_SQLITE_MODULE_NAMES):
            old=deepcopy(manifest)
            old['modules']={name:spec for name,spec in old['modules'].items() if name in names}
            old['handlers']['authentication']=list(binding.CURRENT_AUTHENTICATION_HANDLERS)
            check(old)
        for names, handlers in (
                (binding.PRE_IDOL_WEEKLY_MODULES, binding.PRE_IDOL_WEEKLY_HANDLERS),
                (binding.PRE_PT_SQLITE_MODULE_NAMES, binding.PRE_PT_AUTHENTICATION_HANDLERS),
                (binding.PRE_PT_SQLITE_MODULE_NAMES, binding.PRE_RETURN_POPUP_AUTHENTICATION_HANDLERS),
                (binding.PRE_RETURN_SQLITE_MODULE_NAMES, binding.PRE_RETURN_AUTHENTICATION_HANDLERS),
                (binding.PRE_RETURN_SQLITE_MODULE_NAMES, binding.PRE_CANTEEN_SLOT_AUTHENTICATION_HANDLERS),
                (binding.PRE_SPHERO_SQLITE_MODULE_NAMES, binding.PRE_SPHERO_AUTHENTICATION_HANDLERS),
                (binding.PRE_EXPIRY_NOTICE_SQLITE_MODULE_NAMES, binding.PRE_EXPIRY_NOTICE_AUTHENTICATION_HANDLERS),
                (binding.PRE_ROGUE_CARD_SQLITE_MODULE_NAMES, binding.PRE_ROGUE_CARD_AUTHENTICATION_HANDLERS),
                (binding.PRE_ROGUE_CARD_SQLITE_MODULE_NAMES, binding.PRE_SPECIAL_VIEW_AUTHENTICATION_HANDLERS),
                (binding.PRE_ROGUE_CARD_SQLITE_MODULE_NAMES, binding.PRE_COMMON_PLAN_AUTHENTICATION_HANDLERS),
                (binding.PRE_QUANZHOU_SQLITE_MODULE_NAMES, binding.PRE_QUANZHOU_AUTHENTICATION_HANDLERS),
                (binding.PRE_QUANZHOU_SQLITE_MODULE_NAMES, binding.PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS),
                (binding.CORE_SQLITE_MODULE_NAMES, binding.PRE_RANDOM_DISPLAY_AUTHENTICATION_HANDLERS),
                (binding.CORE_SQLITE_MODULE_NAMES, binding.PRE_LOBBY_AUTHENTICATION_HANDLERS),
                (binding.CORE_SQLITE_MODULE_NAMES, binding.PRE_STICKER_SUIT_AUTHENTICATION_HANDLERS),
                (binding.CORE_SQLITE_MODULE_NAMES, binding.PRE_DANCE_SAVE_AUTHENTICATION_HANDLERS),
                (binding.PRE_BOARD_SQLITE_MODULE_NAMES, binding.PRE_BOARD_AUTHENTICATION_HANDLERS),
                (binding.PRE_AUTOCHESS_SQLITE_MODULE_NAMES, binding.PRE_AUTOCHESS_AUTHENTICATION_HANDLERS),
                (binding.PRE_KADAS_SQLITE_MODULE_NAMES, binding.PRE_KADAS_AUTHENTICATION_HANDLERS),
                (binding.PRE_SUMMER_SQLITE_MODULE_NAMES, binding.PRE_SUMMER_AUTHENTICATION_HANDLERS),
                (binding.PRE_VEHICLE_SQLITE_MODULE_NAMES, binding.PRE_VEHICLE_AUTHENTICATION_HANDLERS),
                (binding.PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES, binding.PRE_VEHICLE_AUTHENTICATION_HANDLERS),
                (binding.PRE_BIRTHDAY_SQLITE_MODULE_NAMES, binding.PRE_BIRTHDAY_AUTHENTICATION_HANDLERS),
                (binding.PRE_ORDER_SQLITE_MODULE_NAMES, binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS),
                (binding.PRE_DRAW_TASK_SQLITE_MODULE_NAMES, binding.PRE_BIG_MONTH_CARD_AUTHENTICATION_HANDLERS)):
            old = deepcopy(manifest)
            old['modules'] = {name: spec for name, spec in old['modules'].items() if name in names}
            old['handlers']['authentication'] = list(handlers)
            binding._manifest_shape(old, previous_binding=True)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(old)
        mutations=[]
        missing=deepcopy(manifest);missing['modules'].pop('v5_server.business.h09_resident_music');mutations.append(missing)
        swapped=deepcopy(manifest);swapped['handlers']['authentication'][-1]=61051;mutations.append(swapped)
        old_commands=deepcopy(manifest);old_commands['handlers']['authentication']=list(binding.CURRENT_AUTHENTICATION_HANDLERS);mutations.append(old_commands)
        old_modules=deepcopy(manifest);old_modules['modules']={name:spec for name,spec in old_modules['modules'].items() if name in binding.CURRENT_SQLITE_MODULE_NAMES};mutations.append(old_modules)
        extra=deepcopy(manifest);extra['modules']['v5_server.business.unreviewed']=next(iter(extra['modules'].values()));mutations.append(extra)
        for candidate in mutations:
            with self.subTest(modules=len(candidate['modules']),commands=len(candidate['handlers']['authentication'])):
                with self.assertRaises(binding.BindingError):check(candidate)

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="local-service-binding-")
        self.root = Path(self._temp.name)
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.store_path = self.root / "saves" / "settings.json"
        write_raw(self.store_path, json_raw({"format_version": 7, "revision": 9021, "values": {}}))
        self.sdk_data_config_raw = b'{"format_version":1,"client":"fixture"}\n'

        self.asset_root = self.root / "assets"
        self.asset_root.mkdir()
        self.seed_id = "123e4567-e89b-42d3-a456-426614174000"
        self.guard_bytes = {
            "local-sdk-cache-seed.json": json_raw({"seed_id": self.seed_id, "format_version": 1}),
            "local-initialization-session.json": json_raw({"mode": "tls-local-initialization"}),
            "local-hall-seed-v5.json": json_raw({"format_version": 5, "seed": "fixture"}),
            "h07-content-config-v5.json": json_raw({"format_version": 5, "content": "fixture"}),
            "sdk-initialization-login-config.json": self.sdk_data_config_raw,
        }
        self.guard_bytes["SDK-cache-ownership.json"] = json_raw(
            {
                "sdk_acceptance_confirmed": False,
                "seed_sha256": sha(self.guard_bytes["local-sdk-cache-seed.json"]),
                "seed_id": self.seed_id,
            }
        )
        self.guard_hashes = {}
        for name, raw in self.guard_bytes.items():
            write_raw(self.data_root / name, raw)
            self.guard_hashes[name] = sha(raw)

        self.role_bytes = {
            role: (f"artifact:{role}\n".encode("ascii"))
            for role in ARTIFACT_ROLES
            if role not in ("sdk_probe_config", "settings_store_config")
        }
        self.role_bytes["local_sdk_cache_seed"] = self.guard_bytes["local-sdk-cache-seed.json"]
        self.role_bytes["local_session_config"] = self.guard_bytes["local-initialization-session.json"]
        self.role_bytes["seed"] = self.guard_bytes["local-hall-seed-v5.json"]
        self.role_bytes["content_config"] = self.guard_bytes["h07-content-config-v5.json"]
        self.artifact_paths = {}
        for role, raw in self.role_bytes.items():
            path = self.asset_root / f"{role}.bin"
            write_raw(path, raw)
            self.artifact_paths[role] = path

        self.runtime_root = self.root / "runtime"
        self.runtime_root.mkdir()
        self.python_path = self.runtime_root / "python.exe"
        self.runtime_file = self.runtime_root / "runtime.bin"
        self.bootstrap_path = self.root / "phase_runtime.py"
        write_raw(self.python_path, b"python runtime fixture\n")
        write_raw(self.runtime_file, b"runtime file fixture\n")
        write_raw(self.bootstrap_path, b"bootstrap fixture\n")
        self.windows_root = self.root / "windows"
        self.windows_root.mkdir()
        self.module_paths = {}
        for index, name in enumerate(sorted(binding.CURRENT_MODULE_NAMES)):
            path = self.root / "modules" / f"module_{index:02d}.py"
            write_raw(path, f"# module {index}\n".encode("ascii"))
            self.module_paths[name] = path

        self.default_config_path, self.default_config_raw = self.make_settings_config(
            "settings-config-v1.json", "1" * 64
        )
        self.current_manifest, self.current_manifest_raw = self.make_run("baseline")
        self.previous_manifest = self.as_legacy_previous(self.current_manifest)
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        self.template_raw = self.make_template(self.current_manifest, self.current_manifest_raw)
        self._seed_data_files()

    def tearDown(self) -> None:
        self._temp.cleanup()

    def make_settings_config(self, name: str, daily_hash: str) -> tuple[Path, bytes]:
        config_path = self.asset_root / name
        artifacts = {
            role: sha(raw)
            for role, raw in self.role_bytes.items()
        }
        config = {
            "format_version": 7,
            "path": str(self.store_path),
            "binding": {
                "session_config_sha256": artifacts["local_session_config"],
                "seed_sha256": artifacts["seed"],
                "content_config_sha256": artifacts["content_config"],
            },
            "archive_text_policy": {
                "format_version": 1,
                "capture_sha256": "2" * 64,
                "decoded_sha256": "3" * 64,
                "seed_sha256": artifacts["seed"],
                "archives": {"1": [1, 2]},
            },
            "navigation_catalog_sha256": artifacts["navigation_catalog"],
            "progression_catalog_sha256": artifacts["progression_catalog"],
            "daily_sign_asset_sha256": daily_hash,
            "seven_day_activity_asset_sha256": "4" * 64,
            "reward_capture_sha256": "5" * 64,
            "role_gift_rules_sha256": "6" * 64,
        }
        raw = json_raw(config)
        write_raw(config_path, raw)
        return config_path, raw

    @staticmethod
    def as_legacy_previous(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["format_version"] = binding.LEGACY_MANIFEST_FORMAT_VERSION
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_BATTLE_MODULE_NAMES
        }
        previous["listeners"] = [
            row for row in previous["listeners"]
            if row["capability"] != "battle_udp"
        ]
        previous["handlers"].pop("battle_udp", None)
        previous["handlers"]["authentication"] = list(
            binding.PRE_BATTLE_AUTHENTICATION_HANDLERS
        )
        return previous

    @staticmethod
    def as_previous_story(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_STORY_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_STORY_AUTHENTICATION_HANDLERS
        )
        return previous

    @staticmethod
    def as_previous_story_chat(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_STORY_CHAT_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS
        )
        return previous

    @staticmethod
    def as_previous_hall_interaction(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_HALL_INTERACTION_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS
        )
        return previous

    @staticmethod
    def as_previous_prologue(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_PROLOGUE_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_PROLOGUE_AUTHENTICATION_HANDLERS
        )
        return previous

    @staticmethod
    def as_previous_expired_materials(manifest: dict) -> dict:
        previous = copy.deepcopy(manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_EXPIRED_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_EXPIRED_AUTHENTICATION_HANDLERS
        )
        return previous

    def make_run(self, name: str, config_path: Path | None = None, config_raw: bytes | None = None) -> tuple[dict, bytes]:
        config_path = config_path or self.default_config_path
        config_raw = config_raw or self.default_config_raw
        cwd = self.root / "runs" / name
        temp_dir = cwd / "binding" / "temp"
        temp_dir.mkdir(parents=True)
        sdk_config_path = cwd / "sdk-probe-config.json"
        lock_path = cwd / "binding" / "runtime-lock.json"
        sdk_raw = b'{"format_version":1,"mode":"local"}\n'
        lock_raw = b'{"format_version":1,"site_enabled":false}\n'
        write_raw(sdk_config_path, sdk_raw)
        write_raw(lock_path, lock_raw)

        artifact_rows = {}
        for role in ARTIFACT_ROLES:
            if role == "sdk_probe_config":
                artifact_path, raw = sdk_config_path, sdk_raw
            elif role == "settings_store_config":
                artifact_path, raw = config_path, config_raw
            else:
                artifact_path = self.artifact_paths[role]
                raw = self.role_bytes[role]
            artifact_rows[role] = {"path": str(artifact_path), "sha256": sha(raw)}

        modules = {
            name: {"path": str(path), "sha256": sha(path.read_bytes())}
            for name, path in self.module_paths.items()
        }
        handlers = {
            "sdk": list(range(10000, 10021)),
            "gateway": [10038, 10050],
            "authentication": list(binding.CURRENT_AUTHENTICATION_HANDLERS),
            "battle_udp": list(binding.CURRENT_BATTLE_UDP_HANDLERS),
        }
        manifest = {
            "format_version": binding.CURRENT_MANIFEST_FORMAT_VERSION,
            "phase": "initialization",
            "disabled_phases": ["hall"],
            "listeners": [
                {"capability": "sdk", "address": "127.0.0.1", "port": 18183},
                {"capability": "gateway", "address": "127.0.0.1", "port": 18184},
                {"capability": "authentication", "address": "127.0.0.1", "port": 18185},
                {"capability": "battle_udp", "address": "127.0.0.1", "port": 18190},
            ],
            "handlers": handlers,
            "entry": "v5_server.business.h07_local_initialization",
            "required_roles": list(ARTIFACT_ROLES),
            "artifacts": artifact_rows,
            "modules": modules,
            "runtime": {
                "executable": {"path": str(self.python_path), "sha256": sha(self.python_path.read_bytes())},
                "base_prefix": str(self.runtime_root),
                "search_paths": [str(self.runtime_root)],
                "files": [{"path": str(self.runtime_file), "sha256": sha(self.runtime_file.read_bytes())}],
                "lock": {"path": str(lock_path), "sha256": sha(lock_raw)},
            },
            "environment": {
                "SYSTEMROOT": str(self.windows_root),
                "WINDIR": str(self.windows_root),
                "TEMP": str(temp_dir),
                "TMP": str(temp_dir),
            },
            "cwd": str(cwd),
            "bootstrap": {"path": str(self.bootstrap_path), "sha256": sha(self.bootstrap_path.read_bytes())},
            "enabled_phases": ["sdk", "gateway", "authentication", "initialization"],
        }
        raw = json_raw(manifest)
        write_raw(cwd / "binding" / "phase-manifest.json", raw)
        return manifest, raw

    def make_template(self, manifest: dict, manifest_raw: bytes) -> bytes:
        plan = {field: "fixture" for field in binding.PLAN_FIELDS}
        for field in binding.PLAN_FIELDS:
            if field.endswith("sha256"):
                plan[field] = "a" * 64
        plan.update(
            {
                "format_version": 7,
                "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
                "address": "127.0.0.1",
                "port": 18183,
                "gateway_port": 18184,
                "game_port": 18185,
                "instance_id": "123e4567-e89b-42d3-a456-426614174001",
                "manifest_sha256": sha(manifest_raw),
                "local_seed_id": self.seed_id,
                "probe_mode": "tls-local-initialization",
            }
        )
        for role, field in binding.ROLE_HEALTH.items():
            plan[field] = manifest["artifacts"][role]["sha256"]
        plan["settings_store_config_sha256"] = manifest["artifacts"]["settings_store_config"]["sha256"]
        return json_raw(plan)

    def _seed_data_files(self) -> None:
        plan = json.loads(self.template_raw)
        plan["instance_id"] = "123e4567-e89b-42d3-a456-426614174002"
        plan["manifest_sha256"] = sha(self.previous_manifest_raw)
        plan["settings_store_config_sha256"] = sha(self.default_config_raw)
        self.template_raw = json_raw(plan)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding" / "phase-manifest.json", self.previous_manifest_raw)
        write_raw(self.data_root / binding.PLAN_NAME, self.template_raw)
        write_raw(self.data_root / binding.MANIFEST_NAME, self.previous_manifest_raw)
        write_raw(self.data_root / binding.SDK_CONFIG_NAME, self.sdk_data_config_raw)
        write_raw(self.data_root / binding.SETTINGS_CONFIG_NAME, self.default_config_raw)

    def data_snapshot(self) -> dict[str, bytes]:
        return {name: (self.data_root / name).read_bytes() for name in binding.DATA_BINDING_NAMES}

    def call_install(
        self,
        manifest: dict,
        manifest_raw: bytes,
        instance: str = "123e4567-e89b-42d3-a456-426614174010",
        template_raw: bytes | None = None,
        guard_hashes: dict[str, str] | None = None,
    ) -> dict:
        return binding.install_client_binding(
            self.data_root,
            manifest,
            manifest_raw,
            instance,
            template_raw or self.template_raw,
            guard_hashes or self.guard_hashes,
            self.store_path,
        )

    def test_prepared_manifest_allows_only_isolated_run_paths(self) -> None:
        actual, _ = self.make_run("prepared")
        binding.validate_prepared_manifest(actual, self.current_manifest)

        drift = json.loads(json.dumps(actual))
        drift["artifacts"]["content_config"]["sha256"] = "f" * 64
        with self.assertRaises(binding.BindingError) as caught:
            binding.validate_prepared_manifest(drift, self.current_manifest)
        self.assertEqual(caught.exception.code, "manifest-drift")

    def test_sqlite_manifest_requires_the_complete_reviewed_module_set(self):
        manifest, _ = self.make_run("sqlite-manifest")
        for name in binding.CURRENT_SQLITE_MODULE_NAMES - binding.CURRENT_MODULE_NAMES:
            manifest["modules"][name] = {"path": str(self.asset_root / "module.py"), "sha256": "1" * 64}
        binding._manifest_shape(manifest)
        binding._manifest_shape(manifest, previous_binding=True)
        del manifest["modules"]["v5_server.business.h09_history"]
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(manifest)

    def test_sqlite_binding_checks_identity_and_never_reads_or_copies_database(self):
        save_id = "123e4567-e89b-42d3-a456-426614174010"
        self.store_path = self.root / "fixture.sqlite3"
        self.store_path.write_bytes(b"not read as bytes by binding")
        for index, name in enumerate(sorted(binding.CURRENT_SQLITE_MODULE_NAMES - binding.CURRENT_MODULE_NAMES)):
            path = self.root / "modules" / f"sqlite_{index}.py"
            write_raw(path, b"# sqlite module\n")
            self.module_paths[name] = path
        config = json.loads(self.default_config_raw)
        config.update(format_version=8, path=str(self.store_path), storage_kind="sqlite-events-v1", save_id=save_id)
        self.default_config_raw = json_raw(config)
        write_raw(self.default_config_path, self.default_config_raw)
        self.current_manifest, self.current_manifest_raw = self.make_run("sqlite-old", self.default_config_path, self.default_config_raw)
        self.previous_manifest, self.previous_manifest_raw = self.current_manifest, self.current_manifest_raw
        self.template_raw = self.make_template(self.current_manifest, self.current_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("sqlite-new", self.default_config_path, self.default_config_raw)
        original_read = binding._stable_read
        def guarded(path, *args, **kwargs):
            self.assertNotEqual(Path(path), self.store_path)
            return original_read(path, *args, **kwargs)
        def header(path, source_binding, identity):
            self.assertEqual((path, identity, source_binding), (self.store_path, save_id, config["binding"]))
            return {"revision": 7, "commit_id": "fixture-commit"}
        with patch.object(binding, "_stable_read", side_effect=guarded):
            receipt = binding.install_sqlite_client_binding(
                self.data_root, current, raw, "123e4567-e89b-42d3-a456-426614174011",
                self.template_raw, self.guard_hashes, self.store_path, save_id=save_id, read_header=header)
        self.assertEqual(receipt["save_commit_id"], "fixture-commit")
        self.assertNotIn("save_sha256", receipt)
        self.assertFalse((Path(receipt["backup_directory"]) / ("save-" + self.store_path.name)).exists())

        before = self.data_snapshot()
        later, later_raw = self.make_run("sqlite-drift", self.default_config_path, self.default_config_raw)
        responses = iter(({"revision": 7, "commit_id": "old"}, {"revision": 8, "commit_id": "new"}))
        with self.assertRaises(binding.BindingError) as caught:
            binding.install_sqlite_client_binding(
                self.data_root, later, later_raw, "123e4567-e89b-42d3-a456-426614174012",
                self.template_raw, self.guard_hashes, self.store_path, save_id=save_id,
                read_header=lambda *_: next(responses))
        self.assertEqual(caught.exception.code, "save-changed-during-install")
        self.assertEqual(before, self.data_snapshot())

    def test_new_reviewed_navigation_catalog_rebinds_without_changing_save(self):
        save_before = self.store_path.read_bytes()
        new_nav = self.asset_root / 'navigation-v2.bin'
        self.role_bytes['navigation_catalog'] = b'new explicitly reviewed test mail catalog'
        write_raw(new_nav, self.role_bytes['navigation_catalog'])
        self.artifact_paths['navigation_catalog'] = new_nav
        config_path, config_raw = self.make_settings_config('settings-navigation-v2.json', '1' * 64)
        manifest, raw = self.make_run('navigation-v2', config_path, config_raw)
        template = self.make_template(manifest, raw)
        self.call_install(manifest, raw, template_raw=template)
        installed = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())
        self.assertEqual(installed['navigation_catalog_sha256'], sha(self.role_bytes['navigation_catalog']))
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_old_navigation_digest_must_still_match_its_own_manifest(self):
        manifest, raw = self.make_run('forged-previous-navigation')
        previous = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())
        previous['navigation_catalog_sha256'] = 'f' * 64
        write_raw(self.data_root / binding.PLAN_NAME, json_raw(previous))
        before = self.data_snapshot()
        with self.assertRaises(binding.BindingError) as caught:
            self.call_install(manifest, raw)
        self.assertEqual(caught.exception.code, 'current-plan-artifact-mismatch')
        self.assertEqual(before, self.data_snapshot())

    def test_second_manual_start_with_same_config_changes_only_instance_and_manifest(self) -> None:
        save_before = self.store_path.read_bytes()
        first, first_raw = self.make_run("manual-first")
        self.call_install(first, first_raw, "123e4567-e89b-42d3-a456-426614174010")
        first_plan = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())

        second, second_raw = self.make_run("manual-second")
        binding.validate_prepared_manifest(second, first)
        result = self.call_install(second, second_raw, "123e4567-e89b-42d3-a456-426614174011")
        second_plan = json.loads((self.data_root / binding.PLAN_NAME).read_bytes())
        changed = {field for field in first_plan if first_plan[field] != second_plan[field]}
        self.assertEqual(changed, {"instance_id", "manifest_sha256"})
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertTrue(result["save_unchanged"])
        self.assertNotIn("save", result)
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_hash_bound_previous_32_module_39_handler_binding_can_upgrade(self) -> None:
        save_before = self.store_path.read_bytes()
        self.previous_manifest["handlers"]["authentication"] = self.previous_manifest["handlers"]["authentication"][:39]
        while len(self.previous_manifest["modules"]) > 32:
            self.previous_manifest["modules"].pop(next(iter(self.previous_manifest["modules"])))
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("daily-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_hash_bound_previous_33_module_45_handler_binding_can_upgrade(self) -> None:
        self.previous_manifest["handlers"]["authentication"] = self.previous_manifest["handlers"]["authentication"][:45]
        while len(self.previous_manifest["modules"]) > 33:
            self.previous_manifest["modules"].pop(next(iter(self.previous_manifest["modules"])))
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("shop-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(result["module_count"], 151)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_new_manifest_requires_exact_module_and_handler_sets(self) -> None:
        self.assertEqual(len(binding.CURRENT_MODULE_NAMES), 151)
        self.assertEqual(len(binding.PRE_CANTEEN_DISPATCH_MODULE_NAMES), 146)
        self.assertEqual(len(binding.PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS), 197)
        self.assertEqual(len(binding.PRE_NORMAL_GUIDES_MODULE_NAMES), 147)
        self.assertEqual(len(binding.PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS), 198)
        self.assertEqual(len(binding.PRE_CANTEEN_BUSINESS_MODULE_NAMES), 149)
        self.assertEqual(len(binding.PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS), 199)
        self.assertEqual(binding.CURRENT_NORMAL_GUIDES_MODULE_NAMES, {
            "v5_server.business.h08_normal_guides",
            "v5_server.business.h08_normal_guides_rules",
        })
        self.assertEqual(binding.CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS, (12012,))
        self.assertEqual(len(binding.PRE_SAMPLE_INTEGRATION_MODULE_NAMES), 135)
        self.assertEqual(len(binding.PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS), 186)
        self.assertEqual(binding.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS,
                         (58002, 58058, 63000))
        self.assertEqual(len(binding.PRE_BUSINESS_EXPANSION_MODULE_NAMES), 86)
        self.assertEqual(
            binding.CURRENT_MODULE_NAMES,
            binding.PRE_BUSINESS_EXPANSION_MODULE_NAMES
            | binding.CURRENT_BUSINESS_EXPANSION_MODULE_NAMES
            | binding.CURRENT_SAMPLE_COMPLETION_MODULE_NAMES
            | binding.CURRENT_REMAINING_CATALOG_MODULE_NAMES
            | {"v5_server.business.h07_hero_star_rules", "v5_server.business.h08_hero_trial",
               "v5_server.business.h07_hero_fragment_exchange",
               "v5_server.business.h07_trust_exchange",
               "v5_server.business.h07_weapon_modules",
               "v5_server.business.h07_servant_exchange"}
            | binding.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES
            | binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES
            | binding.CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES
            | binding.CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES
            | binding.CURRENT_SDK_IMAGES_MODULE_NAMES
            | binding.CURRENT_SDK_PRODUCERS_MODULE_NAMES
             | {"v5_server.business.h08_canteen_dispatch_rules"}
             | binding.CURRENT_NORMAL_GUIDES_MODULE_NAMES
             | binding.CURRENT_CANTEEN_BUSINESS_MODULE_NAMES,
        )
        self.assertEqual(len(binding.PRE_REMAINING_CATALOG_MODULE_NAMES), 97)
        self.assertEqual(
            binding.PRE_REMAINING_CATALOG_MODULE_NAMES,
            binding.PRE_BUSINESS_EXPANSION_MODULE_NAMES
            | binding.CURRENT_BUSINESS_EXPANSION_MODULE_NAMES
            | binding.CURRENT_SAMPLE_COMPLETION_MODULE_NAMES,
        )
        self.assertEqual(binding.CURRENT_REMAINING_CATALOG_MODULE_NAMES,
                         {"v5_server.business.h08_polyhedron_redpoint"})
        self.assertEqual(
            binding.CURRENT_BUSINESS_EXPANSION_MODULE_NAMES,
            {
                "v5_server.business.h08_draw_queries",
                "v5_server.business.h08_achievement_rules",
                "v5_server.business.h08_achievement",
                "v5_server.business.h08_weekly_mode_rules",
                "v5_server.business.h08_weekly_modes",
                "v5_server.business.h08_daily_shop_rules",
                "v5_server.business.h08_daily_shop",
            },
        )
        self.assertEqual(len(binding.PRE_ITEM_USE_MODULE_NAMES), 85)
        self.assertEqual(binding.CURRENT_ITEM_USE_MODULE_NAMES,
                         {"v5_server.business.h08_item_use"})
        self.assertEqual(
            binding.PRE_BUSINESS_EXPANSION_MODULE_NAMES,
            binding.PRE_ITEM_USE_MODULE_NAMES | binding.CURRENT_ITEM_USE_MODULE_NAMES,
        )
        self.assertIn("v5_server.business.h08_mail_catalog", binding.PRE_ITEM_USE_MODULE_NAMES)
        self.assertEqual(len(binding.PRE_MAIL_CATALOG_MODULE_NAMES), 84)
        self.assertEqual(binding.CURRENT_MAIL_CATALOG_MODULE_NAMES,
                         {"v5_server.business.h08_mail_catalog"})
        self.assertEqual(binding.PRE_HALL_INTERACTION_MODULE_NAMES,
                         binding.PRE_MAIL_CATALOG_MODULE_NAMES - binding.CURRENT_HALL_INTERACTION_MODULE_NAMES)
        for name, members in vars(binding).items():
            if name.startswith("PRE_") and name.endswith("SQLITE_MODULE_NAMES"):
                self.assertIn("v5_server.business.h08_item_use", members, name)
                continue
            if (name.startswith("PRE_") and name.endswith("MODULE_NAMES")
                    and name not in ("PRE_BUSINESS_EXPANSION_MODULE_NAMES",
                                     "PRE_SAMPLE_COMPLETION_MODULE_NAMES",
                                     "PRE_REMAINING_CATALOG_MODULE_NAMES",
                                     "PRE_EVIDENCE_MODULE_NAMES",
                                     "PRE_TRUST_EXCHANGE_MODULE_NAMES",
                                     "PRE_CONTRACT_COMPLETION_MODULE_NAMES",
                                     "PRE_OFFLINE_COMPLETION_MODULE_NAMES",
                                     "PRE_CONTRACT_EXHAUSTION_MODULE_NAMES",
                                     "PRE_SAMPLE_INTEGRATION_MODULE_NAMES",
                                     "PRE_COLLECTED_INTEGRATION_MODULE_NAMES",
                                     "PRE_SDK_IMAGES_MODULE_NAMES",
                                     "PRE_SDK_PRODUCERS_MODULE_NAMES",
                                     "PRE_BIRTHDAY_SQLITE_MODULE_NAMES",
                                     "PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES", "PRE_VEHICLE_SQLITE_MODULE_NAMES", "PRE_SUMMER_SQLITE_MODULE_NAMES",
                                      "PRE_CANTEEN_DISPATCH_MODULE_NAMES",
                                      "PRE_NORMAL_GUIDES_MODULE_NAMES",
                                      "PRE_CANTEEN_BUSINESS_MODULE_NAMES")):
                self.assertNotIn("v5_server.business.h08_item_use", members, name)
        for name, members in vars(binding).items():
            if name.startswith("PRE_") and name.endswith("SQLITE_MODULE_NAMES"):
                self.assertIn("v5_server.business.h07_trust_exchange", members, name)
                continue
            if (name.startswith("PRE_") and name.endswith("MODULE_NAMES")
                    and name not in ("PRE_CONTRACT_COMPLETION_MODULE_NAMES",
                                     "PRE_OFFLINE_COMPLETION_MODULE_NAMES",
                                     "PRE_CONTRACT_EXHAUSTION_MODULE_NAMES",
                                     "PRE_SAMPLE_INTEGRATION_MODULE_NAMES",
                                     "PRE_COLLECTED_INTEGRATION_MODULE_NAMES",
                                     "PRE_SDK_IMAGES_MODULE_NAMES",
                                     "PRE_SDK_PRODUCERS_MODULE_NAMES",
                                     "PRE_BIRTHDAY_SQLITE_MODULE_NAMES",
                                     "PRE_BIRTHDAY_MAIL_SQLITE_MODULE_NAMES", "PRE_VEHICLE_SQLITE_MODULE_NAMES", "PRE_SUMMER_SQLITE_MODULE_NAMES",
                                      "PRE_CANTEEN_DISPATCH_MODULE_NAMES",
                                      "PRE_NORMAL_GUIDES_MODULE_NAMES",
                                      "PRE_CANTEEN_BUSINESS_MODULE_NAMES")):
                self.assertNotIn("v5_server.business.h07_trust_exchange", members, name)
        self.assertIn("v5_server.business.h07_hero_fragment_exchange",
                      binding.PRE_TRUST_EXCHANGE_MODULE_NAMES)
        self.assertEqual(len(binding.PRE_TRUST_EXCHANGE_MODULE_NAMES), 101)
        self.assertEqual(
            binding.CURRENT_CONTRACT_COMPLETION_MODULE_NAMES,
            {"v5_server.business.h07_weapon_modules", "v5_server.business.h07_servant_exchange"},
        )
        self.assertEqual(binding.PRE_CONTRACT_COMPLETION_MODULE_NAMES,
                         binding.PRE_TRUST_EXCHANGE_MODULE_NAMES
                         | binding.CURRENT_TRUST_EXCHANGE_MODULE_NAMES)
        self.assertEqual(len(binding.PRE_CONTRACT_COMPLETION_MODULE_NAMES), 102)
        self.assertEqual(binding.PRE_OFFLINE_COMPLETION_MODULE_NAMES,
                         binding.PRE_CONTRACT_COMPLETION_MODULE_NAMES
                         | binding.CURRENT_CONTRACT_COMPLETION_MODULE_NAMES)
        self.assertEqual(binding.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES,
                         binding.PRE_OFFLINE_COMPLETION_MODULE_NAMES
                         | binding.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES)
        self.assertEqual(len(binding.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES), 118)
        self.assertEqual(
            binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES,
            {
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
            },
        )
        self.assertEqual(len(binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES), 17)
        self.assertEqual(len(binding.PRE_HALL_INTERACTION_MODULE_NAMES), 83)
        self.assertEqual(len(binding.CURRENT_HALL_INTERACTION_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_GM_MODULE_NAMES), 81)
        self.assertEqual(len(binding.CURRENT_GM_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_STORY_CHAT_MODULE_NAMES), 82)
        self.assertEqual(len(binding.CURRENT_STORY_CHAT_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS), 130)
        self.assertEqual(binding.PRE_HALL_INTERACTION_AUTHENTICATION_HANDLERS,
                         binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(binding.PRE_PROFILE_MODULE_NAMES), 80)
        self.assertEqual(len(binding.CURRENT_PROFILE_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_RANDOM_COMPAT_MODULE_NAMES), 77)
        self.assertEqual(len(binding.PRE_CAPTURED_MODULE_NAMES), 72)
        self.assertEqual(len(binding.CURRENT_CAPTURED_MODULE_NAMES), 4)
        self.assertEqual(len(binding.CURRENT_SELECTION_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_EXPIRED_MODULE_NAMES), 69)
        self.assertEqual(len(binding.CURRENT_EXPIRED_MATERIALS_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_PROLOGUE_MODULE_NAMES), 68)
        self.assertEqual(len(binding.CURRENT_PROLOGUE_MODULE_NAMES), 1)
        self.assertEqual(len(binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS), 140)
        self.assertEqual(len(binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS), 142)
        self.assertEqual(len(binding.CURRENT_AUTHENTICATION_HANDLERS), 205)
        self.assertEqual(len(binding.PRE_EVIDENCE_MODULE_NAMES), 98)
        self.assertEqual(
            binding.CURRENT_MODULE_NAMES - binding.PRE_EVIDENCE_MODULE_NAMES,
            {
                "v5_server.business.h07_hero_star_rules",
                "v5_server.business.h08_hero_trial",
                "v5_server.business.h07_hero_fragment_exchange",
                "v5_server.business.h07_trust_exchange",
                "v5_server.business.h07_weapon_modules",
                "v5_server.business.h07_servant_exchange",
            } | binding.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES
            | binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES
            | binding.CURRENT_SAMPLE_INTEGRATION_MODULE_NAMES
            | binding.CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES
            | binding.CURRENT_SDK_IMAGES_MODULE_NAMES
            | binding.CURRENT_SDK_PRODUCERS_MODULE_NAMES
            | binding.CURRENT_NORMAL_GUIDES_MODULE_NAMES
            | binding.CURRENT_CANTEEN_BUSINESS_MODULE_NAMES
            | {"v5_server.business.h08_canteen_dispatch_rules"},
        )
        self.assertEqual(binding.EVIDENCE_AUTHENTICATION_HANDLERS, (14012, 30006, 50014, 13018, 14032))
        self.assertEqual(len(binding.PRE_EVIDENCE_AUTHENTICATION_HANDLERS), 147)
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[:147],
                         binding.PRE_EVIDENCE_AUTHENTICATION_HANDLERS)
        self.assertEqual(
            binding.CURRENT_AUTHENTICATION_HANDLERS,
            (*binding.PRE_EVIDENCE_AUTHENTICATION_HANDLERS,
             *binding.EVIDENCE_AUTHENTICATION_HANDLERS,
             *binding.TRUST_EXCHANGE_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS, 58054, 12024, 58010, 58180, 58216,
             *binding.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS, 58102,
             *binding.CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS, 58100, 58012, 58138),
        )
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[151], 14032)
        self.assertEqual(binding.PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS,
                         binding.CURRENT_AUTHENTICATION_HANDLERS[:152])
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[152], 73010)
        self.assertEqual(binding.TRUST_EXCHANGE_AUTHENTICATION_HANDLERS, (73010,))
        self.assertEqual(binding.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
                         (*binding.PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS, 73010))
        self.assertEqual(len(binding.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS), 153)
        self.assertEqual(binding.CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
                         (14118, 46032, 14116, 46030))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS,
                         (*binding.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS, 14118, 46032, 14116, 46030,
                          *binding.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS,
                          *binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
                          *binding.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS, 58054, 12024, 58010, 58180, 58216,
                           *binding.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS, 58102,
                       *binding.CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS,
                       *binding.CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS, 58100, 58012, 58138))
        self.assertEqual(binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
                         binding.PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS
                         + binding.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS), 172)
        self.assertEqual(binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
                         (34012, 34118, 71116, 44014, 44032, 15020,
                          73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[:172],
                         binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS), 144)
        self.assertEqual(len(binding.PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS), 145)
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[:145],
                         binding.PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS)
        self.assertEqual(binding.DRAW_SELECTION_AUTHENTICATION_HANDLERS, (16016, 16020))
        self.assertEqual(
            binding.CURRENT_AUTHENTICATION_HANDLERS,
            (*binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS, 18034, 16016, 16020,
             *binding.EVIDENCE_AUTHENTICATION_HANDLERS,
             *binding.TRUST_EXCHANGE_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS, 58054, 12024, 58010, 58180, 58216,
             *binding.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS, 58102,
             *binding.CURRENT_NORMAL_GUIDES_AUTHENTICATION_HANDLERS,
             *binding.CURRENT_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS, 58100, 58012, 58138),
        )
        self.assertEqual(
            binding.CURRENT_AUTHENTICATION_HANDLERS[:130],
            binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(
            binding.CURRENT_AUTHENTICATION_HANDLERS[:140],
            binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(
            binding.CURRENT_AUTHENTICATION_HANDLERS[:142],
            binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS[-4:-2], (45204, 45106))
        self.assertEqual(binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS[-2:], (44028, 44030))
        self.assertEqual(
            binding.CURRENT_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS,
            (16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016),
        )
        self.assertEqual(
            binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS[-10:],
            binding.CURRENT_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS,
        )
        self.assertEqual(len(binding.PRE_GM_AUTHENTICATION_HANDLERS), 123)
        self.assertEqual(len(binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS), 126)
        self.assertEqual(binding.STORY_CHAT_AUTHENTICATION_HANDLERS,
                         (91002, 91006, 91014, 91016))
        self.assertEqual(binding.GM_AUTHENTICATION_HANDLERS, (32038, 32056, 19034))
        self.assertEqual(binding.PRE_GM_AUTHENTICATION_HANDLERS[7], 19036)
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS.count(19036), 1)
        self.assertEqual(len(binding.PRE_PROFILE_AUTHENTICATION_HANDLERS), 116)
        self.assertEqual(binding.PROFILE_AUTHENTICATION_HANDLERS,
                         (32012, 32014, 32032, 32034, 32114, 32116, 32120))
        self.assertEqual(len(binding.PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS), 113)
        self.assertEqual(len(binding.PRE_CAPTURED_AUTHENTICATION_HANDLERS), 106)
        self.assertEqual(binding.CAPTURED_AUTHENTICATION_HANDLERS,
                         (54038, 15024, 19030, 32042, 56002))
        self.assertEqual(binding.CAPTURED_SELECTION_AUTHENTICATION_HANDLERS,
                         (44016, 44024))
        self.assertEqual(len(binding.PRE_EXPIRED_AUTHENTICATION_HANDLERS), 103)
        self.assertEqual(len(binding.PRE_PROLOGUE_AUTHENTICATION_HANDLERS), 103)
        self.assertEqual(len(binding.PRE_STORY_MODULE_NAMES), 66)
        self.assertEqual(len(binding.PRE_STORY_AUTHENTICATION_HANDLERS), 102)
        self.assertEqual(len(binding.PRE_BATTLE_MODULE_NAMES), 59)
        self.assertEqual(len(binding.PRE_BATTLE_AUTHENTICATION_HANDLERS), 99)
        self.assertEqual(len(binding.PRE_SEIZURE_MODULE_NAMES), 57)
        self.assertEqual(len(binding.PRE_SEIZURE_AUTHENTICATION_HANDLERS), 98)
        self.assertEqual(binding.PRE_BATTLE_AUTHENTICATION_HANDLERS[:-1],
                         binding.PRE_SEIZURE_AUTHENTICATION_HANDLERS)
        self.assertEqual(binding.PRE_BATTLE_AUTHENTICATION_HANDLERS[-1], 35014)
        self.assertEqual(binding.PRE_STORY_AUTHENTICATION_HANDLERS[-3:], (54030, 54032, 54300))
        self.assertEqual(binding.PRE_EXPIRED_AUTHENTICATION_HANDLERS[-4:], (54030, 54032, 54300, 54034))
        self.assertEqual(binding.PRE_PROFILE_AUTHENTICATION_HANDLERS[-17:], (54030, 54032, 54300, 54034, 17018, 24014, 13054, 54038, 15024, 19030, 32042, 56002, 44016, 44024, 42004, 42002, 69002))
        self.assertEqual(binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS[-24:-17], binding.PROFILE_AUTHENTICATION_HANDLERS)
        self.assertEqual(binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS[-17:-14], binding.GM_AUTHENTICATION_HANDLERS)
        self.assertEqual(binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS[-14:-10], binding.STORY_CHAT_AUTHENTICATION_HANDLERS)
        self.assertEqual(binding.CURRENT_HALL_INTERACTION_MODULE_NAMES,
                         {"v5_server.business.h08_hall_interaction"})
        candidate, _ = self.make_run("missing-new-module")
        candidate["modules"].pop("v5_server.business.h08_hall_interaction")
        candidate["modules"]["v5_server.business.replacement"] = {
            "path": str(next(iter(self.module_paths.values()))),
            "sha256": sha(next(iter(self.module_paths.values())).read_bytes()),
        }
        with self.assertRaises(binding.BindingError) as caught:
            binding._manifest_shape(candidate)
        self.assertEqual(caught.exception.code, "manifest-role-count-invalid")

        for module_name, module_file in (
            ("v5_server.business.h07_chips", "h07_chips.py"),
            ("v5_server.business.h07_chips_rules", "h07_chips_rules.py"),
            ("v5_server.business.h08_seizure_rewards", "h08_seizure_rewards.py"),
            ("v5_server.business.h08_seizure_rules", "h08_seizure_rules.py"),
            ("v5_server.network.battle_wire", "battle_wire.py"),
            ("v5_server.network.battle_report", "battle_report.py"),
            ("v5_server.network.battle_channel", "battle_channel.py"),
            ("v5_server.network.battle_endpoint", "battle_endpoint.py"),
            ("v5_server.business.h08_battle_session", "h08_battle_session.py"),
            ("v5_server.business.h08_battle_player", "h08_battle_player.py"),
            ("v5_server.business.h08_seizure_battle", "h08_seizure_battle.py"),
            ("v5_server.business.h08_story_rules", "h08_story_rules.py"),
            ("v5_server.business.h08_story_replay", "h08_story_replay.py"),
            ("v5_server.business.h08_prologue_rules", "h08_prologue_rules.py"),
            ("v5_server.business.h08_expired_materials", "h08_expired_materials.py"),
            ("v5_server.business.h08_chapter_rewards", "h08_chapter_rewards.py"),
            ("v5_server.business.h08_battle_preferences", "h08_battle_preferences.py"),
            ("v5_server.business.h08_resource_battles", "h08_resource_battles.py"),
            ("v5_server.business.h08_resource_battle_rules", "h08_resource_battle_rules.py"),
            ("v5_server.business.h08_resource_battle_rpc", "h08_resource_battle_rpc.py"),
            ("v5_server.business.h08_captured_queries", "h08_captured_queries.py"),
            ("v5_server.business.h08_captured_selections", "h08_captured_selections.py"),
            ("v5_server.business.h08_equip_battle_rules", "h08_equip_battle_rules.py"),
            ("v5_server.business.h08_equip_battles", "h08_equip_battles.py"),
            ("v5_server.business.h08_joint_rotation", "h08_joint_rotation.py"),
            ("v5_server.business.h08_profile", "h08_profile.py"),
            ("v5_server.business.h08_gm", "h08_gm.py"),
            ("v5_server.business.h08_story_chat", "h08_story_chat.py"),
            ("v5_server.business.h08_hall_interaction", "h08_hall_interaction.py"),
            ("v5_server.business.h08_mail_catalog", "h08_mail_catalog.py"),
            ("v5_server.business.h08_item_use", "h08_item_use.py"),
            ("v5_server.business.h08_draw_queries", "h08_draw_queries.py"),
            ("v5_server.business.h08_achievement_rules", "h08_achievement_rules.py"),
            ("v5_server.business.h08_achievement", "h08_achievement.py"),
            ("v5_server.business.h08_weekly_mode_rules", "h08_weekly_mode_rules.py"),
            ("v5_server.business.h08_weekly_modes", "h08_weekly_modes.py"),
            ("v5_server.business.h08_daily_shop_rules", "h08_daily_shop_rules.py"),
            ("v5_server.business.h08_daily_shop", "h08_daily_shop.py"),
        ):
            for field, replacement in (
                ("path", f"D:/wrong/{module_file}"),
                ("sha256", "0" * 64),
            ):
                candidate, _ = self.make_run(f"wrong-{module_file}-{field}")
                candidate["modules"][module_name][field] = replacement
                with self.subTest(module=module_name, module_field=field), self.assertRaises(
                    binding.BindingError
                ) as caught:
                    binding.validate_prepared_manifest(candidate, self.current_manifest)
                self.assertIn(caught.exception.code, ("manifest-drift", "path-not-absolute-canonical"))

            candidate, _ = self.make_run(f"missing-{module_file}")
            candidate["modules"].pop(module_name)
            with self.subTest(module=module_name, missing=True), self.assertRaises(
                binding.BindingError
            ) as caught:
                binding._manifest_shape(candidate)
            self.assertEqual(caught.exception.code, "manifest-role-count-invalid")

            for field in ("path", "sha256"):
                candidate, _ = self.make_run(f"missing-{module_file}-{field}")
                candidate["modules"][module_name].pop(field)
                with self.subTest(module=module_name, missing_field=field), self.assertRaises(
                    binding.BindingError
                ) as caught:
                    binding._manifest_shape(candidate)
                self.assertEqual(caught.exception.code, "manifest-module-invalid")

        for field, replacement in (
            ("path", "D:/wrong/h07_station.py"),
            ("sha256", "0" * 64),
        ):
            candidate, _ = self.make_run(f"wrong-station-module-{field}")
            candidate["modules"]["v5_server.business.h07_station"][field] = replacement
            with self.subTest(module_field=field), self.assertRaises(binding.BindingError) as caught:
                binding.validate_prepared_manifest(candidate, self.current_manifest)
            self.assertIn(caught.exception.code, ("manifest-drift", "path-not-absolute-canonical"))

        for command in (50002, 50018, 35014, 54030, 54032, 54300, 54034, 17018, 24014, 13054, 54038, 15024, 19030, 32042, 56002, 44016, 44024, *binding.PROFILE_AUTHENTICATION_HANDLERS, *binding.GM_AUTHENTICATION_HANDLERS, *binding.STORY_CHAT_AUTHENTICATION_HANDLERS, *binding.CURRENT_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS):
            candidate, _ = self.make_run(f"wrong-new-handler-{command}")
            index = candidate["handlers"]["authentication"].index(command)
            candidate["handlers"]["authentication"][index] = 30005
            with self.assertRaises(binding.BindingError) as caught:
                binding._manifest_shape(candidate)
            self.assertEqual(caught.exception.code, "manifest-handler-count-invalid")
            candidate, _ = self.make_run(f"missing-new-handler-{command}")
            candidate["handlers"]["authentication"].remove(command)
            with self.assertRaises(binding.BindingError) as caught:
                binding._manifest_shape(candidate)
            self.assertEqual(caught.exception.code, "manifest-handler-count-invalid")

        candidate, _ = self.make_run("reordered-captured-selection-handlers")
        candidate["handlers"]["authentication"][-1], candidate["handlers"]["authentication"][-2] = (
            candidate["handlers"]["authentication"][-2],
            candidate["handlers"]["authentication"][-1],
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)

    def test_pre_item_use_binding_migrates_only_exact_85_modules_and_keeps_artifact_guard(self) -> None:
        previous = copy.deepcopy(self.current_manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_ITEM_USE_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 85)
        self.assertEqual(len(previous["handlers"]["authentication"]), 130)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        wrong_members = copy.deepcopy(previous)
        wrong_members["modules"].pop("v5_server.business.h08_hall_interaction")
        wrong_members["modules"]["v5_server.business.h08_item_use"] = copy.deepcopy(
            self.current_manifest["modules"]["v5_server.business.h08_item_use"]
        )
        wrong_handlers = copy.deepcopy(previous)
        wrong_handlers["handlers"]["authentication"][-1] = 91015
        wrong_format = copy.deepcopy(previous)
        wrong_format["format_version"] = binding.LEGACY_MANIFEST_FORMAT_VERSION
        for candidate in (wrong_members, wrong_handlers, wrong_format):
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("item-use-upgrade-from-85-130")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

        drifted_previous = copy.deepcopy(previous)
        drifted_previous["artifacts"]["content_config"]["sha256"] = "0" * 64
        self.previous_manifest = drifted_previous
        self.previous_manifest_raw = json_raw(drifted_previous)
        write_raw(Path(drifted_previous["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("item-use-upgrade-rejects-artifact-drift")
        with self.assertRaisesRegex(binding.BindingError, "current-settings-config-invalid"):
            self.call_install(current, raw)
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_pre_business_expansion_binding_migrates_only_exact_86_130_pair(self) -> None:
        previous = copy.deepcopy(self.current_manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_BUSINESS_EXPANSION_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 86)
        self.assertEqual(len(previous["handlers"]["authentication"]), 130)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        crossed = []
        wrong_handlers = copy.deepcopy(previous)
        wrong_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        crossed.append(("86-modules-140-handlers", wrong_handlers))

        wrong_modules = copy.deepcopy(self.current_manifest)
        wrong_modules["handlers"]["authentication"] = list(
            binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS
        )
        crossed.append(("93-modules-130-handlers", wrong_modules))

        intermediate = copy.deepcopy(self.current_manifest)
        intermediate["modules"].pop("v5_server.business.h08_daily_shop_rules")
        intermediate["modules"].pop("v5_server.business.h08_daily_shop")
        intermediate["handlers"]["authentication"] = intermediate[
            "handlers"
        ]["authentication"][:-2]
        crossed.append(("unreleased-91-modules-138-handlers", intermediate))

        wrong_member = copy.deepcopy(previous)
        wrong_member["modules"].pop("v5_server.business.h08_item_use")
        wrong_member["modules"]["v5_server.business.h08_daily_shop"] = copy.deepcopy(
            self.current_manifest["modules"]["v5_server.business.h08_daily_shop"]
        )
        crossed.append(("86-modules-crossed-member", wrong_member))

        wrong_order = copy.deepcopy(previous)
        wrong_order["handlers"]["authentication"][0:2] = reversed(
            wrong_order["handlers"]["authentication"][0:2]
        )
        crossed.append(("86-modules-reordered-handlers", wrong_order))

        duplicate = copy.deepcopy(previous)
        duplicate["handlers"]["authentication"][-1] = duplicate[
            "handlers"
        ]["authentication"][-2]
        crossed.append(("86-modules-duplicate-handler", duplicate))

        for label, candidate in crossed:
            with self.subTest(label=label), self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        self._seed_data_files()
        current, raw = self.make_run("business-expansion-upgrade-from-86-130")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_mail_catalog_binding_migrates_only_exact_84_modules_with_130_handlers(self) -> None:
        previous = copy.deepcopy(self.current_manifest)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_MAIL_CATALOG_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_BUSINESS_EXPANSION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 84)
        self.assertEqual(len(previous["handlers"]["authentication"]), 130)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        wrong_members = copy.deepcopy(previous)
        wrong_members["modules"].pop("v5_server.business.h08_hall_interaction")
        wrong_members["modules"]["v5_server.business.h08_mail_catalog"] = copy.deepcopy(
            self.current_manifest["modules"]["v5_server.business.h08_mail_catalog"]
        )
        wrong_handlers = copy.deepcopy(previous)
        wrong_handlers["handlers"]["authentication"] = list(binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS)
        wrong_format = copy.deepcopy(previous)
        wrong_format["format_version"] = binding.LEGACY_MANIFEST_FORMAT_VERSION
        for candidate in (wrong_members, wrong_handlers, wrong_format):
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)
        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("mail-catalog-upgrade-from-84-130")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)


    def test_pre_mainline_binding_upgrades_exact_70_module_104_handler_shape(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {name: row for name, row in candidate["modules"].items()
                                if name in binding.PRE_MAINLINE_MODULE_NAMES}
        candidate["handlers"]["authentication"] = list(binding.PRE_MAINLINE_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(candidate["modules"]), 70)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 104)
        binding._manifest_shape(candidate, previous_binding=True)
        for kind in ("module", "handler"):
            invalid = copy.deepcopy(candidate)
            if kind == "module":
                invalid["modules"].pop("v5_server.business.h08_expired_materials")
                invalid["modules"]["v5_server.business.h08_chapter_rewards"] = copy.deepcopy(
                    self.current_manifest["modules"]["v5_server.business.h08_chapter_rewards"])
            else:
                invalid["handlers"]["authentication"][-1] = 24014
            with self.subTest(kind=kind), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)
        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        before = self.store_path.read_bytes()
        current, raw = self.make_run("mainline-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), before)

    def test_pre_captured_binding_migrates_only_the_exact_72_module_106_handler_pair(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_CAPTURED_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_CAPTURED_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(candidate["modules"]), 72)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 106)
        binding._manifest_shape(candidate, previous_binding=True)

        mismatches = []
        current_handlers = copy.deepcopy(candidate)
        current_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        mismatches.append(("new handlers with old modules", current_handlers))

        current_modules = copy.deepcopy(candidate)
        for name in binding.CURRENT_CAPTURED_MODULE_NAMES:
            current_modules["modules"][name] = self.current_manifest["modules"][name]
        mismatches.append(("new modules with old handlers", current_modules))

        reordered = copy.deepcopy(candidate)
        reordered["handlers"]["authentication"][-1], reordered["handlers"]["authentication"][-2] = (
            reordered["handlers"]["authentication"][-2],
            reordered["handlers"]["authentication"][-1],
        )
        mismatches.append(("reordered previous handlers", reordered))

        for label, invalid in mismatches:
            with self.subTest(label=label), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        intermediate = copy.deepcopy(candidate)
        for name in binding.CURRENT_CAPTURED_MODULE_NAMES:
            intermediate["modules"][name] = self.current_manifest["modules"][name]
        intermediate["handlers"]["authentication"] = [
            *binding.PRE_CAPTURED_AUTHENTICATION_HANDLERS,
            *binding.CAPTURED_AUTHENTICATION_HANDLERS,
        ]
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(intermediate, previous_binding=True)

    def test_pre_profile_binding_migrates_only_the_exact_80_module_116_handler_pair(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_PROFILE_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_PROFILE_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(
            (len(candidate["modules"]), len(candidate["handlers"]["authentication"])),
            (80, 116),
        )
        binding._manifest_shape(candidate, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)

        for change in ("module", "handler", "udp", "format"):
            invalid = copy.deepcopy(candidate)
            if change == "module":
                invalid["modules"].pop("v5_server.business.h08_joint_rotation")
            elif change == "handler":
                invalid["handlers"]["authentication"][-1] = 69003
            elif change == "udp":
                invalid["handlers"]["battle_udp"][-1] = 131
            else:
                invalid["format_version"] = binding.LEGACY_MANIFEST_FORMAT_VERSION
            with self.subTest(change=change), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        mismatched = copy.deepcopy(candidate)
        mismatched["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        mismatched = copy.deepcopy(self.current_manifest)
        mismatched["handlers"]["authentication"] = list(
            binding.PRE_PROFILE_AUTHENTICATION_HANDLERS
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        mismatched = copy.deepcopy(candidate)
        mismatched["handlers"]["authentication"] = list(
            binding.PRE_RANK_AUTHENTICATION_HANDLERS[:-1]
        )
        self.assertEqual(len(mismatched["handlers"]["authentication"]), 114)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        before = self.store_path.read_bytes()
        current, raw = self.make_run("profile-upgrade-from-116")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), before)

    def test_pre_rank_binding_migrates_only_exact_80_module_115_handler_contract(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_PROFILE_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(binding.PRE_RANK_AUTHENTICATION_HANDLERS)
        self.assertEqual((len(candidate["modules"]), len(candidate["handlers"]["authentication"])), (80, 115))
        binding._manifest_shape(candidate, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)
        for change in ("handler", "module", "udp"):
            invalid = copy.deepcopy(candidate)
            if change == "handler":
                invalid["handlers"]["authentication"][-1] = 69002
            elif change == "module":
                invalid["modules"].pop("v5_server.business.h08_joint_rotation")
            else:
                invalid["handlers"]["battle_udp"][-1] = 131
            with self.subTest(change=change), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)
        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        before = self.store_path.read_bytes()
        current, raw = self.make_run("rank-query-upgrade")
        self.assertEqual(self.call_install(current, raw)["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), before)

    def test_pre_gm_binding_migrates_only_the_exact_81_module_123_handler_pair(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_GM_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_GM_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(
            (len(candidate["modules"]), len(candidate["handlers"]["authentication"])),
            (81, 123),
        )
        binding._manifest_shape(candidate, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)

        invalid_cases = []
        changed_module = copy.deepcopy(candidate)
        changed_module["modules"].pop("v5_server.business.h08_profile")
        changed_module["modules"]["v5_server.business.unexpected"] = copy.deepcopy(
            self.current_manifest["modules"]["v5_server.business.h08_profile"]
        )
        invalid_cases.append(("module-set", changed_module))

        changed_handler = copy.deepcopy(candidate)
        changed_handler["handlers"]["authentication"][-1] = 19034
        invalid_cases.append(("handler-order", changed_handler))

        wrong_udp = copy.deepcopy(candidate)
        wrong_udp["handlers"]["battle_udp"][-1] = 131
        invalid_cases.append(("udp", wrong_udp))

        wrong_format = copy.deepcopy(candidate)
        wrong_format["format_version"] = binding.LEGACY_MANIFEST_FORMAT_VERSION
        invalid_cases.append(("format", wrong_format))

        new_modules_old_handlers = copy.deepcopy(self.current_manifest)
        new_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_GM_AUTHENTICATION_HANDLERS
        )
        invalid_cases.append(("86-modules-123-handlers", new_modules_old_handlers))

        old_modules_new_handlers = copy.deepcopy(candidate)
        old_modules_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        invalid_cases.append(("81-modules-130-handlers", old_modules_new_handlers))

        for label, invalid in invalid_cases:
            with self.subTest(label=label), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("gm-upgrade-from-81-123")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_pre_story_chat_binding_migrates_only_the_exact_82_module_126_handler_pair(self) -> None:
        candidate = self.as_previous_story_chat(self.current_manifest)
        self.assertEqual(
            (len(candidate["modules"]), len(candidate["handlers"]["authentication"])),
            (82, 126),
        )
        binding._manifest_shape(candidate, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)

        crossed_contracts = []
        old_modules_new_handlers = copy.deepcopy(candidate)
        old_modules_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        crossed_contracts.append(("82-modules-130-handlers", old_modules_new_handlers))

        new_modules_old_handlers = copy.deepcopy(self.current_manifest)
        new_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS
        )
        crossed_contracts.append(("86-modules-126-handlers", new_modules_old_handlers))

        for label, invalid in crossed_contracts:
            with self.subTest(label=label), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        write_raw(
            Path(candidate["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("story-chat-upgrade-from-82-126")
        result = self.call_install(current, raw)
        self.assertEqual(
            (result["module_count"], result["authentication_handler_count"]),
            (151, 205),
        )
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_hall_interaction_binding_migrates_only_the_exact_83_module_130_handler_pair(self) -> None:
        candidate = self.as_previous_hall_interaction(self.current_manifest)
        self.assertEqual(
            (len(candidate["modules"]), len(candidate["handlers"]["authentication"])),
            (83, 130),
        )
        binding._manifest_shape(candidate, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate)

        crossed_contracts = []
        old_modules_wrong_handlers = copy.deepcopy(candidate)
        old_modules_wrong_handlers["handlers"]["authentication"] = list(
            binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS
        )
        crossed_contracts.append(("83-modules-126-handlers", old_modules_wrong_handlers))

        older_modules_current_handlers = copy.deepcopy(candidate)
        older_modules_current_handlers["modules"] = {
            name: row for name, row in older_modules_current_handlers["modules"].items()
            if name in binding.PRE_STORY_CHAT_MODULE_NAMES
        }
        crossed_contracts.append(("82-modules-130-handlers", older_modules_current_handlers))

        current_modules_old_handlers = copy.deepcopy(self.current_manifest)
        current_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_STORY_CHAT_AUTHENTICATION_HANDLERS
        )
        crossed_contracts.append(("86-modules-126-handlers", current_modules_old_handlers))

        wrong_module_set = copy.deepcopy(candidate)
        wrong_module_set["modules"].pop("v5_server.business.h08_story_chat")
        wrong_module_set["modules"]["v5_server.business.h08_hall_interaction"] = copy.deepcopy(
            self.current_manifest["modules"]["v5_server.business.h08_hall_interaction"]
        )
        crossed_contracts.append(("83-modules-wrong-name", wrong_module_set))

        for label, invalid in crossed_contracts:
            with self.subTest(label=label), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        write_raw(
            Path(candidate["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("hall-interaction-upgrade-from-83-130")
        result = self.call_install(current, raw)
        self.assertEqual(
            (result["module_count"], result["authentication_handler_count"]),
            (151, 205),
        )
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_random_compat_binding_migrates_only_the_exact_77_module_113_handler_pair(self) -> None:
        candidate = copy.deepcopy(self.current_manifest)
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_RANDOM_COMPAT_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_RANDOM_COMPAT_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(candidate["modules"]), 77)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 113)
        binding._manifest_shape(candidate, previous_binding=True)

        mismatched = copy.deepcopy(candidate)
        mismatched["modules"].pop("v5_server.business.h08_captured_selections")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        mismatched = copy.deepcopy(candidate)
        mismatched["handlers"]["authentication"][-1] = 42004
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("random-compat-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_pre_install_binding_can_upgrade_without_changing_save(self) -> None:
        self.previous_manifest = self.as_legacy_previous(self.current_manifest)
        self.previous_manifest["modules"] = {k:v for k,v in self.previous_manifest["modules"].items() if k in binding.PRE_LOADOUT_MODULE_NAMES}
        self.previous_manifest["handlers"]["authentication"] = list(binding.PRE_INSTALL_AUTHENTICATION_HANDLERS)
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        before = self.store_path.read_bytes()
        current, raw = self.make_run("chip-install-upgrade")
        self.assertEqual(self.call_install(current, raw)["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), before)
        invalid = copy.deepcopy(self.previous_manifest)
        invalid["handlers"]["authentication"][-1] = 50003
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid, previous_binding=True)

    def test_pre_seizure_binding_is_an_explicit_previous_shape(self) -> None:
        candidate = self.as_legacy_previous(self.current_manifest)
        candidate["modules"] = {
            name: row
            for name, row in candidate["modules"].items()
            if name in binding.PRE_SEIZURE_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_SEIZURE_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(candidate["modules"]), 57)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 98)
        binding._manifest_shape(candidate, previous_binding=True)

        mismatched = copy.deepcopy(candidate)
        mismatched["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(mismatched, previous_binding=True)

        tampered = copy.deepcopy(candidate)
        tampered["handlers"]["authentication"][-1] = 35013
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(tampered, previous_binding=True)

        tampered = copy.deepcopy(candidate)
        tampered["modules"].pop("v5_server.business.h07_battle_target")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(tampered, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        write_raw(
            Path(candidate["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("pre-seizure-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_story_binding_is_an_exact_previous_shape(self) -> None:
        candidate = self.as_previous_story(self.current_manifest)
        self.assertEqual(len(candidate["modules"]), 66)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 102)
        binding._manifest_shape(candidate, previous_binding=True)

        for tamper in ("module", "handler"):
            invalid = copy.deepcopy(candidate)
            if tamper == "module":
                invalid["modules"].pop("v5_server.business.h08_battle_session")
                invalid["modules"]["v5_server.business.unapproved"] = copy.deepcopy(
                    next(iter(invalid["modules"].values()))
                )
            else:
                invalid["handlers"]["authentication"][-1] = 54301
            with self.subTest(tamper=tamper), self.assertRaises(binding.BindingError):
                binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("pre-story-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_expired_materials_binding_migrates_exact_69_modules_without_new_rpc(self) -> None:
        candidate = self.as_previous_expired_materials(self.current_manifest)
        self.assertEqual(len(candidate["modules"]), 69)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 103)
        binding._manifest_shape(candidate, previous_binding=True)

        invalid = copy.deepcopy(candidate)
        invalid["modules"].pop("v5_server.business.h08_prologue_rules")
        invalid["modules"]["v5_server.business.unapproved"] = copy.deepcopy(
            next(iter(invalid["modules"].values()))
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid, previous_binding=True)

        invalid = copy.deepcopy(candidate)
        invalid["handlers"]["authentication"][-1] = 54035
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        write_raw(
            Path(candidate["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("pre-expired-materials-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_pre_prologue_binding_migrates_exact_68_modules_without_new_rpc(self) -> None:
        candidate = self.as_previous_prologue(self.current_manifest)
        self.assertEqual(len(candidate["modules"]), 68)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 103)
        binding._manifest_shape(candidate, previous_binding=True)

        invalid = copy.deepcopy(candidate)
        invalid["modules"].pop("v5_server.business.h07_battle_target")
        invalid["modules"]["v5_server.business.unapproved"] = copy.deepcopy(
            next(iter(invalid["modules"].values()))
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid, previous_binding=True)

        invalid = copy.deepcopy(candidate)
        invalid["handlers"]["authentication"][-1] = 54035
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(invalid, previous_binding=True)

        self.previous_manifest = candidate
        self.previous_manifest_raw = json_raw(candidate)
        write_raw(
            Path(candidate["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        current, raw = self.make_run("pre-prologue-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_offline_completion_migrates_exact_104_module_157_handler_binding(self) -> None:
        current, current_raw = self.make_run("offline-completion-current")
        previous, _ = self.make_run("offline-completion-previous")
        previous["modules"] = {name: row for name, row in previous["modules"].items()
                               if name in binding.PRE_OFFLINE_COMPLETION_MODULE_NAMES}
        previous["handlers"]["authentication"] = list(binding.PRE_OFFLINE_COMPLETION_AUTHENTICATION_HANDLERS)
        self.assertEqual((len(previous["modules"]), len(previous["handlers"]["authentication"])), (104, 157))
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        for field in ("handler", "module", "udp"):
            crossed = copy.deepcopy(previous)
            if field == "handler":
                crossed["handlers"]["authentication"][-1] = 46031
            elif field == "module":
                row = crossed["modules"].pop("v5_server.business.h07_servant_exchange")
                crossed["modules"]["v5_server.business.unreviewed"] = row
            else:
                crossed["handlers"]["battle_udp"] = []
            with self.subTest(field=field), self.assertRaises(binding.BindingError):
                binding._manifest_shape(crossed, previous_binding=True)
        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        write_raw(Path(previous["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        result = self.call_install(current, current_raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)

    def test_offline_completion_requires_each_new_module_and_exact_handler_tail(self) -> None:
        current, _ = self.make_run("offline-completion-exact")
        self.assertEqual(tuple(current["handlers"]["authentication"][157:172]),
                         (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024))
        self.assertEqual(len(binding.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES), 14)
        for name in binding.CURRENT_OFFLINE_COMPLETION_MODULE_NAMES:
            bad = copy.deepcopy(current)
            row = bad["modules"].pop(name)
            with self.subTest(module=name), self.assertRaises(binding.BindingError):
                binding._manifest_shape(bad)
            bad["modules"]["v5_server.business.unreviewed"] = row
            with self.subTest(module_pair=name), self.assertRaises(binding.BindingError):
                binding._manifest_shape(bad, previous_binding=True)
        for index in range(157, 172):
            bad = copy.deepcopy(current)
            bad["handlers"]["authentication"][index] += 1
            with self.subTest(handler=index), self.assertRaises(binding.BindingError):
                binding._manifest_shape(bad)

    def test_legacy_handler_count_is_never_accepted_for_a_new_run(self) -> None:
        candidate, _ = self.make_run("legacy-candidate")
        for count in (38, 39, 40, 41, 42, 44, 45, 47, 56, 57, 58, 98, 99, 100, 101, 102, 103, 147, 150, 151, 152, 153, 155, 156, 172):
            candidate["handlers"]["authentication"] = list(range(20000, 20000 + count))
            with self.subTest(count=count), self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate)
        for count in (38, 40, 42, 44, 47, 56):
            previous_candidate = self.as_legacy_previous(candidate)
            previous_candidate["handlers"]["authentication"] = list(range(20000, 20000 + count))
            with self.subTest(previous_count=count), self.assertRaises(binding.BindingError):
                binding._manifest_shape(previous_candidate, previous_binding=True)

    def test_draw_selection_migrates_exact_98_module_145_handler_binding(self) -> None:
        current, _ = self.make_run("draw-selection-previous")
        previous = copy.deepcopy(current)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_EVIDENCE_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_DRAW_SELECTION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 98)
        self.assertEqual(len(previous["handlers"]["authentication"]), 145)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        for field in ("handler", "module", "udp"):
            crossed = copy.deepcopy(previous)
            if field == "handler":
                crossed["handlers"]["authentication"][-1] = 16016
            elif field == "module":
                crossed["modules"].pop("v5_server.business.h08_polyhedron_redpoint")
            else:
                crossed["handlers"]["battle_udp"] = []
            with self.subTest(field=field), self.assertRaises(binding.BindingError):
                binding._manifest_shape(crossed, previous_binding=True)
        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        write_raw(Path(previous["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, current_raw = self.make_run("draw-selection-upgrade")
        result = self.call_install(current, current_raw)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(result["module_count"], 151)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_evidence_admission_migrates_exact_98_module_147_handler_binding(self) -> None:
        current, current_raw = self.make_run("evidence-admission-current")
        previous, _ = self.make_run("evidence-admission-previous")
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_EVIDENCE_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_EVIDENCE_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 98)
        self.assertEqual(len(previous["handlers"]["authentication"]), 147)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        wrong_module_pair = copy.deepcopy(previous)
        removed = wrong_module_pair["modules"].pop(
            "v5_server.business.h08_polyhedron_redpoint"
        )
        wrong_module_pair["modules"]["v5_server.business.unreviewed"] = removed
        wrong_handler_pair = copy.deepcopy(previous)
        wrong_handler_pair["handlers"]["authentication"][-1] = 50015
        wrong_udp_pair = copy.deepcopy(previous)
        wrong_udp_pair["handlers"]["battle_udp"] = []
        for candidate in (wrong_module_pair, wrong_handler_pair, wrong_udp_pair):
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        write_raw(
            Path(previous["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        result = self.call_install(current, current_raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_fragment_exchange_current_module_and_handler_are_required(self) -> None:
        current, _ = self.make_run("fragment-exchange-current-contract")
        self.assertEqual(len(current["modules"]), 151)
        self.assertEqual(len(current["handlers"]["authentication"]), 205)
        self.assertEqual(current["handlers"]["authentication"][151], 14032)
        binding._manifest_shape(current)

        missing_module = copy.deepcopy(current)
        missing_module["modules"].pop("v5_server.business.h07_hero_fragment_exchange")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing_module)

        missing_handler = copy.deepcopy(current)
        missing_handler["handlers"]["authentication"].pop(151)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing_handler)

        wrong_handler = copy.deepcopy(current)
        wrong_handler["handlers"]["authentication"][151] = 14033
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong_handler)

    def test_trust_exchange_current_module_and_handler_are_required(self) -> None:
        current, _ = self.make_run("trust-exchange-current-contract")
        self.assertEqual(len(current["modules"]), 151)
        self.assertEqual(len(current["handlers"]["authentication"]), 205)
        self.assertIn("v5_server.business.h07_trust_exchange", current["modules"])
        self.assertEqual(current["handlers"]["authentication"][152], 73010)
        binding._manifest_shape(current)

        missing_module = copy.deepcopy(current)
        missing_module["modules"].pop("v5_server.business.h07_trust_exchange")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing_module)

        wrong_module_pair = copy.deepcopy(current)
        removed = wrong_module_pair["modules"].pop(
            "v5_server.business.h07_trust_exchange"
        )
        wrong_module_pair["modules"]["v5_server.business.unreviewed"] = removed
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong_module_pair)

        missing_handler = copy.deepcopy(current)
        missing_handler["handlers"]["authentication"].pop(152)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing_handler)

        wrong_handler_pair = copy.deepcopy(current)
        wrong_handler_pair["handlers"]["authentication"][152] = 73011
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong_handler_pair)

        wrong_udp = copy.deepcopy(current)
        wrong_udp["handlers"]["battle_udp"] = []
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong_udp)

    def test_contract_completion_current_modules_and_handlers_are_required(self) -> None:
        current, _ = self.make_run("contract-completion-current-contract")
        self.assertEqual(len(current["modules"]), 151)
        self.assertEqual(len(current["handlers"]["authentication"]), 205)
        self.assertEqual(
            tuple(current["handlers"]["authentication"][153:157]),
            (14118, 46032, 14116, 46030),
        )
        binding._manifest_shape(current)

        for module in binding.CURRENT_CONTRACT_COMPLETION_MODULE_NAMES:
            missing_module = copy.deepcopy(current)
            missing_module["modules"].pop(module)
            with self.subTest(module=module), self.assertRaises(binding.BindingError):
                binding._manifest_shape(missing_module)

        bad_handlers = []
        partial_handlers = copy.deepcopy(current)
        partial_handlers["handlers"]["authentication"].pop()
        bad_handlers.append(("partial", partial_handlers))
        partial_middle_handler = copy.deepcopy(current)
        partial_middle_handler["handlers"]["authentication"].pop(155)
        bad_handlers.append(("missing-14116", partial_middle_handler))
        reordered_handlers = copy.deepcopy(current)
        reordered_handlers["handlers"]["authentication"][-4:] = reversed(
            reordered_handlers["handlers"]["authentication"][-4:]
        )
        bad_handlers.append(("reordered", reordered_handlers))
        duplicated_handlers = copy.deepcopy(current)
        duplicated_handlers["handlers"]["authentication"][-1] = \
            duplicated_handlers["handlers"]["authentication"][-2]
        bad_handlers.append(("duplicate", duplicated_handlers))
        wrong_middle_handler = copy.deepcopy(current)
        wrong_middle_handler["handlers"]["authentication"][155] = 14117
        bad_handlers.append(("wrong-14116", wrong_middle_handler))
        wrong_handler = copy.deepcopy(current)
        wrong_handler["handlers"]["authentication"][-1] = 46033
        bad_handlers.append(("wrong-value", wrong_handler))
        for name, candidate in bad_handlers:
            with self.subTest(handler_case=name), self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate)

        self.assertEqual(
            tuple(current["handlers"]["authentication"][172:186]),
            (34012, 34118, 71116, 44014, 44032, 15020,
             73022, 52016, 52018, 73018, 59004, 60054, 68156, 14510),
        )
        for module in binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES:
            missing_module = copy.deepcopy(current)
            missing_module["modules"].pop(module)
            with self.subTest(contract_exhaustion_module=module), self.assertRaises(binding.BindingError):
                binding._manifest_shape(missing_module)
        for handler_index in range(172, 186):
            missing_handler = copy.deepcopy(current)
            missing_handler["handlers"]["authentication"].pop(handler_index)
            with self.subTest(contract_exhaustion_handler_index=handler_index), self.assertRaises(binding.BindingError):
                binding._manifest_shape(missing_handler)
            wrong_handler = copy.deepcopy(current)
            wrong_handler["handlers"]["authentication"][handler_index] += 1
            with self.subTest(contract_exhaustion_wrong_handler_index=handler_index), self.assertRaises(binding.BindingError):
                binding._manifest_shape(wrong_handler)

    def test_canteen_refresh_meal_previous_binding_is_exact(self) -> None:
        current, _ = self.make_run("canteen-refresh-meal-contract")
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[-2:], (58012, 58138))
        previous = copy.deepcopy(current)
        previous["handlers"]["authentication"] = list(binding.PRE_CANTEEN_REFRESH_MEAL_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(previous["handlers"]["authentication"]), 203)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        wrong = copy.deepcopy(previous)
        wrong["handlers"]["authentication"][-1] += 1
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong, previous_binding=True)
        missing = copy.deepcopy(previous)
        missing["modules"].pop("v5_server.business.h08_canteen_claim")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing, previous_binding=True)

    def test_sdk_producer_current_and_previous_pairs_are_exact(self) -> None:
        current, _ = self.make_run("sdk-producers-current-contract")
        self.assertEqual((len(current["modules"]), len(current["handlers"]["authentication"])), (151, 205))
        binding._manifest_shape(current)
        binding._manifest_shape(current, previous_binding=True)
        unpublished = copy.deepcopy(current)
        unpublished['handlers']['authentication'].remove(58100)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(unpublished, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(unpublished)

        prior_business = copy.deepcopy(current)
        prior_business["modules"] = {name: row for name, row in current["modules"].items()
                                      if name in binding.PRE_CANTEEN_BUSINESS_MODULE_NAMES}
        prior_business["handlers"]["authentication"] = list(binding.PRE_CANTEEN_BUSINESS_AUTHENTICATION_HANDLERS)
        self.assertEqual((len(prior_business["modules"]), len(prior_business["handlers"]["authentication"])), (149, 199))
        binding._manifest_shape(prior_business, previous_binding=True)

        prior_normal = copy.deepcopy(current)
        prior_normal["modules"] = {
            name: row for name, row in current["modules"].items()
            if name in binding.PRE_NORMAL_GUIDES_MODULE_NAMES
        }
        prior_normal["handlers"]["authentication"] = list(
            binding.PRE_NORMAL_GUIDES_AUTHENTICATION_HANDLERS
        )
        self.assertEqual((len(prior_normal["modules"]),
                          len(prior_normal["handlers"]["authentication"])), (147, 198))
        binding._manifest_shape(prior_normal, previous_binding=True)

        prior_dispatch = copy.deepcopy(current)
        prior_dispatch["modules"].pop("v5_server.business.h08_canteen_business")
        prior_dispatch["modules"].pop("v5_server.business.h08_canteen_business_rules")
        prior_dispatch["modules"].pop("v5_server.business.h08_normal_guides")
        prior_dispatch["modules"].pop("v5_server.business.h08_normal_guides_rules")
        prior_dispatch["modules"].pop("v5_server.business.h08_canteen_dispatch_rules")
        prior_dispatch["handlers"]["authentication"] = list(binding.PRE_CANTEEN_DISPATCH_AUTHENTICATION_HANDLERS)
        self.assertEqual((len(prior_dispatch["modules"]), len(prior_dispatch["handlers"]["authentication"])), (146, 197))
        binding._manifest_shape(prior_dispatch, previous_binding=True)
        for field in ("modules", "handlers"):
            crossed = copy.deepcopy(prior_dispatch)
            crossed[field] = copy.deepcopy(current[field])
            with self.subTest(crossed=field), self.assertRaises(binding.BindingError):
                binding._manifest_shape(crossed, previous_binding=True)

        previous_images = copy.deepcopy(current)
        previous_images["modules"] = {
            name: row for name, row in current["modules"].items()
            if name in binding.PRE_SDK_IMAGES_MODULE_NAMES
        }
        previous_images["handlers"]["authentication"] = list(
            binding.PRE_SDK_IMAGES_AUTHENTICATION_HANDLERS
        )
        self.assertEqual((len(previous_images["modules"]),
                          len(previous_images["handlers"]["authentication"])), (141, 194))
        self.assertEqual(tuple(previous_images["handlers"]["authentication"][190:194]),
                         (12024, 58010, 58180, 58216))
        binding._manifest_shape(previous_images, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous_images)

        previous_producers = copy.deepcopy(current)
        previous_producers["modules"] = {
            name: row for name, row in current["modules"].items()
            if name in binding.PRE_SDK_PRODUCERS_MODULE_NAMES
        }
        previous_producers["handlers"]["authentication"] = list(
            binding.PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS
        )
        self.assertEqual((len(previous_producers["modules"]),
                          len(previous_producers["handlers"]["authentication"])), (142, 194))
        self.assertEqual(tuple(previous_producers["handlers"]["authentication"][190:194]),
                         (12024, 58010, 58180, 58216))
        self.assertEqual(binding.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS,
                         (58018, 58164, 58186))
        binding._manifest_shape(previous_producers, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous_producers)

        crossed_pairs = []
        for modules, handlers in (
            (previous_images["modules"], current["handlers"]["authentication"]),
            (previous_producers["modules"], current["handlers"]["authentication"]),
            (current["modules"], binding.PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS),
            (current["modules"], binding.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS),
            (previous_producers["modules"], binding.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS),
        ):
            candidate = copy.deepcopy(current)
            candidate["modules"] = copy.deepcopy(modules)
            candidate["handlers"]["authentication"] = list(handlers)
            crossed_pairs.append(candidate)
        for candidate in crossed_pairs:
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        for module_name in binding.CURRENT_SDK_PRODUCERS_MODULE_NAMES:
            malformed = copy.deepcopy(current)
            malformed["modules"].pop(module_name)
            with self.subTest(module=module_name), self.assertRaises(binding.BindingError):
                binding._manifest_shape(malformed)
        substituted = copy.deepcopy(current)
        removed = next(iter(binding.CURRENT_SDK_PRODUCERS_MODULE_NAMES))
        substituted["modules"].pop(removed)
        substituted["modules"]["v5_server.business.unreviewed"] = copy.deepcopy(
            current["modules"][removed]
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(substituted)

        for index, handler in enumerate(binding.CURRENT_SDK_PRODUCERS_AUTHENTICATION_HANDLERS):
            missing = copy.deepcopy(current)
            missing["handlers"]["authentication"].pop(194 + index)
            wrong = copy.deepcopy(current)
            wrong["handlers"]["authentication"][194 + index] = handler + 1
            with self.subTest(missing_handler_index=194 + index), self.assertRaises(binding.BindingError):
                binding._manifest_shape(missing)
            with self.subTest(wrong_handler_index=194 + index), self.assertRaises(binding.BindingError):
                binding._manifest_shape(wrong)
        reordered = copy.deepcopy(current)
        reordered["handlers"]["authentication"][194:] = reversed(
            reordered["handlers"]["authentication"][194:]
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(reordered)

    def test_collected_integration_previous_pairs_are_exact(self) -> None:
        current, _ = self.make_run("collected-integration-contract")
        self.assertEqual((len(current["modules"]), len(current["handlers"]["authentication"])), (151, 205))
        self.assertEqual(binding.PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS,
                         binding.CURRENT_AUTHENTICATION_HANDLERS[:190])
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[190:194],
                         (12024, 58010, 58180, 58216))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[194:197],
                         (58018, 58164, 58186))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[197:198], (58102,))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[198:199], (12012,))
        self.assertEqual(binding.CURRENT_AUTHENTICATION_HANDLERS[199:], (58104, 58114, 58106, 58100, 58012, 58138))
        prior_images = copy.deepcopy(current)
        prior_images['modules'] = {name: row for name, row in current['modules'].items()
                                   if name in binding.PRE_SDK_IMAGES_MODULE_NAMES}
        prior_images['handlers']['authentication'] = list(
            binding.PRE_SDK_IMAGES_AUTHENTICATION_HANDLERS
        )
        self.assertEqual((len(prior_images['modules']), len(prior_images['handlers']['authentication'])), (141, 194))
        binding._manifest_shape(prior_images, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(prior_images)
        old = copy.deepcopy(current)
        old["modules"] = {name: value for name, value in old["modules"].items()
                          if name in binding.PRE_COLLECTED_INTEGRATION_MODULE_NAMES}
        self.assertEqual(len(old["modules"]), 137)
        for count, handlers in ((190, binding.PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS),
                                (189, binding.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS)):
            candidate = copy.deepcopy(old)
            candidate["handlers"]["authentication"] = list(handlers)
            self.assertEqual(len(handlers), count)
            binding._manifest_shape(candidate, previous_binding=True)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate)
        for handlers in (binding.CURRENT_AUTHENTICATION_HANDLERS,
                         binding.PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS):
            candidate = copy.deepcopy(old)
            candidate["handlers"]["authentication"] = list(handlers)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)
        for handlers in (binding.PRE_COLLECTED_INTEGRATION_AUTHENTICATION_HANDLERS,
                         binding.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS):
            candidate = copy.deepcopy(current)
            candidate["handlers"]["authentication"] = list(handlers)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

    def test_pre_room_query_binding_is_exact_and_previous_only(self) -> None:
        current, _ = self.make_run("room-query-compatibility")
        previous = copy.deepcopy(current)
        previous["modules"] = {name: row for name, row in current["modules"].items()
                               if name in binding.PRE_COLLECTED_INTEGRATION_MODULE_NAMES}
        previous["handlers"]["authentication"] = list(binding.PRE_ROOM_QUERY_AUTHENTICATION_HANDLERS)
        self.assertEqual(len(previous["modules"]), 137)
        self.assertEqual(len(previous["handlers"]["authentication"]), 189)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        corrupted = copy.deepcopy(previous)
        corrupted["handlers"]["authentication"][-1] = 58054
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(corrupted, previous_binding=True)
        wrong_module = copy.deepcopy(previous)
        wrong_module["modules"]["v5_server.business.unreviewed"] = wrong_module["modules"].pop(
            "v5_server.business.h08_backhome_details")
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(wrong_module, previous_binding=True)
        missing_handler = copy.deepcopy(current)
        missing_handler["handlers"]["authentication"].pop(186)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(missing_handler, previous_binding=True)

    def test_pre_sample_integration_binding_is_exact_and_previous_only(self) -> None:
        current, _ = self.make_run("sample-integration-compatibility")
        previous = copy.deepcopy(current)
        previous["modules"] = {name: row for name, row in current["modules"].items()
                               if name in binding.PRE_SAMPLE_INTEGRATION_MODULE_NAMES}
        previous["handlers"]["authentication"] = list(
            binding.PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        for candidate, handlers in ((copy.deepcopy(current), binding.PRE_SAMPLE_INTEGRATION_AUTHENTICATION_HANDLERS),
                                    (copy.deepcopy(previous), binding.CURRENT_AUTHENTICATION_HANDLERS)):
            candidate["handlers"]["authentication"] = list(handlers)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

    def test_current_previous_binding_still_requires_exact_new_contracts(self) -> None:
        candidate, _ = self.make_run("current-previous-binding-module-set")
        candidate = self.as_legacy_previous(candidate)
        candidate["modules"].pop("v5_server.business.h07_gear_rpc")
        candidate["modules"]["v5_server.business.replacement"] = copy.deepcopy(
            next(iter(candidate["modules"].values()))
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("current-previous-binding-handler-set")
        candidate = self.as_legacy_previous(candidate)
        candidate["handlers"]["authentication"][-1] = 30005
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("never-deployed-80-module-114-handler-binding")
        candidate["modules"] = {
            name: row for name, row in candidate["modules"].items()
            if name in binding.PRE_PROFILE_MODULE_NAMES
        }
        candidate["handlers"]["authentication"] = list(
            binding.PRE_RANK_AUTHENTICATION_HANDLERS[:-1]
        )
        self.assertEqual(len(candidate["modules"]), 80)
        self.assertEqual(len(candidate["handlers"]["authentication"]), 114)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

    def test_sample_completion_migrates_exact_93_modules_and_rejects_partial_expansion(self):
        current, _ = self.make_run("sample-completion-contract")
        self.assertEqual(len(current["modules"]), 151)
        previous = copy.deepcopy(current)
        previous["modules"] = {name: row for name, row in previous["modules"].items()
                               if name in binding.PRE_SAMPLE_COMPLETION_MODULE_NAMES}
        previous["handlers"]["authentication"] = list(
            binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 93)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)
        for module in binding.CURRENT_SAMPLE_COMPLETION_MODULE_NAMES:
            incomplete = copy.deepcopy(current)
            incomplete["modules"].pop(module)
            for historical in (False, True):
                with self.subTest(module=module, historical=historical), self.assertRaises(binding.BindingError):
                    binding._manifest_shape(incomplete, previous_binding=historical)
        for handlers in (binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS,
                         binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS):
            crossed = copy.deepcopy(current)
            crossed["handlers"]["authentication"] = list(handlers)
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(crossed, previous_binding=True)

    def test_remaining_catalog_migration_pairs_exact_module_and_handler_graphs(self):
        current, current_raw = self.make_run("remaining-catalog-current-contract")
        self.assertEqual(len(current["modules"]), 151)
        self.assertEqual(len(current["handlers"]["authentication"]), 205)
        binding._manifest_shape(current)

        previous = copy.deepcopy(current)
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_REMAINING_CATALOG_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 97)
        self.assertEqual(len(previous["handlers"]["authentication"]), 144)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        legacy93 = copy.deepcopy(previous)
        legacy93["modules"] = {
            name: row for name, row in legacy93["modules"].items()
            if name in binding.PRE_SAMPLE_COMPLETION_MODULE_NAMES
        }
        self.assertEqual(len(legacy93["modules"]), 93)
        binding._manifest_shape(legacy93, previous_binding=True)

        crossed_cases = []
        old_graph_new_handlers = copy.deepcopy(previous)
        old_graph_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        crossed_cases.append(old_graph_new_handlers)

        new_graph_old_handlers = copy.deepcopy(current)
        new_graph_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS
        )
        crossed_cases.append(new_graph_old_handlers)

        legacy93_new_handlers = copy.deepcopy(legacy93)
        legacy93_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        crossed_cases.append(legacy93_new_handlers)

        changed_old_graph = copy.deepcopy(previous)
        changed_old_graph["modules"].pop("v5_server.business.h08_item_grants")
        changed_old_graph["modules"]["v5_server.business.unreviewed"] = copy.deepcopy(
            next(iter(changed_old_graph["modules"].values()))
        )
        crossed_cases.append(changed_old_graph)

        for candidate in crossed_cases:
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        previous_for_install, _ = self.make_run("remaining-catalog-previous-binding")
        previous_for_install["modules"] = {
            name: row for name, row in previous_for_install["modules"].items()
            if name in binding.PRE_REMAINING_CATALOG_MODULE_NAMES
        }
        previous_for_install["handlers"]["authentication"] = list(
            binding.PRE_REMAINING_CATALOG_AUTHENTICATION_HANDLERS
        )
        self.previous_manifest = previous_for_install
        self.previous_manifest_raw = json_raw(previous_for_install)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        result = self.call_install(current, current_raw)
        self.assertEqual((result["module_count"], result["authentication_handler_count"]), (151, 205))
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_trust_exchange_migrates_exact_101_module_152_handler_binding(self) -> None:
        current, current_raw = self.make_run("trust-exchange-current")
        previous, _ = self.make_run("trust-exchange-previous")
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_TRUST_EXCHANGE_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_TRUST_EXCHANGE_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 101)
        self.assertEqual(len(previous["handlers"]["authentication"]), 152)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        wrong_module_pair = copy.deepcopy(previous)
        removed = wrong_module_pair["modules"].pop(
            "v5_server.business.h07_hero_fragment_exchange"
        )
        wrong_module_pair["modules"]["v5_server.business.unreviewed"] = removed
        wrong_handler_pair = copy.deepcopy(previous)
        wrong_handler_pair["handlers"]["authentication"][-1] = 73011
        wrong_udp_pair = copy.deepcopy(previous)
        wrong_udp_pair["handlers"]["battle_udp"] = []
        for candidate in (wrong_module_pair, wrong_handler_pair, wrong_udp_pair):
            with self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        write_raw(
            Path(previous["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        result = self.call_install(current, current_raw)
        self.assertEqual(
            (result["module_count"], result["authentication_handler_count"]),
            (151, 205),
        )
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_contract_completion_migrates_only_exact_102_module_153_handler_binding(self) -> None:
        current, current_raw = self.make_run("contract-completion-current")
        previous, _ = self.make_run("contract-completion-previous")
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_CONTRACT_COMPLETION_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 102)
        self.assertEqual(len(previous["handlers"]["authentication"]), 153)
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        partial_module = copy.deepcopy(previous)
        partial_module["modules"].pop("v5_server.business.h07_trust_exchange")
        wrong_module_pair = copy.deepcopy(previous)
        removed = wrong_module_pair["modules"].pop(
            "v5_server.business.h07_trust_exchange"
        )
        wrong_module_pair["modules"]["v5_server.business.unreviewed"] = removed

        partial_handlers = copy.deepcopy(previous)
        partial_handlers["handlers"]["authentication"].pop()
        duplicated_handlers = copy.deepcopy(previous)
        duplicated_handlers["handlers"]["authentication"][-1] = \
            duplicated_handlers["handlers"]["authentication"][-2]
        reordered_handlers = copy.deepcopy(previous)
        reordered_handlers["handlers"]["authentication"][-4:] = reversed(
            reordered_handlers["handlers"]["authentication"][-4:]
        )
        wrong_type = copy.deepcopy(previous)
        wrong_type["handlers"]["authentication"][-2] = float(
            wrong_type["handlers"]["authentication"][-2]
        )
        old_modules_new_handlers = copy.deepcopy(previous)
        old_modules_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        new_modules_old_handlers = copy.deepcopy(current)
        new_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_COMPLETION_AUTHENTICATION_HANDLERS
        )

        for name, candidate in (
            ("partial-module", partial_module),
            ("wrong-module-set", wrong_module_pair),
            ("partial-handlers", partial_handlers),
            ("duplicate-handler", duplicated_handlers),
            ("reordered-handlers", reordered_handlers),
            ("wrong-handler-type", wrong_type),
            ("old-modules-new-handlers", old_modules_new_handlers),
            ("new-modules-old-handlers", new_modules_old_handlers),
        ):
            with self.subTest(name=name), self.assertRaises(binding.BindingError):
                binding._manifest_shape(candidate, previous_binding=True)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        result = self.call_install(current, current_raw)
        self.assertEqual(
            (result["module_count"], result["authentication_handler_count"]),
            (151, 205),
        )
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_contract_exhaustion_migrates_only_exact_118_module_172_handler_binding(self) -> None:
        current, current_raw = self.make_run("contract-exhaustion-current")
        previous, _ = self.make_run("contract-exhaustion-previous")
        previous["modules"] = {
            name: row for name, row in previous["modules"].items()
            if name in binding.PRE_CONTRACT_EXHAUSTION_MODULE_NAMES
        }
        previous["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous["modules"]), 118)
        self.assertEqual(len(previous["handlers"]["authentication"]), 172)
        self.assertEqual(
            tuple(previous["handlers"]["authentication"]),
            binding.CURRENT_AUTHENTICATION_HANDLERS[:172],
        )
        binding._manifest_shape(previous, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous)

        old_modules_new_handlers = copy.deepcopy(previous)
        old_modules_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )
        new_modules_old_handlers = copy.deepcopy(current)
        new_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        )
        unpublished_partial = copy.deepcopy(previous)
        module_name = next(iter(binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES))
        unpublished_partial["modules"][module_name] = current["modules"][module_name]
        unpublished_partial["handlers"]["authentication"].append(
            binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS[0]
        )
        partial_module_set = copy.deepcopy(current)
        for module_name in binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES:
            partial_module_set["modules"].pop(module_name)

        staged_shapes = []
        added_modules = sorted(binding.CURRENT_CONTRACT_EXHAUSTION_MODULE_NAMES)
        current_tail = binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        for module_count, handler_count in (
            (122, 178), (125, 181), (129, 183), (131, 184),
        ):
            staged = copy.deepcopy(previous)
            for module_name in added_modules[:module_count - 118]:
                staged["modules"][module_name] = current["modules"][module_name]
            staged["handlers"]["authentication"] = list(
                binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
                + current_tail[:handler_count - 172]
            )
            self.assertEqual(len(staged["modules"]), module_count)
            self.assertEqual(len(staged["handlers"]["authentication"]), handler_count)
            staged_shapes.append((f"unpublished-{module_count}-{handler_count}", staged))

        unpublished_133_185 = copy.deepcopy(current)
        for module_name in (
            "v5_server.business.h08_sdk_images",
            "v5_server.business.h08_oath_story_reads",
            "v5_server.business.h08_oath_story_read_rules",
            "v5_server.business.h08_backhome_details",
            "v5_server.business.h08_draw_details_rules",
            "v5_server.business.h08_canteen_dispatch_rules",
            *binding.CURRENT_SDK_PRODUCERS_MODULE_NAMES,
            *binding.CURRENT_COLLECTED_INTEGRATION_MODULE_NAMES,
            *binding.CURRENT_NORMAL_GUIDES_MODULE_NAMES,
            *binding.CURRENT_CANTEEN_BUSINESS_MODULE_NAMES,
        ):
            unpublished_133_185["modules"].pop(module_name)
        unpublished_133_185["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
            + binding.CURRENT_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS[:-1]
        )
        self.assertEqual((len(unpublished_133_185["modules"]),
                          len(unpublished_133_185["handlers"]["authentication"])),
                         (133, 185))
        staged_shapes.append(("unpublished-133-185", unpublished_133_185))

        crossed_modules_old_handlers = copy.deepcopy(current)
        crossed_modules_old_handlers["handlers"]["authentication"] = list(
            binding.PRE_CONTRACT_EXHAUSTION_AUTHENTICATION_HANDLERS
        )
        crossed_old_modules_new_handlers = copy.deepcopy(previous)
        crossed_old_modules_new_handlers["handlers"]["authentication"] = list(
            binding.CURRENT_AUTHENTICATION_HANDLERS
        )

        for name, candidate in (
            ("old-modules-new-handlers", old_modules_new_handlers),
            ("new-modules-old-handlers", new_modules_old_handlers),
            ("unpublished-partial-pair", unpublished_partial),
            ("partial-current-module-set", partial_module_set),
            ("crossed-modules-old-handlers", crossed_modules_old_handlers),
            ("crossed-old-modules-new-handlers", crossed_old_modules_new_handlers),
            *staged_shapes,
        ):
            for previous_binding in (False, True):
                with self.subTest(name=name, previous_binding=previous_binding), self.assertRaises(binding.BindingError):
                    binding._manifest_shape(candidate, previous_binding=previous_binding)

        self.previous_manifest = previous
        self.previous_manifest_raw = json_raw(previous)
        write_raw(
            Path(previous["cwd"]) / "binding/phase-manifest.json",
            self.previous_manifest_raw,
        )
        self._seed_data_files()
        save_before = self.store_path.read_bytes()
        result = self.call_install(current, current_raw)
        self.assertEqual(
            (result["module_count"], result["authentication_handler_count"]),
            (151, 205),
        )
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_weekly_reward_manifest_accepts_only_exact_historical_module_handler_tuples(self) -> None:
        current, _ = self.make_run("weekly-reward-current-contract")
        self.assertEqual(len(current["modules"]), 151)
        self.assertEqual(len(current["handlers"]["authentication"]), 205)
        binding._manifest_shape(current)
        binding._manifest_shape(current, previous_binding=True)

        previous_reward, _ = self.make_run("weekly-reward-previous-contract")
        previous_reward["modules"] = {name: row for name, row in previous_reward["modules"].items()
                                      if name in binding.PRE_SAMPLE_COMPLETION_MODULE_NAMES}
        previous_reward["handlers"]["authentication"] = list(
            binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous_reward["modules"]), 93)
        self.assertEqual(len(previous_reward["handlers"]["authentication"]), 142)
        binding._manifest_shape(previous_reward, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous_reward)

        previous_reset, _ = self.make_run("weekly-reset-previous-contract")
        previous_reset["modules"] = {name: row for name, row in previous_reset["modules"].items()
                                     if name in binding.PRE_SAMPLE_COMPLETION_MODULE_NAMES}
        previous_reset["handlers"]["authentication"] = list(
            binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS
        )
        self.assertEqual(len(previous_reset["modules"]), 93)
        self.assertEqual(len(previous_reset["handlers"]["authentication"]), 140)
        binding._manifest_shape(previous_reset, previous_binding=True)
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(previous_reset)

        invalid_current_handlers = []
        reordered = list(binding.CURRENT_AUTHENTICATION_HANDLERS)
        reordered[-2:] = reversed(reordered[-2:])
        invalid_current_handlers.append(("reordered", reordered))

        replaced = list(binding.CURRENT_AUTHENTICATION_HANDLERS)
        replaced[-2] = 44029
        invalid_current_handlers.append(("replacement", replaced))

        duplicated = list(binding.CURRENT_AUTHENTICATION_HANDLERS)
        duplicated[-1] = duplicated[-2]
        invalid_current_handlers.append(("duplicate", duplicated))

        mixed = list(binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS)
        mixed[-1] = 44028
        invalid_current_handlers.append(("mixed-old-and-new", mixed))

        for name, handlers in invalid_current_handlers:
            with self.subTest(name=name):
                candidate, _ = self.make_run(f"weekly-reward-invalid-{name}")
                candidate["handlers"]["authentication"] = handlers
                with self.assertRaises(binding.BindingError):
                    binding._manifest_shape(candidate)
                with self.assertRaises(binding.BindingError):
                    binding._manifest_shape(candidate, previous_binding=True)

    def test_previous_binding_shape_accepts_only_the_known_historical_counts(self) -> None:
        binding._manifest_shape(self.previous_manifest, previous_binding=True)
        for module_count in (32, 33, 34, 38, 39, 44, 48, 50):
            for handler_count in (39, 41, 45, 46, 54, 57, 58, 59, 80, 81, 82, 83):
                if handler_count in (82, 83) and module_count != 50:
                    continue
                if module_count == 44 and handler_count not in (80, 81):
                    continue
                if module_count == 48 and handler_count != 81:
                    continue
                if module_count == 50 and handler_count not in (82, 83):
                    continue
                candidate, _ = self.make_run(f"historical-{module_count}-{handler_count}")
                candidate = self.as_legacy_previous(candidate)
                candidate["modules"] = {k:v for k,v in candidate["modules"].items() if k in binding.PRE_LOADOUT_MODULE_NAMES}
                if module_count == 44:
                    for module_name in (
                        "v5_server.business.h07_chips",
                        "v5_server.business.h07_chips_rules",
                        "v5_server.business.h07_station",
                        "v5_server.business.h07_station_rules",
                        "v5_server.business.h07_equipment_enchant",
                        "v5_server.business.h07_equipment_enchant_rules",
                    ):
                        candidate["modules"].pop(module_name)
                elif module_count == 48:
                    for module_name in (
                        "v5_server.business.h07_chips",
                        "v5_server.business.h07_chips_rules",
                    ):
                        candidate["modules"].pop(module_name)
                elif module_count != len(binding.PRE_LOADOUT_MODULE_NAMES):
                    while len(candidate["modules"]) > module_count:
                        candidate["modules"].pop(next(iter(candidate["modules"])))
                if handler_count != len(binding.PRE_BATTLE_AUTHENTICATION_HANDLERS):
                    candidate["handlers"]["authentication"] = (
                        list(binding.CURRENT_AUTHENTICATION_HANDLERS[:80]) if handler_count == 80
                        else list(binding.PRE_LOADOUT_AUTHENTICATION_HANDLERS) if handler_count == 83
                        else list(binding.PRE_INSTALL_AUTHENTICATION_HANDLERS) if handler_count == 82
                        else list(binding.PRE_CHIP_AUTHENTICATION_HANDLERS) if handler_count == 81
                        else list(range(20000, 20000 + handler_count))
                    )
                with self.subTest(modules=module_count, handlers=handler_count):
                    binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-bad-module-count")
        candidate = self.as_legacy_previous(candidate)
        for _ in range(3):
            candidate["modules"].pop(next(iter(candidate["modules"])))
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-44-wrong-module-set")
        candidate = self.as_legacy_previous(candidate)
        for module_name in (
            "v5_server.business.h07_chips",
            "v5_server.business.h07_chips_rules",
            "v5_server.business.h07_station",
            "v5_server.business.h07_station_rules",
            "v5_server.business.h07_equipment_enchant",
            "v5_server.business.h07_equipment_enchant_rules",
        ):
            candidate["modules"].pop(module_name)
        candidate["modules"]["v5_server.business.unapproved"] = copy.deepcopy(
            next(iter(candidate["modules"].values()))
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-48-wrong-module-set")
        candidate = self.as_legacy_previous(candidate)
        for module_name in (
            "v5_server.business.h07_chips",
            "v5_server.business.h07_chips_rules",
        ):
            candidate["modules"].pop(module_name)
        candidate["modules"]["v5_server.business.unapproved"] = copy.deepcopy(
            next(iter(candidate["modules"].values()))
        )
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-48-wrong-handler-set")
        candidate = self.as_legacy_previous(candidate)
        for module_name in (
            "v5_server.business.h07_chips",
            "v5_server.business.h07_chips_rules",
        ):
            candidate["modules"].pop(module_name)
        candidate["handlers"]["authentication"] = list(
            binding.PRE_CHIP_AUTHENTICATION_HANDLERS
        )
        candidate["handlers"]["authentication"][-1] = 13061
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-gear-wrong-handler-set")
        candidate = self.as_legacy_previous(candidate)
        candidate["handlers"]["authentication"] = list(binding.CURRENT_AUTHENTICATION_HANDLERS[:80])
        candidate["handlers"]["authentication"][-1] = 30005
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        candidate, _ = self.make_run("historical-bad-handler-count")
        candidate = self.as_legacy_previous(candidate)
        candidate["handlers"]["authentication"] = list(range(20000, 20038))
        with self.assertRaises(binding.BindingError):
            binding._manifest_shape(candidate, previous_binding=True)

        save_before = self.store_path.read_bytes()
        while len(self.previous_manifest["modules"]) > 39:
            self.previous_manifest["modules"].pop(next(iter(self.previous_manifest["modules"])))
        self.previous_manifest["handlers"]["authentication"] = binding.CURRENT_AUTHENTICATION_HANDLERS[:57]
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("authentication-handler-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

        self.previous_manifest["handlers"]["authentication"] = binding.CURRENT_AUTHENTICATION_HANDLERS[:58]
        self.previous_manifest_raw = json_raw(self.previous_manifest)
        write_raw(Path(self.previous_manifest["cwd"]) / "binding/phase-manifest.json", self.previous_manifest_raw)
        self._seed_data_files()
        current, raw = self.make_run("one-key-upgrade")
        result = self.call_install(current, raw)
        self.assertEqual(result["authentication_handler_count"], 205)
        self.assertEqual(result["module_count"], 151)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        backup = Path(current["cwd"]) / "previous-client-binding" / binding.MANIFEST_NAME
        self.assertEqual(backup.read_bytes(), self.previous_manifest_raw)

    def test_strict_json_rejects_duplicate_nonfinite_and_out_of_range_values(self) -> None:
        for raw in (
            b'{"value":1,"value":2}',
            b'{"value":NaN}',
            b'{"value":9223372036854775808}',
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(binding.BindingError) as caught:
                    binding._strict_json(raw, 128, "test-json-invalid")
                self.assertEqual(caught.exception.code, "test-json-invalid")

    def test_invalid_template_guard_missing_config_and_manifest_drift_do_not_write_data(self) -> None:
        cases = []

        run, raw = self.make_run("invalid-template")
        template = json.loads(self.template_raw)
        template["port"] = 9999
        cases.append((run, raw, json_raw(template), self.guard_hashes, "plan-template-drift"))

        run, raw = self.make_run("invalid-guard")
        bad_guards = dict(self.guard_hashes)
        bad_guards["h07-content-config-v5.json"] = "0" * 64
        cases.append((run, raw, self.template_raw, bad_guards, "guard-template-mismatch"))

        run, raw = self.make_run("missing-config")
        missing = json.loads(json.dumps(run))
        missing_config = self.asset_root / "missing-settings-config.json"
        missing["artifacts"]["settings_store_config"]["path"] = str(missing_config)
        missing_raw = json_raw(missing)
        write_raw(Path(missing["cwd"]) / "binding" / "phase-manifest.json", missing_raw)
        cases.append((missing, missing_raw, self.template_raw, self.guard_hashes, "file-unavailable"))

        run, raw = self.make_run("manifest-drift")
        disk_manifest = Path(run["cwd"]) / "binding" / "phase-manifest.json"
        write_raw(disk_manifest, raw + b" ")
        cases.append((run, raw, self.template_raw, self.guard_hashes, "manifest-drift"))

        for index, (manifest, manifest_raw, template_raw, guards, code) in enumerate(cases):
            with self.subTest(index=index):
                before = self.data_snapshot()
                with self.assertRaises(binding.BindingError) as caught:
                    self.call_install(
                        manifest,
                        manifest_raw,
                        f"123e4567-e89b-42d3-a456-4266141740{20 + index:02d}",
                        template_raw,
                        guards,
                    )
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(self.data_snapshot(), before)

    def test_replace_failure_rolls_back_manifest_and_existing_shared_config(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-v2.json", "7" * 64
        )
        manifest, manifest_raw = self.make_run(
            "replace-failure", alternate_config_path, alternate_config_raw
        )
        before = self.data_snapshot()
        old_shared_config = before[binding.SETTINGS_CONFIG_NAME]
        original_replace = binding.os.replace

        def fail_plan_replace(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                raise OSError("injected replacement failure")
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=fail_plan_replace):
            with self.assertRaises(binding.BindingError) as caught:
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174030")
        self.assertEqual(caught.exception.code, "install-failed")
        after = self.data_snapshot()
        self.assertEqual(after, before)
        self.assertEqual(after[binding.SETTINGS_CONFIG_NAME], old_shared_config)
        backup = Path(manifest["cwd"]) / "previous-client-binding"
        self.assertEqual((backup / binding.SETTINGS_CONFIG_NAME).read_bytes(), old_shared_config)
        self.assertEqual((backup / f"save-{self.store_path.name}").read_bytes(), self.store_path.read_bytes())
        self.assertTrue(list(Path(manifest["cwd"]).glob("client-binding-failure-*.json")))

    def test_keyboard_interrupt_rolls_back_and_propagates(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-interrupt.json", "9" * 64
        )
        manifest, manifest_raw = self.make_run(
            "replace-interrupt", alternate_config_path, alternate_config_raw
        )
        before = self.data_snapshot()
        save_before = self.store_path.read_bytes()
        original_replace = binding.os.replace

        def interrupt_plan_replace(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                raise KeyboardInterrupt
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=interrupt_plan_replace):
            with self.assertRaises(KeyboardInterrupt):
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174032")

        self.assertEqual(self.data_snapshot(), before)
        self.assertEqual(self.store_path.read_bytes(), save_before)
        self.assertTrue(list(Path(manifest["cwd"]).glob("client-binding-failure-*.json")))

    def test_rollback_preserves_an_external_data_update(self) -> None:
        alternate_config_path, alternate_config_raw = self.make_settings_config(
            "settings-config-v3.json", "8" * 64
        )
        manifest, manifest_raw = self.make_run(
            "external-update", alternate_config_path, alternate_config_raw
        )
        external_manifest = b'{"external_update":true}\n'
        original_replace = binding.os.replace

        def external_change_then_fail(source, destination):
            if Path(destination).name == binding.PLAN_NAME:
                write_raw(self.data_root / binding.MANIFEST_NAME, external_manifest)
                raise OSError("injected concurrent DATA update")
            return original_replace(source, destination)

        with patch.object(binding.os, "replace", side_effect=external_change_then_fail):
            with self.assertRaises(binding.BindingError):
                self.call_install(manifest, manifest_raw, "123e4567-e89b-42d3-a456-426614174031")
        self.assertEqual((self.data_root / binding.MANIFEST_NAME).read_bytes(), external_manifest)
        self.assertEqual((self.data_root / binding.PLAN_NAME).read_bytes(), self.template_raw)
        self.assertEqual(
            (self.data_root / binding.SETTINGS_CONFIG_NAME).read_bytes(), self.default_config_raw
        )
        self.assertEqual(self.store_path.read_bytes(), json_raw({"format_version": 7, "revision": 9021, "values": {}}))


if __name__ == "__main__":
    unittest.main()
