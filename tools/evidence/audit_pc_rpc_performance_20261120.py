#!/usr/bin/env python3
"""Read-only static and evidence audit for PC business RPC performance.

The script does not import the game server, open a save, launch a service or
client, or mutate log/evidence inputs. By default it writes the requested
Markdown audit; pass --no-write to print it without creating a file.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any


AUDIT_DATE = "2026-11-20"
TIMING_FIELDS = ("rpc_ms", "duration_ms", "elapsed_ms", "ms")
TEXT_TIMING_MARKER = re.compile(
    rb"request_completed|duration_ms|rpc_ms|elapsed_ms|latency_ms", re.IGNORECASE
)
EXCLUDED_DIRS = {
    ".git", "node_modules", "__pycache__", "before", "sources", "runtime",
    "dist", "build", "out", "venv", ".venv",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        return None


def iter_files(root: Path, suffixes: set[str]) -> list[Path]:
    if not root.is_dir():
        return []
    found: list[Path] = []
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(name for name in dirs if name not in EXCLUDED_DIRS)
        parent = Path(directory)
        for name in files:
            path = parent / name
            if path.suffix.lower() in suffixes and not path.is_symlink():
                found.append(path)
    return sorted(found)


def read_ast(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    except (OSError, UnicodeError, SyntaxError):
        return None


def safe_literal(node: ast.AST, env: dict[str, Any]) -> Any | None:
    """Evaluate only literal containers and set expressions; never execute code."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        items = [safe_literal(item, env) for item in node.elts]
        if any(item is None for item in items):
            return None
        if isinstance(node, ast.Tuple):
            return tuple(items)
        if isinstance(node, ast.List):
            return list(items)
        try:
            return set(items)
        except TypeError:
            return None
    if isinstance(node, ast.Dict):
        pairs = [
            (safe_literal(key, env), safe_literal(value, env))
            for key, value in zip(node.keys, node.values)
        ]
        if any(key is None or value is None for key, value in pairs):
            return None
        try:
            return dict(pairs)
        except TypeError:
            return None
    if isinstance(node, ast.Call) and not node.keywords:
        if isinstance(node.func, ast.Name) and node.func.id in {"frozenset", "set", "tuple", "list"}:
            if len(node.args) > 1:
                return None
            value = safe_literal(node.args[0], env) if node.args else []
            if value is None:
                return None
            try:
                return {"frozenset": frozenset, "set": set, "tuple": tuple, "list": list}[
                    node.func.id
                ](value)
            except TypeError:
                return None
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "keys"
            and isinstance(node.func.value, ast.Name)
            and not node.args
        ):
            value = env.get(node.func.value.id)
            return set(value) if isinstance(value, dict) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = safe_literal(node.left, env)
        right = safe_literal(node.right, env)
        if left is None or right is None:
            return None
        try:
            return left | right
        except TypeError:
            return None
    return None


def numeric_ids(value: Any) -> set[int]:
    if type(value) is int:
        return {value}
    if isinstance(value, dict):
        return {key for key in value if type(key) is int}
    if isinstance(value, (tuple, list, set, frozenset)):
        return {item for item in value if type(item) is int}
    return set()


def numeric_dict_keys(node: ast.AST) -> set[int]:
    """Read numeric keys from a literal mapping even when its values are callables."""
    if not isinstance(node, ast.Dict):
        return set()
    result: set[int] = set()
    for key in node.keys:
        if key is None:
            continue
        try:
            value = ast.literal_eval(key)
        except (ValueError, TypeError, SyntaxError):
            continue
        if type(value) is int:
            result.add(value)
    return result


def top_level_constants(tree: ast.Module) -> dict[str, Any]:
    env: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                value = safe_literal(node.value, env)
                if value is not None:
                    env[target.id] = value
    return env


def post_login_allowlist(root: Path) -> tuple[set[int], str | None]:
    path = root / "v5_server/business/h07_local_initialization.py"
    tree = read_ast(path)
    if tree is None:
        return set(), "Unable to parse h07_local_initialization.py"
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "StageContract"
        ):
            continue
        for keyword in node.keywords:
            if keyword.arg == "authentication_handlers":
                try:
                    values = ast.literal_eval(keyword.value)
                except (ValueError, TypeError, SyntaxError):
                    return set(), "Unable to statically evaluate authentication_handlers"
                if isinstance(values, (tuple, list)) and all(type(value) is int for value in values):
                    return set(values), None
    return set(), "StageContract.authentication_handlers was not found"


def gateway_allowlist(root: Path) -> tuple[set[int], str | None]:
    path = root / "v5_server/business/h07_local_initialization.py"
    tree = read_ast(path)
    if tree is None:
        return set(), "Unable to parse h07_local_initialization.py"
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "StageContract"
        ):
            continue
        for keyword in node.keywords:
            if keyword.arg == "gateway_handlers":
                try:
                    values = ast.literal_eval(keyword.value)
                except (ValueError, TypeError, SyntaxError):
                    return set(), "Unable to statically evaluate gateway_handlers"
                if isinstance(values, (tuple, list)) and all(type(value) is int for value in values):
                    return set(values), None
    return set(), "StageContract.gateway_handlers was not found"


