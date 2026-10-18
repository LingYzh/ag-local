#!/usr/bin/env python
"""Fail-closed, offline client inventory, clone, and missing-resource register."""

from __future__ import annotations

import argparse
import datetime as _datetime
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Callable


SCHEMA_VERSION = "ag-local-client-snapshot/v1"
REPARSE_POINT = 0x400
DEFAULT_BLOCK_SIZE = 4 * 1024 * 1024
MAX_RECORDED_ERRORS = 10000
MAX_INDEX_BYTES = 128 * 1024 * 1024
EXPECTED_PREFLIGHT_SHA256 = "93655d8f6af77a609484b9bc60b7ba1eeb4eaab82c3f5e5362f9642e5e68cb5d"
DEFAULT_STOP_RULE = (
    "If a later controlled stage first references or attempts to load this hash, "
    "or reports a missing-resource/load error or unexplained stall attributable "
    "to it, stop at that stage, record the request and evidence, and resolve the "
    "resource before continuing. Do not download it automatically or create a placeholder."
)


class SnapshotFailure(RuntimeError):
    """A fail-closed reason that should stop the current operation."""


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def absolute_path(value: os.PathLike[str] | str) -> str:
    return os.path.normpath(os.path.abspath(os.fspath(value)))


def path_key(value: os.PathLike[str] | str) -> str:
    return os.path.normcase(absolute_path(value))


def path_is_within(candidate: str, root: str) -> bool:
    candidate = path_key(candidate)
    root = path_key(root)
    try:
        return os.path.commonpath((candidate, root)) == root
    except ValueError:
        return False


def paths_overlap(first: str, second: str) -> bool:
    return path_is_within(first, second) or path_is_within(second, first)


def _is_reparse(st: os.stat_result) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & REPARSE_POINT)


def _metadata(st: os.stat_result) -> dict[str, int]:
    return {
        "sizeBytes": int(st.st_size),
        "mode": int(st.st_mode),
        "device": int(st.st_dev),
        "fileId": int(getattr(st, "st_ino", 0)),
        "linkCount": int(getattr(st, "st_nlink", 1)),
        "fileAttributes": int(getattr(st, "st_file_attributes", 0)),
        "atimeNs": int(getattr(st, "st_atime_ns", int(st.st_atime * 1_000_000_000))),
        "mtimeNs": int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000))),
        "ctimeNs": int(getattr(st, "st_ctime_ns", int(st.st_ctime * 1_000_000_000))),
    }


_STABILITY_FIELDS = (
    "sizeBytes",
    "mode",
    "device",
    "fileId",
    "linkCount",
    "fileAttributes",
    "mtimeNs",
    "ctimeNs",
)

_DIRECTORY_STABILITY_FIELDS = tuple(
    field for field in _STABILITY_FIELDS if field != "sizeBytes"
)

_CROSS_PROVIDER_STABILITY_FIELDS = (
    "sizeBytes",
    "mode",
    "device",
    "fileId",
    "linkCount",
    "fileAttributes",
    "mtimeNs",
)

_WINDOWS_EXECUTE_BITS = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH


def _metadata_matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(expected.get(field) == actual.get(field) for field in _STABILITY_FIELDS)


def _directory_metadata_matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(
        expected.get(field) == actual.get(field)
        for field in _DIRECTORY_STABILITY_FIELDS
    )


def _path_handle_metadata_matches(
    expected: dict[str, Any],
    actual: dict[str, Any],
    *,
    windows: bool | None = None,
) -> bool:
    """Compare path metadata with an opened file handle across Windows providers."""
    is_windows = os.name == "nt" if windows is None else windows
    for field in _CROSS_PROVIDER_STABILITY_FIELDS:
        expected_value = expected.get(field)
        actual_value = actual.get(field)
        if field == "mode" and is_windows:
            expected_value = int(expected_value) & ~_WINDOWS_EXECUTE_BITS
            actual_value = int(actual_value) & ~_WINDOWS_EXECUTE_BITS
        if expected_value != actual_value:
            return False
    return True


def _same_handle_metadata_matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """Compare two metadata reads from the same open file handle/provider."""
    return all(expected.get(field) == actual.get(field) for field in _STABILITY_FIELDS)


def _metadata_signature(record: dict[str, Any]) -> tuple[int, ...]:
    return tuple(int(record[field]) for field in _STABILITY_FIELDS)


def _entry_names_signature(names: list[str]) -> tuple[int, str]:
    ordered_names = sorted(names, key=lambda name: (name.casefold(), name))
    digest = hashlib.sha256()
    for name in ordered_names:
        encoded_name = os.fsencode(name)
        digest.update(len(encoded_name).to_bytes(8, "big"))
        digest.update(encoded_name)
    return len(ordered_names), digest.hexdigest()


def _validate_path_chain(path: str, *, require_leaf: bool, leaf_must_be_directory: bool = False) -> str:
    """Reject reparse points in an absolute path and validate existing components."""
    full = absolute_path(path)
    path_object = Path(full)
    parts = path_object.parts
    if not parts:
        raise SnapshotFailure("path-empty")
    current = Path(parts[0])
    for index, part in enumerate(parts[1:], start=1):
        current = current / part
        is_leaf = index == len(parts) - 1
        if not os.path.lexists(current):
            if is_leaf and require_leaf:
                raise SnapshotFailure("path-missing: " + str(current))
            continue
        try:
            current_stat = os.lstat(current)
        except OSError as exc:
            raise SnapshotFailure("path-stat-failed: %s: %s" % (current, exc)) from exc
        if _is_reparse(current_stat):
            raise SnapshotFailure("reparse-path-component: " + str(current))
        if not is_leaf and not stat.S_ISDIR(current_stat.st_mode):
            raise SnapshotFailure("path-parent-not-directory: " + str(current))
        if is_leaf and leaf_must_be_directory and not stat.S_ISDIR(current_stat.st_mode):
            raise SnapshotFailure("path-leaf-not-directory: " + str(current))
    if len(parts) == 1:
        if not os.path.lexists(current):
            if require_leaf:
                raise SnapshotFailure("path-missing: " + full)
        else:
            current_stat = os.lstat(current)
            if _is_reparse(current_stat):
                raise SnapshotFailure("reparse-path-component: " + full)
            if leaf_must_be_directory and not stat.S_ISDIR(current_stat.st_mode):
                raise SnapshotFailure("path-leaf-not-directory: " + full)
    return full


def _validate_source_root(value: str) -> str:
    root = _validate_path_chain(value, require_leaf=True, leaf_must_be_directory=True)
    root_stat = os.lstat(root)
    if _is_reparse(root_stat):
        raise SnapshotFailure("source-root-is-reparse-point")
    if not stat.S_ISDIR(root_stat.st_mode):
        raise SnapshotFailure("source-root-not-directory")
    return root


def _relative_path(parent_relative: str, name: str) -> str:
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise SnapshotFailure("unsafe-path-component")
    if parent_relative:
        return parent_relative + "/" + name
    return name


