#!/usr/bin/env python
"""Extract one narrowly pinned SDK update response without publishing values."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any


MAX_LOG_BYTES = 8 * 1024 * 1024
MAX_CAPTURE_BYTES = 256 * 1024
MAX_SOURCE_FILE_BYTES = 512 * 1024 * 1024
MAX_JSON_DEPTH = 64
CALLBACK_PREFIX = b"GameToSDK jsonString:"
ASSET_HASH = "assethash_307_321_a66c600ea8c72f003e03969fdd352250"
ASSET_HASH_WITH_EXTENSION = ASSET_HASH + ".bytes"
ASSET_INDEX_FILENAME = ASSET_HASH_WITH_EXTENSION

EXPECTED_SOURCE_INPUTS = {
    "AetherGazer.exe": "99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524",
    "GameAssembly.dll": "03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7",
    "UnityPlayer.dll": "5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129",
    "AetherGazer_Data\\il2cpp_data\\Metadata\\global-metadata.dat": "66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d",
    "AetherGazer_Data\\StreamingAssets\\Windows\\f\\9\\f9468cd00564c3c98e4f819210760be1.ys": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
}

EXPECTED_ITEM_FIELDS = (
    {
        "createDate", "modifyDate", "sortWeight", "type", "version", "versionName",
        "matchedAppVersion", "forceUpdate", "fileSize", "disDate", "downloadUrl",
        "extraData", "platformType", "enableWhiteList", "enableFullPub",
        "enableGrayPub", "assethash", "batchId",
    },
    {
        "createDate", "modifyDate", "sortWeight", "type", "version", "versionName",
        "forceUpdate", "fileSize", "disDate", "downloadUrl", "platformType",
        "enableWhiteList", "enableFullPub", "enableGrayPub", "batchId",
    },
)
INTEGER_FIELDS = {"createDate", "modifyDate", "sortWeight", "fileSize", "disDate", "batchId"}
BOOLEAN_FIELDS = {"forceUpdate", "enableWhiteList", "enableFullPub", "enableGrayPub"}
STRING_FIELDS = {
    "type", "version", "versionName", "matchedAppVersion", "downloadUrl", "extraData",
    "platformType", "assethash",
}
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


class ExtractionError(ValueError):
    """A non-sensitive reason code for rejecting a sample."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _JSONObject(dict):
    """A decoded JSON object that remembers repeated property names."""

    def __init__(self, pairs):
        super().__init__()
        self.pairs = list(pairs)
        self.has_duplicate_keys = False
        for key, value in self.pairs:
            if key in self:
                self.has_duplicate_keys = True
            self[key] = value


class _NonFinite:
    pass


def _object_from_pairs(pairs):
    return _JSONObject(pairs)


def _parse_json(raw: bytes):
    try:
        text = raw.decode("utf-8", errors="strict")
        return json.loads(
            text,
            object_pairs_hook=_object_from_pairs,
            parse_constant=lambda _value: _NonFinite(),
        )
    except UnicodeDecodeError:
        raise ExtractionError("json-utf8-invalid") from None
    except (json.JSONDecodeError, RecursionError, ValueError):
        raise ExtractionError("json-invalid") from None


def _has_duplicate_or_nonfinite(value: Any) -> bool:
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, _NonFinite):
            return True
        if type(current) is float and not math.isfinite(current):
            return True
        if isinstance(current, _JSONObject):
            if current.has_duplicate_keys:
                return True
            pending.extend(current.values())
        elif isinstance(current, dict):
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
    return False


def _all_values(obj: _JSONObject, key: str):
    return [value for pair_key, value in obj.pairs if pair_key == key]


def _candidate_signal(value: Any) -> bool:
    """Recognize the update tuple broadly enough to reject malformed variants."""
    if not isinstance(value, _JSONObject):
        return False
    for data in _all_values(value, "data"):
        item_groups = [data] if isinstance(data, list) else []
        if isinstance(data, _JSONObject):
            item_groups.extend(items for items in _all_values(data, "items") if isinstance(items, list))
        for items in item_groups:
            for item in items:
                if not isinstance(item, _JSONObject):
                    continue
                type_values = _all_values(item, "type")
                if any(item_type in ("noInstall", "install") for item_type in type_values):
                    return True
                version_values = _all_values(item, "version")
                matched_values = _all_values(item, "matchedAppVersion")
                if any(type(item_version) is int and item_version in (307, 321) for item_version in version_values):
                    return True
                if any(type(matched) is int and matched == 307 for matched in matched_values):
                    return True
    return False


