from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
import hashlib
import json
import os
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
SAMPLING_SOURCE = ROOT / "tools/lab/start-official-sdk-sample.ps1"
ACL_CHECKER_SOURCE = ROOT / "tools/evidence/check_official_sample_acl.ps1"
PCAP_PARSER_SOURCE = ROOT / "tools/evidence/analyze_official_startup.py"
PUBLIC_OUTPUT = ROOT / "docs/refactor/validation/h04-h06/official-password-captcha-01.json"

EXPECTED_LOG_BYTES = 233542
EXPECTED_LOG_SHA256 = "d27fe4558d53426ced6e0fe6c5beba218f289535e7606afa684fea9bc7a92e35"
EXPECTED_LOG_LF = 5120
EXPECTED_PCAP_BYTES = 18619712
EXPECTED_PCAP_SHA256 = "753d38f7891a120688f7d85c1af43aeba8e21bc8c58b3f275f4bd6f458f40df7"
EXPECTED_INPUTS = {
    "AetherGazer.exe": ("client_executable",),
    "GameAssembly.dll": ("game_assembly",),
    "UnityPlayer.dll": ("unity_player",),
    r"AetherGazer_Data\il2cpp_data\Metadata\global-metadata.dat": ("il2cpp_metadata",),
    r"AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys": ("streaming_asset",),
}

class ValidationFailure(Exception):
    pass

def require(condition: bool, label: str) -> None:
    if not condition:
        raise ValidationFailure(label)

def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def parse_object_at(lines: list[str], line_number: int):
    line = lines[line_number - 1]
    start = line.find("{")
    require(start >= 0, "expected_json_object_missing")
    value, _ = json.JSONDecoder().raw_decode(line[start:])
    require(type(value) is dict, "expected_json_object_wrong_type")
    return value

def code_is(value, expected: str) -> bool:
    return type(value) is str and value == expected

def opaque_field(name: str, value, expected_length: int) -> dict:
    require(type(value) is str, "opaque_field_not_string")
    require(len(value) == expected_length, "opaque_field_length_mismatch")
    return {"name": name, "type": "string", "length": len(value)}

def parse_expected_manifest(script_text: str) -> dict[str, str]:
    marker = "$taskExpected = @{"
    start = script_text.find(marker)
    require(start >= 0, "source_manifest_missing")
    tail = script_text[start + len(marker):]
    end = tail.find("}\nforeach")
    require(end >= 0, "source_manifest_boundary_missing")
    pairs = re.findall(r"(?m)^\s*'([^']+)'='([0-9a-f]{64})'\s*$", tail[:end])
    manifest = {key.replace("/", "\\"): value for key, value in pairs}
    require(set(manifest) == set(EXPECTED_INPUTS), "source_manifest_key_set_mismatch")
    return manifest

def check_acl(acl_result_path: Path, checker_hash: str) -> dict:
    data = read_json(acl_result_path)
    require(data.get("checker_source_sha256") == checker_hash, "acl_checker_source_hash_mismatch")
    require(data.get("directory_acl_ok") is True, "private_directory_acl_failed")
    require(data.get("directory_ace_count") == 3, "private_directory_acl_count_mismatch")
    require(data.get("directory_reparse") is False, "private_directory_reparse_point")
    require(data.get("sid_values_exported") is False, "sid_export_flag_mismatch")
    require(data.get("allowed_principal_classes") == ["current_user", "SYSTEM", "Administrators"], "acl_principal_class_mismatch")
    file_rows = data.get("files")
    require(type(file_rows) is list and len(file_rows) == 2, "private_file_acl_rows_mismatch")
    by_name = {row.get("file"): row for row in file_rows if type(row) is dict}
    require(set(by_name) == {"capture.json", "Player.log"}, "private_file_acl_names_mismatch")
    for row in by_name.values():
        require(row.get("ok") is True and row.get("ace_count") == 3 and row.get("reparse") is False, "private_file_acl_failed")
    require(data.get("output_contains_paths") is False, "acl_output_path_flag_mismatch")
    return {
        "verified": True,
        "directory_inheritance_protected": True,
        "allowed_principal_classes": ["current_user", "SYSTEM", "Administrators"],
        "directory_ace_count": 3,
        "capture_json_and_player_log_inherit_same_allowlist": True,
        "sid_values_exported": False,
        "reparse_points_found": False,
    }

