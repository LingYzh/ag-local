from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from tools.lab import run_local_service as service
from tools.lab import local_service_binding


INSTANCE = "123e4567-e89b-42d3-a456-426614174000"
MANIFEST_HASH = "a" * 64
FALSE_FLAGS = {
    "sdk_passed": False,
    "business_passed": False,
    "business_acceptance": False,
    "hall_passed": False,
}


def _event(name, **overrides):
    value = {
        "event": name,
        "instance": INSTANCE,
        "manifest_sha256": MANIFEST_HASH,
        "mode": service.MODE,
        "capabilities": list(service.CAPABILITIES),
        **FALSE_FLAGS,
    }
    value.update(overrides)
    return value


class FakeInput:
    def __init__(self):
        self.lines = []
        self.closed = False

    def write(self, value):
        self.lines.append(value)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self):
        self.stdin = FakeInput()
        self.stdout = io.StringIO()
        self.returncode = None
        self.wait_called = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.wait_called = True
        self.returncode = 0
        return 0

    def kill(self):
        raise AssertionError("kill must never be used")

    def terminate(self):
        raise AssertionError("terminate must never be used")


class RunLocalServiceTests(unittest.TestCase):
    def test_owned_prepare_errors_are_bounded_exceptions(self):
        with self.assertRaisesRegex(service.ServiceError, '^startup-preparation-invalid$'):
            service._OwnedParser().error('private detailed parser input')

    def test_owned_failure_exits_without_waiting_for_open_parent_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / 'profile.json'
            profile.write_text('{}', encoding='ascii')
            child = subprocess.Popen([sys.executable, '-I', '-B', str(REPOSITORY_ROOT / 'tools/lab/run_local_service.py'),
                                      '--profile', str(profile), '--desktop-control', INSTANCE],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                self.assertEqual(child.wait(timeout=8), 1)
                output = child.stdout.read()
                self.assertIn(b'"kind":"failure"', output)
                self.assertEqual(child.stderr.read(), b'')
            finally:
                child.stdin.close()
                if child.poll() is None:
                    child.wait(timeout=8)
                child.stdout.close()
                child.stderr.close()

    def test_large_seed_json_uses_explicit_artifact_limit(self):
        from tools.lab import run_sdk_initialization_login as controller
        raw = b'{"seed":"' + b'x' * controller.MAX_TOKEN_RESPONSE_BYTES + b'"}'
        with self.assertRaises(controller.ControllerError):
            controller._strict_json(raw)
        self.assertEqual(len(controller._strict_json(raw, controller.MAX_INITIALIZATION_ARTIFACT_BYTES)['seed']),
                         controller.MAX_TOKEN_RESPONSE_BYTES)
    def test_initialization_runner_pins_current_admission_modules_and_handler_order(self):
        from tools.lab import run_sdk_initialization_login as controller
        from v5_server.business.h06_local_login import _validated_manifest_binding
        from v5_server.business.h07_local_initialization import STAGE_CONTRACT

        controller._validate_module_contract()
        with self.assertRaisesRegex(ValueError, 'h06-context-invalid'):
            _validated_manifest_binding(None, STAGE_CONTRACT)
        self.assertEqual(len(controller.MODULE_PATHS), 411)
        self.assertEqual(controller.AUTHENTICATION_HANDLERS[-134:], (
            75006, 75010, 75012, 89018, 89030, 89434, 89804,
            89016, 89022, 89028, 89034, 89432, 89436, 89802, 89806,
            89014, 89026, 89036, 89038, 89438, 88212, 23012, 12030, 89702, 89704, 89706, 89708, 89002, 89004, 89006, 89008, 84332, 84334,
            89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89138, 89142, 89144, 89146, 89148,
            85000, 85010, 85012, 85014, 85016, 85018, 85020, 85022, 85024, 85026, 85028, 85036, 85038, 58198, 32058, 32068, 32070, 32122, 32124, 32126, 32128, 32130, 79602, 28820, 28822, 28830, 28832, 28834, 32134, 13042,
            89602, 89604, 89606, 89608, 89610, 89612, 89616, 89618, 89620, 89622, 89624, 89626, 89628,
            32040, 32060, 32064, 32112, 32206, 32208,
            83003, 83005, 83007, 83009, 83011, 83013, 83018, 83022, 83024, 83040, 83126, 59016, 59018, 59020, 59022, 59024, 58040, 58142, 58144, 58146, 58174, 58024, 62012, 62016, 62020, 76152, 76154, 58154, 58192, 68152, 68186, 64078, 64084, 58116, 58108, 58120, 63006,
        ))
        self.assertEqual(set(controller.MODULE_PATHS), local_service_binding.CORE_SQLITE_MODULE_NAMES)
        self.assertEqual(controller.MODULE_PATHS['v5_server.business.h09_birthday_mail'],
                         'v5_server/business/h09_birthday_mail.py')
        self.assertEqual(len(local_service_binding.CURRENT_SQLITE_MODULE_NAMES), 162)
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h07_hero_star_rules"],
                         "v5_server/business/h07_hero_star_rules.py")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h08_hero_trial"],
                         "v5_server/business/h08_hero_trial.py")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h07_hero_fragment_exchange"],
                         "v5_server/business/h07_hero_fragment_exchange.py")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h07_trust_exchange"],
                         "v5_server/business/h07_trust_exchange.py")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h07_weapon_modules"],
                         "v5_server/business/h07_weapon_modules.py")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h07_servant_exchange"],
                         "v5_server/business/h07_servant_exchange.py")
        for name in ("h08_idol_pve", "h08_idol_score",
                     "h08_canteen_claim", "h08_canteen_claim_rules",
                     "h08_canteen_dispatch_rules", "h08_normal_guides",
                     "h08_normal_guides_rules", "h08_canteen_business",
                     "h08_canteen_business_rules"):
            self.assertEqual(controller.MODULE_PATHS[f"v5_server.business.{name}"],
                             f"v5_server/business/{name}.py")
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[197:],
                         (58102, 12012, 58104, 58114, 58106, 58100, 58012, 58138))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[:147],
                         local_service_binding.PRE_EVIDENCE_AUTHENTICATION_HANDLERS)
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[147:172],
                         (14012, 30006, 50014, 13018, 14032, 73010, 14118, 46032, 14116, 46030,
                          20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[151], 14032)
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[152], 73010)
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[153:157], (14118, 46032, 14116, 46030))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[157:172],
                         (20020, 15012, 14112, 14114, 15022, 58218, 52022, 58126, 58200, 88312, 30018, 17028, 17030, 34116, 13024))
        previous_modules = list(controller.MODULE_PATHS)[:86]
        previous_handlers = local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[:130]
        self.assertEqual(
            controller.MODULE_PATHS.get("v5_server.business.h08_captured_selections"),
            "v5_server/business/h08_captured_selections.py",
        )
        self.assertEqual(
            controller.MODULE_PATHS.get("v5_server.business.h08_profile"),
            "v5_server/business/h08_profile.py",
        )
        self.assertEqual(
            previous_modules[-4],
            "v5_server.business.h08_story_chat",
        )
        self.assertEqual(
            previous_modules[-3],
            "v5_server.business.h08_hall_interaction",
        )
        self.assertEqual(previous_modules[-2], "v5_server.business.h08_mail_catalog")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h08_mail_catalog"],
                         "v5_server/business/h08_mail_catalog.py")
        self.assertEqual(previous_modules[-1], "v5_server.business.h08_item_use")
        self.assertEqual(controller.MODULE_PATHS["v5_server.business.h08_item_use"],
                         "v5_server/business/h08_item_use.py")
        self.assertEqual(
            controller.MODULE_PATHS["v5_server.business.h08_gm"],
            "v5_server/business/h08_gm.py",
        )
        self.assertEqual(
            controller.MODULE_PATHS["v5_server.business.h08_story_chat"],
            "v5_server/business/h08_story_chat.py",
        )
        self.assertEqual(
            controller.MODULE_PATHS["v5_server.business.h08_hall_interaction"],
            "v5_server/business/h08_hall_interaction.py",
        )
        self.assertEqual(controller.CAPTURED_SELECTION_AUTHENTICATION_HANDLERS, (44016, 44024))
        for name in ('h08_equip_battle_rules', 'h08_equip_battles', 'h08_joint_rotation'):
            self.assertEqual(controller.MODULE_PATHS[f'v5_server.business.{name}'],
                             f'v5_server/business/{name}.py')
        self.assertEqual(previous_handlers[-14:-7],
                         (32012, 32014, 32032, 32034, 32114, 32116, 32120))
        self.assertEqual(previous_handlers[-7:-4],
                         (32038, 32056, 19034))
        self.assertEqual(len(previous_handlers), 130)
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS.count(32054), 1)
        self.assertEqual(previous_handlers[-4:],
                         (91002, 91006, 91014, 91016))

        self.assertEqual(local_service_binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS[130:],
                         (16012, 16018, 53004, 53006, 45202, 45104, 45102, 45112, 20014, 20016))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[140:142], (45204, 45106))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[142:147],
                         (44028, 44030, 18034, 16016, 16020))
        self.assertEqual(len(local_service_binding.PRE_WEEKLY_RESET_AUTHENTICATION_HANDLERS), 140)
        self.assertEqual(len(local_service_binding.PRE_WEEKLY_REWARD_AUTHENTICATION_HANDLERS), 142)
        self.assertEqual(len(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS), 205)
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[172:186],
                         (34012, 34118, 71116, 44014, 44032, 15020, 73022, 52016,
                          52018, 73018, 59004, 60054, 68156, 14510))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[186:189],
                         (58002, 58058, 63000))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[189:194],
                         (58054, 12024, 58010, 58180, 58216))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[194:197],
                         (58018, 58164, 58186))
        self.assertEqual(local_service_binding.CURRENT_AUTHENTICATION_HANDLERS[:194],
                         local_service_binding.PRE_SDK_PRODUCERS_AUTHENTICATION_HANDLERS)
        self.assertEqual(list(controller.MODULE_PATHS)[142:151], [
            'v5_server.business.h08_idol_pve',
            'v5_server.business.h08_idol_score',
            'v5_server.business.h08_canteen_claim',
            'v5_server.business.h08_canteen_claim_rules',
            'v5_server.business.h08_canteen_dispatch_rules',
            'v5_server.business.h08_normal_guides',
            'v5_server.business.h08_normal_guides_rules',
            'v5_server.business.h08_canteen_business',
            'v5_server.business.h08_canteen_business_rules',
        ])
        self.assertEqual(list(controller.MODULE_PATHS)[135:151], [
            'v5_server.business.h08_backhome_details',
            'v5_server.business.h08_draw_details_rules',
            'v5_server.business.h08_hero_choice_rules',
            'v5_server.business.h08_hero_choice',
            'v5_server.business.h08_unclaimed_tips',
            'v5_server.business.h08_dorm_layout',
            'v5_server.business.h08_sdk_images',
            'v5_server.business.h08_idol_pve',
            'v5_server.business.h08_idol_score',
            'v5_server.business.h08_canteen_claim',
            'v5_server.business.h08_canteen_claim_rules',
            'v5_server.business.h08_canteen_dispatch_rules',
            'v5_server.business.h08_normal_guides',
            'v5_server.business.h08_normal_guides_rules',
            'v5_server.business.h08_canteen_business',
            'v5_server.business.h08_canteen_business_rules',
        ])
        self.assertEqual(list(controller.MODULE_PATHS)[86:118], [
            'v5_server.business.' + name for name in (
                'h08_draw_queries', 'h08_achievement_rules', 'h08_achievement',
                'h08_weekly_mode_rules', 'h08_weekly_modes',
                'h08_daily_shop_rules', 'h08_daily_shop',
                'h08_configured_shop_rules', 'h08_configured_shop',
                'h08_item_grant_rules', 'h08_item_grants',
                'h08_polyhedron_redpoint', 'h07_hero_star_rules', 'h08_hero_trial',
                'h07_hero_fragment_exchange', 'h07_trust_exchange',
                'h07_weapon_modules', 'h07_servant_exchange',
                'h08_shop_read_marks', 'h08_transition', 'h08_transition_rules',
                'h08_dorm_preferences', 'h08_item_exchange', 'h08_race_collect',
                'h08_race_collect_rules',
                'h08_dance_sequences', 'h08_rogue_collection', 'h08_letter_read_marks', 'h08_accumulate_sign', 'h08_month_card_tip', 'h08_equipment_decompose', 'h08_equipment_decompose_rules')])
        self.assertEqual(list(controller.MODULE_PATHS)[118:135], [
            'v5_server.business.' + name for name in (
                'h08_recharge_rewards', 'h08_recharge_rewards_rules',
                'h08_weekly_read_marks', 'h08_diamond_exchange',
                'h08_relation_story_rewards', 'h08_relation_story_reward_rules',
                'h08_loading_preferences', 'h08_combo_skill_upgrade',
                'h08_combo_skill_upgrade_rules', 'h08_newbie_level_rewards',
                'h08_newbie_level_reward_rules', 'h08_activity_point_rewards',
                'h08_activity_point_reward_rules', 'h08_skin_story_rewards',
                'h08_skin_story_reward_rules', 'h08_oath_story_reads',
                'h08_oath_story_read_rules')])
        for name in list(controller.MODULE_PATHS)[86:]:
            self.assertEqual(controller.MODULE_PATHS[name], name.replace('.', '/') + '.py')

    def test_stale_navigation_template_is_rejected_before_service_start(self):
        artifacts = {role: {"sha256": "a" * 64}
                     for role in local_service_binding.ROLE_HEALTH}
        template = {field: "a" * 64 for field in local_service_binding.ROLE_HEALTH.values()}
        template["settings_store_config_sha256"] = "b" * 64
        service._validate_client_template_artifacts(template, {"artifacts": artifacts})
        template["navigation_catalog_sha256"] = "c" * 64
        with self.assertRaisesRegex(service.ServiceError, "client-template-artifact-mismatch"):
            service._validate_client_template_artifacts(template, {"artifacts": artifacts})

    def test_bounded_read_accepts_exact_limit_and_rejects_oversize_or_metadata_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.bin"
            path.write_bytes(b"fixed-input")
            self.assertEqual(service._read(path, 11), b"fixed-input")
            with self.assertRaisesRegex(service.ServiceError, "input-size-or-drift"):
                service._read(path, 10)
            actual = path.stat()
            changed = SimpleNamespace(st_size=actual.st_size + 1, st_mtime_ns=actual.st_mtime_ns)
            with patch.object(service.os, "fstat", side_effect=[actual, changed]):
                with self.assertRaisesRegex(service.ServiceError, "input-size-or-drift"):
                    service._read(path, 11)

    def test_json_rejects_duplicate_keys_nonfinite_numbers_and_bad_utf8(self):
        cases = (
            (b'{"token":"first","token":"dummy-secret"}', "duplicate-json-key"),
            (b'{"value":NaN}', "invalid-json-number"),
            (b'{"value":\xff}', "invalid-json"),
        )
        for raw, code in cases:
            with self.subTest(code=code), self.assertRaises(service.ServiceError) as caught:
                service._json(raw)
            self.assertEqual(str(caught.exception), code)

    def test_verified_file_rejects_hash_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approved.json"
            path.write_bytes(b'{"approved":true}')
            spec = {"path": str(path), "sha256": hashlib.sha256(b"different").hexdigest()}
            with self.assertRaises(service.ServiceError) as caught:
                service._verified(spec)
            self.assertEqual(str(caught.exception), "approved-file-changed")

    def test_startup_timings_record_only_stage_metadata(self):
        token = "dummy-private-token-value"
        with tempfile.TemporaryDirectory(prefix="timing-private-path-") as directory:
            output = Path(directory) / token
            output.mkdir()
            path = output / "startup-timings.json"
            self.assertTrue(service._record_startup_timings(
                path, service.time.monotonic() - 0.01,
                {"load_profile": 2, "prepare": 3, "phase_start": 4, "health": token,
                 "binding": 6, "preview": 7, "private": token},
                "binding"))
            raw = path.read_text(encoding="utf-8")
            value = json.loads(raw)

        self.assertEqual(value["format_version"], 1)
        self.assertEqual(value["failed_stage"], "binding")
        self.assertEqual(set(value["durations_ms"]), set(service.STARTUP_TIMING_STAGES))
        self.assertIsNone(value["durations_ms"]["health"])
        self.assertEqual(value["durations_ms"]["preview"], 7)
        self.assertGreaterEqual(value["durations_ms"]["total"], 0)
        self.assertNotIn(token, raw)
        self.assertNotIn("timing-private-path-", raw)

    def test_launcher_preview_uses_winps_environment_without_changing_parent(self):
        preview = {"mode": "Preview", "plan_valid": True, "static_bindings_verified": True,
                   "listeners_available": True, "service_health_verified": True,
                   "client_started": False, "helper_started": False, "credentials_requested": False}
        with patch.dict(service.os.environ, {"PSModulePath": "powershell-7-only", "KEEP_ME": "unchanged"}), \
                patch.object(service.subprocess, "run", return_value=SimpleNamespace(
                    returncode=0, stdout=json.dumps(preview))) as invoke:
            service._preview_launcher()
            child_environment = invoke.call_args.kwargs["env"]
            self.assertFalse(any(name.casefold() == "psmodulepath" for name in child_environment))
            self.assertEqual(child_environment["KEEP_ME"], "unchanged")
            self.assertEqual(service.os.environ["PSModulePath"], "powershell-7-only")

    def test_run_forwards_runtime_from_verified_approval_to_prepare(self):
        from tools.lab import local_service_binding as binding_helper
        from tools.lab import run_sdk_initialization_login as controller

        approved_runtime = {"approved": "runtime-marker"}
        profile = {"ttl_seconds": 30, "guard_hashes": {}, "store_path": "unused-store"}
        approved = {"runtime": approved_runtime, "listeners": []}
        prepared = {
            "manifest": {"listeners": []},
            "binding": {"sha256": MANIFEST_HASH, "path": "D:/unused-manifest.json"},
            "seed": SimpleNamespace(seed_id="synthetic-seed"),
            "initialization_plan": SimpleNamespace(close=lambda: None),
        }
        prepare_calls = []
        observed_status = []
        records = []

        class StubPhase:
            def __init__(self, *_args):
                self.process = SimpleNamespace(poll=lambda: None)
                self.verified = False
                self.stopped = False

            def start(self):
                pass

            def health(self, _seed_id):
                pass

            def status(self):
                observed_status.append(True)

            def close(self):
                self.stopped = True

        def make_arguments(_profile, _approved, _template, output):
            return SimpleNamespace(output=output)

        def prepare(args, _parser, *, approved_runtime=None):
            prepare_calls.append(approved_runtime)
            args.output.mkdir()
            return prepared

        def enqueue_stop(commands):
            commands.put("status")
            commands.put("stop")

        clock = [0]

        def elapsed_hours():
            clock[0] += 7200
            return clock[0]

        with tempfile.TemporaryDirectory() as directory:
            with (patch.object(service, "PRIVATE_ROOT", Path(directory)),
                  patch.object(service, "load_profile", return_value=(profile, approved, b"{}", "b" * 64)),
                  patch.object(service, "assert_ports_free"),
                  patch.object(service, "owner_lock", return_value=contextlib.nullcontext()),
                  patch.object(service, "build_arguments", side_effect=make_arguments),
                  patch.object(service, "_read", return_value=b"manifest"),
                  patch.object(service, "_verified", return_value=b"guard"),
                  patch.object(service, "_preview_launcher"),
                  patch.object(service, "_input_commands", side_effect=enqueue_stop),
                  patch.object(service, "_write_record", side_effect=lambda path, row: records.append(row)),
                  patch.object(service.time, "monotonic", side_effect=elapsed_hours),
                  patch.object(service, "_record_startup_timings", return_value=True),
                  patch.object(service, "OwnedPhase", StubPhase),
                  patch.object(controller, "_validate_module_contract"),
                  patch.object(controller, "_prepare", side_effect=prepare),
                  patch.object(binding_helper, "validate_prepared_manifest"),
                  patch.object(binding_helper, "install_client_binding", return_value={} ),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(service.run(Path("unused-profile.json")), 0)

        self.assertEqual(prepare_calls, [approved_runtime])
        self.assertEqual(observed_status, [True])
        self.assertTrue(all(row["expires_utc"] is None for row in records))
        self.assertTrue(all(row["ttl_seconds"] is None for row in records))

    def test_startup_cleanup_receipt_precedes_failure_without_ready(self):
        from tools.lab import local_service_binding as binding_helper
        from tools.lab import run_sdk_initialization_login as controller
        listeners = [{"capability": name, "address": "127.0.0.1", "port": 20000 + i}
                     for i, name in enumerate(("sdk", "gateway", "authentication", "battle_udp"))]
        for kind, exit_code in (("admission-rejected-no-listener", 1), ("verified-phase-shutdown", 0)):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                records = []
                class Desktop:
                    owner = INSTANCE
                    def progress(self, stage): records.append(("progress", stage))
                    def check_parent(self): pass
                    def send(self, event, **kwargs): records.append((event, kwargs)); return True
                class Phase:
                    def __init__(self, *_args):
                        self.process = SimpleNamespace(returncode=exit_code)
                        self.verified = kind == "verified-phase-shutdown"
                        self.stopped = self.verified
                    def start(self):
                        if not self.verified: raise service.ServiceError("owned-process-exited-before-signal")
                    def health(self, _seed): pass
                    def close(self): return kind
                approved_runtime = {"marker": "runtime"}
                profile = {"ttl_seconds": 30, "guard_hashes": {}, "store_path": "unused"}
                approved = {"runtime": approved_runtime, "listeners": listeners}
                prepared = {"manifest": {"listeners": listeners}, "binding": {"sha256": MANIFEST_HASH, "path": "unused"},
                            "seed": SimpleNamespace(seed_id="seed"), "initialization_plan": SimpleNamespace(close=lambda: None)}
                def prepare(args, _parser, *, approved_runtime=None):
                    args.output.mkdir(); (args.output / "service-stderr.txt").write_bytes(
                        b'{"event":"admission_failed","code":"MODULE_PATH_MISMATCH"}\n' if exit_code else b'')
                    return prepared
                with (patch.object(service, "PRIVATE_ROOT", Path(directory)),
                      patch.object(service, "load_profile", return_value=(profile, approved, b"{}", "b" * 64)),
                      patch.object(service, "assert_ports_free"),
                      patch.object(service, "owner_lock", return_value=contextlib.nullcontext()),
                      patch.object(service, "build_arguments", side_effect=lambda _p, _a, _t, out: SimpleNamespace(output=out)),
                      patch.object(service, "_write_record"), patch.object(service, "_read", return_value=b"manifest"), patch.object(service, "_verified", return_value=b"guard"),
                      patch.object(service, "_preview_launcher", side_effect=service.ServiceError("preview-failed")),
                      patch.object(service, "_record_startup_timings", return_value=True),
                      patch.object(service, "OwnedPhase", Phase), patch.object(controller, "_validate_module_contract"),
                      patch.object(controller, "_prepare", side_effect=prepare),
                      patch.object(binding_helper, "validate_prepared_manifest"),
                      patch.object(binding_helper, "install_client_binding", return_value={})):
                    with self.assertRaises(service.ServiceError): service.run(Path("unused"), desktop=Desktop())
                self.assertNotIn("ready", [event for event, _ in records])
                receipts = [row for event, row in records if event == "startup-cleaned"]
                self.assertEqual(len(receipts), 1)
                self.assertEqual(receipts[0]["cleanupKind"], kind)
                self.assertEqual(receipts[0]["phaseExitCode"], exit_code)
                self.assertEqual(receipts[0]["profileSha256"], "b" * 64)
                self.assertEqual(receipts[0]["manifestSha256"], MANIFEST_HASH)
                self.assertEqual(receipts[0]["listeners"], listeners)

    def test_busy_port_is_rejected_without_closing_external_socket(self):
        listener = socket.socket()
        try:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            with self.assertRaises(service.ServiceError) as caught:
                service.assert_ports_free([
                    {"capability": "sdk", "address": "127.0.0.1", "port": port}
                ])
            self.assertEqual(str(caught.exception), "service-port-in-use")
            self.assertNotEqual(listener.fileno(), -1)
            self.assertEqual(listener.getsockname(), ("127.0.0.1", port))
        finally:
            listener.close()

    def test_busy_battle_udp_port_is_checked_with_exclusive_datagram_bind(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            with self.assertRaises(service.ServiceError) as caught:
                service.assert_ports_free([
                    {"capability": "battle_udp", "address": "127.0.0.1", "port": port}
                ])
            self.assertEqual(str(caught.exception), "service-port-in-use")
            self.assertNotEqual(listener.fileno(), -1)
            self.assertEqual(listener.getsockname(), ("127.0.0.1", port))
        finally:
            listener.close()

    def test_current_readiness_capabilities_are_sorted_and_include_battle_udp(self):
        self.assertEqual(service.CAPABILITIES, sorted(service.CAPABILITIES))
        self.assertEqual(service.CAPABILITIES,
                         ["authentication", "battle_udp", "gateway", "sdk"])

    def test_owned_phase_accepts_exact_ready_and_status_identity(self):
        phase = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        phase.process = FakeProcess()
        phase.events.put(_event("ready"))
        phase.events.put(_event("status"))
        phase.events.put(_event("status"))
        self.assertEqual(phase.expect("ready"), _event("ready"))
        self.assertEqual(phase.expect("status"), _event("status"))
        self.assertEqual(phase.status(), _event("status"))
        self.assertEqual(json.loads(phase.process.stdin.lines[0])["command"], "status")

    def test_owned_phase_rejects_wrong_order_and_mismatched_contract(self):
        wrong_order = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        wrong_order.events.put(_event("status"))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_order.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-order-invalid")

        wrong_contract = service.OwnedPhase({}, {"sha256": MANIFEST_HASH}, Path("unused"), INSTANCE)
        wrong_contract.events.put(_event("ready", instance="123e4567-e89b-42d3-a456-426614174001"))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_contract.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-identity-invalid")

        wrong_contract.events.put(_event("ready", manifest_sha256="b" * 64))
        with self.assertRaises(service.ServiceError) as caught:
            wrong_contract.expect("ready")
        self.assertEqual(str(caught.exception), "private-lifecycle-contract-invalid")

    def test_close_checks_status_then_stopped_exit_eof_stderr_and_bind(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "service-stderr.txt").write_bytes(b"")
            process = FakeProcess()
            phase = service.OwnedPhase({"listeners": []}, {"sha256": MANIFEST_HASH}, output, INSTANCE)
            phase.process = process
            phase.process.stdout = io.StringIO(
                json.dumps(_event("status")) + "\n" + json.dumps(_event("stopped")) + "\n"
            )
            phase.stderr = (output / "service-stderr.txt").open("ab")
            phase.journal = io.StringIO()
            phase.verified = True
            phase.thread = threading.Thread(target=phase._pump)
            phase.thread.start()
            phase.thread.join(timeout=2)
            self.assertFalse(phase.thread.is_alive(), "event pump should finish at stdout EOF")
            with patch.object(service, "assert_ports_free") as bind_check:
                phase.close()

            commands = [json.loads(line)["command"] for line in process.stdin.lines]
            self.assertEqual(commands, ["status", "shutdown"])
            self.assertTrue(process.wait_called)
            self.assertFalse(phase.thread.is_alive())
            self.assertTrue(phase.stopped)
            self.assertEqual(process.returncode, 0)
            self.assertTrue(process.stdin.closed)
            self.assertEqual((output / "service-stderr.txt").stat().st_size, 0)
            bind_check.assert_called_once_with([])

    def test_admission_rejection_only_accepts_exact_drained_exited_evidence(self):
        payload = b'{"event":"admission_failed","code":"MODULE_PATH_MISMATCH"}\n'
        phase_rejection = json.dumps({"event": "phase_rejected", "instance": INSTANCE,
                                      "phase": "initialization", "code": "h05-local-mix-identity-window"},
                                     separators=(",", ":")).encode("utf-8") + b"\n"
        for label, stderr, stdout_count, exit_code, blocked, accepted in (
                ("valid", payload, 0, 1, False, True),
                ("phase-rejected", phase_rejection, 0, 1, False, True),
                ("phase-rejected-wrong-instance", phase_rejection.replace(INSTANCE.encode(), b"wrong-instance"), 0, 1, False, False),
                ("phase-rejected-wrong-phase", phase_rejection.replace(b"initialization", b"sdk"), 0, 1, False, False),
                ("phase-rejected-invalid-code", phase_rejection.replace(b"h05-local-mix-identity-window", b"not a code"), 0, 1, False, False),
                ("unknown", b'{"event":"admission_failed","code":"OTHER"}\n', 0, 1, False, False),
                ("extra-stderr", payload + b'extra\n', 0, 1, False, False),
                ("stdout", payload, 1, 1, False, False),
                ("wrong-exit", payload, 0, 2, False, False),
                ("occupied-port", payload, 0, 1, True, False)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                output = Path(directory)
                (output / "service-stderr.txt").write_bytes(stderr)
                phase = service.OwnedPhase({"listeners": [], "phase": "initialization"},
                                           {"sha256": MANIFEST_HASH}, output, INSTANCE)
                phase.process = FakeProcess(); phase.process.returncode = exit_code
                phase.stdout_line_count = stdout_count
                phase.thread = threading.Thread(target=lambda: None)
                phase.thread.start(); phase.thread.join()
                with patch.object(service, "assert_ports_free", side_effect=(service.ServiceError("port") if blocked else None)) as bind:
                    if accepted:
                        self.assertEqual(phase.close(), "admission-rejected-no-listener")
                        self.assertEqual(bind.call_count, 2)
                    else:
                        with self.assertRaises(service.ServiceError):
                            phase.close()

    def test_unfinished_stdout_reader_never_proves_admission_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "service-stderr.txt").write_bytes(b'{"event":"admission_failed","code":"MODULE_PATH_MISMATCH"}\n')
            phase = service.OwnedPhase({"listeners": []}, {"sha256": MANIFEST_HASH}, output, INSTANCE)
            phase.process = FakeProcess(); phase.process.returncode = 1
            phase.thread = SimpleNamespace(join=lambda **_kwargs: None, is_alive=lambda: True)
            with patch.object(service, "assert_ports_free") as bind:
                with self.assertRaisesRegex(service.ServiceError, "private-journal-not-finished"):
                    phase.close()
                bind.assert_not_called()

    def test_live_unverified_phase_never_proves_admission_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory); (output / "service-stderr.txt").write_bytes(b"")
            phase = service.OwnedPhase({"listeners": []}, {"sha256": MANIFEST_HASH}, output, INSTANCE)
            phase.process = FakeProcess()
            phase.thread = threading.Thread(target=lambda: None); phase.thread.start(); phase.thread.join()
            with patch.object(service, "assert_ports_free"):
                self.assertIsNone(phase.close())

    def test_main_generic_failure_hides_exception_text(self):
        token = "dummy-private-token-value"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["run_local_service.py", "--profile", "unused.json"]), \
                patch.object(service, "run", side_effect=RuntimeError(token)), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = service.main()
        self.assertEqual(result, 1)
        self.assertNotIn(token, stdout.getvalue() + stderr.getvalue())
        self.assertIn("RuntimeError", stderr.getvalue())
        self.assertIn("private run directory", stderr.getvalue())

    def test_main_service_error_prints_only_fixed_code(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["run_local_service.py", "--profile", "unused.json"]), \
                patch.object(service, "run", side_effect=service.ServiceError("approved-file-changed")), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = service.main()
        self.assertEqual(result, 1)
        self.assertEqual(stderr.getvalue(), "Local service unavailable: approved-file-changed.\n")

    def test_build_arguments_uses_only_approved_artifact_paths_and_has_prepare_contract(self):
        role_names = {
            "local_seed": "local_sdk_cache_seed", "token_response": "sdk_token_response",
            "mix_identity": "local_mix_identity", "session_config": "local_session_config",
            "certificate": "base_tls_certificate_pem", "private_key": "base_tls_private_key_pem",
            "base_response": "sdk_base_response", "open_certificate": "open_tls_certificate_pem",
            "open_private_key": "open_tls_private_key_pem", "update_response": "sdk_update_response",
            "resource_index": "sdk_resource_index",
            **{name: name for name in (
                "schema", "voice_package_list", "voice_hash_ja", "voice_hash_zh", "content_config",
                "seed", "login_plan", "settings_store_config", "navigation_catalog", "progression_catalog",
            )},
        }
        approved = {
            "artifacts": {
                role: {"path": f"D:/approved/{role}.dat", "sha256": "c" * 64}
                for role in set(role_names.values())
            },
            "listeners": [
                {"capability": "sdk", "port": 12001},
                {"capability": "gateway", "port": 12002},
                {"capability": "authentication", "port": 12003},
                {"capability": "battle_udp", "port": 12004},
            ],
        }
        profile = {"python": {"path": "D:/venv/python.exe", "sha256": "d" * 64}, "ttl_seconds": 900}
        template = {"certificate_der_sha256": "e" * 64, "open_certificate_der_sha256": "f" * 64}
        args = service.build_arguments(profile, approved, template, Path("D:/private/output"))

        prepare_paths = (
            "python", "output", "local_seed", "certificate", "private_key", "base_response",
            "open_certificate", "open_private_key", "update_response", "resource_index", "token_response",
            "mix_identity", "schema", "session_config", "voice_package_list", "voice_hash_ja",
            "voice_hash_zh", "content_config", "seed", "login_plan", "settings_store_config",
            "navigation_catalog", "progression_catalog",
        )
        for name in prepare_paths:
            with self.subTest(argument=name):
                self.assertTrue(hasattr(args, name))
        self.assertEqual(str(args.local_seed), "D:\\approved\\local_sdk_cache_seed.dat")
        self.assertEqual(str(args.python), "D:\\venv\\python.exe")
        self.assertEqual((args.port, args.gateway_port, args.game_port), (12001, 12002, 12003))
        self.assertEqual(args.battle_udp_port, 12004)
        self.assertEqual(args.mode, service.MODE)
        self.assertFalse(args.self_test)
        for name in (
            "python_sha256", "certificate_der_sha256", "open_certificate_der_sha256", "base_response_sha256",
            "update_response_sha256", "resource_index_sha256", "token_response_sha256", "mix_identity_sha256",
            "session_config_sha256", "content_config_sha256", "seed_sha256", "login_plan_sha256",
            "settings_store_config_sha256", "navigation_catalog_sha256", "progression_catalog_sha256",
        ):
            self.assertTrue(hasattr(args, name), name)


if __name__ == "__main__":
    unittest.main()