def _require(condition: bool, code: str):
    if not condition:
        raise ExtractionError(code)


def _validate_capture(capture_dict: Any):
    _require(isinstance(capture_dict, dict), "capture-object-invalid")
    required = {
        "format_version": 1,
        "mode": "official_sdk_sample",
        "normal_official_profile": True,
        "raw_log_private": True,
        "laboratory_acceptance": False,
        "network_or_trust_changes": False,
        "client_started": True,
    }
    for key, expected in required.items():
        actual = capture_dict.get(key)
        _require(type(actual) is type(expected) and actual == expected, "capture-identity-invalid")
    source_hash = capture_dict.get("source_sha256")
    _require(isinstance(source_hash, str) and SHA256_RE.fullmatch(source_hash) is not None,
             "capture-source-hash-invalid")
    source_inputs = capture_dict.get("source_inputs")
    _require(isinstance(source_inputs, dict) and set(source_inputs) == set(EXPECTED_SOURCE_INPUTS),
             "capture-source-inputs-invalid")
    for name, expected_hash in EXPECTED_SOURCE_INPUTS.items():
        actual_hash = source_inputs.get(name)
        _require(isinstance(actual_hash, str) and actual_hash == expected_hash,
                 "capture-source-input-hash-invalid")
    return source_hash


def _check_json_depth(raw: bytes, max_depth: int = MAX_JSON_DEPTH):
    depth = 0
    in_string = False
    escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:
                escaped = True
            elif byte == 0x22:
                in_string = False
        elif byte == 0x22:
            in_string = True
        elif byte in (0x7B, 0x5B):
            depth += 1
            if depth > max_depth:
                raise ExtractionError("json-depth-cap")
        elif byte in (0x7D, 0x5D):
            depth -= 1
    if in_string:
        raise ExtractionError("json-structure-invalid")


def _type_name(value: Any) -> str:
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer"
    if type(value) is float:
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "null"


def _validate_item_fields(item: Any, index: int):
    _require(isinstance(item, _JSONObject), "update-item-invalid")
    expected_fields = EXPECTED_ITEM_FIELDS[index]
    _require(set(item) == expected_fields, "update-item-fields-invalid")
    for name in INTEGER_FIELDS & expected_fields:
        _require(type(item[name]) is int, "update-item-integer-invalid")
    for name in BOOLEAN_FIELDS & expected_fields:
        _require(type(item[name]) is bool, "update-item-boolean-invalid")
    for name in STRING_FIELDS & expected_fields:
        _require(isinstance(item[name], str) and bool(item[name]), "update-item-string-invalid")


def _validate_update_response(response: Any):
    _require(isinstance(response, _JSONObject), "update-response-invalid")
    _require(set(response) == {"errorCode", "data"}, "update-response-fields-invalid")
    _require(type(response.get("errorCode")) is str and response["errorCode"] == "0",
             "update-response-error-code-invalid")
    data = response.get("data")
    _require(isinstance(data, list), "update-response-data-invalid")
    items = data
    _require(isinstance(items, list) and len(items) == 2, "update-response-items-invalid")
    _validate_item_fields(items[0], 0)
    _validate_item_fields(items[1], 1)

    item0, item1 = items
    _require(item0["type"] == "noInstall" and item0["version"] == "321"
             and item0["versionName"] == "v5.3.1" and item0["matchedAppVersion"] == "307"
             and item0["platformType"] == "pc" and item0["forceUpdate"] is False
             and item0["assethash"] == ASSET_HASH_WITH_EXTENSION,
             "update-item-zero-tuple-invalid")
    _require(item1["type"] == "install" and item1["version"] == "307"
             and item1["versionName"] == "307" and item1["platformType"] == "pc"
             and item1["forceUpdate"] is True,
             "update-item-one-tuple-invalid")
    try:
        extra_data = _parse_json(item0["extraData"].encode("utf-8"))
    except ExtractionError:
        raise ExtractionError("update-extra-data-json-invalid") from None
    _require(not _has_duplicate_or_nonfinite(extra_data), "update-extra-data-json-invalid")
    _require(isinstance(extra_data, _JSONObject) and set(extra_data) == {"assethash"}
             and type(extra_data["assethash"]) is str and extra_data["assethash"] == ASSET_HASH_WITH_EXTENSION,
             "update-extra-data-assethash-invalid")
    return items


