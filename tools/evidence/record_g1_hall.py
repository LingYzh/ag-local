#!/usr/bin/env python3
"""Create a redacted, read-only G1 hall evidence summary for the 2026-10-18 runs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EXPECTED_PROFILE_SHA256 = "d03dcaa6873d27f615366e6de73cf06c5d6d1142e4780bbb456b6357b14f1641"
EXPECTED_BASE_MANIFEST_SHA256 = "4c6b0dc5d2b72d25eb805c0f870d945a16e1d2bb7d8d8cea05e764792123cdc9"
EXPECTED_SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
EXPECTED_MISSING_REPORT_SHA256 = "d719ee8cd7fdcbc26a66bc23c38082fcf9328310f34a48a49f7647b43f78f736"
RUNS = (
    {
        "run_id": "0f73f3cc-6d1c-4873-951e-f5398f001df5",
        "instance": "8dc287e5-3489-41ae-9274-45ebb9416267",
    },
    {
        "run_id": "719280db-35f0-4375-9747-4d35f6445acc",
        "instance": "26f75191-7cb3-4257-ac34-69439ab5e220",
    },
)
EXPECTED_UI_ASAR_SHA256 = "7e1dd33bf7a290cbe948875e8e898f6cbbb54c38fa2a5bf2a3efb0bbc4893d3d"
CURRENT_UI_ASAR_SHA256 = "3439924b116c5a80fed13847f4b0e218ea4252d41afa6316f37992cb274ea971"
BASELINE_VERIFICATION_SHA256 = "0605bd87ea6cfacfbdff5015956027563f768ad7e2054574f871a7342673750e"


class EvidenceError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_fingerprint(items: list[tuple[str, str]]) -> str:
    body = "".join(f"{name}\0{digest.lower()}\n" for name, digest in sorted(items))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"Cannot read JSON metadata: {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise EvidenceError(f"Expected JSON object: {path.name}")
    return value


def safe_ref(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return f"external-private/{path.name}"


def require_file(path: Path, label: str) -> str:
    if not path.is_file():
        raise EvidenceError(f"Required evidence file is missing ({label}): {path}")
    return sha256_file(path)


def verify_declared_file(entry: Any, workspace: Path, label: str) -> tuple[str, str]:
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not isinstance(entry.get("sha256"), str):
        raise EvidenceError(f"Malformed bound file entry: {label}")
    path = Path(entry["path"])
    if not path.is_absolute():
        path = workspace / path
    current = require_file(path, label)
    if current.lower() != entry["sha256"].lower():
        raise EvidenceError(f"Bound file hash mismatch: {label}")
    return current, safe_ref(path, workspace)


def report_hash(path: Path) -> str:
    return require_file(path, path.name)


def collect_runtime(manifest: dict[str, Any], workspace: Path) -> dict[str, Any]:
    runtime = manifest.get("runtime")
    if not isinstance(runtime, dict):
        raise EvidenceError("Approved manifest has no runtime object")
    lock_sha, _ = verify_declared_file(runtime.get("lock"), workspace, "runtime lock")
    runtime_entries: list[tuple[str, str]] = []
    files = runtime.get("files")
    if not isinstance(files, list):
        raise EvidenceError("Approved manifest runtime files must be a list")
    for index, entry in enumerate(files):
        current, _ = verify_declared_file(entry, workspace, f"runtime file {index}")
        runtime_entries.append((str(index), current))
    executable_sha, _ = verify_declared_file(runtime.get("executable"), workspace, "runtime executable")
    return {
        "lock_sha256": lock_sha,
        "file_count": len(runtime_entries),
        "files_fingerprint_sha256": canonical_fingerprint(runtime_entries),
        "executable_sha256": executable_sha,
    }


def collect_modules(manifest: dict[str, Any], workspace: Path) -> dict[str, Any]:
    modules = manifest.get("modules")
    if not isinstance(modules, dict):
        raise EvidenceError("Approved manifest has no module map")
    entries: list[tuple[str, str]] = []
    for name, entry in modules.items():
        current, _ = verify_declared_file(entry, workspace, f"module {name}")
        entries.append((name, current))
    return {
        "count": len(entries),
        "source_fingerprint_sha256": canonical_fingerprint(entries),
    }


def collect_bound_artifacts(manifest: dict[str, Any], workspace: Path) -> dict[str, str]:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        raise EvidenceError("Approved manifest has no artifact map")
    result: dict[str, str] = {}
    for name in ("schema", "content_config", "seed", "login_plan", "settings_store_config"):
        entry = artifacts.get(name)
        digest, _ = verify_declared_file(entry, workspace, f"artifact {name}")
        result[name] = digest
    return result


def input_verification_mode(observation: dict[str, Any]) -> str:
    legacy_key = "critical_original_and_clone_inputs_verified"
    clone_key = "critical_clone_inputs_verified"
    declared_keys = sorted(
        key for key in observation if key.startswith("critical_") and key.endswith("_inputs_verified")
    )
    if declared_keys not in ([legacy_key], [clone_key]):
        raise EvidenceError("Native observation has an unknown or ambiguous protected-input verification shape")
    if legacy_key in observation and observation[legacy_key] is True:
        return "historical-original-and-clone"
    if clone_key in observation and observation[clone_key] is True:
        return "clone-only"
    raise EvidenceError("Native observation does not confirm its declared protected-input verification")


def collect_protected_inputs(observations: list[dict[str, Any]], clone_root: Path, original_root: Path | None) -> dict[str, Any]:
    if len(observations) != 2:
        raise EvidenceError("Exactly two native observations are required")
    verification_modes = [input_verification_mode(observation) for observation in observations]
    reports = [observation.get("critical_client_inputs") for observation in observations]
    if any(not isinstance(items, list) or len(items) != 5 for items in reports):
        raise EvidenceError("Native observation does not contain exactly five protected input hashes")
    first = {str(item.get("Path")): str(item.get("SHA", "")).lower() for item in reports[0] if isinstance(item, dict)}
    second = {str(item.get("Path")): str(item.get("SHA", "")).lower() for item in reports[1] if isinstance(item, dict)}
    if first != second or len(first) != 5 or any(not digest for digest in first.values()):
        raise EvidenceError("Protected input records differ between native runs")

    records = []
    for relative, expected in sorted(first.items()):
        rel_path = Path(relative)
        clone_path = clone_root / rel_path
        clone_actual = require_file(clone_path, f"protected clone input {clone_path.name}")
        if clone_actual.lower() != expected:
            raise EvidenceError(f"Current protected clone input hash mismatch: {clone_path.name}")
        record: dict[str, Any] = {
            "name": rel_path.name,
            "recorded_sha256": expected,
            "current_clone_sha256": clone_actual,
            "clone_matches": True,
        }
        if original_root is not None:
            original_path = original_root / rel_path
            original_actual = require_file(original_path, f"protected original input {original_path.name}")
            if original_actual.lower() != expected:
                raise EvidenceError(f"Current protected original input hash mismatch: {original_path.name}")
            record["current_original_sha256"] = original_actual
            record["original_matches"] = True
        records.append(record)

    return {
        "count": len(records),
        "records": records,
        "startup_verification_modes": verification_modes,
        "startup_clone_verified_both_runs": True,
        "startup_original_and_clone_verified_both_runs": all(
            mode == "historical-original-and-clone" for mode in verification_modes
        ),
        "current_original_root_rechecked": original_root is not None,
        "current_clone_root_rechecked": True,
    }


def build_report(workspace: Path, lab_root: Path, profile_path: Path, output_path: Path, original_client_root: Path | None,
                 launch_verification: Path | None = None) -> dict[str, Any]:
    workspace = workspace.resolve()
    lab_root = lab_root.resolve()
    profile_path = profile_path.resolve()
    output_path = output_path.resolve()
    profile = read_json(profile_path)
    profile_sha = report_hash(profile_path)
    if profile_sha != EXPECTED_PROFILE_SHA256:
        raise EvidenceError("Current service profile does not match the approved fingerprint")

    approved = profile.get("approved_manifest")
    if not isinstance(approved, dict) or not isinstance(approved.get("path"), str):
        raise EvidenceError("Profile has no approved manifest reference")
    manifest_path = Path(approved["path"])
    if not manifest_path.is_absolute():
        manifest_path = workspace / manifest_path
    manifest_sha = report_hash(manifest_path)
    if approved.get("sha256", "").lower() != EXPECTED_BASE_MANIFEST_SHA256 or manifest_sha != EXPECTED_BASE_MANIFEST_SHA256:
        raise EvidenceError("Approved base manifest hash does not match profile declaration and expected fingerprint")
    manifest = read_json(manifest_path)

    modules = collect_modules(manifest, workspace)
    if modules["count"] != 32:
        raise EvidenceError("Approved base manifest no longer contains the expected 32 modules")
    runtime = collect_runtime(manifest, workspace)
    artifacts = collect_bound_artifacts(manifest, workspace)
    if artifacts["schema"] != EXPECTED_SCHEMA_SHA256:
        raise EvidenceError("Approved schema hash changed")

    launch_files = profile.get("launch_files")
    if not isinstance(launch_files, dict) or len(launch_files) != 7:
        raise EvidenceError("Profile must declare exactly seven launch files")
    launch_records = []
    prior_launch_hashes = {}
    if launch_verification is not None:
        if report_hash(launch_verification) != BASELINE_VERIFICATION_SHA256:
            raise EvidenceError("Prior read-only verification is not the fixed root-reviewed baseline")
        baseline = read_json(launch_verification)
        fingerprint = baseline.get("service_fingerprint", {})
        if baseline.get("passed") is not True or fingerprint.get("profile_sha256") != profile_sha:
            raise EvidenceError("Prior verification does not describe this historical profile")
        prior_launch_hashes = {row["path"]: row["sha256"] for row in fingerprint.get("launch_files", [])}
        if prior_launch_hashes != launch_files:
            raise EvidenceError("Prior verification launch inventory differs from the historical profile")
    for relative, expected in sorted(launch_files.items()):
        path = workspace / relative
        current = require_file(path, f"launch file {relative}")
        if current.lower() != str(expected).lower():
            if relative != "tools/lab/start-client-initialization-login.ps1" or prior_launch_hashes.get(relative) != expected:
                raise EvidenceError(f"Current launch file hash mismatch: {relative}")
            launch_records.append({"path": relative, "sha256": expected,
                "verification": "fixed prior read-only measurement; source subsequently extended for desktop launch",
                "measurement_report_sha256": BASELINE_VERIFICATION_SHA256,
                "current_source_claimed_as_native_tested": False})
        else:
            launch_records.append({"path": relative.replace("\\", "/"), "sha256": current, "verification": "current file hash"})

    run_records: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    for specification in RUNS:
        run_id = specification["run_id"]
        instance = specification["instance"]
        log_dir = lab_root / "logs" / "5.3.1-307-321" / f"initialization-login-{run_id}"
        private_dir = profile_path.parent / f"initialization-login-manual-{instance}"
        controller_path = private_dir / "controller-report.json"
        receipt_path = private_dir / "client-binding-receipt.json"
        observation_path = log_dir / "client-observation.json"
        helper_path = log_dir / "helper-status.json"
        events_path = private_dir / "service-events.jsonl"
        controller = read_json(controller_path)
        receipt = read_json(receipt_path)
        observation = read_json(observation_path)
        helper = read_json(helper_path)
        observations.append(observation)

        controller_sha = report_hash(controller_path)
        receipt_sha = report_hash(receipt_path)
        observation_sha = report_hash(observation_path)
        helper_sha = report_hash(helper_path)
        events_sha = report_hash(events_path)
        with events_path.open("r", encoding="utf-8") as event_stream:
            service_events = [json.loads(line) for line in event_stream if line.strip()]
        lifecycle_events = [event for event in service_events if event.get("event") in ("ready", "stopped")]
        event_count = len(service_events)
        checks = {
            "controller_passed": controller.get("passed") is True,
            "controller_instance_matches": controller.get("instance") == instance,
            "receipt_hash_matches_controller": controller.get("binding_receipt_sha256") == receipt_sha,
            "receipt_instance_matches": receipt.get("instance") == instance,
            "receipt_manifest_matches_controller": receipt.get("manifest_sha256") == controller.get("manifest_sha256"),
            "client_instance_matches_controller": observation.get("probe_instance") == instance,
            "client_manifest_matches_controller": observation.get("probe_manifest_sha256") == controller.get("manifest_sha256"),
            "client_run_id_matches": observation.get("run_id") == run_id,
            "same_profile": controller.get("profile_sha256") == profile_sha,
            "desktop_controller_mode": controller.get("controller_mode") == "desktop",
            "graceful_exit_zero": controller.get("graceful_shutdown_exit_code") == 0 and helper.get("helper_exit_code") == 0,
            "no_forced_termination": controller.get("forced_termination") is False,
            "zero_service_stderr": controller.get("service_stderr_bytes") == 0,
            "listener_released": controller.get("listener_closed_by_exclusive_bind") is True,
            "shutdown_requested": controller.get("shutdown_requested") is True,
            "service_ready_and_stopped_identity": (
                sum(event.get("event") == "ready" for event in lifecycle_events) == 1
                and sum(event.get("event") == "stopped" for event in lifecycle_events) == 1
                and all(event.get("instance") == instance
                        and (event.get("event") != "ready" or event.get("manifest_sha256") == controller.get("manifest_sha256"))
                        for event in lifecycle_events)
            ),
            "clone_inputs_verified_at_start": input_verification_mode(observation) in (
                "historical-original-and-clone", "clone-only"
            ),
            "network_guard_verified": observation.get("network_guard_verified") is True,
            "module_and_handler_counts": receipt.get("module_count") == 32 and receipt.get("authentication_handler_count") == 39,
            "settings_store_config_matches_approved_base": receipt.get("settings_store_config_sha256") == artifacts["settings_store_config"],
        }
        if not all(checks.values()):
            failed = ", ".join(name for name, passed in checks.items() if not passed)
            raise EvidenceError(f"Per-run binding/lifecycle verification failed for {instance}: {failed}")

        run_records.append({
            "run_id": run_id,
            "instance": instance,
            "client_started_utc": observation.get("client_start_utc"),
            "controller_mode": controller.get("controller_mode"),
            "profile_sha256": controller.get("profile_sha256"),
            "service_manifest_sha256": controller.get("manifest_sha256"),
            "probe_manifest_sha256": observation.get("probe_manifest_sha256"),
            "protected_input_verification_mode": input_verification_mode(observation),
            "original_inputs_verified_at_start": input_verification_mode(observation) == "historical-original-and-clone",
            "controller_report": {
                "path": f"private-evidence/initialization-login-manual-{instance}/controller-report.json",
                "sha256": controller_sha,
                "receipt_sha256": receipt_sha,
            },
            "client_observation": {
                "path": f"lab-logs/5.3.1-307-321/initialization-login-{run_id}/client-observation.json",
                "sha256": observation_sha,
                "helper_status_sha256": helper_sha,
                "profile_probe_sha256": report_hash(log_dir / "profile-probe.json"),
                "cache_verification_sha256": report_hash(log_dir / "cache-verification.json"),
            },
            "service_event_log": {
                "path": f"private-evidence/initialization-login-manual-{instance}/service-events.jsonl",
                "sha256": events_sha,
                "line_count": event_count,
            },
            "binding": {
                "receipt_plan_sha256": receipt.get("plan_sha256"),
                "settings_store_config_sha256": receipt.get("settings_store_config_sha256"),
                "save_revision": receipt.get("save_revision"),
                "save_sha256": receipt.get("save_sha256"),
                "save_unchanged_during_binding": receipt.get("save_unchanged") is True,
                "module_count": receipt.get("module_count"),
                "authentication_handler_count": receipt.get("authentication_handler_count"),
            },
            "client_bindings": {
                "schema_sha256": observation.get("schema_sha256"),
                "content_config_sha256": observation.get("content_config_sha256"),
                "seed_sha256": observation.get("seed_sha256"),
                "login_plan_sha256": observation.get("login_plan_sha256"),
            },
            "shutdown": {
                "graceful_exit_code": controller.get("graceful_shutdown_exit_code"),
                "service_stderr_bytes": controller.get("service_stderr_bytes"),
                "listener_released": controller.get("listener_closed_by_exclusive_bind"),
                "forced_termination": controller.get("forced_termination"),
            },
            "checks": checks,
        })

    shared_fields = ("schema_sha256", "content_config_sha256", "seed_sha256", "login_plan_sha256")
    shared_bindings = {field: observations[0].get(field) for field in shared_fields}
    if any(observations[1].get(field) != observations[0].get(field) for field in shared_fields):
        raise EvidenceError("Native run schema/content/seed/login-plan bindings differ")
    if any(shared_bindings[name] != artifacts[artifact] for name, artifact in (
        ("schema_sha256", "schema"),
        ("content_config_sha256", "content_config"),
        ("seed_sha256", "seed"),
        ("login_plan_sha256", "login_plan"),
    )):
        raise EvidenceError("Native run binding does not match the approved base manifest artifact")

    clone_root = lab_root / "clients" / "5.3.1-307-321"
    protected_inputs = collect_protected_inputs(observations, clone_root, original_client_root)

    missing_path = workspace / "docs/refactor/validation/h04-h06/missing-resources-76.json"
    missing_sha = report_hash(missing_path)
    if missing_sha != EXPECTED_MISSING_REPORT_SHA256:
        raise EvidenceError("76-item missing-resource report changed from the reviewed source")
    missing = read_json(missing_path)
    if len(missing.get("records", [])) != 76:
        raise EvidenceError("76-item missing-resource report no longer contains 76 records")
    if missing.get("phase_relevance") != "unknown" or any(
        record.get("phaseAssessment", {}).get("hall") != "unknown"
        or record.get("phaseAssessment", {}).get("sdk") != "unknown"
        or record.get("phaseAssessment", {}).get("startup") != "unknown"
        for record in missing["records"]
    ):
        raise EvidenceError("Missing-resource unknown assessments changed")

    desktop_report_path = workspace / "docs/refactor/validation/h08/desktop-control-01.json"
    desktop_report = read_json(desktop_report_path)
    desktop_package_sha = desktop_report.get("package", {}).get("asar_sha256")
    if desktop_package_sha != EXPECTED_UI_ASAR_SHA256:
        raise EvidenceError("Contemporaneous desktop package report no longer identifies the reviewed ASAR")
    migration_path = workspace / "docs/refactor/validation/h08/lingyzh-migration-01.json"
    migration = read_json(migration_path)
    if migration.get("package", {}).get("asarSha256") != CURRENT_UI_ASAR_SHA256:
        raise EvidenceError("Current UI migration package fingerprint changed")

    script_sha = sha256_file(Path(__file__).resolve())
    result = {
        "format_version": 1,
        "recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "passed": True,
        "g1_passed": True,
        "scope": "5.3.1 / app 307 / resource 321 native hall, implemented role detail flows and persisted settings/rewards only",
        "user_acceptance": {
            "confirmed_by": "user in this conversation",
            "visible_interactive_hall_and_implemented_flows": "confirmed for both native rounds",
            "relogin_and_service_restart_persistence": "user confirmed acceptable; no numeric re-comparison requested",
            "intermittent_login_view_404": "user confirmed it does not block the main flow; retained as unassigned observation",
            "not_automatically_inferred_from_report_flags": True,
        },
        "archive_script": {
            "path": safe_ref(Path(__file__).resolve(), workspace),
            "sha256": script_sha,
            "read_only": True,
            "starts_services_or_clients": False,
            "writes_saves": False,
        },
        "evidence_roots": {
            "private_profile_and_controller_reports": safe_ref(profile_path, workspace).rsplit("/", 1)[0],
            "native_client_reports": "<lab-root>/logs/5.3.1-307-321",
            "isolated_client_clone": "<lab-root>/clients/5.3.1-307-321",
        },
        "service_fingerprint": {
            "profile_sha256": profile_sha,
            "approved_base_manifest": {
                "path": safe_ref(manifest_path, workspace),
                "declared_sha256": approved.get("sha256"),
                "current_sha256": manifest_sha,
                "verified": True,
            },
            "modules": modules,
            "runtime_summary": runtime,
            "launch_files": launch_records,
            "prior_launch_measurement": None if launch_verification is None else {
                "report": safe_ref(launch_verification, workspace), "sha256": BASELINE_VERIFICATION_SHA256,
                "limitation": "This is an immutable earlier measurement, not retained full bytes of the old launcher; the new desktop extension has separate acceptance evidence.",
            },
            "base_artifacts": artifacts,
            "settings_store_config_sha256": artifacts["settings_store_config"],
        },
        "native_runs": run_records,
        "shared_client_business_bindings": shared_bindings,
        "protected_inputs": protected_inputs,
        "missing_resources": {
            "report": "docs/refactor/validation/h04-h06/missing-resources-76.json",
            "report_sha256": missing_sha,
            "input_report_sha256": missing.get("input_report_sha256"),
            "index_sha256": missing.get("index_sha256"),
            "count": len(missing["records"]),
            "bytes": sum(int(record["declaredSizeBytes"]) for record in missing["records"]),
            "phase_assessment": "unknown for startup, SDK and hall for every item",
            "limitation": "Only resources touched by the confirmed hall flow are covered; no claim that all 76 items are optional or that the full client resource set is complete.",
        },
        "desktop_package_context": {
            "contemporaneous_asar_sha256": desktop_package_sha,
            "evidence_report": "docs/refactor/validation/h08/desktop-control-01.json",
            "per_instance_asar_binding": False,
            "limitation": "Both controller reports record controller_mode=desktop but contain no desktop executable/ASAR hash. This records the package verified in the contemporaneous desktop report without claiming an exact per-instance package receipt.",
            "later_ui_only_package_sha256": migration.get("package", {}).get("asarSha256"),
            "later_package_native_round_claimed": False,
        },
        "error_observations": {
            "login_view_404": "unassigned; current evidence does not establish an HTTP status line or a service request failure; user confirms main flow unaffected",
            "static_client_observation_acceptance_flags": "not treated as runtime failure; report fields are statically preset and user acceptance is recorded separately",
        },
        "g1_criteria": [
            {"id": 1, "passed": True, "evidence": ["service_fingerprint", "native_runs", "protected_inputs", "missing_resources"], "limitation": "Unknown/unreached resources remain unknown; no whole-resource completeness claim."},
            {"id": 2, "passed": True, "evidence": ["native_runs", "user_acceptance"], "limitation": "Acceptance is user-confirmed for the implemented scope; static report flags are not used as a substitute."},
            {"id": 3, "passed": True, "evidence": ["native_runs", "user_acceptance"], "limitation": "Visible/interactive stable hall is user-confirmed; the intermittent login-view 404 remains unassigned."},
            {"id": 4, "passed": True, "evidence": ["native_runs", "user_acceptance"], "limitation": "User confirms persistence; save snapshots advanced from revision 92 to 104, so snapshots are not described as byte-identical."},
            {"id": 5, "passed": True, "evidence": ["protected_inputs"], "limitation": (
                "Both the explicitly supplied original root and isolated clone were rehashed for the five protected inputs; startup verification modes are recorded per run; no whole-client completeness claim."
                if original_client_root is not None else
                "Current isolated clone was rehashed; startup verification modes are recorded per run, and no current original-root rehash was requested."
            )},
            {"id": 6, "passed": True, "evidence": ["native_runs", "error_observations"], "limitation": "404 text is not counted as an HTTP request failure without a parsed status/request association; failures outside hall scope remain out of claim."},
            {"id": 7, "passed": True, "evidence": ["service_fingerprint", "native_runs", "shared_client_business_bindings"], "limitation": "Per-instance manifest hashes differ as expected for per-instance bindings; both resolve to the same approved profile/base, with identical module inventory fingerprint and core business artifact hashes."},
        ],
    }
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--lab-root", type=Path, default=Path(r"D:\ag-local-lab"))
    parser.add_argument(
        "--profile",
        type=Path,
        default=Path(r"D:\ag-local\qa\h05\local-token-login-20261014-a\manual-service-profile-v1.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "docs/refactor/validation/h08/g1-hall-01.json",
    )
    parser.add_argument(
        "--launch-verification", type=Path,
        help="Fixed earlier read-only measurement for the subsequently changed client launcher only",
    )
    parser.add_argument(
        "--original-client-root",
        type=Path,
        default=None,
        help="Optional explicitly verified original client root; no directory search is performed.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = build_report(args.workspace, args.lab_root, args.profile, args.output, args.original_client_root, args.launch_verification)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, args.output)
    except (EvidenceError, OSError) as exc:
        print(f"G1 evidence archive stopped: {exc}", file=sys.stderr)
        return 2
    print(f"G1 evidence report written: {args.output}")
    print(f"Report SHA-256: {sha256_file(args.output)}")
    print("Read-only input verification passed; no service, client, or save was opened for writing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