def _windows_component_issue(relative_path: str) -> str | None:
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update("COM%d" % number for number in range(1, 10))
    reserved.update("LPT%d" % number for number in range(1, 10))
    for component in relative_path.split("/"):
        if not component or component.endswith((".", " ")):
            return "windows-name-trailing-dot-or-space"
        if ":" in component:
            return "windows-name-contains-colon"
        stem = component.split(".", 1)[0].upper()
        if stem in reserved:
            return "windows-reserved-name"
    return None


def _append_limited(target: list[dict[str, Any]], record: dict[str, Any]) -> None:
    if len(target) < MAX_RECORDED_ERRORS:
        target.append(record)
    elif len(target) == MAX_RECORDED_ERRORS:
        target.append({
            "code": "record-cap-reached",
            "path": "",
            "detail": "Additional error or issue records were omitted.",
        })


def _entry_record(root: str, relative_path: str, full_path: str, kind: str, st: os.stat_result) -> dict[str, Any]:
    result: dict[str, Any] = {
        "recordType": kind,
        "relativePath": relative_path,
        "fullPath": full_path,
    }
    result.update(_metadata(st))
    if kind == "file":
        result["sha256"] = None
    return result


def _path_from_relative(root: str, relative_path: str) -> str:
    if not relative_path:
        return root
    return os.path.join(root, *relative_path.split("/"))


def _stat_lstat(path: str) -> tuple[dict[str, int], os.stat_result]:
    st = os.lstat(path)
    if _is_reparse(st):
        raise SnapshotFailure("reparse-entry: " + path)
    return _metadata(st), st


def _hash_regular_file(
    path: str,
    expected_metadata: dict[str, Any],
    block_size: int,
) -> tuple[str, int, dict[str, int]]:
    before_metadata, before_stat = _stat_lstat(path)
    if not stat.S_ISREG(before_stat.st_mode):
        raise SnapshotFailure("file-type-changed-before-read: " + path)
    if not _metadata_matches(expected_metadata, before_metadata):
        raise SnapshotFailure("source-changed-before-read: " + path)
    digest = hashlib.sha256()
    byte_count = 0
    try:
        with open(path, "rb") as source_file:
            opened_metadata = _metadata(os.fstat(source_file.fileno()))
            if not _path_handle_metadata_matches(expected_metadata, opened_metadata):
                raise SnapshotFailure("source-changed-during-open: " + path)
            while True:
                block = source_file.read(block_size)
                if not block:
                    break
                digest.update(block)
                byte_count += len(block)
            after_handle_metadata = _metadata(os.fstat(source_file.fileno()))
    except SnapshotFailure:
        raise
    except OSError as exc:
        raise SnapshotFailure("file-read-failed: %s: %s" % (path, exc)) from exc
    after_path_metadata, after_stat = _stat_lstat(path)
    if not stat.S_ISREG(after_stat.st_mode):
        raise SnapshotFailure("file-type-changed-during-read: " + path)
    if byte_count != expected_metadata["sizeBytes"]:
        raise SnapshotFailure("source-size-changed-during-read: " + path)
    if not _same_handle_metadata_matches(opened_metadata, after_handle_metadata):
        raise SnapshotFailure("source-changed-during-read: " + path)
    if not _metadata_matches(expected_metadata, after_path_metadata):
        raise SnapshotFailure("source-path-changed-during-read: " + path)
    return digest.hexdigest(), byte_count, after_path_metadata


ProgressCallback = Callable[[dict[str, Any]], None]