def _json_semantically_equal(left: Any, right: Any, depth: int = 0) -> bool:
    if depth > MAX_JSON_DEPTH or type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return set(left) == set(right) and all(
            _json_semantically_equal(left[key], right[key], depth + 1) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _json_semantically_equal(a, b, depth + 1) for a, b in zip(left, right)
        )
    return left == right


def _callback_signal(callback: Any) -> bool:
    if not isinstance(callback, _JSONObject):
        return False
    callback_types = _all_values(callback, "callbackType")
    return "UpdateInfoGet" in callback_types or ("info1" in callback and "info2" in callback)


def _parse_callback_line(line: bytes):
    callback_bytes = line[len(CALLBACK_PREFIX):].strip(b" \t")
    try:
        callback = _parse_json(callback_bytes)
    except ExtractionError:
        if b'"UpdateInfoGet"' in callback_bytes or (b'"info1"' in callback_bytes and b'"info2"' in callback_bytes):
            raise ExtractionError("update-callback-json-invalid") from None
        return None
    if not _callback_signal(callback):
        return None
    _require(not _has_duplicate_or_nonfinite(callback), "update-callback-json-invalid")
    _require(isinstance(callback, _JSONObject), "update-callback-invalid")
    _require(type(callback.get("code")) is int and callback["code"] == 0,
             "update-callback-code-invalid")
    _require(type(callback.get("callbackType")) is str and callback["callbackType"] == "UpdateInfoGet",
             "update-callback-type-invalid")
    _require(type(callback.get("info1")) is str and bool(callback["info1"])
             and type(callback.get("info2")) is str and bool(callback["info2"]),
             "update-callback-info-invalid")
    try:
        info1 = _parse_json(callback["info1"].encode("utf-8"))
        info2 = _parse_json(callback["info2"].encode("utf-8"))
    except ExtractionError:
        raise ExtractionError("update-callback-info-json-invalid") from None
    _require(not _has_duplicate_or_nonfinite(info1) and not _has_duplicate_or_nonfinite(info2),
             "update-callback-info-json-invalid")
    _require(isinstance(info1, _JSONObject) and isinstance(info2, _JSONObject),
             "update-callback-info-object-invalid")
    return callback, callback_bytes, info1, info2


def _field_shape(item: dict[str, Any]) -> dict[str, str]:
    return {key: _type_name(item[key]) for key in sorted(item)}


def extract(log_bytes: bytes, capture_dict: dict[str, Any]) -> dict[str, Any]:
    """Return the exact response line and a strict value-redacted public summary."""
    _require(isinstance(log_bytes, bytes), "log-bytes-invalid")
    _require(len(log_bytes) <= MAX_LOG_BYTES, "log-byte-cap")
    try:
        log_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ExtractionError("log-utf8-invalid") from None
    _validate_capture(capture_dict)

    physical_lines = log_bytes.split(b"\n")
    normalized_lines = [line[:-1] if line.endswith(b"\r") else line for line in physical_lines]
    candidate_indexes = []
    for index, line in enumerate(normalized_lines):
        if not line.startswith(b"{"):
            continue
        try:
            _check_json_depth(line)
            parsed = _parse_json(line)
        except ExtractionError:
            continue
        if _candidate_signal(parsed):
            _require(not _has_duplicate_or_nonfinite(parsed), "update-response-json-invalid")
            candidate_indexes.append((index, _validate_update_response(parsed)))

    _require(bool(candidate_indexes), "update-response-not-found")
    _require(len(candidate_indexes) == 1, "update-pair-count-invalid")
    pairs = []
    for response_index, items in candidate_indexes:
        callback_matches = []
        start = response_index + 1
        stop = min(len(normalized_lines), response_index + 11)
        for callback_index in range(start, stop):
            line = normalized_lines[callback_index]
            if not line.startswith(CALLBACK_PREFIX):
                continue
            parsed_callback = _parse_callback_line(line)
            if parsed_callback is not None:
                callback, callback_bytes, info1, info2 = parsed_callback
                callback_matches.append((callback_index, callback, callback_bytes, info1, info2))
        _require(len(callback_matches) == 1, "update-callback-count-invalid")
        callback_index, callback, callback_bytes, info1, info2 = callback_matches[0]
        _require(_json_semantically_equal(info1, items[0]) and _json_semantically_equal(info2, items[1]),
                 "update-callback-mapping-invalid")
        pairs.append((response_index, normalized_lines[response_index], callback_index, callback, callback_bytes, items))

    _require(len(pairs) == 1, "update-pair-count-invalid")
    response_index, response_bytes, callback_index, callback, callback_bytes, items = pairs[0]
    summary = {
        "version_tuple": {
            "matched_app_version": "307",
            "client_version": "307",
            "resource_version": "321",
            "platform": "pc",
        },
        "asset_index_filename": ASSET_INDEX_FILENAME,
        "item_types": [items[0]["type"], items[1]["type"]],
        "field_shapes": {
            "item0": _field_shape(items[0]),
            "item1": _field_shape(items[1]),
            "callback": {
                "callbackType": "string",
                "code": "integer",
                "info1": "string",
                "info2": "string",
            },
        },
        "response_line_number": response_index + 1,
        "callback_line_number": callback_index + 1,
        "response_sha256": hashlib.sha256(response_bytes).hexdigest(),
        "response_bytes": len(response_bytes),
        "callback_json_sha256": hashlib.sha256(callback_bytes).hexdigest(),
        "callback_json_bytes": len(callback_bytes),
        "mapping_verified": True,
    }
    return {"response_bytes": response_bytes, "public_summary": summary}


