"""Exercise the real isolated bootstrap with an inert synthetic socket probe.

This verifies admission and owned shutdown only; it is not SDK/game acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.runtime.build_phase_manifest import build, file_spec

PROBE = '''import json, socket, sys
def run(context):
    row = context["manifest"]["listeners"][0]
    sock = socket.socket()
    sock.bind((row["address"], row["port"]))
    sock.listen()
    print(json.dumps({"event":"ready","instance":context["instance_id"],"capabilities":[row["capability"]],"hall_passed":False}),flush=True)
    for line in sys.stdin:
        request = json.loads(line)
        if request.get("instance") != context["instance_id"]:
            continue
        command = request.get("command")
        if command == "status":
            print(json.dumps({"event":"status","instance":context["instance_id"]}),flush=True)
        elif command == "shutdown":
            sock.close()
            print(json.dumps({"event":"stopped","instance":context["instance_id"]}),flush=True)
            return 0
    sock.close()
    return 1
'''


def check(output: Path, interpreter: Path, expected_sha256: str):
    output.mkdir(parents=True, exist_ok=False)
    init = output / "__init__.py"
    init.write_bytes(b"")
    entry = output / "probe.py"
    entry.write_text(PROBE, encoding="utf-8")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    config = {"phase": "sdk", "entry": "v5_server.probe",
              "modules": {"v5_server": str(init), "v5_server.probe": str(entry)}, "artifacts": {},
              "listeners": [{"capability": "sdk", "address": "127.0.0.1", "port": port}],
              "handlers": {"sdk": ["synthetic_admission_probe"]}}
    binding, environment = build(config, interpreter, expected_sha256, output / "binding", output)
    instance = str(uuid.uuid4())
    command = [str(interpreter), "-I", "-S", "-B", str(ROOT / "v5_server/bootstrap/phase_runtime.py"),
               "--manifest", binding["path"], "--manifest-sha256", binding["sha256"], "--instance-id", instance]
    records = []
    child = subprocess.Popen(command, env=environment, cwd=output, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    ready = json.loads(child.stdout.readline())
    if ready != {"event": "ready", "instance": instance, "capabilities": ["sdk"], "hall_passed": False}:
        raise RuntimeError("probe did not announce expected owned capability")
    with socket.create_connection(("127.0.0.1", port), timeout=2):
        pass
    child.stdin.write(json.dumps({"command": "status", "instance": instance}) + "\n")
    child.stdin.flush()
    if json.loads(child.stdout.readline()) != {"event": "status", "instance": instance}:
        raise RuntimeError("private instance identity not independently verified")
    child.stdin.write(json.dumps({"command": "shutdown", "instance": instance}) + "\n")
    child.stdin.flush()
    if json.loads(child.stdout.readline()) != {"event": "stopped", "instance": instance}:
        raise RuntimeError("owned shutdown was not acknowledged")
    if child.wait(timeout=10) != 0:
        raise RuntimeError("probe did not exit normally")
    records.append({"case": "admit-declared-phase-owned-stop", "passed": True})
    manifest = json.loads(Path(binding["path"]).read_bytes())
    # Change actual entry without changing its manifest binding.
    entry.write_text(PROBE + "\n# replaced after binding\n", encoding="utf-8")
    failures = [("entry-content-changed", command, environment, output)]
    for name, cmd, env, cwd in failures:
        result = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, timeout=30)
        error = json.loads(result.stderr)
        if result.returncode != 1 or result.stdout or error["code"] != "FILE_HASH_MISMATCH":
            raise RuntimeError("tampered entry did not fail before import")
        records.append({"case": name, "passed": True, "code": error["code"]})
    entry.write_text(PROBE, encoding="utf-8")
    for name, env, cwd, expected in (
        ("environment-changed", {**environment, "PYTHONPATH": str(output)}, output, "ENVIRONMENT_MISMATCH"),
        ("cwd-changed", environment, output.parent, "CWD_MISMATCH")):
        result = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True, timeout=30)
        error = json.loads(result.stderr)
        if result.returncode != 1 or result.stdout or error["code"] != expected:
            raise RuntimeError("environment/cwd drift did not fail before import")
        records.append({"case": name, "passed": True, "code": error["code"]})
    report = {"format_version": 1, "synthetic_only": True, "client_executed": False,
              "business_acceptance": False, "manifest_sha256": binding["sha256"],
              "source_sha256": {"bootstrap": manifest["bootstrap"]["sha256"],
                                "builder": file_spec(ROOT / "tools/runtime/build_phase_manifest.py")["sha256"],
                                "checker": file_spec(Path(__file__))["sha256"]},
              "runtime_file_count": len(manifest["runtime"]["files"]), "cases": records, "passed": True}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--python-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.output, args.python, args.python_sha256)))
