"""Extract allowlisted region contract shapes from one private official sample.

Raw response values are never written. The source hash and current protected
client inputs are checked independently of the observed business outcome.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.evidence.extract_official_password_sample import (
    EXPECTED_INPUTS, check_acl, hash_file, parse_expected_manifest, require,
)

ZONE_FIELDS = {"env", "ip", "port", "maintain", "maintainReason", "serverId",
               "newServerFlag", "serverName", "config", "gameUserInfoList"}
CONFIG_KEYS = {"OFFICIAL_URL", "USE_SDK_HOT_FIX", "REST_URL", "PC_FEEDBACK",
               "GATEWAY_SERVER_URL", "SDK_LOGIN_URL", "PAY_URL", "NOTICE_URL"}


def value_shape(value):
    if type(value) is str:
        return {"type": "string", "utf8_bytes": len(value.encode("utf-8"))}
    if type(value) is list:
        return {"type": "array", "count": len(value)}
    return {"type": {int: "integer", bool: "boolean", type(None): "null", dict: "object"}.get(type(value), "other")}


def extract(raw: bytes) -> dict:
    require(0 < len(raw) < 16 * 1024 * 1024, "bounded_log_required")
    lines = raw.decode("utf-8-sig", errors="strict").split("\n")
    decoder = json.JSONDecoder()
    regions, mixes, queries, markers = [], [], [], []
    mix = None
    for number, line in enumerate(lines, 1):
        start = line.find("{")
        if start >= 0:
            try:
                obj, _ = decoder.raw_decode(line[start:])
            except ValueError:
                obj = None
            if type(obj) is dict and obj.get("errorCode") == "0":
                data = obj.get("data")
                if type(data) is dict and {"id", "token", "channelId", "gameId", "channelUserId"}.issubset(data):
                    mix = data
                    mixes.append({"line": number, "error_code": "0", "field_count": len(data),
                                  "id_type": type(data["id"]).__name__,
                                  "id_outside_int32": type(data["id"]) is int and data["id"] > 2**31-1,
                                  "token_shape": value_shape(data["token"])})
                if type(data) is list and data and all(type(z) is dict and {"ip", "port", "serverId", "config"}.issubset(z) for z in data):
                    zones = []
                    for zone in data:
                        require(set(zone).issubset(ZONE_FIELDS), "region_unknown_field_requires_review")
                        configs = zone["config"]
                        require(type(configs) is list and len(configs) <= 64, "region_config_bounds")
                        config_rows = []
                        for config in configs:
                            require(type(config) is dict and set(config) == {"key", "value"}, "region_config_shape")
                            key = config["key"]
                            require(type(key) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", key) is not None, "region_config_name")
                            config_rows.append({"key": key, "value_shape": value_shape(config["value"])})
                        zones.append({"fields": {key: value_shape(value) for key, value in zone.items()},
                                      "config": config_rows})
                    regions.append({"line": number, "envelope_fields": sorted(obj), "error_code": "0", "zones": zones})
        for url in re.findall(r"https://prod-api-activity\.ys4fun\.com/[^\s<>\"']+", line):
            parsed = urlsplit(url)
            pairs = parse_qsl(parsed.query, keep_blank_values=True)
            if parsed.path == "/skzy-activity/gateway/get" and ("action", "server") in pairs:
                queries.append({"line": number, "keys": sorted(key for key, _ in pairs),
                                "version_307": ("version", "307") in pairs,
                                "mix_id_matches_preceding_success": mix is not None and ("mixId", str(mix["id"])) in pairs})
        for command in (10038, 10039, 10042, 10043, 10200):
            if re.search(r"(?<![0-9])"+str(command)+r"(?![0-9])", line):
                markers.append({"line": number, "command": command})
    return {"line_numbering": "physical LF, one based", "mix_success_responses": mixes,
            "region_success_responses": regions, "server_queries": queries,
            "protocol_command_markers_only": markers,
            "protocol_markers_prove_local_acceptance": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-directory", required=True, type=Path)
    parser.add_argument("--acl-result", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(not args.output.exists(), "new_output_required")
    capture_path = args.run_directory / "capture.json"
    log_path = args.run_directory / "Player.log"
    capture_raw, raw = capture_path.read_bytes(), log_path.read_bytes()
    capture = json.loads(capture_raw.decode("utf-8-sig"))
    source = ROOT / "tools/lab/start-official-sdk-sample.ps1"
    source_hash = hash_file(source)
    require(capture.get("source_sha256") == source_hash, "sampling_source_hash")
    require(capture.get("format_version") == 1 and capture.get("purpose") == "startup"
            and capture.get("mode") == "official_sdk_sample" and capture.get("client_started") is True
            and capture.get("normal_official_profile") is True and capture.get("raw_log_private") is True
            and capture.get("network_or_trust_changes") is False and capture.get("automatic_termination") is False
            and capture.get("laboratory_acceptance") is False, "capture_contract")
    expected = parse_expected_manifest(source.read_text(encoding="utf-8-sig").replace("\r\n", "\n"))
    inputs = capture.get("source_inputs")
    require(type(inputs) is dict and set(inputs) == set(EXPECTED_INPUTS), "capture_inputs")
    bindings = []
    for name, (role,) in EXPECTED_INPUTS.items():
        digest = inputs[name]
        require(digest == expected[name], "capture_input_manifest")
        require(hash_file(Path(r'D:\AetherGazerStarter\AetherGazer') / name) == digest,
                "current_original_input")
        require(hash_file(Path(r'D:\ag-local-lab\clients\5.3.1-307-321') / name) == digest,
                "current_clone_input")
        bindings.append({"role": role, "sha256": digest, "capture_original_clone_match": True})
    acl = check_acl(args.acl_result, hash_file(ROOT / "tools/evidence/check_official_sample_acl.ps1"))
    result = {"format_version": 1, "recorded_utc": datetime.now(timezone.utc).isoformat(),
              "capture_created_utc": capture["created_utc"], "run_id": args.run_directory.name,
              "capture_sha256": hashlib.sha256(capture_raw).hexdigest(),
              "player_log_bytes": len(raw), "player_log_sha256": hashlib.sha256(raw).hexdigest(),
              "sampling_source_sha256": source_hash, "extractor_sha256": hash_file(Path(__file__)),
              "protected_inputs": bindings, "private_acl": acl, "contract": extract(raw),
              "official_values_exported_or_copied": False, "h06_local_acceptance": False,
              "supersedes_source_selection_gap": "official-sdk-sample-selection-01.json"}
    require(log_path.read_bytes() == raw and capture_path.read_bytes() == capture_raw, "inputs_changed")
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=True)
        stream.write("\n")
    print(json.dumps({"report_written": True, "region_responses": len(result["contract"]["region_success_responses"]),
                      "mix_success_responses": len(result["contract"]["mix_success_responses"]),
                      "official_values_exported": False}))


if __name__ == "__main__":
    main()