def _is_reparse_point(metadata) -> bool:
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT
    )


def _absolute_path(path_value: str | Path, code: str) -> Path:
    path = Path(path_value)
    _require(path.is_absolute(), code)
    _require(".." not in path.parts, code)
    return Path(os.path.abspath(os.fspath(path)))


def _assert_plain_path(path: Path, *, must_exist: bool, kind: str | None = None):
    _require(path.is_absolute(), "path-not-absolute")
    components = [Path(path.anchor)]
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        components.append(current)
    for component in components:
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            if must_exist:
                raise ExtractionError("path-component-missing") from None
            continue
        except OSError:
            raise ExtractionError("path-inspection-failed") from None
        _require(not _is_reparse_point(metadata), "reparse-path-rejected")
    if not must_exist:
        return
    try:
        metadata = path.lstat()
    except OSError:
        raise ExtractionError("path-unavailable") from None
    _require(not _is_reparse_point(metadata), "reparse-path-rejected")
    if kind == "file":
        _require(stat.S_ISREG(metadata.st_mode), "input-file-type-invalid")
    elif kind == "directory":
        _require(stat.S_ISDIR(metadata.st_mode), "input-directory-type-invalid")


def _stat_identity(metadata):
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
    )


def _read_stable_file(path: Path, max_bytes: int) -> bytes:
    _assert_plain_path(path, must_exist=True, kind="file")
    try:
        before_path = path.lstat()
        with path.open("rb") as stream:
            before_handle = os.fstat(stream.fileno())
            raw = stream.read(max_bytes + 1)
            after_handle = os.fstat(stream.fileno())
        after_path = path.lstat()
    except OSError:
        raise ExtractionError("input-read-failed") from None
    _require(not _is_reparse_point(after_path), "reparse-path-rejected")
    _require(_stat_identity(before_path) == _stat_identity(before_handle)
             == _stat_identity(after_handle) == _stat_identity(after_path), "input-changed-during-read")
    _require(len(raw) <= max_bytes and len(raw) == after_path.st_size, "input-byte-cap-or-size-mismatch")
    return raw


def _hash_stable_file(path: Path) -> str:
    _assert_plain_path(path, must_exist=True, kind="file")
    try:
        before_path = path.lstat()
        _require(before_path.st_size <= MAX_SOURCE_FILE_BYTES, "source-file-byte-cap")
        digest = hashlib.sha256()
        total = 0
        with path.open("rb") as stream:
            before_handle = os.fstat(stream.fileno())
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                _require(total <= MAX_SOURCE_FILE_BYTES, "source-file-byte-cap")
                digest.update(chunk)
            after_handle = os.fstat(stream.fileno())
        after_path = path.lstat()
    except OSError:
        raise ExtractionError("source-file-read-failed") from None
    _require(not _is_reparse_point(after_path), "reparse-path-rejected")
    _require(_stat_identity(before_path) == _stat_identity(before_handle)
             == _stat_identity(after_handle) == _stat_identity(after_path)
             and total == after_path.st_size, "source-file-changed-during-hash")
    return digest.hexdigest()


def _read_capture(path: Path):
    raw = _read_stable_file(path, MAX_CAPTURE_BYTES)
    try:
        capture = _parse_json(raw)
    except ExtractionError:
        raise ExtractionError("capture-json-invalid") from None
    _require(isinstance(capture, _JSONObject) and not _has_duplicate_or_nonfinite(capture),
             "capture-json-invalid")
    return raw, capture


