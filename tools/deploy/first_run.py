"""Create an independent current-user save from a trusted portable release.

An inspected data-only backup may supply its state. Existing saves are never rewritten. This preparer does not install
certificate trust, launch the game, or change the active desktop binding.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import subprocess
import sys
import time
import threading
import uuid

HASH = re.compile(r"[0-9a-f]{64}\Z")
PUBLIC_ROLES = {"schema", "sdk_base_response", "sdk_update_response", "sdk_resource_index",
                "voice_package_list", "voice_hash_ja", "voice_hash_zh"}
MAX_JSON = 16 * 1024 * 1024
SOURCE_ROOT = Path(__file__).resolve().parents[2]
PROGRESS_PREFIX = "AGLOCAL_SETUP_PROGRESS "
PROGRESS_STAGES = {"bundle", "engine", "inspect-client", "generate-save", "prepare-binding", "prepare-client"}
_progress_enabled = False
_progress_last = 0.0
_progress_output_open = True


def disable_progress_output():
    global _progress_output_open
    _progress_output_open = False
    # A failed TextIOWrapper flush can leave bytes buffered. Replace the real
    # process stderr so interpreter shutdown does not retry that broken pipe.
    if sys.stderr is sys.__stderr__:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass


def progress(stage, completed=0, total=1, force=False):
    global _progress_last, _progress_output_open
    if not _progress_enabled or not _progress_output_open:
        return
    now = time.monotonic()
    if not force and completed not in (0, total) and now - _progress_last < 0.2:
        return
    _progress_last = now
    value = {"version": 1, "stage": stage, "completed": completed, "total": total}
    try:
        print(PROGRESS_PREFIX + json.dumps(value, ensure_ascii=True, separators=(",", ":")), file=sys.stderr, flush=True)
    except OSError:
        disable_progress_output()


def valid_progress(line):
    if len(line) > 4096 or not line.startswith(PROGRESS_PREFIX.encode("ascii")):
        return False
    try:
        payload = line[len(PROGRESS_PREFIX):]
        payload.decode("ascii")
        value = parse(payload)
        return (type(value) is dict and set(value) == {"version", "stage", "completed", "total"}
                and type(value["version"]) is int and value["version"] == 1
                and value["stage"] in PROGRESS_STAGES
                and type(value["completed"]) is int and type(value["total"]) is int
                and 0 <= value["completed"] <= value["total"] <= 100000 and value["total"] >= 1)
    except (ValueError, TypeError, UnicodeError):
        return False


def run_worker_progress(command):
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, creationflags=0x08000000)
    stdout = bytearray()
    stderr = bytearray()
    overflow = [False]

    def drain_stdout():
        while True:
            chunk = child.stdout.read(4096)
            if not chunk:
                break
            if len(stdout) + len(chunk) <= 128 * 1024:
                stdout.extend(chunk)
            else:
                overflow[0] = True

    def drain_stderr():
        line = bytearray()
        dropping = False
        while True:
            chunk = child.stderr.read(1)
            if not chunk:
                break
            if chunk == b"\n":
                if not dropping:
                    handle_line(bytes(line))
                line.clear()
                dropping = False
            elif not dropping:
                if len(line) >= 65536:
                    line.clear()
                    dropping = True
                    overflow[0] = True
                else:
                    line.extend(chunk)
        if line and not dropping:
            handle_line(bytes(line))

    def handle_line(line):
        global _progress_output_open
        if valid_progress(line):
            if _progress_output_open:
                try:
                    sys.stderr.buffer.write(line + b"\n")
                    sys.stderr.buffer.flush()
                except OSError:
                    disable_progress_output()
        elif len(stderr) + len(line) + 1 <= 65536:
            stderr.extend(line + b"\n")
        else:
            overflow[0] = True

    threads = [threading.Thread(target=drain_stdout), threading.Thread(target=drain_stderr)]
    for thread in threads:
        thread.start()
    code = child.wait()
    for thread in threads:
        thread.join()
    require(not overflow[0], "installed-worker-output")
    return subprocess.CompletedProcess(command, code, bytes(stdout), bytes(stderr))


def require(condition, code):
    if not condition:
        raise ValueError(code)


def encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def plain(value, *, directory=False):
    path = Path(value)
    require(path.is_absolute() and ".." not in path.parts and not str(path).startswith("\\\\"), "path-invalid")
    for part in (path, *path.parents):
        info = part.lstat()
        require(not part.is_symlink() and not getattr(info, "st_file_attributes", 0) & 0x400, "path-reparse")
    require(path.resolve(strict=True) == path and (path.is_dir() if directory else path.is_file()), "path-invalid")
    return path


def read(path, limit=MAX_JSON):
    path = plain(path)
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        require(0 <= before.st_size <= limit, "file-size")
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    require(len(raw) == before.st_size and identity(before) == identity(after) == identity(path.lstat()), "file-drift")
    return raw


def file_hash(path):
    path = plain(path)
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        value = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
        after = os.fstat(stream.fileno())
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    require(identity(before) == identity(after) == identity(path.lstat()), "file-drift")
    return value.hexdigest()


def parse(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, "json-duplicate")
            result[key] = value
        return result
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs,
                      parse_constant=lambda _: require(False, "json-number"))


def write_new(path, raw):
    plain(path.parent, directory=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"path": str(path), "sha256": digest(raw)}


def json_new(path, value):
    return write_new(path, encode(value))


def relative(root, value):
    require(type(value) is str and "\\" not in value and ":" not in value and "\x00" not in value, "bundle-relative-path")
    path = PurePosixPath(value)
    require(not path.is_absolute() and str(path) == value and all(p not in ("", ".", "..") for p in path.parts), "bundle-relative-path")
    return root.joinpath(*path.parts)


def bundle_inputs(bundle, expected, *, sources_only=False):
    root = plain(bundle, directory=True)
    raw = read(root / "bundle-manifest.json")
    require(type(expected) is str and HASH.fullmatch(expected) and digest(raw) == expected, "bundle-pin")
    value = parse(raw)
    require(type(value) is dict and value.get("format_version") == 1 and type(value.get("files")) is list,
            "bundle-format")
    require(set(value.get("artifacts", {})) == PUBLIC_ROLES, "bundle-public-artifacts")
    require(1 <= len(value["files"]) <= 100000, "bundle-file-count")
    files = {}
    total = 0
    progress("bundle", 0, len(value["files"]))
    for index, row in enumerate(value["files"], 1):
        require(type(row) is dict and set(row) == {"path", "sha256", "size", "role"}, "bundle-file-shape")
        path = relative(root, row["path"])
        require(row["path"] not in files and HASH.fullmatch(row["sha256"]) and
                type(row["size"]) is int and 0 <= row["size"] <= 2 * 1024**3, "bundle-file-shape")
        if not (sources_only and row["path"].startswith("runtime/")):
            require(plain(path).stat().st_size == row["size"] and file_hash(path) == row["sha256"], "bundle-file-pin")
        total += row["size"]
        files[row["path"]] = row
        progress("bundle", index, len(value["files"]))
    require(total <= 32 * 1024**3, "bundle-byte-count")
    if sources_only:
        runtime = value.get("runtime")
        require(type(runtime) is dict and runtime.get("root") == "runtime"
                and type(runtime.get("files")) is list and len(runtime["files"]) > 0,
                "bundle-runtime-contract")
        runtime_rows = {}
        for row in runtime["files"]:
            require(type(row) is dict and set(row) == {"path", "sha256", "size"}
                    and type(row["path"]) is str and row["path"].startswith("runtime/")
                    and row["path"] not in runtime_rows, "bundle-runtime-contract")
            original = files.get(row["path"])
            require(original is not None and original["role"] == "runtime"
                    and original["sha256"] == row["sha256"] and original["size"] == row["size"],
                    "bundle-runtime-contract")
            runtime_rows[row["path"]] = row
        require({name for name, row in files.items() if row["role"] == "runtime" or name.startswith("runtime/")}
                == set(runtime_rows), "bundle-runtime-contract")
        executable = runtime.get("executable")
        require(type(executable) is dict and executable.get("path") == "runtime/python.exe"
                and files.get("runtime/python.exe", {}).get("role") == "runtime", "bundle-runtime-contract")
    actual = set()
    if sources_only:
        plain(root / "runtime", directory=True)
    for parent, directories, names in os.walk(root, followlinks=False):
        if sources_only and Path(parent) == root:
            directories[:] = [name for name in directories if name != "runtime"]
        for name in directories:
            plain(Path(parent) / name, directory=True)
        for name in names:
            path = plain(Path(parent) / name)
            actual.add(path.relative_to(root).as_posix())
    expected_files = {name for name in files if not (sources_only and name.startswith("runtime/"))}
    require(actual == expected_files | {"bundle-manifest.json"}, "bundle-unlisted-file")
    for spec in [*value["artifacts"].values(), *value["modules"].values(), value["bootstrap"],
                 *value["launch_files"], value["runtime"]["executable"], value["runtime"]["lock"],
                 value["native"]["adapter"], value["native"]["broker"], value["native"]["qualification"]]:
        require(spec.get("path") in files and files[spec["path"]]["sha256"] == spec.get("sha256"), "bundle-reference-pin")
    return root, value, files


def sid():
    # The copied, hash-bound importer contains a token-only SID reader. It does
    # not execute the import CLI or inspect any prior deployment.
    import importlib.util
    path = SOURCE_ROOT / "tools/deploy/import_current_user_instance.py"
    spec = importlib.util.spec_from_file_location("first_run_primitives", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.current_token_sid()


def local_app_data():
    buffer = ctypes.create_unicode_buffer(32768)
    shell = ctypes.WinDLL("shell32")
    require(shell.SHGetFolderPathW(None, 0x1C, None, 0, buffer) == 0, "local-app-data")
    return plain(buffer.value, directory=True)


def powershell(script, *arguments):
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    executable = plain(system_root / "System32/WindowsPowerShell/v1.0/powershell.exe")
    # Windows exposes environment names case-insensitively; dict(os.environ)
    # commonly contains PSMODULEPATH. Do not leak PowerShell 7 modules to 5.1.
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    result = subprocess.run([str(executable), "-NoProfile", "-EP", "Bypass", "-File", str(script), *map(str, arguments)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, creationflags=0x08000000, timeout=120, check=False)
    require(result.returncode == 0 and len(result.stdout) <= 65536, "device-preparation-failed")
    value = parse(result.stdout)
    require(type(value) is dict and value.get("valid") is True, "device-preparation-failed")
    return value


@contextmanager
def library_lock(root):
    path = root / "setup.lock"
    if path.exists():
        plain(path)
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        import msvcrt
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise ValueError("setup-already-running") from None
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def engine_install(bundle, manifest, files, release_sha, root, client):
    key = release_sha[:24] + "-" + digest(str(client).casefold().encode("utf-8"))[:12]
    engines = root / "engines"
    engines.mkdir(exist_ok=True)
    plain(engines, directory=True)
    engine = engines / key
    receipt = {"format_version": 1, "bundle_sha256": release_sha, "client_root": str(client)}
    if engine.exists():
        plain(engine, directory=True)
        require(parse(read(engine / "installation.json")) == receipt, "engine-binding")
        progress("engine", 0, len(files))
        for index, row in enumerate(files.values(), 1):
            target = relative(engine, row["path"])
            require(plain(target).stat().st_size == row["size"] and file_hash(target) == row["sha256"], "engine-file-pin")
            progress("engine", index, len(files))
        return engine
    # Publish a reusable engine only after every immutable file is complete.
    # Interrupted attempts remain separate; retry never overwrites their files.
    staging = engines / (".prepare-" + key + "-" + str(uuid.uuid4()))
    staging.mkdir(exist_ok=False)
    progress("engine", 0, len(files))
    for index, row in enumerate(files.values(), 1):
        source, target = relative(bundle, row["path"]), relative(staging, row["path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        plain(target.parent, directory=True)
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                outgoing.write(chunk)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        require(file_hash(target) == row["sha256"], "engine-copy-pin")
        progress("engine", index, len(files))
    json_new(staging / "installation.json", receipt)
    require(not engine.exists(), "engine-publication-collision")
    staging.rename(engine)
    return engine


def device_certificates(root, current_sid, *, reuse_only=False):
    pointer = root / "device.json"
    script = SOURCE_ROOT / "tools/deploy/device-certificates.ps1"
    if pointer.exists():
        value = parse(read(pointer, 4096))
        require(type(value) is dict and set(value) == {"format_version", "sid", "directory", "manifest_sha256"}
                and value["format_version"] == 1 and value["sid"] == current_sid
                and re.fullmatch(r"certificates-[0-9a-f-]{36}", value["directory"]), "device-binding")
        result = powershell(script, "-Mode", "Verify", "-DeviceDirectory", root, "-ExpectedSid", current_sid,
                            "-CertificateDirectory", root / value["directory"])
        require(result["manifest_sha256"] == value["manifest_sha256"], "device-certificate-pin")
        return result
    require(not reuse_only, "device-binding")
    result = powershell(script, "-Mode", "Create", "-DeviceDirectory", root, "-ExpectedSid", current_sid)
    directory = plain(result["certificate_directory"], directory=True)
    require(directory.parent == root, "device-certificate-path")
    json_new(pointer, {"format_version": 1, "sid": current_sid, "directory": directory.name,
                       "manifest_sha256": result["manifest_sha256"]})
    return result


def create(bundle, bundle_sha, client, parent, name, skip, *, restore_archive=None, restore_sha=None):
    require(os.name == "nt", "windows-required")
    require(type(name) is str and 1 <= len(name.strip()) <= 60 and all(c.isprintable() for c in name), "save-name")
    bundle, manifest, files = bundle_inputs(bundle, bundle_sha)
    client = plain(client, directory=True)
    parent = local_app_data() if parent is None else plain(parent, directory=True)
    proposed_root = parent / "MasurcaRegulus"
    engine_key = bundle_sha[:24] + "-" + digest(str(client).casefold().encode("utf-8"))[:12]
    installed_app = proposed_root / "engines" / engine_key / "application"
    # The installed worker is deliberately located beneath the owned library.
    # Other source/bundle/client overlap remains forbidden before any write.
    protected_roots = (client, bundle) if SOURCE_ROOT == installed_app else (client, bundle, SOURCE_ROOT)
    for protected in protected_roots:
        require(not (proposed_root == protected or proposed_root in protected.parents or protected in proposed_root.parents),
                "deployment-root-overlap")
    current_sid = sid()
    library = powershell(SOURCE_ROOT / "tools/deploy/device-library.ps1", "-Mode", "Prepare",
                         "-ParentDirectory", parent, "-ExpectedSid", current_sid)
    root = plain(library["library_root"], directory=True)
    require(not (root == client or root in client.parents or client in root.parents), "client-library-overlap")
    with library_lock(root):
        engine = engine_install(bundle, manifest, files, bundle_sha, root, client)
        engine_python = relative(engine, manifest["runtime"]["executable"]["path"])
        # The profile loader verifies interpreter origin, including its absolute
        # location. Continue in the copied interpreter rather than weakening it.
        installed_worker = (plain(sys.executable) == plain(engine_python)
                            and SOURCE_ROOT == engine / "application")
        if installed_worker:
            certificate = device_certificates(root, current_sid)
            result = create_save(engine, manifest, root, client, current_sid, name.strip(), skip, certificate,
                                 restore_archive=restore_archive, restore_sha=restore_sha)
            result.update(library_root=str(root), library_id=library["library_id"],
                          certificate_directory=certificate["certificate_directory"],
                          certificates=certificate["certificates"], bundle_sha256=bundle_sha)
            return result
    command = [str(engine_python), "-B", "-I", "-X", "utf8",
               str(engine / "application/tools/deploy/first_run.py"),
               "--bundle", str(bundle), "--bundle-sha256", bundle_sha,
               "--client", str(client), "--parent", str(parent), "--name=" + name]
    if skip:
        command.append("--skip-prologue")
    if restore_archive is not None:
        require(type(restore_sha) is str and re.fullmatch(r"[0-9a-f]{64}", restore_sha), "restore-pin-required")
        command.extend(("--restore-archive", str(restore_archive), "--restore-sha256", restore_sha))
    if _progress_enabled:
        command.append("--progress")
        completed = run_worker_progress(command)
    else:
        completed = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, creationflags=0x08000000, check=False)
    require(len(completed.stdout) <= 128 * 1024 and len(completed.stderr) <= 65536, "installed-worker-output")
    if completed.returncode:
        try:
            worker_error = parse(completed.stderr).get("error")
        except Exception:
            worker_error = None
        require(type(worker_error) is str and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", worker_error), "installed-worker-failed")
        raise ValueError(worker_error)
    result = parse(completed.stdout)
    require(type(result) is dict and result.get("valid") is True and result.get("bundle_sha256") == bundle_sha
            and result.get("library_root") == str(root) and result.get("sid") == current_sid, "installed-worker-result")
    return result


def factory_launch_files(release_rows, v3_paths, v4_paths, *, sqlite=False):
    release_launch = {Path(row["path"]).relative_to("application").as_posix(): row["sha256"] for row in release_rows}
    require(len(release_launch) == len(release_rows)
            and set(release_launch) in (set(v3_paths), set(v4_paths)), "fresh-launch-contract")
    paths = v4_paths if sqlite else v3_paths
    require(not sqlite or set(release_launch) == set(v4_paths), "fresh-sqlite-launch-contract")
    return {name: release_launch[name] for name in paths}


def factory_sqlite_capable(release, files, sqlite_modules):
    """Only a complete, pinned new release opts in; older releases stay JSON."""
    helper = "application/tools/deploy/migrate_sqlite_save.py"
    row = files.get(helper)
    return (bool(sqlite_modules) and set(release["modules"]) == set(sqlite_modules) and row is not None
            and row.get("path") == helper and bool(HASH.fullmatch(row.get("sha256", ""))))


def replace_private(path, raw):
    """Replace an unpublished, newly created binding file within this attempt."""
    plain(path)
    with path.open("wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def sqlite_baseline(control, phase, settings_config):
    """Bind the SQLite manifest to a new, complete run directory."""
    baseline = control / 'sqlite-baseline'
    binding = baseline / 'binding'
    temp = binding / 'temp'
    temp.mkdir(parents=True, exist_ok=False)
    sql_phase = deepcopy(phase)
    lock = phase['runtime']['lock']
    probe = phase['artifacts']['sdk_probe_config']
    lock_copy = write_new(binding / 'runtime-lock.json', read(Path(lock['path'])))
    probe_copy = write_new(baseline / 'sdk-probe-config.json', read(Path(probe['path'])))
    require(lock_copy['sha256'] == lock['sha256'] and probe_copy['sha256'] == probe['sha256'],
            'fresh-sqlite-baseline-drift')
    sql_phase['cwd'] = str(baseline)
    sql_phase['runtime']['lock'] = lock_copy
    sql_phase['environment'].update(TEMP=str(temp), TMP=str(temp))
    sql_phase['artifacts'].update(sdk_probe_config=probe_copy, settings_store_config=settings_config)
    json_new(binding / 'phase-manifest.json', sql_phase)
    return sql_phase


def restore_database(restored, destination, installation_id):
    """Fork inspected data into a new identity without importing archive code."""
    from tools.deploy.save_archive import _verify_sqlite
    from v5_server.business.h09_sqlite_store import SQLiteStateStore, fork_verified_save
    require(restored.get("verified") is True, "restore-unverified")
    source = plain(restored["database"])
    config = parse(read(Path(restored["artifacts"]["settings_store_config"])))
    require(config.get("format_version") == 8 and config.get("storage_kind") == "sqlite-events-v1"
            and config.get("binding") == restored["binding"]
            and config.get("save_id") == restored["source_save_id"], "restore-config-invalid")
    summary = _verify_sqlite(source, restored["binding"], restored["source_save_id"])
    require(all(summary[key] == restored[key] for key in ("revision", "commit_id", "metadata")),
            "restore-source-drift")
    with SQLiteStateStore(source, binding=restored["binding"], save_id=restored["source_save_id"], readonly=True) as store:
        rows = store._conn.execute("SELECT source_sha256 FROM legacy_imports").fetchall()
        require(len(rows) == 1, "restore-baseline-invalid")
        baseline = rows[0][0]
    proof = fork_verified_save(source, destination, binding=restored["binding"],
        source_save_id=restored["source_save_id"], target_save_id=installation_id, baseline_sha256=baseline)
    config.update(path=str(destination), save_id=installation_id)
    require(_verify_sqlite(destination, restored["binding"], installation_id) == summary,
            "restore-fork-mismatch")
    proof.update(archive_sha256=restored["archive_sha256"], metadata=summary["metadata"])
    return config, proof


def create_save(engine, release, root, client, current_sid, name, skip, certificate,
                *, restore_archive=None, restore_sha=None):
    # Imports begin only after all release files have been verified and copied.
    app = plain(engine / "application", directory=True)
    sys.path.insert(0, str(app))
    from v5_server.business import h07_account_snapshot as fresh
    from v5_server.business import local_sdk_cache_seed, local_mix_identity, h05_tls_token_login
    from v5_server.business import h06_local_login, h07_daily_sign_rewards, h07_continuous_rewards
    from v5_server.business import h07_role_transactions, h07_initialization
    from tools.lab import deployment_instance
    from tools.lab import run_sdk_initialization_login as preparer
    from tools.lab import run_local_service as service
    from tools.lab import local_service_binding
    from tools.deploy import import_current_user_instance as primitives
    installation_id = str(uuid.uuid4())
    saves = root / "saves"
    saves.mkdir(exist_ok=True)
    plain(saves, directory=True)
    instance = saves / installation_id
    instance.mkdir(exist_ok=False)
    for leaf in ("data", "control", "reference", "client-logs"):
        (instance / leaf).mkdir()
    data, control, reference = (instance / leaf for leaf in ("data", "control", "reference"))
    state_root = data / "client-state" / installation_id
    state_root.mkdir(parents=True)
    progress("inspect-client")
    identified = deployment_instance.identify_client_images(client, release["native"]["client_sha256"])
    progress("generate-save")
    network = {"format_version": 2, "policy": "process-loopback-v1", "client_root": str(client),
               **identified, "adapter_sha256": release["native"]["adapter"]["sha256"],
               "broker_sha256": release["native"]["broker"]["sha256"], "configuration_lifetime": "owned-client-process"}
    network_spec = json_new(reference / "process-network.json", network)
    adapter = {"format_version": 2, "tuple": "5.3.1-307-321", "abi_version": 1,
               "broker": {"path": "tools/launcher/native/broker.exe", "sha256": release["native"]["broker"]["sha256"]},
               "adapter": {"path": "tools/launcher/native/adapter.dll", "sha256": release["native"]["adapter"]["sha256"]},
               "policy": {"path": "tools/lab/login_state_policy.py", "sha256": ""},
               "client_sha256": release["native"]["client_sha256"],
               "qualification_sha256": release["native"]["qualification"]["sha256"],
               "network_policy": {"mode": "process-loopback-v1", "receipt_sha256": network_spec["sha256"]}}
    sqlite = factory_sqlite_capable(release, {row["path"]: row for row in release["files"]},
                                    getattr(local_service_binding, "CORE_SQLITE_MODULE_NAMES", ()))
    launch = factory_launch_files(release["launch_files"], service.V3_LAUNCH_PATHS,
                                  getattr(service, "V4_LAUNCH_PATHS", service.V3_LAUNCH_PATHS), sqlite=sqlite)
    adapter["policy"]["sha256"] = launch["tools/lab/login_state_policy.py"]
    adapter_path = app / "tools/launcher/native/adapter-manifest.json"
    if adapter_path.exists():
        require(parse(read(adapter_path)) == adapter, "engine-adapter-binding")
        adapter_spec = {"path": str(adapter_path), "sha256": file_hash(adapter_path)}
    else:
        adapter_spec = json_new(adapter_path, adapter)
    restored = None
    if restore_archive is not None:
        require(sqlite, "restore-sqlite-bundle-required")
        from tools.deploy.save_archive import inspect_backup, digest_file
        require(type(restore_sha) is str and re.fullmatch(r"[0-9a-f]{64}", restore_sha), "restore-pin-required")
        require(digest_file(restore_archive)[0] == restore_sha, "restore-archive-drift")
        restored = inspect_backup(restore_archive, work_root=reference)
        require(restored["archive_sha256"] == restore_sha, "restore-archive-drift")
    sdk = (local_sdk_cache_seed.parse_seed(read(Path(restored["artifacts"]["local_sdk_cache_seed"])))
           if restored else local_sdk_cache_seed.make_seed())
    sdk_spec = write_new(data / "local-sdk-cache-seed.json",
        read(Path(restored["artifacts"]["local_sdk_cache_seed"])) if restored else local_sdk_cache_seed.serialize_seed(sdk))
    mix = None if restored else local_mix_identity.make_identity(sdk, sdk_spec["sha256"])
    mix_spec = write_new(data / "local-mix-identity-v2.json",
        read(Path(restored["artifacts"]["local_mix_identity"])) if restored else local_mix_identity.serialize_identity(mix))
    token_spec = write_new(data / "sdk-token-response.json",
        read(Path(restored["artifacts"]["sdk_token_response"])) if restored else h05_tls_token_login.token_response_bytes(sdk))
    ports = {row["capability"]: row["port"] for row in release["listeners"]}
    session = None if restored else {"format_version": 1, "tuple": {"app": 307, "resource": 321, "version": "5.3.1"},
               "mode": "tls-local-initialization", "local_mix_identity_sha256": mix_spec["sha256"],
               "identity": {"account": str(mix.mix_user_id), "gateway_password": mix.mix_token,
                   "channel_id": 9, "app_id": h06_local_login.APP_ID, "platform_type": 3, "server_id": 1,
                   "game_ip": "127.0.0.1", "game_port": ports["authentication"],
                   "user_id": secrets.randbelow(8_000_000_000) + 1_000_000_000,
                   "register_timestamp": int(time.time()), "uid_sign": secrets.token_hex(16)}}
    session_spec = (write_new(data / "local-initialization-session.json", read(Path(restored["artifacts"]["local_session_config"])))
                    if restored else json_new(data / "local-initialization-session.json", session))
    artifacts = {role: str(relative(engine, spec["path"])) for role, spec in release["artifacts"].items()}
    schema_raw = read(Path(artifacts["schema"]), 32 * 1024 * 1024)
    generated = None
    if not restored:
        if sqlite:
            generated = fresh.build_sqlite_fresh_save(session_spec["sha256"], name, skip, schema_raw)
        else:
            generated = fresh.build_fresh_save(fresh.FRESH_PRESET, session_spec["sha256"], name, skip, schema_raw)
    generated_names = {"content": ("content_config", "h07-content-config-v5.json"),
        "seed": ("seed", "local-hall-seed-v5.json"), "plan": ("login_plan", "h07-login-plan-v5.json"),
        "navigation": ("navigation_catalog", "h07-navigation-catalog.json"),
        "progression": ("progression_catalog", "h07-progression-catalog.json")}
    for key, (role, filename) in generated_names.items():
        artifacts[role] = write_new(data / filename,
            read(Path(restored["artifacts"][role])) if restored else fresh.fresh_encode(generated[key]))["path"]
    if restored:
        settings_config, restore_proof = restore_database(restored, data / "save.sqlite3", installation_id)
        json_new(reference / "restore-proof.json", restore_proof)
    else:
        settings_config = {"format_version": 7, "path": str(data / "settings.json"),
        "binding": {"session_config_sha256": session_spec["sha256"], "seed_sha256": fresh.fresh_digest(generated["seed"]),
                    "content_config_sha256": fresh.fresh_digest(generated["content"])},
        "archive_text_policy": {"format_version": 2, "initialization_policy_sha256": generated["seed"]["initialization_policy_sha256"],
            "preset_sha256": generated["seed"]["preset_sha256"], "seed_sha256": fresh.fresh_digest(generated["seed"]), "archives": {}},
        "navigation_catalog_sha256": fresh.fresh_digest(generated["navigation"]),
        "progression_catalog_sha256": fresh.fresh_digest(generated["progression"]),
        "daily_sign_asset_sha256": h07_daily_sign_rewards.SIGN_CFG_ASSET_SHA256,
        "seven_day_activity_asset_sha256": h07_continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256,
        "reward_capture_sha256": h07_continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256,
        "role_gift_rules_sha256": h07_role_transactions.RULES_SHA256}
    artifacts.update(local_sdk_cache_seed=sdk_spec["path"], sdk_token_response=token_spec["path"],
                     local_mix_identity=mix_spec["path"], local_session_config=session_spec["path"],
                     settings_store_config=json_new(data / "h07-settings-store-config-v7.json", settings_config)["path"])
    plan = h07_initialization.load_initialization_plan(schema_raw, read(Path(artifacts["content_config"])),
        read(Path(artifacts["seed"])), read(Path(artifacts["login_plan"])), session_config_sha256=session_spec["sha256"])
    try:
        plan.configure_progression(read(Path(artifacts["progression_catalog"])), file_hash(Path(artifacts["progression_catalog"])))
        plan.configure_navigation(read(Path(artifacts["navigation_catalog"])), file_hash(Path(artifacts["navigation_catalog"])))
        plan.configure_settings(encode(settings_config))
        plan._encode_provider_bodies(plan._now())
    finally:
        plan.close()
    certificate_dir = plain(certificate["certificate_directory"], directory=True)
    cert_rows = {row["name"]: row for row in certificate["certificates"]}
    artifacts.update(base_tls_certificate_pem=str(certificate_dir / "base-cert.pem"),
        base_tls_private_key_pem=str(certificate_dir / "base-key.pem"),
        open_tls_certificate_pem=str(certificate_dir / "open-cert.pem"), open_tls_private_key_pem=str(certificate_dir / "open-key.pem"))
    ownership = {"format_version": 2, "seed_id": sdk.seed_id, "seed_sha256": sdk_spec["sha256"],
                 "sdk_acceptance_confirmed": False, "current_user_sid": current_sid, "installation_id": installation_id}
    json_new(data / "SDK-cache-ownership.json", ownership)
    runtime = release["runtime"]
    approved_runtime = {"executable": {"path": str(relative(engine, runtime["executable"]["path"])), "sha256": runtime["executable"]["sha256"]},
        "base_prefix": str(relative(engine, runtime["root"])), "search_paths": [str(relative(engine, p)) for p in runtime["search_paths"]],
        "files": [{"path": str(relative(engine, s["path"])), "sha256": s["sha256"]} for s in runtime["files"]],
        "lock": {"path": str(relative(engine, runtime["lock"]["path"])), "sha256": runtime["lock"]["sha256"]}}
    approved_runtime["files"].sort(key=lambda row: row["path"])
    dummy_template = {"certificate_der_sha256": cert_rows["base"]["public_der_sha256"],
                      "open_certificate_der_sha256": cert_rows["open"]["public_der_sha256"]}
    approved = {"artifacts": {role: {"path": p, "sha256": file_hash(Path(p))} for role, p in artifacts.items()},
                "listeners": release["listeners"]}
    profile_stub = {"python": approved_runtime["executable"]}
    output = control / ("initialization-login-approved-" + str(uuid.uuid4()))
    args = service.build_arguments(profile_stub, approved, dummy_template, output)
    class Parser:
        def error(self, _message):
            raise ValueError("fresh-save-preparation-rejected")
    progress("prepare-binding")
    prepared = preparer._prepare(args, Parser(), approved_runtime=approved_runtime, output_root=control)
    prepared["initialization_plan"].close()
    phase = prepared["manifest"]
    summary = {"format_version": 1, "kind": "generated-new-device-configuration", "native_game_accepted": False,
               "installation_id": installation_id, "skip_prologue": skip, "policy_sha256": fresh.fresh_digest(fresh.FRESH_POLICY)}
    if restored:
        summary.update(kind="restored-data-only-backup", source_save_id=restored["source_save_id"],
                       archive_sha256=restore_sha, source_revision=restored["revision"],
                       source_commit_id=restored["commit_id"])
    summary_spec = json_new(reference / "summary.json", summary)
    # Legacy route field names remain for wire compatibility; these receipts
    # honestly describe setup, never a forged prior native-client acceptance.
    template = {field: "0" * 64 for field in local_service_binding.PLAN_FIELDS}
    template.update(format_version=7, tuple={"app": 307, "resource": 321, "version": "5.3.1"},
        address="127.0.0.1", port=ports["sdk"], instance_id=output.name.removeprefix("initialization-login-approved-"),
        manifest_sha256=prepared["binding"]["sha256"], prior_run_id=installation_id,
        prior_summary_sha256=summary_spec["sha256"], probe_mode="tls-local-initialization",
        certificate_thumbprint=cert_rows["base"]["thumbprint"], certificate_der_sha256=cert_rows["base"]["public_der_sha256"],
        open_certificate_thumbprint=cert_rows["open"]["thumbprint"], open_certificate_der_sha256=cert_rows["open"]["public_der_sha256"],
        trust_ownership_sha256=certificate["manifest_sha256"], open_trust_ownership_sha256=certificate["manifest_sha256"],
        trust_tool_sha256=file_hash(app / "tools/deploy/device-library.ps1"), open_trust_tool_sha256=file_hash(app / "tools/deploy/device-library.ps1"),
        local_seed_id=sdk.seed_id, cache_initializer_sha256=launch["tools/lab/current_user_runtime.py"],
        gateway_port=ports["gateway"], game_port=ports["authentication"])
    for role, field in primitives.HEALTH_ROLES.items():
        template[field] = phase["artifacts"][role]["sha256"]
    template.update(base_response_sha256=phase["artifacts"]["sdk_base_response"]["sha256"],
        update_response_sha256=phase["artifacts"]["sdk_update_response"]["sha256"],
        resource_index_sha256=phase["artifacts"]["sdk_resource_index"]["sha256"],
        local_sdk_cache_seed_sha256=sdk_spec["sha256"])
    require(set(template) == local_service_binding.PLAN_FIELDS, "fresh-route-fields")
    template_spec = json_new(control / "client-plan-template.json", template)
    for role, filename in primitives.DATA_ARTIFACT_PATHS.items():
        destination = data / filename
        source = Path(phase["artifacts"][role]["path"])
        if destination.exists():
            require(file_hash(destination) == phase["artifacts"][role]["sha256"], "fresh-data-collision")
        else:
            write_new(destination, read(source, 32 * 1024 * 1024))
    write_new(data / "sdk-initialization-login-config.json", read(Path(phase["artifacts"]["sdk_probe_config"]["path"])))
    json_new(data / "sdk-initialization-login.json", template)
    write_new(data / "sdk-initialization-login-phase-manifest.json", read(Path(prepared["binding"]["path"])))
    layout = {"format_version": 2, "installation_id": installation_id, "strategy": "current-user-lightweight",
        "application_root": str(app), "runtime_root": str(relative(engine, runtime["root"])),
        "data_root": str(data), "control_root": str(control), "reference_root": str(reference),
        "client_root": str(client), "client_logs_root": str(instance / "client-logs"),
        "network_guard_path": network_spec["path"], "base_certificate_directory": str(certificate_dir),
        "open_certificate_directory": str(certificate_dir), "prior_summary_path": summary_spec["path"],
        "prior_run_directory": str(reference), "state_root": str(state_root),
        "registry_key": "Software\\AGLocal\\Instances\\" + installation_id + "\\PlayerPrefs",
        "adapter_manifest_path": adapter_spec["path"], "current_user_sid": current_sid}
    deployment_spec = json_new(control / "deployment.json", layout)
    profile = {"format_version": 3, "python": approved_runtime["executable"], "approved_manifest": prepared["binding"],
        "client_plan_template": template_spec, "launch_files": launch,
        "guard_hashes": {filename: file_hash(data / filename) for filename in service.DATA_GUARD_NAMES},
        "data_root": str(data), "store_path": settings_config["path"], "ttl_seconds": 900,
        "deployment_instance": deployment_spec, "client_adapter_manifest": adapter_spec}
    if sqlite:
        # The profile and JSON are private bootstrap inputs, never a published
        # fallback. Migration validates the same identity and cold/warm wire.
        database = data / "save.sqlite3"
        if restored:
            sql_config = settings_config
        else:
            private = reference / "private-bootstrap"
            private.mkdir()
            legacy_profile = json_new(private / "profile.json", profile)
            helper = app / "tools/deploy/migrate_sqlite_save.py"
            helper_row = next(row for row in release["files"]
                              if row["path"] == "application/tools/deploy/migrate_sqlite_save.py")
            require(file_hash(helper) == helper_row["sha256"], "fresh-migration-helper-pin")
            spec = importlib.util.spec_from_file_location("fresh_sqlite_migration", helper)
            migration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(migration)
            migrated = migration.migrate(legacy_profile["path"], database)
            require(migrated["passed"] is True and migrated["target_save_id"] == installation_id,
                    "fresh-sqlite-migration-invalid")
            sql_config = migrated["config"]
        require(sql_config["path"] == str(database) and sql_config["save_id"] == installation_id
                and sql_config["binding"] == settings_config["binding"], "fresh-sqlite-binding-invalid")
        config_spec = json_new(reference / "h09-settings-store-config-v8.json", sql_config)
        sql_phase = sqlite_baseline(control, phase, config_spec)
        sql_binding = json_new(control / "sqlite-phase-manifest.json", sql_phase)
        template.update(manifest_sha256=sql_binding["sha256"],
                        settings_store_config_sha256=config_spec["sha256"])
        template_spec = json_new(control / "sqlite-client-plan-template.json", template)
        replace_private(data / local_service_binding.SETTINGS_CONFIG_NAME, encode(sql_config))
        replace_private(data / local_service_binding.MANIFEST_NAME, encode(sql_phase))
        replace_private(data / local_service_binding.PLAN_NAME, encode(template))
        if not restored:
            Path(settings_config["path"]).rename(private / "settings.json")
            Path(migrated["work"]).rename(private / "migration")
        profile.update(format_version=4, store_kind="sqlite-events-v1", store_path=str(database),
                       approved_manifest=sql_binding, client_plan_template=template_spec)
    profile_spec = json_new(control / "profile.json", profile)
    runtime_spec = json_new(control / "desktop-runtime.json", {"version": 1, "profilePath": profile_spec["path"],
        "profileSha256": profile_spec["sha256"], "entryPoint": str(app / "tools/lab/run_local_service.py")})
    service.load_profile(profile_spec["path"])
    progress("prepare-client")
    initialized = subprocess.run([str(approved_runtime["executable"]["path"]), "-B", "-I", "-X", "utf8",
        str(app / "tools/lab/current_user_client.py"), "--deployment", deployment_spec["path"],
        "--deployment-sha", deployment_spec["sha256"], "--mode", "initialize"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=0x08000000, check=False)
    require(initialized.returncode == 0 and len(initialized.stdout) <= 65536, "private-client-state-initialization")
    initialized_state = parse(initialized.stdout)
    require(initialized_state.get("initialized") is True and initialized_state.get("client_started") is False,
            "private-client-state-initialization")
    marker = control / (".save-" + str(uuid.uuid4()) + ".tmp")
    json_new(marker, {"format_version": 1, "id": installation_id, "name": name,
        "skip_prologue": skip, "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "runtime": runtime_spec})
    marker.rename(control / "save.json")
    return {"valid": True, "id": installation_id, "name": name, "skip_prologue": skip,
        "instance_directory": str(instance), "runtime_path": runtime_spec["path"],
        "runtime_sha256": runtime_spec["sha256"], "profile_sha256": profile_spec["sha256"],
        "client_root": str(client), "client_build": identified["client_build"], "sid": current_sid}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--bundle-sha256", required=True)
    parser.add_argument("--client", required=True, type=Path)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--skip-prologue", action="store_true")
    parser.add_argument("--restore-archive", type=Path)
    parser.add_argument("--restore-sha256")
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args()
    global _progress_enabled, _progress_output_open
    _progress_enabled = args.progress
    _progress_output_open = True
    try:
        require((args.restore_archive is None) == (args.restore_sha256 is None), "restore-pin-required")
        result = create(args.bundle, args.bundle_sha256, args.client, args.parent, args.name, args.skip_prologue,
                        restore_archive=args.restore_archive, restore_sha=args.restore_sha256)
        print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
        return 0
    except Exception as error:
        code = str(error)
        if re.fullmatch(r"[a-z][a-z0-9-]{0,63}", code) is None:
            code = "first-run-preparation-failed"
        print(json.dumps({"error": code}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
