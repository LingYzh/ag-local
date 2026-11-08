"""Summarize an existing Process Monitor CSV without exporting captured values.

The input may contain credentials in its Detail column. This tool deliberately
never copies that column or command lines. It observes accesses; it does not
establish a process's ownership, redirect anything, or authorize game startup.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.lab.login_state_policy import playerpref_scope, PRIVATE_PREFS, SHARED_PREFS, GAME_CONFIG_FILES


PROCESSES = frozenset({"aethergazer.exe", "zfgamebrowser.exe", "unitycrashhandler64.exe"})
MAX_BYTES = 256 * 1024 * 1024
MAX_ROWS = 2_000_000
READS = frozenset({"ReadFile", "RegQueryValue", "RegEnumValue", "RegEnumKey"})
WRITES = frozenset({"WriteFile", "RegSetValue", "RegDeleteValue", "RegDeleteKey",
                    "RegCreateKey", "SetDispositionInformationFile",
                    "SetRenameInformationFile", "SetEndOfFileInformationFile"})
REQUIRED = frozenset({"Process Name", "Operation", "Path", "Result"})


def classify(path: str) -> tuple[str, str] | None:
    """Return a public scope and bounded relative name, never a user's home path."""
    normalized = path.replace("/", "\\")
    lower = normalized.lower()
    marker = "\\appdata\\locallow\\yongshi\\aethergazer\\"
    if marker in lower:
        relative = normalized[lower.index(marker) + len(marker):]
        # SDK files can have temporary/backup suffixes; retain those operations.
        if re.fullmatch(r"ys_(?:mix_)?prefs\.json(?:[._-][a-z0-9._-]{1,40})?", relative, re.I):
            return "sdk-identity", relative.lower()
        if relative.lower() == "player-browser.log":
            return "browser-log", "Player-browser.log"
        if relative.lower() in GAME_CONFIG_FILES:
            return "game-private-config", relative.lower()
        # Unknown files can have account-dependent names. Hash those names.
        return "game-locallow-unclassified", "name-sha256:" + hashlib.sha256(relative.encode()).hexdigest()
    registry = re.search(r"\\software\\yongshi\\aethergazer(?:\\|$)", lower)
    if registry and (lower.startswith("hkcu\\") or lower.startswith("hku\\")):
        relative = normalized[registry.end():]
        scope = playerpref_scope(relative) if relative and "\\" not in relative else "unclassified"
        if scope != "unclassified":
            logical = next(name for name in PRIVATE_PREFS | SHARED_PREFS
                           if relative == name or relative.startswith(name + "_h"))
            return "game-playerprefs-" + scope, logical
        return "game-playerprefs-unclassified", "name-sha256:" + hashlib.sha256(relative.encode()).hexdigest()
    if any(term in lower for term in ("\\cookies", "\\local storage", "\\session storage",
                                      "\\indexeddb", "\\webcache", "\\cef_cache")):
        return "browser-storage-candidate", "path-sha256:" + hashlib.sha256(normalized.encode()).hexdigest()
    if lower.startswith(("hkcu\\", "hku\\")):
        return "other-user-registry-unclassified", "path-sha256:" + hashlib.sha256(normalized.encode()).hexdigest()
    if "\\appdata\\" in lower:
        return "other-profile-file-unclassified", "path-sha256:" + hashlib.sha256(normalized.encode()).hexdigest()
    return None


def summarize(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError("CSV exceeds bounded input size")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames is None or not REQUIRED.issubset(reader.fieldnames):
        raise ValueError("Missing Process Monitor CSV columns")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Duplicate CSV columns")
    groups: dict[tuple, dict] = {}
    process_counts: Counter = Counter()
    selected = 0
    total = 0
    for total, row in enumerate(reader, 1):
        if total > MAX_ROWS:
            raise ValueError("CSV exceeds bounded row count")
        if None in row or any(row.get(key) is None for key in REQUIRED):
            raise ValueError("Malformed CSV row")
        process = row["Process Name"].lower()
        if process not in PROCESSES:
            continue
        process_counts[process] += 1
        target = classify(row["Path"])
        if target is None:
            continue
        selected += 1
        scope, name = target
        key = process, scope, name
        group = groups.setdefault(key, {"process": process, "scope": scope, "target": name,
                                        "firstRow": total, "lastRow": total,
                                        "operations": Counter(), "results": Counter(),
                                        "successfulReads": 0, "successfulMutations": 0})
        operation, result = row["Operation"], row["Result"]
        # Do not allow arbitrary cell contents to escape through public fields.
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{0,79}", operation):
            raise ValueError("Unexpected operation field")
        if not re.fullmatch(r"[A-Z0-9 _()-]{1,80}", result):
            raise ValueError("Unexpected result field")
        group["lastRow"] = total
        group["operations"][operation] += 1
        group["results"][result] += 1
        if result == "SUCCESS":
            group["successfulReads"] += operation in READS
            group["successfulMutations"] += operation in WRITES
    return {"formatVersion": 1, "sourceSha256": hashlib.sha256(raw).hexdigest(),
            "summarizerSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "policySha256": hashlib.sha256((ROOT / "tools/lab/login_state_policy.py").read_bytes()).hexdigest(),
            "sourceBytes": len(raw), "totalRows": total, "selectedRows": selected,
            "targetProcessRows": dict(process_counts), "targets": list(groups.values()),
            "detailExported": False, "registryValuesExported": False,
            "clientLaunchAuthorized": False,
            "limits": ["No events does not prove no access: capture interval and filters must be reviewed.",
                       "CreateFile/open alone is not counted as reading or writing contents.",
                       "RegCreateKey success may open an existing key; counted conservatively as a mutation.",
                       "Browser candidate paths are heuristic; unknown paths remain unclassified.",
                       "Row order is preserved; timestamps, process ownership and caller stacks are not established."]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.csv.stat().st_size > MAX_BYTES:
        raise ValueError("CSV exceeds bounded input size")
    with args.csv.open("rb") as stream:
        import os
        before = os.fstat(stream.fileno())
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(raw) != before.st_size:
        raise ValueError("CSV changed while reading")
    report = summarize(raw)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    print(json.dumps({key: report[key] for key in ("totalRows", "selectedRows", "detailExported")}))


if __name__ == "__main__":
    main()