def _source_path(client_root: Path, relative_name: str) -> Path:
    return client_root.joinpath(*relative_name.split("\\"))


def _write_new_file(path: Path, content: bytes):
    try:
        with path.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise ExtractionError("output-write-failed") from None


def _run_cli(argv=None, *, repository_root: Path | None = None, client_root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract the pinned official SDK update callback pair into private/public artifacts.",
        allow_abbrev=False,
    )
    parser.add_argument("--log", required=True, help="absolute private Player.log path")
    parser.add_argument("--capture", required=True, help="absolute capture.json path")
    parser.add_argument("--expected-log-sha256", required=True, help="lowercase SHA-256 of Player.log")
    parser.add_argument("--output", required=True, help="new absolute output directory under the pinned QA identity")
    args = parser.parse_args(argv)

    try:
        _require(SHA256_RE.fullmatch(args.expected_log_sha256) is not None, "expected-log-hash-invalid")
        root = Path(repository_root if repository_root is not None else Path(__file__).resolve().parents[2])
        _require(root.is_absolute(), "repository-root-invalid")
        _assert_plain_path(root, must_exist=True, kind="directory")
        qa_base = root / "qa" / "h05" / "tls-startup-20261012-c"
        _assert_plain_path(qa_base, must_exist=True, kind="directory")

        log_path = _absolute_path(args.log, "log-path-not-absolute")
        capture_path = _absolute_path(args.capture, "capture-path-not-absolute")
        output_path = _absolute_path(args.output, "output-path-not-absolute")
        _assert_plain_path(log_path, must_exist=True, kind="file")
        _assert_plain_path(capture_path, must_exist=True, kind="file")
        _require(log_path.name == "Player.log" and capture_path.name == "capture.json"
                 and os.path.normcase(os.path.abspath(log_path.parent))
                 == os.path.normcase(os.path.abspath(capture_path.parent)),
                 "sample-input-identity-invalid")
        _require(os.path.normcase(os.path.abspath(output_path.parent))
                 == os.path.normcase(os.path.abspath(qa_base)), "output-identity-invalid")
        _require(not os.path.lexists(output_path), "output-already-exists")

        capture_raw, capture = _read_capture(capture_path)
        captured_source_hash = _validate_capture(capture)
        source_script = root / "tools" / "lab" / "start-official-sdk-sample.ps1"
        actual_source_hash = _hash_stable_file(source_script)
        _require(captured_source_hash == actual_source_hash, "capture-source-hash-mismatch")

        actual_client_root = Path(client_root) if client_root is not None else Path(r"D:\AetherGazerStarter\AetherGazer")
        _assert_plain_path(actual_client_root, must_exist=True, kind="directory")
        for relative_name, expected_hash in EXPECTED_SOURCE_INPUTS.items():
            actual_hash = _hash_stable_file(_source_path(actual_client_root, relative_name))
            _require(actual_hash == expected_hash, "source-input-hash-mismatch")

        log_bytes = _read_stable_file(log_path, MAX_LOG_BYTES)
        log_hash = hashlib.sha256(log_bytes).hexdigest()
        _require(log_hash == args.expected_log_sha256, "log-hash-mismatch")
        result = extract(log_bytes, capture)
        report = {
            "capture_sha256": hashlib.sha256(capture_raw).hexdigest(),
            "log_sha256": log_hash,
            "source_sha256": actual_source_hash,
            "source_inputs_verified": True,
            "public_summary": result["public_summary"],
        }
        report_bytes = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")

        try:
            output_path.mkdir(mode=0o700, exist_ok=False)
        except OSError:
            raise ExtractionError("output-directory-create-failed") from None
        _assert_plain_path(output_path, must_exist=True, kind="directory")
        _write_new_file(output_path / "response.json", result["response_bytes"])
        _write_new_file(output_path / "report.json", report_bytes)
        print(json.dumps({"status": "written", "response_sha256": result["public_summary"]["response_sha256"],
                          "report_file": "report.json"}, sort_keys=True))
        return 0
    except ExtractionError as exc:
        print(json.dumps({"status": "rejected", "reason": exc.code}, sort_keys=True), file=sys.stderr)
        return 2


def main(argv=None) -> int:
    return _run_cli(argv)


if __name__ == "__main__":
    raise SystemExit(main())