def active_dispatch_modules(root: Path) -> set[str]:
    """Read imports from the session/account dispatchers and gear registry."""
    base = "v5_server.business"
    modules: set[str] = {base + ".h07_account_snapshot", base + ".h07_initialization"}
    account_path = root / "v5_server/business/h07_account_snapshot.py"
    account_tree = read_ast(account_path)
    if account_tree is not None:
        dispatcher = next(
            (
                node
                for node in ast.walk(account_tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "_handle_extension_rpc"
            ),
            None,
        )
        if dispatcher is not None:
            for node in ast.walk(dispatcher):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.level:
                    module = base + (("." + node.module) if node.module else "")
                    for _ in range(max(0, node.level - 1)):
                        module = module.rpartition(".")[0]
                    if node.module:
                        modules.add(module)
                    else:
                        modules.update(base + "." + alias.name for alias in node.names)
                elif node.module and node.module.startswith(base + "."):
                    modules.add(node.module)

    gear_path = root / "v5_server/business/h07_gear_rpc.py"
    gear_tree = read_ast(gear_path)
    if gear_tree is not None:
        registry = next(
            (
                node
                for node in ast.walk(gear_tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "modules"
            ),
            None,
        )
        if registry is not None:
            for node in ast.walk(registry):
                if isinstance(node, ast.ImportFrom) and node.module == "v5_server.business":
                    modules.update(base + "." + alias.name for alias in node.names)
        gear_handler = next(
            (
                node for node in ast.walk(gear_tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "handle_gear_rpc"
            ),
            None,
        )
        if gear_handler is not None:
            for node in ast.walk(gear_handler):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(base + "."):
                    modules.add(node.module)
    return modules


def command_aliases(function: ast.AST) -> set[str]:
    aliases = {"frame.command"}
    if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and function.name == "_dispatch_frame":
        aliases.add("command")
    for node in ast.walk(function):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            is_frame_command = (
                isinstance(value, ast.Attribute)
                and value.attr == "command"
                and isinstance(value.value, ast.Name)
                and value.value.id == "frame"
            )
            is_getattr_command = (
                isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "getattr"
                and len(value.args) >= 2
                and isinstance(value.args[0], ast.Name)
                and value.args[0].id == "frame"
                and isinstance(value.args[1], ast.Constant)
                and value.args[1].value == "command"
            )
            if is_frame_command or is_getattr_command:
                aliases.update(target.id for target in targets if isinstance(target, ast.Name))
    return aliases


def is_command_expression(node: ast.AST, aliases: set[str]) -> bool:
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "command"
        and isinstance(node.value, ast.Name)
        and node.value.id == "frame"
    ):
        return True
    if isinstance(node, ast.Name) and node.id in aliases:
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) >= 2
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "frame"
        and isinstance(node.args[1], ast.Constant)
        and node.args[1].value == "command"
    )