def validate_capture_sources(capture: dict, script_hash: str, script_text: str, original_root: Path, clone_root: Path) -> list[dict]:
    require(capture.get("format_version") == 1, "capture_format_version_mismatch")
    require(capture.get("mode") == "official_sdk_sample", "capture_mode_mismatch")
    require(capture.get("purpose") == "password-captcha", "capture_purpose_mismatch")
    require(capture.get("manual_password_login_allowed") is True, "capture_purpose_flag_mismatch")
    require(capture.get("normal_official_profile") is True, "capture_profile_flag_mismatch")
    require(capture.get("raw_log_private") is True, "capture_privacy_flag_mismatch")
    require(capture.get("laboratory_acceptance") is False, "capture_acceptance_flag_mismatch")
    require(capture.get("automatic_termination") is False, "capture_termination_flag_mismatch")
    require(capture.get("network_or_trust_changes") is False, "capture_network_flag_mismatch")
    require(capture.get("client_started") is True, "capture_client_start_flag_mismatch")
    require(type(capture.get("observational_pid")) is int, "capture_pid_metadata_missing")
    require(capture.get("source_sha256") == script_hash, "capture_source_hash_mismatch")

    manifest = parse_expected_manifest(script_text)
    source_inputs = capture.get("source_inputs")
    require(type(source_inputs) is dict and len(source_inputs) == 5, "capture_input_count_mismatch")
    normalized_inputs = {str(key).replace("/", "\\"): value for key, value in source_inputs.items()}
    require(set(normalized_inputs) == set(EXPECTED_INPUTS), "capture_input_key_set_mismatch")

    rows = []
    for relative, (role,) in EXPECTED_INPUTS.items():
        recorded = normalized_inputs[relative]
        require(type(recorded) is str and re.fullmatch(r"[0-9a-f]{64}", recorded) is not None, "capture_input_hash_invalid")
        require(recorded == manifest[relative], "capture_input_does_not_match_bound_source")
        original_path = original_root / Path(relative)
        clone_path = clone_root / Path(relative)
        require(original_path.is_file() and clone_path.is_file(), "protected_input_missing")
        original_hash = hash_file(original_path)
        clone_hash = hash_file(clone_path)
        require(original_hash == recorded and clone_hash == recorded, "post_capture_original_clone_hash_mismatch")
        rows.append({
            "role": role,
            "sha256": recorded,
            "matches_capture_record": True,
            "matches_bound_sampling_manifest": True,
            "matches_current_original": True,
            "matches_current_clone": True,
            "verified_after_capture_read_only": True,
        })
    return rows