def scan_tree(
    root_value: str,
    *,
    max_files: int,
    max_bytes: int,
    max_directories: int = 10000,
    block_size: int = DEFAULT_BLOCK_SIZE,
    progress: ProgressCallback | None = None,
    phase: str = "snapshot",
    progress_files: int = 1000,
    progress_bytes: int = 2 * 1024 * 1024 * 1024,
) -> dict[str, Any]:
    """Hash a whole directory tree without following reparse points."""
    if max_files < 1 or max_bytes < 0 or max_directories < 1:
        raise SnapshotFailure("invalid-scan-limits")
    if block_size < 1024:
        raise SnapshotFailure("invalid-block-size")
    root = _validate_source_root(root_value)
    files: list[dict[str, Any]] = []
    directories: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    total_bytes = 0
    complete = True
    stop_scanning = False
    stack: list[tuple[str, str]] = [(root, "")]
    seen_file_ids: dict[tuple[int, int], str] = {}
    last_progress_file_count = 0
    last_progress_bytes = 0

    while stack and not stop_scanning:
        directory_path, directory_relative = stack.pop()
        try:
            directory_stat = os.lstat(directory_path)
        except OSError as exc:
            _append_limited(errors, {
                "code": "directory-stat-failed",
                "path": directory_path,
                "detail": "%s: %s" % (type(exc).__name__, exc),
            })
            complete = False
            continue
        if _is_reparse(directory_stat):
            _append_limited(issues, {
                "code": "reparse-directory",
                "path": directory_path,
                "detail": "Reparse points are never traversed.",
            })
            complete = False
            continue
        if not stat.S_ISDIR(directory_stat.st_mode):
            _append_limited(issues, {
                "code": "directory-type-changed",
                "path": directory_path,
                "detail": "A queued directory is no longer a directory.",
            })
            complete = False
            continue
        directory_record = _entry_record(root, directory_relative, directory_path, "directory", directory_stat)
        directories.append(directory_record)
        if len(directories) > max_directories:
            _append_limited(issues, {
                "code": "directory-limit-exceeded",
                "path": directory_path,
                "detail": "Directory count exceeds the configured limit %d." % max_directories,
            })
            complete = False
            stop_scanning = True
            break
        try:
            with os.scandir(directory_path) as iterator:
                children = list(iterator)
        except OSError as exc:
            _append_limited(errors, {
                "code": "directory-traversal-failed",
                "path": directory_path,
                "detail": "%s: %s" % (type(exc).__name__, exc),
            })
            complete = False
            continue
        children.sort(key=lambda entry: (entry.name.casefold(), entry.name))
        entry_name_count, entry_names_sha256 = _entry_names_signature(
            [child.name for child in children]
        )
        directory_record["entryNameCount"] = entry_name_count
        directory_record["entryNamesSha256"] = entry_names_sha256
        child_directories: list[tuple[str, str]] = []
        for child in children:
            try:
                relative_path = _relative_path(directory_relative, child.name)
                full_path = os.path.join(directory_path, child.name)
                child_stat = os.lstat(full_path)
            except (OSError, SnapshotFailure) as exc:
                _append_limited(errors, {
                    "code": "entry-inspection-failed",
                    "path": os.path.join(directory_path, child.name),
                    "detail": "%s: %s" % (type(exc).__name__, exc),
                })
                complete = False
                continue
            name_issue = _windows_component_issue(relative_path)
            if name_issue:
                _append_limited(issues, {
                    "code": name_issue,
                    "path": full_path,
                    "detail": "The path cannot be represented safely in a Windows destination.",
                })
                complete = False
            if _is_reparse(child_stat):
                _append_limited(issues, {
                    "code": "reparse-entry",
                    "path": full_path,
                    "detail": "Reparse points are never followed or copied.",
                })
                complete = False
                continue
            if stat.S_ISDIR(child_stat.st_mode):
                child_directories.append((full_path, relative_path))
                continue
            if not stat.S_ISREG(child_stat.st_mode):
                _append_limited(issues, {
                    "code": "unsupported-entry-type",
                    "path": full_path,
                    "detail": "Only regular files and directories are accepted.",
                })
                complete = False
                continue
            if len(files) + 1 > max_files:
                _append_limited(issues, {
                    "code": "file-limit-exceeded",
                    "path": full_path,
                    "detail": "File count exceeds the configured limit %d." % max_files,
                })
                complete = False
                stop_scanning = True
                break
            file_metadata = _metadata(child_stat)
            if file_metadata["sizeBytes"] < 0 or total_bytes + file_metadata["sizeBytes"] > max_bytes:
                _append_limited(issues, {
                    "code": "byte-limit-exceeded",
                    "path": full_path,
                    "detail": "Regular file bytes exceed the configured limit %d." % max_bytes,
                })
                complete = False
                stop_scanning = True
                break
            if file_metadata["linkCount"] > 1:
                _append_limited(issues, {
                    "code": "hardlink-detected",
                    "path": full_path,
                    "detail": "File link count is %d." % file_metadata["linkCount"],
                })
                complete = False
            file_id = (file_metadata["device"], file_metadata["fileId"])
            if file_metadata["fileId"] and file_id in seen_file_ids:
                _append_limited(issues, {
                    "code": "duplicate-file-id",
                    "path": full_path,
                    "detail": "This file shares an identity with %s." % seen_file_ids[file_id],
                })
                complete = False
            elif file_metadata["fileId"]:
                seen_file_ids[file_id] = full_path
            try:
                file_hash, byte_count, stable_metadata = _hash_regular_file(
                    full_path,
                    file_metadata,
                    block_size,
                )
            except SnapshotFailure as exc:
                _append_limited(issues, {
                    "code": "file-snapshot-failed",
                    "path": full_path,
                    "detail": str(exc),
                })
                complete = False
                continue
            file_record = _entry_record(root, relative_path, full_path, "file", child_stat)
            file_record.update(stable_metadata)
            file_record["sha256"] = file_hash
            files.append(file_record)
            total_bytes += byte_count
            if progress is not None and (
                len(files) - last_progress_file_count >= progress_files
                or total_bytes - last_progress_bytes >= progress_bytes
            ):
                progress({
                    "phase": phase,
                    "completedFiles": len(files),
                    "totalFiles": None,
                    "completedDirectories": len(directories),
                    "completedBytes": total_bytes,
                    "totalBytes": None,
                })
                last_progress_file_count = len(files)
                last_progress_bytes = total_bytes
        for child_directory in reversed(child_directories):
            stack.append(child_directory)

    for directory_record in directories:
        directory_path = directory_record["fullPath"]
        expected_entry_count = directory_record.get("entryNameCount")
        expected_entry_hash = directory_record.get("entryNamesSha256")
        if expected_entry_count is not None and expected_entry_hash is not None:
            try:
                with os.scandir(directory_path) as iterator:
                    final_entry_names = [entry.name for entry in iterator]
            except OSError as exc:
                _append_limited(errors, {
                    "code": "directory-final-traversal-failed",
                    "path": directory_path,
                    "detail": "%s: %s" % (type(exc).__name__, exc),
                })
                complete = False
            else:
                final_entry_count, final_entry_hash = _entry_names_signature(final_entry_names)
                if (
                    final_entry_count != expected_entry_count
                    or final_entry_hash != expected_entry_hash
                ):
                    _append_limited(issues, {
                        "code": "directory-entry-membership-changed-during-scan",
                        "path": directory_path,
                        "detail": (
                            "Immediate entry names changed: expected count/hash %d/%s, "
                            "got %d/%s."
                        ) % (
                            expected_entry_count,
                            expected_entry_hash,
                            final_entry_count,
                            final_entry_hash,
                        ),
                    })
                    complete = False
        try:
            current_stat = os.lstat(directory_path)
            current_metadata = _metadata(current_stat)
        except OSError as exc:
            _append_limited(errors, {
                "code": "directory-final-stat-failed",
                "path": directory_path,
                "detail": "%s: %s" % (type(exc).__name__, exc),
            })
            complete = False
            continue
        if _is_reparse(current_stat) or not stat.S_ISDIR(current_stat.st_mode):
            _append_limited(issues, {
                "code": "directory-changed-during-scan",
                "path": directory_path,
                "detail": "Directory type changed during the snapshot.",
            })
            complete = False
        elif not _directory_metadata_matches(directory_record, current_metadata):
            _append_limited(issues, {
                "code": "directory-metadata-changed-during-scan",
                "path": directory_path,
                "detail": "Directory stability metadata other than provider-dependent size changed during the snapshot.",
            })
            complete = False

    files.sort(key=lambda record: (record["relativePath"].casefold(), record["relativePath"]))
    directories.sort(key=lambda record: (record["relativePath"].casefold(), record["relativePath"]))
    if progress is not None:
        progress({
            "phase": phase,
            "completedFiles": len(files),
            "totalFiles": len(files) if complete else None,
            "completedDirectories": len(directories),
            "completedBytes": total_bytes,
            "totalBytes": total_bytes if complete else None,
            "event": "scan-finished",
        })
    return {
        "schemaVersion": SCHEMA_VERSION,
        "root": root,
        "generatedAtUtc": utc_now(),
        "complete": complete and not errors and not issues,
        "fileCount": len(files),
        "directoryCountIncludingRoot": len(directories),
        "regularFileSizeBytes": total_bytes,
        "maxFiles": max_files,
        "maxBytes": max_bytes,
        "maxDirectories": max_directories,
        "blockSizeBytes": block_size,
        "files": files,
        "directories": directories,
        "errors": errors,
        "issues": issues,
    }