def module_route_ids(tree: ast.Module, module_name: str) -> set[int]:
    env = top_level_constants(tree)
    result: set[int] = set()

    # Generic account/gear dispatcher tables. Exclude provider-source lists,
    # which carry initialization dependencies rather than callable routes.
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            name = target.id.upper()
            if ("RPC" in name or "HANDLER" in name) and "PROVIDER" not in name:
                result.update(numeric_ids(safe_literal(node.value, env)))
                result.update(numeric_dict_keys(node.value))

    # Route handlers and special session/account dispatchers. The small
    # expression evaluator recognizes only static values.
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (
            (node.name.startswith("handle_") and "rpc" in node.name.lower())
            or (module_name.endswith("h07_account_snapshot") and node.name == "_handle_extension_rpc")
            or (module_name.endswith("h07_initialization") and node.name == "_dispatch_frame")
            or (module_name.endswith("h07_gear_rpc") and node.name == "_handle_joint_query")
            or (module_name.endswith("h07_battle_target") and node.name == "handle_query")
        )
    ]
    for function in functions:
        local_env = dict(env)
        aliases = command_aliases(function)
        for node in ast.walk(function):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = safe_literal(node.value, local_env)
                for target in targets:
                    if isinstance(target, ast.Name):
                        if value is not None:
                            local_env[target.id] = value
                        name = target.id.upper()
                        if (
                            ("RPC" in name or "HANDLER" in name or name in {"HANDLERS", "ROUTES"})
                            and "PROVIDER" not in name
                        ):
                            result.update(numeric_ids(value))
                            result.update(numeric_dict_keys(node.value))

            if isinstance(node, ast.Compare):
                left = node.left
                is_command = is_command_expression(left, aliases)
                if is_command:
                    for operator, comparator in zip(node.ops, node.comparators):
                        if isinstance(operator, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                            result.update(numeric_ids(safe_literal(comparator, local_env)))
                            if isinstance(comparator, ast.Name):
                                result.update(numeric_ids(local_env.get(comparator.id)))

            # Some adapters select a request schema with _FIELDS.get(command)
            # and captured-query handlers use handlers.get(frame.command).
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":
                receiver = node.func.value
                if isinstance(receiver, ast.Name) and node.args:
                    argument = node.args[0]
                    is_command = is_command_expression(argument, aliases)
                    receiver_name = receiver.id.upper()
                    if is_command and (
                        "FIELD" in receiver_name
                        or "HANDLER" in receiver_name
                        or "RPC" in receiver_name
                        or receiver_name == "HANDLERS"
                    ):
                        result.update(numeric_ids(local_env.get(receiver.id)))

    return result


def build_routes(root: Path) -> dict[str, Any]:
    allowed, error = post_login_allowlist(root)
    gateway, gateway_error = gateway_allowlist(root)
    modules = active_dispatch_modules(root)
    routes: dict[str, set[int]] = {}
    module_errors: list[str] = []
    for module in sorted(modules):
        path = root.joinpath(*module.split(".")).with_suffix(".py")
        if not path.is_file():
            continue
        tree = read_ast(path)
        if tree is None:
            module_errors.append(module)
            continue
        found = module_route_ids(tree, module) & (allowed | gateway)
        if found:
            routes[module.rsplit(".", 1)[-1]] = found
    all_routes = set().union(*routes.values()) if routes else set()
    return {
        "allowlist": allowed,
        "allowlist_error": error,
        "gateway_allowlist": gateway,
        "gateway_error": gateway_error,
        "modules": routes,
        "route_ids": all_routes,
        "unmapped_allowlist": allowed - all_routes,
        "unmapped_gateway": gateway - all_routes,
        "dispatch_module_count": len(modules),
        "module_parse_errors": module_errors,
    }


def evidence_roots(root: Path, lab_root: Path | None) -> list[Path]:
    roots = [root / "docs/refactor/validation"]
    qa = root / "qa"
    if qa.is_dir():
        for path in qa.iterdir():
            if path.is_dir() and re.search(r"(performance|rpc|request)", path.name, re.I):
                roots.append(path)
    if lab_root is not None and (lab_root / "logs").is_dir():
        roots.append(lab_root / "logs")
    return roots


def flatten_json(value: Any, trail: str = ""):
    if isinstance(value, dict):
        yield trail, value
        for key, child in value.items():
            yield from flatten_json(child, f"{trail}.{key}" if trail else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from flatten_json(child, f"{trail}[{index}]")


def valid_ms(value: Any) -> float | None:
    if type(value) not in (int, float):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def scan_evidence(root: Path, lab_root: Path | None, timing_paths=()) -> dict[str, Any]:
    dirs = evidence_roots(root, lab_root)
    json_paths: set[Path] = set()
    jsonl_paths: set[Path] = set()
    for directory in dirs:
        json_paths.update(iter_files(directory, {".json"}))
        jsonl_paths.update(iter_files(directory, {".jsonl"}))
    qa = root / "qa"
    service_event_paths = {
        path for path in iter_files(qa, {".jsonl", ".1", ".2", ".3"})
        if re.fullmatch(r"service-events\.jsonl(?:\.\d+)?", path.name.lower())
    }
    jsonl_paths.update(service_event_paths)
    jsonl_paths.update(timing_paths)

    native_raw: list[dict[str, Any]] = []
    rpc_raw: list[dict[str, Any]] = []
    fixture_raw: list[dict[str, Any]] = []
    fixture_source_paths: set[Path] = set()
    json_errors: list[str] = []
    relevant_sources: Counter[str] = Counter()

    def record_objects(path: Path, values: Any) -> None:
        for trail, row in flatten_json(values):
            command = row.get("command")
            if type(command) is not int:
                continue
            has_timing_sample = False
            duration = valid_ms(row.get("duration_ms"))
            if row.get("event") == "synthetic_rpc" and duration is not None:
                storage = row.get("storage")
                if storage in ("sqlite", "fixture"):
                    fixture_raw.append({"command": command, "ms": duration,
                                        "boundary": "regression/" + storage,
                                        "source": str(path), "result": row.get("result")})
                    relevant_sources[str(path)] += 1
                continue
            from_service_events = path in service_event_paths
            game_request_event = (
                row.get("event") == "request_completed" and row.get("transport") == "game"
            )
            has_native_shape = (
                duration is not None
                and (
                    row.get("event") == "request_completed"
                    or (row.get("transport") in {"game", "http"} and "status" in row)
                    or ("status" in row and "name" in row and any(part in trail.lower() for part in ("native", "request")))
                )
            )
            if has_native_shape and (not from_service_events or game_request_event):
                native_raw.append(
                    {
                        "command": command,
                        "ms": duration,
                        "name": str(row.get("name", "")),
                        "status": str(row.get("status", "")),
                        "instance": str(row.get("instance", row.get("service_instance", ""))),
                        "at": str(row.get("at", "")),
                        "service_event": from_service_events,
                        "source": str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                        "trail": trail,
                    }
                )
                has_timing_sample = True

            for field in ("rpc_ms", "ms"):
                latency = valid_ms(row.get(field))
                if latency is not None:
                    sample = {
                        "command": command,
                        "ms": latency,
                        "field": field,
                        "boundary": str(row.get("boundary", "")),
                        "source": str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                        "trail": trail,
                        "name": str(row.get("name", row.get("label", ""))),
                    }
                    if sample["boundary"] or path in fixture_source_paths:
                        fixture_raw.append(sample)
                    else:
                        rpc_raw.append(sample)
                    has_timing_sample = True

            # Feature-level service request reports use command + duration_ms
            # without the newer event/transport wrapper.
            if (
                duration is not None
                and not from_service_events
                and not has_native_shape
                and "result_code" in row
                and "status" in row
            ):
                native_raw.append(
                    {
                        "command": command,
                        "ms": duration,
                        "name": str(row.get("name", "")),
                        "status": str(row.get("status", "")),
                        "instance": str(row.get("instance", "")),
                        "at": str(row.get("at", "")),
                        "service_event": from_service_events,
                        "source": str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                        "trail": trail,
                    }
                )
                has_timing_sample = True
            if has_timing_sample:
                relevant_sources[str(path)] += 1

    for path in sorted(json_paths):
        value = safe_json(path)
        if value is None:
            json_errors.append(str(path))
            continue
        if isinstance(value, dict):
            scope = str(value.get("scope", "")).lower()
            if "synthetic" in scope and "fixture" in scope:
                fixture_source_paths.add(path)
        record_objects(path, value)
    for path in sorted(jsonl_paths):
        try:
            with path.open("r", encoding="utf-8-sig", errors="strict") as stream:
                for line_number, line in enumerate(stream, 1):
                    if not line.strip():
                        continue
                    try:
                        record_objects(path, json.loads(line))
                    except (json.JSONDecodeError, RecursionError):
                        json_errors.append(f"{path}:{line_number}")
        except (OSError, UnicodeError):
            json_errors.append(str(path))

    # Parent/child evidence reports frequently repeat the same native event.
    # Use its service instance, timestamp, route, outcome, name and duration.
    def dedupe_native(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        native_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        for row in rows:
            key = (row["instance"], row["at"], row["command"], round(row["ms"], 6))
            if key not in native_by_key:
                native_by_key[key] = {**row, "names": {row["name"]} if row["name"] else set()}
            elif row["name"]:
                native_by_key[key]["names"].add(row["name"])
        return list(native_by_key.values())

    service_event_native = [row for row in native_raw if row["service_event"]]
    service_event_deduped = dedupe_native(service_event_native)
    supplemental_native = dedupe_native([row for row in native_raw if not row["service_event"]])
    # The qa service event stream is the canonical request distribution. Keep
    # report-only copies separate so they cannot inflate the primary counts.
    native = service_event_deduped or supplemental_native

    # Direct benchmarks lack a stable event ID; preserve each stored observation
    # and group it by evidence file instead of pretending it is a single run.
    rpc = rpc_raw

    lab_log_inventory = {
        "files": 0,
        "json_files": 0,
        "jsonl_files": 0,
        "text_files": 0,
        "text_files_with_timing_markers": 0,
        "text_timing_marker_count": 0,
        "json_request_timing_objects": 0,
        "extension_counts": Counter(),
    }
    if lab_root is not None and (lab_root / "logs").is_dir():
        log_root = lab_root / "logs"
        for path in iter_files(log_root, {".json", ".jsonl", ".log", ".bin"}):
            lab_log_inventory["files"] += 1
            lab_log_inventory["extension_counts"][path.suffix.lower() or "<none>"] += 1
            if path.suffix.lower() == ".json":
                lab_log_inventory["json_files"] += 1
            elif path.suffix.lower() == ".jsonl":
                lab_log_inventory["jsonl_files"] += 1
            elif path.suffix.lower() == ".log":
                lab_log_inventory["text_files"] += 1
                count = 0
                try:
                    with path.open("rb") as stream:
                        for line in stream:
                            count += len(TEXT_TIMING_MARKER.findall(line))
                except OSError:
                    continue
                lab_log_inventory["text_timing_marker_count"] += count
                if count:
                    lab_log_inventory["text_files_with_timing_markers"] += 1
        for path in json_paths:
            if path.is_relative_to(log_root):
                value = safe_json(path)
                if value is not None:
                    for _, row in flatten_json(value):
                        if type(row.get("command")) is int and any(valid_ms(row.get(key)) is not None for key in TIMING_FIELDS):
                            lab_log_inventory["json_request_timing_objects"] += 1

    return {
        "roots": [str(path) for path in dirs],
        "json_files": len(json_paths),
        "jsonl_files": len(jsonl_paths),
        "json_errors": json_errors,
        "native_events": native,
        "supplemental_native_events": supplemental_native,
        "native_duplicates_removed": len(native_raw) - len(service_event_deduped) - len(supplemental_native),
        "service_event_files": len(service_event_paths),
        "service_event_raw_events": len(service_event_native),
        "service_event_deduped_events": len(service_event_deduped),
        "service_event_contributing_files": len({row["source"] for row in service_event_deduped}),
        "service_event_commands": len({row["command"] for row in service_event_deduped}),
        "service_event_stats": stats([row["ms"] for row in service_event_deduped]),
        "service_event_native_events": service_event_deduped,
        "rpc_samples": rpc,
        "fixture_samples": fixture_raw,
        "fixture_source_files": len({row["source"] for row in fixture_raw}),
        "source_sample_counts": dict(sorted(relevant_sources.items())),
        "lab_log_inventory": lab_log_inventory,
    }


def nearest_percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[min(index, len(ordered) - 1)]


def stats(values: list[float]) -> dict[str, float | None]:
    return {
        "min": min(values) if values else None,
        "p50": nearest_percentile(values, 0.50),
        "p95": nearest_percentile(values, 0.95),
        "max": max(values) if values else None,
    }


def fmt_ms(value: float | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


def format_id_list(ids: set[int] | list[int]) -> str:
    return ", ".join(str(value) for value in sorted(ids)) or "—"


def matching_test_files(root: Path, module: str) -> list[str]:
    network_tests = root / "tests/network"
    if not network_tests.is_dir():
        return []
    basename = module.rsplit(".", 1)[-1]
    candidates = {basename, basename.removesuffix("_adapter"), basename.removesuffix("_projector")}
    matches = []
    for path in network_tests.glob("test_*.py"):
        if any(candidate in path.stem for candidate in candidates):
            matches.append(str(path.relative_to(root)))
    return sorted(matches)


def native_event_stats(events: list[dict[str, Any]]) -> dict[str, Any]:
    by_command: dict[int, list[float]] = defaultdict(list)
    by_command_status: dict[int, Counter[str]] = defaultdict(Counter)
    by_status: Counter[str] = Counter()
    for row in events:
        by_command[row["command"]].append(row["ms"])
        by_status[row["status"]] += 1
        by_command_status[row["command"]][row["status"]] += 1
    return {
        "count": len(events),
        "commands": by_command,
        "command_status": by_command_status,
        "status": by_status,
        "overall": stats([row["ms"] for row in events]),
        "heartbeat_count": len(by_command.get(10050, [])),
    }


def rpc_sample_stats(samples: list[dict[str, Any]]) -> dict[str, Any]:
    by_command: dict[int, list[float]] = defaultdict(list)
    by_source: Counter[str] = Counter()
    for row in samples:
        by_command[row["command"]].append(row["ms"])
        by_source[row["source"]] += 1
    return {"commands": by_command, "sources": by_source, "count": len(samples)}


def fixture_boundary_stats(samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in samples:
        boundary = row["boundary"]
        entry = grouped.setdefault(boundary, {"count": 0, "commands": set(), "sources": set()})
        entry["count"] += 1
        entry["commands"].add(row["command"])
        entry["sources"].add(row["source"])
    return grouped


def external_supplement() -> list[dict[str, str]]:
    """Measurements supplied separately for this audit."""
    return [
        {
            "name": "r677 冷登录离线 A/B",
            "detail": "`bench_native_login.py`：8,085 ms → 6,931 ms；198 帧、冷启动摘要及登录事务效果摘要一致。",
        },
        {
            "name": "r705 黑区切档离线 A/B",
            "detail": "回放实机的 16 次切档，冻结版中位 477 ms，优化版中位 304 ms，另一次复跑为 370 ms。两次规则校验合计中位 0.079 ms。回包和冷恢复摘要一致。",
        },
        {
            "name": "刻印研发购买离线 A/B",
            "detail": "同一份购买前备份、固定时间，各测三轮。材料 32000230 中位从 2.61 s 降到 1.68 s，刻印 32000021 从 2.74 s 降到 2.07 s。两笔购买各自的三帧回包与通知逐字节相同，扣款及冷重开到账一致。",
        },
        {
            "name": "r677 实机登录及带分析器 profile",
            "detail": "10200 实机登录 7,111 ms；分析器开销下 3 次状态编码累计 8.28 s、183 次分区编码。profile 累计值是带分析器采样，不能当作 7,111 ms 墙钟时间。",
        },
        {
            "name": "r677→r705 最新手测入口",
            "detail": "20012 两件购买：2,265/1,913 ms；44024：16 次调用，325–526 ms；梦境 54032：546 ms；梦境 45112：361 ms。该组独立提供，保留在混合历史分布之外。",
        },
    ]


def external_supplement_commands() -> set[int]:
    """Command IDs explicitly supplied with the independent measurements."""
    return {10200, 20012, 44024, 54032, 45112}


def render_markdown(root: Path, lab_root: Path | None, routes: dict[str, Any], evidence: dict[str, Any]) -> str:
    allowlist = routes["allowlist"]
    route_ids = routes["route_ids"]
    unmapped = routes["unmapped_allowlist"]
    gateway_ids = routes["gateway_allowlist"]
    modules: dict[str, set[int]] = routes["modules"]
    native = evidence["native_events"]
    native_info = native_event_stats(native)
    rpc_info = rpc_sample_stats(evidence["rpc_samples"])

    native_by_command = native_info["commands"]
    supplemental_native_by_command = native_event_stats(evidence["supplemental_native_events"])["commands"]
    rpc_by_command = rpc_info["commands"]
    non_heartbeat_stats = stats(
        [row["ms"] for row in evidence["native_events"] if row["command"] != 10050]
    )
    non_heartbeat_ok = [
        row["ms"] for row in evidence["native_events"]
        if row["command"] != 10050 and row["status"] == "ok"
    ]
    non_heartbeat_ok_stats = stats(non_heartbeat_ok)
    fixture_boundaries = fixture_boundary_stats(evidence["fixture_samples"])
    fixture_by_command: dict[int, list[float]] = defaultdict(list)
    for row in evidence["fixture_samples"]:
        fixture_by_command[row["command"]].append(row["ms"])
    external_route_ids = external_supplement_commands()
    sampled_ids = (
        set(native_by_command)
        | set(supplemental_native_by_command)
        | set(rpc_by_command)
        | set(fixture_by_command)
        | external_route_ids
    )
    route_sampled = route_ids & sampled_ids
    route_unmeasured = route_ids - sampled_ids
    test_map = {name: matching_test_files(root, name) for name in modules}
    modules_with_tests = sum(bool(paths) for paths in test_map.values())
    lifecycle_ids = {10038, 10042, 10050, 10200} & route_ids
    init_ids = set(modules.get("h07_initialization", set()))
    init_ack_ids = init_ids - lifecycle_ids - {38014, 38016}
    telemetry_ids = {38014, 38016} & init_ids
    module_table = []
    for name in sorted(modules):
        ids = modules[name]
        n_count = sum(len(native_by_command.get(command, [])) for command in ids)
        r_count = sum(len(rpc_by_command.get(command, [])) for command in ids)
        f_count = sum(len(fixture_by_command.get(command, [])) for command in ids)
        external_count = len(ids & external_route_ids)
        no_timing = ids - sampled_ids
        module_table.append(
            f"| `{name}` | {len(ids)} | {format_id_list(ids)} | {n_count} | {r_count} | {f_count} | {external_count} | {format_id_list(no_timing)} | {len(test_map[name])} |"
        )

    family_counts: dict[str, set[int]] = defaultdict(set)
    for module_name, ids in modules.items():
        family = module_name.split("_", 1)[0]
        family_counts[family].update(ids)
    family_table = []
    for family in sorted(family_counts):
        ids = family_counts[family]
        family_table.append(
            f"| {family} | {len(ids)} | {len(ids & sampled_ids)} | {len(ids - sampled_ids)} |"
        )

    native_table = []
    native_name_groups: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for row in evidence["native_events"]:
        native_name_groups[(row["command"], row["name"] or "(no event name)")].append(row)
    names_per_command: dict[int, set[str]] = defaultdict(set)
    for command, event_name in native_name_groups:
        names_per_command[command].add(event_name)
    native_name_table = []
    for (command, event_name), rows in sorted(native_name_groups.items()):
        if len(names_per_command[command]) < 2:
            continue
        values = [row["ms"] for row in rows]
        value_stats = stats(values)
        status_counts = dict(Counter(row["status"] for row in rows))
        native_name_table.append(
            f"| {command} | {event_name} | {len(rows)} | {fmt_ms(value_stats['p50'])} | {fmt_ms(value_stats['p95'])} | {fmt_ms(value_stats['max'])} | {status_counts} |"
        )
    for command in sorted(native_by_command):
        values = native_by_command[command]
        value_stats = stats(values)
        route_owners = ", ".join(f"`{name}`" for name in sorted(name for name, ids in modules.items() if command in ids)) or "admission/control only"
        event_names = sorted(
            {
                name
                for row in evidence["native_events"]
                if row["command"] == command
                for name in row.get("names", {row.get("name", "")})
                if name
            }
        )
        name_summary = "; ".join(event_names[:4])
        if len(event_names) > 4:
            name_summary += f"; +{len(event_names) - 4} names"
        native_table.append(
            f"| {command} | {len(values)} | {fmt_ms(value_stats['p50'])} | {fmt_ms(value_stats['p95'])} | {fmt_ms(value_stats['max'])} | {dict(native_info['command_status'][command])} | {name_summary or '—'} | {route_owners} |"
        )

    rpc_table = []
    for command in sorted(rpc_by_command):
        values = rpc_by_command[command]
        value_stats = stats(values)
        sources = sorted({row["source"] for row in evidence["rpc_samples"] if row["command"] == command})
        short_sources = ", ".join(f"`{Path(source).name}`" for source in sources[:3])
        if len(sources) > 3:
            short_sources += f", +{len(sources) - 3} files"
        rpc_table.append(
            f"| {command} | {len(values)} | {fmt_ms(value_stats['p50'])} | {fmt_ms(value_stats['p95'])} | {fmt_ms(value_stats['max'])} | {short_sources} |"
        )

    fixture_table = []
    for boundary, detail in sorted(
        fixture_boundaries.items(), key=lambda item: (-item[1]["count"], item[0])
    ):
        fixture_table.append(
            f"| {boundary or 'boundary 未记录'} | {detail['count']} | {len(detail['commands'])} | {len(detail['sources'])} |"
        )

    lab = evidence["lab_log_inventory"]
    extensions = ", ".join(f"`{key}` {value}" for key, value in sorted(lab["extension_counts"].items())) or "未发现"
    source_lines = []
    for path, count in evidence["source_sample_counts"].items():
        try:
            relative = str(Path(path).relative_to(root))
        except ValueError:
            relative = path
        source_lines.append(f"| `{relative}` | {count} | {sha256_file(Path(path)) if Path(path).is_file() else '—'} |")

    native_ratio = (100.0 * native_info["heartbeat_count"] / native_info["count"]) if native_info["count"] else 0.0
    non_heartbeat = native_info["count"] - native_info["heartbeat_count"]
    external_rows = "\n".join(f"| {row['name']} | {row['detail']} |" for row in external_supplement())

    lines = [
        f"# PC RPC 业务性能审计（{AUDIT_DATE}）",
        "",
        "## 范围与结论",
        "",
        "本审计只读取当前工作树、已留存的 QA JSON/JSONL 证据，以及可选的 sibling lab 日志目录。路由通过 Python AST 静态检查，不导入业务模块；没有启动服务或游戏，也没有改生产代码。QA 脚本只会在显式输出目标上写审计 Markdown。",
        "",
        f"当前 `h07_local_initialization.STAGE_CONTRACT.authentication_handlers` 有 **{len(allowlist)}** 个唯一准入 ID；它只说明服务准许接收，不等于 {len(allowlist)} 个业务场景均实现或成功。静态读取覆盖 `h07_initialization._dispatch_frame`、`h07_account_snapshot._handle_extension_rpc`、`h07_gear_rpc.modules()` 注册表及其已知局部处理器，并识别到 **{len(route_ids)}** 个唯一 gateway/业务分派 selector，分布于 **{len(modules)}** 个模块。认证 ID 静态未映射 **{len(unmapped)}** 个，gateway ID 未映射 **{len(routes['unmapped_gateway'])}** 个。静态可分派不等于客户端页面自然可达或有效请求成功。",
        "",
        f"QA game `request_completed` 共 **{native_info['count']}** 条，覆盖 **{len(native_by_command)}** 个命令；其中 `{10050}` 心跳占 **{native_info['heartbeat_count']} ({native_ratio:.1f}%)**，其余请求 {non_heartbeat} 条。排除心跳后 `status=ok` 的 {len(non_heartbeat_ok)} 条 p50/p95/max = **{fmt_ms(non_heartbeat_ok_stats['p50'])}/{fmt_ms(non_heartbeat_ok_stats['p95'])}/{fmt_ms(non_heartbeat_ok_stats['max'])} ms**。计入原生请求、离线 RPC、合成 fixture 及本次另附的 5 个带 command 独立手测后，有计时记录的静态 command ID **{len(route_sampled)}/{len(route_ids)}**，仍无 command ID 计时 **{len(route_unmeasured)}** 个；共享 command 跨模块或业务语义，命令级记录不保证每个 owner/path 都测过。历史计时不等同于当前客户端入口实测。",
        "",
        f"QA `service-events.jsonl` 共 **{evidence['service_event_files']}** 个文件，其中 **{evidence['service_event_contributing_files']}** 个含 game `request_completed`；提取 {evidence['service_event_raw_events']} 条 game 请求，按 instance/时间/command/duration 去重后 **{evidence['service_event_deduped_events']}** 条、**{evidence['service_event_commands']}** 种命令。该跨日期/副本分布 p50/p95/max = **{fmt_ms(evidence['service_event_stats']['p50'])}/{fmt_ms(evidence['service_event_stats']['p95'])}/{fmt_ms(evidence['service_event_stats']['max'])} ms**；另有 {len(evidence['supplemental_native_events'])} 条 validation JSON 原生计时副本单独计入覆盖判断，不与此分布相加。两组均不代表 r677 当前基线。",
        "",
        "已保存的计时显示两个不同瓶颈：r677 的冷登录路径仍以秒计；普通 H07/H08 持久化 RPC 的历史分析曾从 5–6 秒降至数百毫秒，但这些历史数据不能代表 2026-11-20 的完整路由面。H09 新玩法及多数商业入口缺少当前版本、逐 RPC 的正向端到端测量。",
        "",
        "## 路由覆盖口径",
        "",
        "- `authentication_handlers` 是服务端准入清单；它不等价于所有场景均已实现，也不证明有效路径返回成功。gateway handshake 与 post-login command 分开解析。",
        "- 静态 selector 来自连接/初始化状态分派、命令比较、局部 handler 表、RPC schema 表和注册模块调用链；多模块可以共享 command，模块计数会重叠，唯一 ID 按集合去重。",
        "- 按 h07/h08/h09 统计的族计数也会因为共享 command 跨模块而重叠，不能相加替代总唯一 ID。",
        "- `10038/10042/10050/10200` 属于 gateway/auth/heartbeat/login initialization 生命周期；`38014/38016` 是 telemetry/stay-time。它们保留在总表中，但不按普通用户业务交易解释。",
        "- 命令数字不保证业务语义唯一。native event table 同时列出持久化 `name`；例如 `11010` 两种签到、`20012` 三类商店、`54030/54032` 的周玩法与夺回记录按 name 区分。无 name 的独立手测只按 supplied scope 标注。",
        "- 测试覆盖列只表示存在命名匹配的 `tests/network/test_*.py` 文件，不表示本轮运行了测试。",
        "",
        "### 高层覆盖",
        "",
        "| 路由族 | 唯一静态 command ID | 有 command 级计时 | 无 command 级计时 |",
        "| --- | ---: | ---: | ---: |",
        *family_table,
        "",
        f"静态路由模块中 **{modules_with_tests}/{len(modules)}** 个有名称匹配的网络测试文件；当前审计未执行任何测试。",
        "",
        "### 静态路由与计时覆盖明细",
        "",
        "| 模块/handler 来源 | command ID 数 | 明确路由 ID | 原生 game 请求样本 | 独立 RPC 样本 | 合成 fixture 计时记录 | 独立手测 ID 数 | 全局无计时的 command ID | 匹配测试文件数 |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |",
        *module_table,
        "",
        "### 准入表中未映射到静态 selector 的 ID",
        "",
        format_id_list(unmapped),
        "",
        f"gateway_handlers 未映射：{format_id_list(routes['unmapped_gateway'])}。目前两组均无静态未映射 ID；此前读取器遗漏的局部 callable 字典、`getattr(frame, 'command')` selector、会话分派和 Gear 子处理器已纳入本版 AST 扫描。",
        "",
        "| 路由层 | 唯一 ID | 命令 ID | 说明 |",
        "| --- | ---: | --- | --- |",
        f"| session/gateway/auth/login lifecycle | {len(lifecycle_ids)} | {format_id_list(lifecycle_ids)} | 包含 gateway handler `{format_id_list(gateway_ids)}`；`10050` 与认证准入重合。 |",
        f"| post-login initialization ack/push | {len(init_ack_ids)} | {format_id_list(init_ack_ids)} | 本地确认、通知回执和初始化选择回调；按实际 event name 区分用途。 |",
        f"| telemetry/stay-time | {len(telemetry_ids)} | {format_id_list(telemetry_ids)} | 分别为遥测和停留时长入口。 |",
        "",
        "",
        "## 已有耗时分布",
        "",
        "原生服务请求日志中的 `duration_ms` 含服务端排队、处理和发送路径；它不是 UI 端到端时间。离线 direct RPC 样本调用业务/编解码/持久化路径，不包含客户端动画、网络传输或页面停顿。不同证据版本与资格状态不应直接当成同一基线。分位数采用 nearest-rank。",
        "",
        f"原生请求汇总：{native_info['count']} 条，状态统计 `{dict(native_info['status'])}`；全体 min/p50/p95/max = **{fmt_ms(native_info['overall']['min'])}/{fmt_ms(native_info['overall']['p50'])}/{fmt_ms(native_info['overall']['p95'])}/{fmt_ms(native_info['overall']['max'])} ms**。排除 `{10050}` 心跳后的 {non_heartbeat} 条请求，min/p50/p95/max = **{fmt_ms(non_heartbeat_stats['min'])}/{fmt_ms(non_heartbeat_stats['p50'])}/{fmt_ms(non_heartbeat_stats['p95'])}/{fmt_ms(non_heartbeat_stats['max'])} ms**。两组都跨日期和副本，只用于查看已存档分布，不是 r677/r705 SLA。",
        "",
        "### 原生服务请求：按命令",
        "",
        "| 请求 command | 样本数 | p50 ms | p95 ms | max ms | status counts | 日志 event name | 静态路由归属 |",
        "| ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
        *native_table,
        "",
        "### 共用 command 的 event name 耗时拆分",
        "",
        "只列 raw service event 中一个 command 对应多个 `name` 的组。这样保留商店、签到、玩法或拒绝分支的语义差异；无 `name` 的独立手测仍在上节按提供的玩法上下文单列。",
        "",
        "| command | event name | 样本数 | p50 ms | p95 ms | max ms | status counts |",
        "| ---: | --- | ---: | ---: | ---: | ---: | --- |",
        *(native_name_table or ["| — | 无多 name 命令 | 0 | — | — | — | — |"]),
        "",
        "### 离线直接 RPC 耗时证据：按命令",
        "",
        "表中仅包含非合成 fixture 的 `rpc_ms`/`ms` 记录，来自多个时间点和隔离副本；不合并成单一当前版本 SLA。没有 `command` 字段的 provider 初始化/冷回放微基准另见下面的基线说明。",
        "",
        "| command | 记录条数 | p50 ms | p95 ms | max ms | 证据文件 |",
        "| ---: | ---: | ---: | ---: | ---: | --- |",
        *(rpc_table or ["| — | 0 | — | — | — | 无可解析的直接 command timing 样本 |"]),
        "",
        "### 合成 disposable fixture 计时：按调用边界",
        "",
        f"扫描到 {len(evidence['fixture_samples'])} 条记录、{len({row['command'] for row in evidence['fixture_samples']})} 个命令、{evidence['fixture_source_files']} 个 fixture 文件。它们使用小型合成/隔离 fixture，不含 service/client/network E2E；调用边界可能嵌套，所以下表只列观测条数和命令覆盖，不跨边界计算延迟分位数或相加。",
        "",
        "| 调用边界 | 计时记录数 | 命令数 | 文件数 |",
        "| --- | ---: | ---: | ---: |",
        *(fixture_table or ["| 无 | 0 | 0 | 0 |"]),
        "",
        "### 重点历史/当前 A/B",
        "",
        "| 路径 | 已有测量 | 范围与限制 |",
        "| --- | --- | --- |",
        "| 角色装备/交易 H07 | 旧 revision 194 单笔基线 5.65–6.05 s；检查点后常见 0.2–0.35 s；连续收取 5 个 2.114 s、派遣 5 个 0.976 s。 | 直接业务 RPC + 持久化，临时副本；历史优化证据，不代表当前 r677 所有交易。见 `docs/refactor/validation/h08/rpc-performance-23.json`。 |",
        "| 初始化及 196 provider 冷回放 | warm 196 462→380 ms；forced-cold 196 2,899→2,794 ms。 | 10/25 前后 r463 附近的离线样本；仍约 2.8 s 冷回放。见 `docs/refactor/validation/h08/catalog-performance-review-58.json`。 |",
        "| r600 签到/商店/跃迁 | 新领取和持久化交易约 1.6–2.3 s；跃迁保存最终约 166–268 ms。 | 冻结副本、真实 codec/save 路径；用户资格和正式 UI 等待不等同。见 `docs/refactor/h08-overall-performance-20261031.md`。 |",
        "",
        "### 本次另附的独立实测",
        "",
        "以下数据来自同一任务中的独立输入，不属于脚本扫描到的历史事件分布；不把不同版本、实机与离线数据合并成一个 percentile。",
        "",
        "| 测量 | 数据与口径 |",
        "| --- | --- |",
        *external_rows.splitlines(),
        "",
        "### 检出的持久化计时证据文件",
        "",
        "| 文件 | 样本对象数 | SHA-256 |",
        "| --- | ---: | --- |",
        *(source_lines or ["| 无 | 0 | — |"]),
        "",
        "### Raw lab 日志目录清点",
        "",
        f"目录：`{str(lab_root / 'logs') if lab_root else '未传入 --lab-root'}`。脚本看到 {lab['files']} 个 `.json/.jsonl/.log/.bin` 文件；扩展名分布：{extensions}。JSON 命令计时对象 {lab['json_request_timing_objects']}，文本计时标记 {lab['text_timing_marker_count']}，命中文本文件 {lab['text_files_with_timing_markers']}。marker 扫描是可复跑的读取统计，不会输出原始日志行。",
        "",
        "## 未实测入口与优先级",
        "",
        "“未实测”指在审计可读的现有证据里没有足够的 route-specific latency sample；静态网络测试、可见 client callback、某次 handler 执行，以及 native success/拒绝，均不能互相替代。",
        "",
        "| 优先级 | 路径 | 现状 | 下一轮测量边界 |",
        "| --- | --- | --- | --- |",
        "| P0 | 冷登录、10200 初始化、登录事务和 198 帧状态发布 | r677 实机仍 7.111 s；离线 A/B 下降到 6.931 s，仍为秒级。 | 继续以当前 revision 的隔离副本做 A/B：统一输入/保存副本、无分析器墙钟、拆分状态投影/编码/持久化；核对 198 帧内容和冷态一致，保留真机 7.111 s 作为服务实测参照。 |",
        "| P1 | H07 gear / role ledger：装备、角色成长、背包、商店、任务、邮件、通行证 | 有历史 fixture/离线读写证据；混合历史不足以说明 r705 当前提交、目标存档规模和真实成功资格。 | 在隔离副本对常见读/写、长账本、重复拒绝、冷首请求分层采样；逐项记录 handler、codec、持久化和 end-to-end。每笔 CAS/原子落盘保持原语义。 |",
        f"| P1 | 黑区/周常、核心验证、Ω、虚构推演、战棋与 H09 小游戏的入场/操作/结算 | 统计上有 {len(route_unmeasured)} 个静态路由 ID 没有任何 route-specific timing sample；H09 玩法多数缺当前客户端有效请求与结算时延。 | 按一次准备、一次非战斗操作、一次真实有效结算分别量 handler、编码/推送、保存；失败请求单独列出；不把 63000/result2 的拒绝当成功路径耗时。 |",
        "| P2 | 大列表/目录/记录类查询：主界面 provider、抽取历史、邮件、捕获内容、每周玩法目录 | 现有 196 provider 初始化已有 2.8 s 冷回放基线，页面单路 query 多为少样本。 | 确认 provider 输出大小与 codec 时间，覆盖冷首次/热重复/最大有效列表，区分静态资源加载和服务端处理。 |",
        f"| P3 | 心跳、遥测/停留时长、聊天等低成本/非核心路径 | 心跳有 {native_info['heartbeat_count']}/{native_info['count']} 个原生请求样本并主导总体分布；遥测本地丢弃样本也较多。 | 维持健康阈值/拒绝稳定性监控即可；从业务性能汇总排除心跳。 |",
        "",
        "优先级基于用户等待、状态投影/持久化复杂度和当前缺测程度，不代表每项都已确认存在回归。",
        "",
        "## 可重复运行",
        "",
        "从仓库根目录运行：",
        "",
        "```powershell",
        "python -B tools/evidence/audit_pc_rpc_performance_20261120.py",
        "```",
        "",
        "默认读取 `docs/refactor/validation/**`、`qa/**/service-events.jsonl`、名称匹配 performance/rpc/request 的 `qa` 子目录，以及存在时的 sibling `ag-local-lab/logs`；只写回本审计文档。若 lab 路径不同，可传 `--lab-root D:\\path\\to\\ag-local-lab`。要只预览输出，传 `--no-write`。脚本不启动游戏或服务，不执行测试。",
        "",
        f"静态 allowlist 解析状态：{routes['allowlist_error'] or '成功'}。输入 JSON 解析错误：{len(evidence['json_errors'])}；handler 模块解析错误：{len(routes['module_parse_errors'])}。",
        "",
    ]
    regression = [row for row in evidence["fixture_samples"] if row["boundary"].startswith("regression/")]
    if regression:
        lines.extend(["", "## 本次网络回归的请求耗时", "",
                      "按响应结果与存储后端分组。计时覆盖处理器返回，客户端网络传输和界面刷新另行实测。",
                      "", "| 存储 | 响应结果 | 请求数 | 命令数 | p50 ms | p95 ms |",
                      "| --- | --- | ---: | ---: | ---: | ---: |"])
        groups = defaultdict(list)
        successes = defaultdict(list)
        for row in regression:
            result = row["result"]
            label = "未含结果码" if result is None else ("成功" if result == 0 else "非零结果")
            storage = row["boundary"].split("/")[1]
            groups[(storage, label)].append(row)
            if storage == "sqlite" and result == 0:
                successes[row["command"]].append(row["ms"])
        for (storage, label), rows in sorted(groups.items()):
            times = stats([row["ms"] for row in rows])
            lines.append(f"| {storage} | {label} | {len(rows)} | {len({r['command'] for r in rows})} "
                         f"| {fmt_ms(times['p50'])} | {fmt_ms(times['p95'])} |")
        lines.extend(["", "成功响应至少三次的 SQLite 命令按 p95 降序列出前十项。",
                      "", "| 命令 | 样本 | p50 ms | p95 ms |", "| ---: | ---: | ---: | ---: |"])
        slowest = [(stats(ms), cmd, len(ms)) for cmd, ms in successes.items() if len(ms) >= 3]
        for times, cmd, count in sorted(slowest, key=lambda item: (-item[0]["p95"], item[1]))[:10]:
            lines.append(f"| {cmd} | {count} | {fmt_ms(times['p50'])} | {fmt_ms(times['p95'])} |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    default_root = Path(__file__).resolve().parent.parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=default_root)
    parser.add_argument(
        "--lab-root",
        type=Path,
        default=default_root.parent / f"{default_root.name}-lab",
        help="Sibling lab root containing logs/ (read-only).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/refactor/pc-rpc-performance-audit-20261120.md"),
        help="Markdown report path, relative to --repo-root unless absolute.",
    )
    parser.add_argument("--no-write", action="store_true", help="Print the report without writing it.")
    parser.add_argument("--rpc-timings", type=Path, action="append", default=[],
                        help="Include the JSONL emitted by run_python_tests.py --rpc-timings.")
    args = parser.parse_args()
    root = args.repo_root.resolve()
    lab_root = args.lab_root.resolve() if args.lab_root else None
    routes = build_routes(root)
    evidence = scan_evidence(root, lab_root, [path.resolve(strict=True) for path in args.rpc_timings])
    report = render_markdown(root, lab_root, routes, evidence)
    if args.no_write:
        sys.stdout.write(report)
        return 0
    output = args.output if args.output.is_absolute() else root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8", newline="\n")
    print(f"Wrote {output}")
    print(
        f"allowlist={len(routes['allowlist'])} static_routes={len(routes['route_ids'])} "
        f"unmapped={len(routes['unmapped_allowlist'])} native_events={len(evidence['native_events'])} "
        f"rpc_samples={len(evidence['rpc_samples'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