def pcap_scan(pcap_path: Path, prior_summary_path: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from tools.evidence.analyze_official_startup import PcapNGScanner, decode_tcp

    raw = pcap_path.read_bytes()
    require(len(raw) == EXPECTED_PCAP_BYTES, "pcap_size_mismatch")
    require(sha256_bytes(raw) == EXPECTED_PCAP_SHA256, "pcap_hash_mismatch")
    port_443 = 0
    plaintext_prefixes = 0

    def on_packet(record):
        nonlocal port_443, plaintext_prefixes
        decoded, _ = decode_tcp(record)
        if decoded is None:
            return
        if decoded["sport"] == 443 or decoded["dport"] == 443:
            port_443 += 1
            if decoded["payload"].startswith((b"GET ", b"POST ", b"HTTP/1.")):
                plaintext_prefixes += 1

    scan = PcapNGScanner(pcap_path).scan(on_packet)
    require(scan.complete and not scan.errors and not scan.truncated_records, "pcap_scan_incomplete")

    offset = 0
    endian = None
    secret_blocks = 0
    while offset < len(raw):
        block_type = raw[offset:offset + 4]
        if block_type == b"\x0a\x0d\x0d\x0a":
            magic = raw[offset + 8:offset + 12]
            require(magic in (b"\x4d\x3c\x2b\x1a", b"\x1a\x2b\x3c\x4d"), "pcap_section_endian_invalid")
            endian = "<" if magic == b"\x4d\x3c\x2b\x1a" else ">"
        require(endian is not None and offset + 8 <= len(raw), "pcap_block_header_invalid")
        kind, length = struct.unpack_from(endian + "II", raw, offset)
        require(length >= 12 and offset + length <= len(raw), "pcap_block_length_invalid")
        if kind == 10:
            secret_blocks += 1
        offset += length
    require(offset == len(raw), "pcap_block_framing_invalid")

    def local_time(ns: int) -> str:
        return datetime.fromtimestamp(ns / 1_000_000_000, timezone.utc).astimezone(timezone(timedelta(hours=8))).isoformat(timespec="microseconds")

    parser_hash = hash_file(PCAP_PARSER_SOURCE)
    result = {
        "bytes": len(raw),
        "sha256": sha256_bytes(raw),
        "packet_records": scan.packet_records,
        "scan_complete": True,
        "scan_errors": 0,
        "truncated_records": scan.truncated_records,
        "interfaces": len(scan.interfaces),
        "link_types": sorted({interface["linktype"] for interface in scan.interfaces}),
        "capture_start_utc_plus_8": local_time(scan.min_timestamp_ns),
        "capture_end_utc_plus_8": local_time(scan.max_timestamp_ns),
        "port_443_packet_records": port_443,
        "plaintext_http_prefix_records_on_443": plaintext_prefixes,
        "decryption_secrets_blocks": secret_blocks,
        "https_body_recovery_performed": False,
        "ip_mac_dns_payload_identity_exported": False,
        "parser_source_sha256": parser_hash,
        "python_version": sys.version.split()[0],
    }
    prior = read_json(prior_summary_path)
    compare_fields = {
        "pcap_bytes": result["bytes"],
        "pcap_sha256": result["sha256"],
        "packet_records": result["packet_records"],
        "scan_complete": result["scan_complete"],
        "scan_errors": result["scan_errors"],
        "truncated_records": result["truncated_records"],
        "interfaces": result["interfaces"],
        "link_types": result["link_types"],
        "capture_start_utc_plus_8": result["capture_start_utc_plus_8"],
        "capture_end_utc_plus_8": result["capture_end_utc_plus_8"],
        "port_443_packet_records": result["port_443_packet_records"],
        "http_plaintext_prefix_records_on_443": result["plaintext_http_prefix_records_on_443"],
        "decryption_secrets_blocks": result["decryption_secrets_blocks"],
        "https_body_recovery_performed": result["https_body_recovery_performed"],
        "ip_mac_dns_payload_identity_exported": result["ip_mac_dns_payload_identity_exported"],
        "parser_source_sha256": result["parser_source_sha256"],
        "python_version": result["python_version"],
    }
    require(all(prior.get(key) == value for key, value in compare_fields.items()), "pcap_rerun_prior_summary_mismatch")
    result["matches_prior_root_summary"] = True
    return result

def validate_public_report(report: dict) -> None:
    serialized = json.dumps(report, ensure_ascii=True, sort_keys=True)
    require(re.search(r"(?i)(?:[A-Z]:\\|\\\\[^\\]+\\)", serialized) is None, "public_report_contains_local_path")
    require(re.search(r"\bS-\d-\d+(?:-\d+)+\b", serialized) is None, "public_report_contains_sid")
    require(re.search(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", serialized, re.I) is None, "public_report_contains_uuid")
    forbidden_keys = {"errormessage", "errormsg", "password", "token", "phone", "cardno", "realname", "observational_pid"}
    def visit(value):
        if isinstance(value, dict):
            for key, child in value.items():
                require(str(key).lower() not in forbidden_keys, "public_report_contains_sensitive_key")
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(report)
    require(len(report["provenance"]["extractor_source_sha256"]) == 64, "extractor_source_hash_invalid")
    require(len(report["provenance"]["acl_checker_source_sha256"]) == 64, "acl_checker_source_hash_invalid")
    require("public_report_sha256" not in json.dumps(report.get("provenance", {})), "public_report_self_hash_present")
    require(len(report["provenance"]["source_inputs"]) == 5, "public_report_source_input_count_mismatch")
    player = report["player_log"]
    require(len(player["captcha_init_responses"]) == 2, "public_report_captcha_count_mismatch")
    for response in player["captcha_init_responses"]:
        for field in response["opaque_field_metadata"]:
            require(set(field) == {"name", "type", "length"}, "public_report_contains_captcha_value")
    for field in player["native_captcha_callback"]["fields"]:
        require(set(field) == {"name", "type", "length"}, "public_report_contains_callback_value")
    require(player["mix_login"]["error_message_exported"] is False, "public_report_error_message_flag_mismatch")
    require(player["real_name_flow"]["universal_requirement_inferred"] is False, "public_report_real_name_inference_flag_mismatch")
    require(report["pcap"]["decryption_secrets_blocks"] == 0 and report["pcap"]["https_body_recovery_performed"] is False, "public_report_pcap_limit_mismatch")
    require(any("pinned to this sample" in limit for limit in report["limits"]), "fixed_sample_limitation_missing")


def build(run: Path, pcap_path: Path, original_root: Path, clone_root: Path, acl_result_path: Path, prior_summary_path: Path) -> dict:
    log_path = run / "Player.log"
    capture_path = run / "capture.json"
    log_raw = log_path.read_bytes()
    require(len(log_raw) == EXPECTED_LOG_BYTES, "log_size_mismatch")
    require(sha256_bytes(log_raw) == EXPECTED_LOG_SHA256, "log_hash_mismatch")
    require(log_raw.count(b"\n") == EXPECTED_LOG_LF, "log_lf_count_mismatch")
    lines = [line.rstrip("\r") for line in log_raw.decode("utf-8").split("\n")]
    capture = read_json(capture_path)
    script_raw = SAMPLING_SOURCE.read_bytes()
    script_hash = sha256_bytes(script_raw)
    script_text = script_raw.decode("utf-8-sig")
    source_rows = validate_capture_sources(capture, script_hash, script_text, original_root, clone_root)
    checker_hash = hash_file(ACL_CHECKER_SOURCE)
    acl = check_acl(acl_result_path, checker_hash)

    local_zone = timezone(timedelta(hours=8))
    captured_at = datetime.fromisoformat(capture["created_utc"])
    require(captured_at.tzinfo is not None, "capture_timestamp_missing_timezone")
    sample_date = captured_at.astimezone(local_zone).date().isoformat()

    init_lines = []
    for line_number in (3945, 4205):
        outer = parse_object_at(lines, line_number)
        require(code_is(outer.get("errorCode"), "0"), "captcha_init_error_code_mismatch")
        data = outer.get("data")
        require(type(data) is dict, "captcha_init_data_missing")
        require(data.get("providerType") == "geetest_v3" and data.get("success") is True, "captcha_init_provider_or_success_mismatch")
        client = data.get("clientInitParam")
        require(type(client) is dict, "captcha_client_init_missing")
        require(client.get("success") is True and client.get("newFailback") is True and client.get("offline") is False, "captcha_client_init_flags_mismatch")
        opaque = [
            opaque_field("captchaId", client.get("captchaId"), 32),
            opaque_field("challenge", client.get("challenge"), 32),
            opaque_field("geetestUserId", client.get("geetestUserId"), 32),
        ]
        init_lines.append({
            "line": line_number,
            "error_code": "0",
            "error_code_type": "string",
            "provider_type": "geetest_v3",
            "outer_success": True,
            "client_init_success": True,
            "new_failback": True,
            "offline": False,
            "opaque_field_metadata": opaque,
            "opaque_values_exported": False,
        })

    callback = parse_object_at(lines, 3963)
    callback_fields = []
    for field_name, field_length in (("geetest_challenge", 34), ("geetest_validate", 32), ("geetest_seccode", 39)):
        callback_fields.append(opaque_field(field_name, callback.get(field_name), field_length))

    line_for_url = lines[3951 - 1]
    url_match = re.search(r"https://webstatic\.ys4fun\.com/[^\s\"<>]+", line_for_url)
    require(url_match is not None, "captcha_web_url_missing")
    safe_url = urlsplit(url_match.group(0).rstrip(",);"))
    query_keys = sorted({key for key, _ in parse_qsl(safe_url.query, keep_blank_values=True)})
    require(safe_url.hostname == "webstatic.ys4fun.com" and safe_url.path == "/gameweb/prod/geetest.html", "captcha_web_url_target_mismatch")
    require(query_keys == ["captchaId", "challenge", "success"], "captcha_web_query_key_set_mismatch")

    password_response = parse_object_at(lines, 4047)
    require(code_is(password_response.get("errorCode"), "0"), "password_api_response_code_mismatch")
    mix_response = parse_object_at(lines, 4434)
    require(code_is(mix_response.get("errorCode"), "52015"), "mix_response_code_mismatch")
    mix_data_present = mix_response.get("data") is not None
    require(not mix_data_present, "mix_success_data_unexpected")

    gateway_marker = any("GateWayLogin" in line for line in lines)
    require(not gateway_marker, "gateway_login_marker_unexpected")
    require(any("GetCaptchaInitData" in line for line in lines), "captcha_request_marker_missing")
    require(any("LoginByPwd" in line for line in lines), "password_request_marker_missing")
    require("NotifyEXEExit" in lines[4764 - 1], "notify_exit_line_marker_mismatch")

    pcap = pcap_scan(pcap_path, prior_summary_path)
    report = {
        "format_version": 1,
        "sample": {
            "sample_date_utc_plus_8": sample_date,
            "capture_purpose": "official_password_captcha",
            "client_profile": "normal_official_profile",
            "user_operated_password_login": True,
            "user_reported_normal_client_login_completed": True,
            "user_reported_additional_real_name_authentication": True,
            "capture_client_started": True,
            "laboratory_acceptance": False,
        },
        "provenance": {
            "sampling_source_sha256": script_hash,
            "extractor_source_sha256": hash_file(Path(__file__)),
            "acl_checker_source_sha256": checker_hash,
            "capture_source_binding_verified": True,
            "source_inputs": source_rows,
            "post_capture_recheck": "read_only",
            "private_run_acl": acl,
        },
        "player_log": {
            "bytes": len(log_raw),
            "sha256": sha256_bytes(log_raw),
            "physical_lf_count": log_raw.count(b"\n"),
            "line_numbering": "UTF-8 decode followed by split('\\n'); one-based physical LF lines",
            "captcha_init_responses": init_lines,
            "captcha_web_page": {
                "line": 3951,
                "host": "webstatic.ys4fun.com",
                "path": "/gameweb/prod/geetest.html",
                "query_keys": query_keys,
                "query_values_exported": False,
            },
            "native_captcha_callback": {
                "line": 3963,
                "fields": callback_fields,
                "opaque_values_exported": False,
            },
            "password_login": {
                "request_log_line": 4025,
                "response_line": 4047,
                "response_error_code": "0",
                "response_error_code_type": "string",
                "request_body_fields_exported": False,
            },
            "real_name_flow": {
                "captcha_response_line": 4205,
                "submission_line": 4253,
                "response_line": 4277,
                "request_and_response_values_exported": False,
                "universal_requirement_inferred": False,
            },
            "mix_login": {
                "request_line": 4421,
                "response_line": 4434,
                "error_code": "52015",
                "error_code_type": "string",
                "success_data_present": False,
                "error_message_exported": False,
                "code_interpretation": None,
                "gateway_login_marker_observed": False,
            },
            "process_exit": {
                "notification_line": 4764,
                "process_exit_code_verified": False,
            },
        },
        "pcap": pcap,
        "limits": [
            "HTTPS bodies were not recovered: the capture contains no decryption secrets and the 443 scan found no plaintext HTTP prefixes.",
            "The report records the password endpoint response code; it does not establish password request body fields.",
            "Mix error code 52015 is recorded without interpretation; the sampled log contains no successful Mix data or gateway login marker.",
            "The NotifyEXEExit log line does not establish a verified process exit code.",
            "The user's reported login and additional real-name step do not establish Mix, gateway, H05, or H06 acceptance.",
            "The extractor is pinned to this sample's input hashes and physical log line offsets; other samples require reviewed expectations and offsets.",
        ],
        "redaction": {
            "official_account_values_exported": False,
            "password_values_exported": False,
            "captcha_values_exported": False,
            "real_name_or_card_values_exported": False,
            "error_messages_exported": False,
            "local_paths_exported": False,
            "process_id_exported": False,
            "sid_values_exported": False,
        },
    }
    validate_public_report(report)
    return report

def validated_path(value: str, label: str, kind: str, must_exist: bool = True) -> Path:
    candidate = Path(value)
    require(candidate.is_absolute(), label + "_must_be_absolute")
    try:
        resolved = candidate.resolve(strict=must_exist)
    except (OSError, RuntimeError):
        raise ValidationFailure(label + "_path_unresolvable") from None
    if must_exist:
        require(resolved.exists(), label + "_missing")
        require(resolved.is_dir() if kind == "directory" else resolved.is_file(), label + "_wrong_type")
    else:
        require(resolved.parent.is_dir(), label + "_parent_missing")
        require(resolved.suffix.lower() == ".json", label + "_extension_invalid")
    return resolved

def validate_cli_paths(args) -> dict[str, Path]:
    paths = {
        "run": validated_path(args.run, "run", "directory"),
        "pcap": validated_path(args.pcap, "pcap", "file"),
        "original": validated_path(args.original, "original", "directory"),
        "clone": validated_path(args.clone, "clone", "directory"),
        "acl_result": validated_path(args.acl_result, "acl_result", "file"),
        "previous_pcap_summary": validated_path(args.previous_pcap_summary, "previous_pcap_summary", "file"),
        "output": validated_path(args.output, "output", "file", must_exist=False),
    }
    try:
        paths["output"].relative_to(ROOT / "docs" / "refactor" / "validation")
    except ValueError:
        raise ValidationFailure("output_must_be_in_public_validation_directory") from None
    require(paths["output"] not in {paths["run"], paths["pcap"], paths["acl_result"], paths["previous_pcap_summary"]}, "output_aliases_input")
    require(paths["output"] != paths["run"] / "Player.log" and paths["output"] != paths["run"] / "capture.json", "output_aliases_private_input")
    return paths

def main() -> int:
    parser = argparse.ArgumentParser(description="Extract the pinned, sanitized official password sample report.")
    parser.add_argument("--run", required=True, help="absolute private capture directory")
    parser.add_argument("--pcap", required=True, help="absolute pcapng file")
    parser.add_argument("--original", required=True, help="absolute protected original client directory")
    parser.add_argument("--clone", required=True, help="absolute protected clone directory")
    parser.add_argument("--acl-result", required=True, help="absolute sanitized ACL result JSON")
    parser.add_argument("--previous-pcap-summary", required=True, help="absolute prior pcap scan summary JSON")
    parser.add_argument("--output", required=True, help="absolute public report path under docs/refactor/validation")
    try:
        args = parser.parse_args()
        paths = validate_cli_paths(args)
        require(hash_file(SAMPLING_SOURCE) == read_json(paths["run"] / "capture.json").get("source_sha256"), "capture_source_hash_mismatch")
        report = build(paths["run"], paths["pcap"], paths["original"], paths["clone"], paths["acl_result"], paths["previous_pcap_summary"])
        paths["output"].write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        stored = read_json(paths["output"])
        validate_public_report(stored)
        require(stored == report, "written_report_does_not_match_validated_report")
        print(json.dumps({
            "status": "validated",
            "sampling_source_sha256": report["provenance"]["sampling_source_sha256"],
            "extractor_source_sha256": report["provenance"]["extractor_source_sha256"],
            "acl_checker_source_sha256": report["provenance"]["acl_checker_source_sha256"],
            "source_input_pairs_verified": len(report["provenance"]["source_inputs"]),
            "private_acl_verified": report["provenance"]["private_run_acl"]["verified"],
            "sanitized_report_written": True,
        }, sort_keys=True))
        return 0
    except Exception as exc:
        if isinstance(exc, ValidationFailure):
            print("validation_failed:" + str(exc), file=sys.stderr)
        else:
            print("validation_failed:" + type(exc).__name__, file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