def write_snapshot_jsonl(snapshot: dict[str, Any], output_path: str) -> str:
    output = Path(output_path)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        header = {key: value for key, value in snapshot.items() if key not in ("files", "directories")}
        header["recordType"] = "snapshot-header"
        stream.write(json.dumps(header, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")
        for record in snapshot["directories"]:
            stream.write(json.dumps(record, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")
        for record in snapshot["files"]:
            stream.write(json.dumps(record, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")
    return sha256_file(str(output))


def sha256_file(path: str, block_size: int = DEFAULT_BLOCK_SIZE) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(block_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def snapshot_is_clean(snapshot: dict[str, Any]) -> bool:
    return bool(snapshot.get("complete")) and not snapshot.get("errors") and not snapshot.get("issues")


def _content_map(snapshot: dict[str, Any]) -> dict[str, tuple[int, str]]:
    return {
        record["relativePath"]: (int(record["sizeBytes"]), str(record["sha256"]))
        for record in snapshot["files"]
    }


def compare_snapshot_content(
    expected: dict[str, Any],
    actual: dict[str, Any],
) -> dict[str, Any]:
    expected_files = _content_map(expected)
    actual_files = _content_map(actual)
    expected_dirs = {record["relativePath"] for record in expected["directories"]}
    actual_dirs = {record["relativePath"] for record in actual["directories"]}
    missing_files = sorted(expected_files.keys() - actual_files.keys())
    added_files = sorted(actual_files.keys() - expected_files.keys())
    changed_files = sorted(
        path
        for path in expected_files.keys() & actual_files.keys()
        if expected_files[path] != actual_files[path]
    )
    missing_directories = sorted(expected_dirs - actual_dirs)
    added_directories = sorted(actual_dirs - expected_dirs)
    return {
        "matches": not (missing_files or added_files or changed_files or missing_directories or added_directories),
        "missingFiles": missing_files,
        "addedFiles": added_files,
        "changedFiles": changed_files,
        "missingDirectories": missing_directories,
        "addedDirectories": added_directories,
        "expectedFileCount": len(expected_files),
        "actualFileCount": len(actual_files),
        "expectedDirectoryCountIncludingRoot": len(expected_dirs),
        "actualDirectoryCountIncludingRoot": len(actual_dirs),
    }


def compare_source_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    content = compare_snapshot_content(before, after)
    before_file_records = {record["relativePath"]: record for record in before["files"]}
    after_file_records = {record["relativePath"]: record for record in after["files"]}
    before_directory_records = {record["relativePath"]: record for record in before["directories"]}
    after_directory_records = {record["relativePath"]: record for record in after["directories"]}
    changed_files = sorted(
        path
        for path in before_file_records.keys() & after_file_records.keys()
        if (
            before_file_records[path]["sha256"] != after_file_records[path]["sha256"]
            or not _metadata_matches(before_file_records[path], after_file_records[path])
        )
    )
    changed_directories = sorted(
        path
        for path in before_directory_records.keys() & after_directory_records.keys()
        if (
            not _directory_metadata_matches(before_directory_records[path], after_directory_records[path])
            or before_directory_records[path].get("entryNameCount")
            != after_directory_records[path].get("entryNameCount")
            or before_directory_records[path].get("entryNamesSha256")
            != after_directory_records[path].get("entryNamesSha256")
        )
    )
    return {
        "matches": content["matches"] and not changed_files and not changed_directories,
        "content": content,
        "changedFileMetadata": changed_files,
        "changedDirectoryMetadata": changed_directories,
        "atimeCompared": False,
        "atimeNote": "Access time is recorded but excluded because reads may update it.",
    }


def _ensure_disjoint_paths(paths: list[tuple[str, str]]) -> None:
    for index, (first_label, first_path) in enumerate(paths):
        for second_label, second_path in paths[index + 1:]:
            if paths_overlap(first_path, second_path):
                raise SnapshotFailure(
                    "paths-overlap: %s=%s and %s=%s"
                    % (first_label, absolute_path(first_path), second_label, absolute_path(second_path))
                )


def _validate_new_directory(path: str) -> str:
    full = absolute_path(path)
    _validate_path_chain(full, require_leaf=False)
    if os.path.lexists(full):
        raise SnapshotFailure("destination-already-exists: " + full)
    return full


def _available_bytes(path: str) -> int:
    current = absolute_path(path)
    while not os.path.exists(current):
        parent = os.path.dirname(current)
        if parent == current:
            raise SnapshotFailure("no-existing-volume-root-for: " + path)
        current = parent
    return int(shutil.disk_usage(current).free)


def _copy_file(source: str, destination: str, expected_record: dict[str, Any], block_size: int) -> tuple[str, int]:
    expected_metadata = expected_record
    before_metadata, before_stat = _stat_lstat(source)
    if not stat.S_ISREG(before_stat.st_mode) or not _metadata_matches(expected_metadata, before_metadata):
        raise SnapshotFailure("source-changed-before-copy: " + source)
    digest = hashlib.sha256()
    byte_count = 0
    try:
        with open(source, "rb") as source_file:
            opened_metadata = _metadata(os.fstat(source_file.fileno()))
            if not _path_handle_metadata_matches(expected_metadata, opened_metadata):
                raise SnapshotFailure("source-changed-during-copy-open: " + source)
            with open(destination, "xb") as destination_file:
                while True:
                    block = source_file.read(block_size)
                    if not block:
                        break
                    destination_file.write(block)
                    digest.update(block)
                    byte_count += len(block)
                destination_file.flush()
            after_handle_metadata = _metadata(os.fstat(source_file.fileno()))
    except SnapshotFailure:
        raise
    except OSError as exc:
        raise SnapshotFailure("copy-failed: %s -> %s: %s" % (source, destination, exc)) from exc
    after_metadata, after_stat = _stat_lstat(source)
    if not stat.S_ISREG(after_stat.st_mode) or not _same_handle_metadata_matches(
        opened_metadata,
        after_handle_metadata,
    ):
        raise SnapshotFailure("source-changed-during-copy: " + source)
    if not _metadata_matches(expected_metadata, after_metadata):
        raise SnapshotFailure("source-path-changed-during-copy: " + source)
    actual_hash = digest.hexdigest()
    if byte_count != int(expected_record["sizeBytes"]) or actual_hash != expected_record["sha256"]:
        raise SnapshotFailure("copied-bytes-differ-from-source-snapshot: " + source)
    try:
        shutil.copystat(source, destination, follow_symlinks=False)
    except OSError as exc:
        raise SnapshotFailure("metadata-copy-failed: %s -> %s: %s" % (source, destination, exc)) from exc
    return actual_hash, byte_count


def copy_snapshot(
    source_snapshot: dict[str, Any],
    destination_value: str,
    *,
    block_size: int = DEFAULT_BLOCK_SIZE,
    progress: ProgressCallback | None = None,
    progress_files: int = 1000,
    progress_bytes: int = 2 * 1024 * 1024 * 1024,
) -> dict[str, Any]:
    """Copy each regular file as a newly-created ordinary file."""
    if not snapshot_is_clean(source_snapshot):
        raise SnapshotFailure("source-snapshot-not-clean")
    source_root = source_snapshot["root"]
    destination_root = _validate_new_directory(destination_value)
    if paths_overlap(source_root, destination_root):
        raise SnapshotFailure("source-and-destination-overlap")
    Path(destination_root).parent.mkdir(parents=True, exist_ok=True)
    _validate_path_chain(destination_root, require_leaf=False)
    if os.path.lexists(destination_root):
        raise SnapshotFailure("destination-created-during-preflight: " + destination_root)
    Path(destination_root).mkdir()

    directories = sorted(
        source_snapshot["directories"],
        key=lambda record: (record["relativePath"].count("/"), record["relativePath"].casefold(), record["relativePath"]),
    )
    for record in directories:
        relative_path = record["relativePath"]
        if not relative_path:
            continue
        output_path = _path_from_relative(destination_root, relative_path)
        try:
            Path(output_path).mkdir()
        except OSError as exc:
            raise SnapshotFailure("destination-directory-create-failed: %s: %s" % (output_path, exc)) from exc

    copied_files = 0
    copied_bytes = 0
    last_progress_files = 0
    last_progress_bytes = 0
    for record in source_snapshot["files"]:
        source_path = _path_from_relative(source_root, record["relativePath"])
        destination_path = _path_from_relative(destination_root, record["relativePath"])
        _copy_file(source_path, destination_path, record, block_size)
        copied_files += 1
        copied_bytes += int(record["sizeBytes"])
        if progress is not None and (
            copied_files - last_progress_files >= progress_files
            or copied_bytes - last_progress_bytes >= progress_bytes
        ):
            progress({
                "phase": "copy",
                "completedFiles": copied_files,
                "totalFiles": len(source_snapshot["files"]),
                "completedDirectories": len(directories),
                "completedBytes": copied_bytes,
                "totalBytes": int(source_snapshot["regularFileSizeBytes"]),
            })
            last_progress_files = copied_files
            last_progress_bytes = copied_bytes

    for record in sorted(
        directories,
        key=lambda item: (-item["relativePath"].count("/"), item["relativePath"].casefold(), item["relativePath"]),
    ):
        source_path = record["fullPath"]
        destination_path = _path_from_relative(destination_root, record["relativePath"])
        try:
            shutil.copystat(source_path, destination_path, follow_symlinks=False)
        except OSError as exc:
            raise SnapshotFailure("directory-metadata-copy-failed: %s -> %s: %s" % (
                source_path, destination_path, exc
            )) from exc
    if progress is not None:
        progress({
            "phase": "copy",
            "completedFiles": copied_files,
            "totalFiles": len(source_snapshot["files"]),
            "completedDirectories": len(directories),
            "completedBytes": copied_bytes,
            "totalBytes": int(source_snapshot["regularFileSizeBytes"]),
            "event": "copy-finished",
        })
    return {
        "destinationRoot": destination_root,
        "copiedFileCount": copied_files,
        "copiedBytes": copied_bytes,
        "method": "ordinary per-file read/write with exclusive destination creation and copystat metadata preservation",
        "hardlinksCreated": False,
        "junctionsCreated": False,
        "reparseEntriesFollowed": False,
    }


class ProgressWriter:
    def __init__(self, path: str, *, echo: bool = True):
        self.path = Path(path)
        self.stream = self.path.open("x", encoding="utf-8", newline="\n")
        self.echo = echo

    def __call__(self, event: dict[str, Any]) -> None:
        row = dict(event)
        row["timeUtc"] = utc_now()
        encoded = json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        self.stream.write(encoded + "\n")
        self.stream.flush()
        if self.echo:
            print("PROGRESS " + encoded, file=sys.stderr, flush=True)

    def close(self) -> None:
        self.stream.close()


def _json_load_no_duplicates(raw: bytes, *, label: str) -> Any:
    def object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise SnapshotFailure("%s-duplicate-json-key: %s" % (label, key))
            result[key] = value
        return result
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=object_without_duplicates)
    except SnapshotFailure:
        raise
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SnapshotFailure("%s-json-invalid: %s" % (label, exc)) from exc


def _safe_relative_index_path(value: str) -> str:
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or any(part in ("", ".", "..") for part in normalized.split("/")):
        raise SnapshotFailure("resource-index-path-unsafe")
    if ":" in normalized:
        raise SnapshotFailure("resource-index-path-unsafe")
    return "/".join(path.parts)


def _safe_index_stat(source_root: str, relative_path: str) -> tuple[str | None, os.stat_result | None]:
    current = source_root
    parts = relative_path.split("/")
    for index, part in enumerate(parts):
        current = os.path.join(current, part)
        try:
            current_stat = os.lstat(current)
        except FileNotFoundError:
            return None, None
        except OSError as exc:
            raise SnapshotFailure("resource-path-stat-failed: %s: %s" % (current, exc)) from exc
        if _is_reparse(current_stat):
            raise SnapshotFailure("resource-path-reparse-entry: " + current)
        is_last = index == len(parts) - 1
        if not is_last and not stat.S_ISDIR(current_stat.st_mode):
            return None, None
        if is_last and not stat.S_ISREG(current_stat.st_mode):
            raise SnapshotFailure("resource-path-not-regular-file: " + current)
    return current, current_stat


def build_missing_resource_register(
    source_root_value: str,
    baseline_path_value: str,
    output_path_value: str,
    *,
    expected_baseline_sha256: str = EXPECTED_PREFLIGHT_SHA256,
) -> dict[str, Any]:
    source_root = _validate_source_root(source_root_value)
    baseline_path = _validate_path_chain(baseline_path_value, require_leaf=True)
    baseline_path_stat = os.lstat(baseline_path)
    if _is_reparse(baseline_path_stat) or not stat.S_ISREG(baseline_path_stat.st_mode):
        raise SnapshotFailure("baseline-report-not-regular-file")
    baseline_hash = sha256_file(baseline_path)
    if baseline_hash.lower() != expected_baseline_sha256.lower():
        raise SnapshotFailure(
            "baseline-report-hash-mismatch: expected %s, got %s"
            % (expected_baseline_sha256.lower(), baseline_hash.lower())
        )
    baseline = _json_load_no_duplicates(Path(baseline_path).read_bytes(), label="baseline-report")
    if not isinstance(baseline, dict) or not isinstance(baseline.get("resourceIndex"), dict):
        raise SnapshotFailure("baseline-resource-index-summary-missing")
    if path_key(str(baseline.get("sourceRoot", ""))) != path_key(source_root):
        raise SnapshotFailure("baseline-source-root-mismatch")
    expected_summary = baseline["resourceIndex"]
    index_relative_path = _safe_relative_index_path(str(expected_summary.get("indexRelativePath", "")))
    index_path, index_stat = _safe_index_stat(source_root, index_relative_path)
    if index_path is None or index_stat is None:
        raise SnapshotFailure("resource-index-file-missing")
    if int(index_stat.st_size) > MAX_INDEX_BYTES:
        raise SnapshotFailure("resource-index-byte-cap-exceeded")
    try:
        index_raw = Path(index_path).read_bytes()
    except OSError as exc:
        raise SnapshotFailure("resource-index-read-failed: %s" % exc) from exc
    index_hash = hashlib.sha256(index_raw).hexdigest()
    index_document = _json_load_no_duplicates(index_raw, label="resource-index")
    if not isinstance(index_document, dict) or not isinstance(index_document.get("assetHashList"), list):
        raise SnapshotFailure("resource-index-asset-hash-list-missing")
    rows = index_document["assetHashList"]
    if len(rows) > 2_000_000:
        raise SnapshotFailure("resource-index-record-cap-exceeded")

    index_parent = str(PurePosixPath(index_relative_path).parent)
    if index_parent == ".":
        index_parent = ""
    row_records: list[dict[str, Any]] = []
    unique_hash_records: dict[str, dict[str, Any]] = {}
    unique_paths: set[str] = set()
    unique_hashes: set[str] = set()
    declared_bytes = 0
    malformed_count = 0
    unsafe_count = 0
    duplicate_path_count = 0
    for row_index, row in enumerate(rows):
        if not isinstance(row, str):
            malformed_count += 1
            continue
        parts = row.split("|")
        if len(parts) != 3:
            malformed_count += 1
            continue
        logical_path = parts[0].replace("\\", "/").lstrip("/")
        resource_hash = parts[1].lower()
        try:
            size_bytes = int(parts[2], 10)
        except ValueError:
            malformed_count += 1
            continue
        if (
            not logical_path
            or any(part == ".." for part in logical_path.split("/"))
            or not re.fullmatch(r"[0-9a-f]{32}", resource_hash)
            or size_bytes < 0
        ):
            malformed_count += 1
            continue
        if PurePosixPath(logical_path).is_absolute() or ":" in logical_path:
            unsafe_count += 1
            continue
        path_key_value = logical_path.casefold()
        if path_key_value in unique_paths:
            duplicate_path_count += 1
        unique_paths.add(path_key_value)
        unique_hashes.add(resource_hash)
        declared_bytes += size_bytes
        record = {
            "logicalPath": logical_path,
            "resourceHash": resource_hash,
            "declaredSizeBytes": size_bytes,
            "rowIndex": row_index,
        }
        row_records.append(record)
        grouped = unique_hash_records.setdefault(resource_hash, {
            "resourceHash": resource_hash,
            "logicalPaths": [],
            "declaredSizes": set(),
            "rowIndexes": [],
        })
        grouped["logicalPaths"].append(logical_path)
        grouped["declaredSizes"].add(size_bytes)
        grouped["rowIndexes"].append(row_index)

    matched_record_count = 0
    missing_record_count = 0
    missing_record_bytes = 0
    size_mismatch_count = 0
    size_unverifiable_count = 0
    missing_hashes: list[dict[str, Any]] = []
    resource_path_by_hash: dict[str, str] = {}
    missing_hash_bytes = 0
    for record in row_records:
        resource_hash = record["resourceHash"]
        stored_relative = "/".join(
            part for part in (
                index_parent,
                resource_hash[0],
                resource_hash[1],
                resource_hash + ".ys",
            ) if part
        )
        resource_path_by_hash[resource_hash] = stored_relative
        stored_path, stored_stat = _safe_index_stat(source_root, stored_relative)
        if stored_path is None or stored_stat is None:
            missing_record_count += 1
            missing_record_bytes += int(record["declaredSizeBytes"])
            continue
        matched_record_count += 1
        if int(stored_stat.st_size) != int(record["declaredSizeBytes"]):
            size_mismatch_count += 1
        if not stat.S_ISREG(stored_stat.st_mode):
            size_unverifiable_count += 1

    for resource_hash in sorted(unique_hash_records):
        grouped = unique_hash_records[resource_hash]
        sizes = grouped["declaredSizes"]
        if len(sizes) != 1:
            raise SnapshotFailure("resource-hash-size-conflict: " + resource_hash)
        stored_relative = resource_path_by_hash[resource_hash]
        stored_path, stored_stat = _safe_index_stat(source_root, stored_relative)
        if stored_path is not None and stored_stat is not None:
            continue
        size_bytes = next(iter(sizes))
        missing_hash_bytes += size_bytes
        logical_paths = sorted(set(grouped["logicalPaths"]), key=lambda value: (value.casefold(), value))
        missing_hashes.append({
            "logicalPath": logical_paths[0],
            "logicalPaths": logical_paths,
            "resourceHash": resource_hash,
            "declaredSizeBytes": size_bytes,
            "storedRelativePath": stored_relative,
            "actualState": "missing",
            "phaseAssessment": {
                "startup": "unknown",
                "sdk": "unknown",
                "hall": "unknown",
            },
            "evidence": {
                "baselineReportPath": baseline_path,
                "baselineReportSha256": baseline_hash,
                "resourceIndexPath": index_path,
                "resourceIndexRelativePath": index_relative_path,
                "resourceIndexSha256": index_hash,
                "indexRowIndexes": sorted(set(grouped["rowIndexes"])),
                "storedPathLookup": "non-following lstat found no regular file at the indexed content-addressed path",
            },
            "trialObservations": "Not observed; no client or launcher was run for this register.",
            "impactStage": "unknown",
            "disposition": "未确定",
            "stopRule": DEFAULT_STOP_RULE,
        })

    actual_summary = {
        "recordCount": len(row_records),
        "uniqueHashCount": len(unique_hashes),
        "uniqueAssetPathCount": len(unique_paths),
        "declaredResourceSizeBytes": declared_bytes,
        "matchedStoredFileCount": matched_record_count,
        "missingStoredFileCount": missing_record_count,
        "missingUniqueHashCount": len(missing_hashes),
        "missingDeclaredResourceSizeBytes": missing_record_bytes,
        "sizeMismatchRecordCount": size_mismatch_count,
        "sizeUnverifiableRecordCount": size_unverifiable_count,
        "malformedRecordCount": malformed_count,
        "unsafePathRecordCount": unsafe_count,
        "duplicatePathCount": duplicate_path_count,
    }
    summary_mismatches = {
        key: {
            "expected": expected_summary.get(key),
            "actual": value,
        }
        for key, value in actual_summary.items()
        if expected_summary.get(key) != value
    }
    if summary_mismatches:
        raise SnapshotFailure("resource-index-summary-mismatch: " + json.dumps(summary_mismatches, sort_keys=True))
    if len(missing_hashes) != 76 or missing_hash_bytes != 991553023:
        raise SnapshotFailure(
            "missing-resource-count-or-byte-total-mismatch: hashes=%d bytes=%d"
            % (len(missing_hashes), missing_hash_bytes)
        )
    register = {
        "schemaVersion": "ag-local-missing-resource-register/v1",
        "generatedAtUtc": utc_now(),
        "sourceRoot": source_root,
        "classificationNote": (
            "No optionality or gameplay category is inferred from catalog paths or pending-list placement. "
            "Phase relevance remains unknown until a controlled client observation establishes it."
        ),
        "evidence": {
            "baselineReportPath": baseline_path,
            "baselineReportSha256": baseline_hash,
            "resourceIndexPath": index_path,
            "resourceIndexRelativePath": index_relative_path,
            "resourceIndexSha256": index_hash,
        },
        "summary": {
            **actual_summary,
            "missingUniqueHashDeclaredBytes": missing_hash_bytes,
            "allMissingResourcePhaseAssessments": "unknown",
        },
        "records": missing_hashes,
    }
    output_path = absolute_path(output_path_value)
    _validate_path_chain(output_path, require_leaf=False)
    if os.path.lexists(output_path):
        raise SnapshotFailure("resource-register-output-already-exists: " + output_path)
    with open(output_path, "x", encoding="utf-8", newline="\n") as stream:
        json.dump(register, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")
    register["outputPath"] = output_path
    register["outputSha256"] = sha256_file(output_path)
    return register


def _summary_from_snapshot(snapshot: dict[str, Any], manifest_path: str, manifest_hash: str) -> dict[str, Any]:
    return {
        "root": snapshot["root"],
        "complete": bool(snapshot["complete"]),
        "fileCount": int(snapshot["fileCount"]),
        "directoryCountIncludingRoot": int(snapshot["directoryCountIncludingRoot"]),
        "regularFileSizeBytes": int(snapshot["regularFileSizeBytes"]),
        "manifestPath": absolute_path(manifest_path),
        "manifestSha256": manifest_hash,
        "errorCount": len(snapshot["errors"]),
        "issueCount": len(snapshot["issues"]),
    }


def _write_report(report_path: str, report: dict[str, Any]) -> None:
    temporary = report_path + ".tmp"
    with open(temporary, "x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")
    os.replace(temporary, report_path)


def run_clone(args: argparse.Namespace) -> int:
    source_root = _validate_source_root(args.source)
    destination_root = absolute_path(args.destination)
    report_dir = _validate_new_directory(args.report_dir)
    optional_dirs = []
    for label, value in (
        ("data", args.data_dir),
        ("logs", args.logs_dir),
        ("saves", args.saves_dir),
    ):
        if value:
            optional_dirs.append((label, _validate_new_directory(value)))
    if optional_dirs and len(optional_dirs) != 3:
        raise SnapshotFailure("data-logs-saves-directories-must-be-specified-together")
    path_set = [("source", source_root), ("destination", destination_root), ("report", report_dir)]
    path_set.extend(optional_dirs)
    _ensure_disjoint_paths(path_set)
    if destination_root != absolute_path(args.destination):
        raise SnapshotFailure("destination-path-normalization-mismatch")
    Path(report_dir).parent.mkdir(parents=True, exist_ok=True)
    _validate_path_chain(report_dir, require_leaf=False)
    if os.path.lexists(report_dir):
        raise SnapshotFailure("report-directory-created-during-preflight")
    Path(report_dir).mkdir()

    report_path = os.path.join(report_dir, "clone-report.json")
    progress_path = os.path.join(report_dir, "progress.jsonl")
    report: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "operation": "offline-client-clone",
        "status": "running",
        "stage": "initialization",
        "startedAtUtc": utc_now(),
        "completedAtUtc": None,
        "source": {
            "root": source_root,
            "expectedFileCount": args.expected_files,
            "expectedRegularFileSizeBytes": args.expected_bytes,
            "maxFiles": args.max_files,
            "maxRegularFileSizeBytes": args.max_bytes,
            "maxDirectories": args.max_directories,
        },
        "destination": {
            "root": destination_root,
            "ordinaryCopy": True,
            "hardlinksCreated": False,
            "junctionsCreated": False,
            "reparseEntriesFollowed": False,
        },
        "labDirectories": [],
        "sourceBefore": None,
        "destinationVerification": None,
        "sourceAfter": None,
        "sourceStableAcrossCopy": False,
        "destinationMatchesSource": False,
        "resourceRegister": None,
        "failure": None,
        "limitations": [
            "The launcher, client, and local service were not run; no download or network request was made.",
            "External user profiles, configuration paths, caches, and account state were not assessed by this H04 client-tree copy.",
            "No official profile or account snapshot was copied. The separate saves directory is an empty lab directory only.",
            "The digest guarantee covers regular file contents and directory paths inside the selected source root; it is not a volume image or a claim about NTFS ACLs or alternate data streams.",
        ],
    }
    progress_writer: ProgressWriter | None = None
    exit_code = 1
    try:
        progress_writer = ProgressWriter(progress_path)
        progress_writer({
            "phase": "initialization",
            "event": "started",
            "sourceRoot": source_root,
            "destinationRoot": destination_root,
        })
        report["stage"] = "source-snapshot-before"
        source_before = scan_tree(
            source_root,
            max_files=args.max_files,
            max_bytes=args.max_bytes,
            max_directories=args.max_directories,
            block_size=args.block_size,
            progress=progress_writer,
            phase="source-snapshot-before",
            progress_files=args.progress_files,
            progress_bytes=args.progress_bytes,
        )
        before_manifest_path = os.path.join(report_dir, "source-before.jsonl")
        before_manifest_hash = write_snapshot_jsonl(source_before, before_manifest_path)
        report["sourceBefore"] = _summary_from_snapshot(source_before, before_manifest_path, before_manifest_hash)
        report["sourceBefore"]["errors"] = source_before["errors"]
        report["sourceBefore"]["issues"] = source_before["issues"]
        if not snapshot_is_clean(source_before):
            raise SnapshotFailure("source-snapshot-before-is-incomplete-or-unsafe")
        if args.expected_files is not None and source_before["fileCount"] != args.expected_files:
            raise SnapshotFailure(
                "source-file-count-differs-from-baseline: expected %d, got %d"
                % (args.expected_files, source_before["fileCount"])
            )
        if args.expected_bytes is not None and source_before["regularFileSizeBytes"] != args.expected_bytes:
            raise SnapshotFailure(
                "source-byte-total-differs-from-baseline: expected %d, got %d"
                % (args.expected_bytes, source_before["regularFileSizeBytes"])
            )
        free_bytes = _available_bytes(destination_root)
        required_bytes = int(source_before["regularFileSizeBytes"]) + int(args.reserve_bytes)
        report["destination"]["availableFreeBytesBeforeCopy"] = free_bytes
        report["destination"]["requiredBytesIncludingReserve"] = required_bytes
        report["destination"]["reserveBytes"] = int(args.reserve_bytes)
        if free_bytes < required_bytes:
            raise SnapshotFailure(
                "insufficient-destination-space: free=%d required=%d" % (free_bytes, required_bytes)
            )

        report["stage"] = "ordinary-copy"
        copy_result = copy_snapshot(
            source_before,
            destination_root,
            block_size=args.block_size,
            progress=progress_writer,
            progress_files=args.progress_files,
            progress_bytes=args.progress_bytes,
        )
        report["destination"].update(copy_result)

        report["stage"] = "destination-verification"
        destination_snapshot = scan_tree(
            destination_root,
            max_files=args.max_files,
            max_bytes=args.max_bytes,
            max_directories=args.max_directories,
            block_size=args.block_size,
            progress=progress_writer,
            phase="destination-verification",
            progress_files=args.progress_files,
            progress_bytes=args.progress_bytes,
        )
        destination_manifest_path = os.path.join(report_dir, "destination-verification.jsonl")
        destination_manifest_hash = write_snapshot_jsonl(destination_snapshot, destination_manifest_path)
        destination_summary = _summary_from_snapshot(
            destination_snapshot,
            destination_manifest_path,
            destination_manifest_hash,
        )
        destination_summary["errors"] = destination_snapshot["errors"]
        destination_summary["issues"] = destination_snapshot["issues"]
        destination_comparison = compare_snapshot_content(source_before, destination_snapshot)
        destination_summary["comparisonToSourceBefore"] = destination_comparison
        report["destinationVerification"] = destination_summary
        report["destinationMatchesSource"] = snapshot_is_clean(destination_snapshot) and destination_comparison["matches"]
        if not report["destinationMatchesSource"]:
            raise SnapshotFailure("destination-verification-failed")

        if args.baseline_json:
            report["stage"] = "missing-resource-register"
            register_path = os.path.join(report_dir, "missing-resource-register.json")
            register = build_missing_resource_register(
                source_root,
                args.baseline_json,
                register_path,
                expected_baseline_sha256=args.baseline_sha256,
            )
            report["resourceRegister"] = {
                "path": register["outputPath"],
                "sha256": register["outputSha256"],
                "summary": register["summary"],
                "resourceIndexSha256": register["evidence"]["resourceIndexSha256"],
                "baselineReportSha256": register["evidence"]["baselineReportSha256"],
            }

        report["stage"] = "source-snapshot-after"
        source_after = scan_tree(
            source_root,
            max_files=args.max_files,
            max_bytes=args.max_bytes,
            max_directories=args.max_directories,
            block_size=args.block_size,
            progress=progress_writer,
            phase="source-snapshot-after",
            progress_files=args.progress_files,
            progress_bytes=args.progress_bytes,
        )
        after_manifest_path = os.path.join(report_dir, "source-after.jsonl")
        after_manifest_hash = write_snapshot_jsonl(source_after, after_manifest_path)
        source_after_summary = _summary_from_snapshot(source_after, after_manifest_path, after_manifest_hash)
        source_after_summary["errors"] = source_after["errors"]
        source_after_summary["issues"] = source_after["issues"]
        source_comparison = compare_source_snapshots(source_before, source_after)
        source_after_summary["comparisonToSourceBefore"] = source_comparison
        report["sourceAfter"] = source_after_summary
        report["sourceStableAcrossCopy"] = snapshot_is_clean(source_after) and source_comparison["matches"]
        if not report["sourceStableAcrossCopy"]:
            raise SnapshotFailure("source-changed-or-snapshot-incomplete-during-copy")

        if optional_dirs:
            for label, directory_path in optional_dirs:
                Path(directory_path).parent.mkdir(parents=True, exist_ok=True)
                _validate_path_chain(directory_path, require_leaf=False)
                if os.path.lexists(directory_path):
                    raise SnapshotFailure("lab-directory-created-during-copy: " + directory_path)
                Path(directory_path).mkdir()
                report["labDirectories"].append({
                    "purpose": label,
                    "path": directory_path,
                    "createdAtUtc": utc_now(),
                    "emptyAtCreation": True,
                })
        report["stage"] = "verified-copy"
        report["status"] = "verified_copy_external_paths_unassessed"
        progress_writer({
            "phase": "complete",
            "event": "verified-copy",
            "sourceFiles": source_before["fileCount"],
            "sourceBytes": source_before["regularFileSizeBytes"],
            "destinationFiles": destination_snapshot["fileCount"],
            "sourceStableAcrossCopy": True,
            "destinationMatchesSource": True,
        })
        exit_code = 0
    except Exception as exc:
        report["status"] = "failed"
        report["failure"] = {
            "stage": report["stage"],
            "type": type(exc).__name__,
            "detail": str(exc),
        }
        if progress_writer is not None:
            try:
                progress_writer({
                    "phase": report["stage"],
                    "event": "failed",
                    "errorType": type(exc).__name__,
                    "error": str(exc),
                })
            except OSError:
                pass
    finally:
        report["completedAtUtc"] = utc_now()
        if progress_writer is not None:
            progress_writer.close()
        _write_report(report_path, report)
    print("Report: " + report_path)
    print("Status: " + str(report["status"]))
    if report["failure"]:
        print("Failure: " + str(report["failure"]["detail"]), file=sys.stderr)
    return exit_code


def _add_common_limits(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-files", type=int, required=True)
    parser.add_argument("--max-bytes", type=int, required=True)
    parser.add_argument("--max-directories", type=int, default=10000)
    parser.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE)
    parser.add_argument("--progress-files", type=int, default=1000)
    parser.add_argument("--progress-bytes", type=int, default=2 * 1024 * 1024 * 1024)


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bounded read-only client inventory, ordinary offline clone, and missing-resource register."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    clone_parser = subparsers.add_parser("clone", help="snapshot, copy, and verify a complete source tree")
    clone_parser.add_argument("--source", required=True)
    clone_parser.add_argument("--destination", required=True)
    clone_parser.add_argument("--report-dir", required=True)
    clone_parser.add_argument("--expected-files", type=int)
    clone_parser.add_argument("--expected-bytes", type=int)
    clone_parser.add_argument("--reserve-bytes", type=int, default=5 * 1024 * 1024 * 1024)
    clone_parser.add_argument("--data-dir")
    clone_parser.add_argument("--logs-dir")
    clone_parser.add_argument("--saves-dir")
    clone_parser.add_argument("--baseline-json")
    clone_parser.add_argument("--baseline-sha256", default=EXPECTED_PREFLIGHT_SHA256)
    _add_common_limits(clone_parser)

    register_parser = subparsers.add_parser(
        "missing-resources",
        help="write the unresolved, hash-deduplicated resource-index absence register",
    )
    register_parser.add_argument("--source", required=True)
    register_parser.add_argument("--baseline-json", required=True)
    register_parser.add_argument("--output", required=True)
    register_parser.add_argument("--baseline-sha256", default=EXPECTED_PREFLIGHT_SHA256)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "clone":
            if args.reserve_bytes < 0:
                raise SnapshotFailure("invalid-reserve-bytes")
            return run_clone(args)
        if args.command == "missing-resources":
            register = build_missing_resource_register(
                args.source,
                args.baseline_json,
                args.output,
                expected_baseline_sha256=args.baseline_sha256,
            )
            print("Register: " + register["outputPath"])
            print("SHA256: " + register["outputSha256"])
            print(
                "Missing: hashes=%d unique-bytes=%d"
                % (register["summary"]["missingUniqueHashCount"], register["summary"]["missingUniqueHashDeclaredBytes"])
            )
            return 0
        parser.error("unsupported command")
    except SnapshotFailure as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
