"""Strict, bounded reader for an explicitly selected deployment instance."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

FIELDS = {
    "format_version", "installation_id", "strategy", "application_root", "data_root",
    "control_root", "client_root", "client_logs_root", "reference_root", "lab_root",
    "runtime_root", "account_name", "account_profile", "account_ownership_path",
    "network_guard_path", "base_certificate_directory", "open_certificate_directory",
    "prior_summary_path", "prior_run_directory",
}
FILE_FIELDS = {"account_ownership_path", "network_guard_path", "prior_summary_path"}
PATH_FIELDS = FIELDS - {"format_version", "installation_id", "strategy", "account_name"}
CURRENT_USER_FIELDS = (FIELDS - {"account_name", "account_profile", "account_ownership_path", "lab_root"}) | {
    "state_root", "registry_key", "adapter_manifest_path", "current_user_sid",
}
CURRENT_USER_FILE_FIELDS = {"network_guard_path", "prior_summary_path", "adapter_manifest_path"}
CURRENT_USER_PATH_FIELDS = CURRENT_USER_FIELDS - {
    "format_version", "installation_id", "strategy", "registry_key", "current_user_sid",
}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
HASH = re.compile(r"[0-9a-f]{64}\Z")
SID_COMPONENT = re.compile(r"(?:0|[1-9][0-9]*)\Z")
ADAPTER_MANIFEST_FIELDS = {
    "format_version", "tuple", "abi_version", "broker", "adapter", "policy",
    "client_sha256", "qualification_sha256",
}
ADAPTER_ASSET_FIELDS = {"path", "sha256"}
ADAPTER_MANIFEST_V2_FIELDS = ADAPTER_MANIFEST_FIELDS | {"network_policy"}
ADAPTER_MANIFEST_MAX_BYTES = 128 * 1024
ADAPTER_ASSET_MAX_BYTES = 512 * 1024 * 1024
PROCESS_NETWORK_POLICY = "process-loopback-v1"
PROCESS_NETWORK_CONFIG_FIELDS = {
    "format_version", "policy", "client_root", "client_build", "client_images",
    "adapter_sha256", "broker_sha256", "configuration_lifetime",
}
PROCESS_NETWORK_CONFIG_MAX_BYTES = 128 * 1024
CLIENT_IMAGE_COMMON = {
    "AetherGazer.exe": "99a8b1f556afbe881025ba8c771ad6b2680984130232639c137f428918673524",
    "UnityPlayer.dll": "5e539ba2b9ec9832b7a1ab4c25933a1471af698fef15b5aadf7cdffd906d0129",
    "AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes":
        "35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda",
    "AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes":
        "35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda",
    "AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys":
        "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "UnityCrashHandler64.exe": "7e51119d137787c6748f89f3fffff3dcd9d38ac9634378567c190a79807de8c1",
    "AetherGazer_Data/Plugins/ZFGameBrowser.exe":
        "b8756fa3ec2195108df17ef8074c2deceb06e114ad1b0580445e98f74ba26ee8",
    "AetherGazer_Data/Plugins/ZFProxyWeb.dll":
        "2c45764d445bbeacda091f214eaaf4faf6a43febf352d9657f7032e80aed01cf",
    "AetherGazer_Data/Plugins/zf_cef.dll":
        "1a41359801a10913fde588f01318205ab9469283db21f700d0be3de24b2aea68",
}
CLIENT_IMAGE_VARIANTS = {
    "baseline-307-321": {
        "GameAssembly.dll": "03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7",
        "AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat":
            "66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d",
    },
    "native-hotfix-20261020-307-321": {
        "GameAssembly.dll": "e5ddc9c8e7a2de662935ad4f7ed2541edf2bff326b443fd4d99bc4871c3c7fa1",
        "AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat":
            "55f2c153bdd968d80265b76f6dfc4df55b4602579f0c8862d21545148bb51187",
    },
}


def _pairs(rows):
    result = {}
    for key, value in rows:
        if key in result:
            raise ValueError("deployment-duplicate-key")
        result[key] = value
    return result


def plain_path(value, *, directory=False):
    if type(value) is not str or not value or "\x00" in value:
        raise ValueError("deployment-path-invalid")
    path = Path(value)
    if (not path.is_absolute() or ".." in path.parts or str(path) != value
            or (os.name == "nt" and (value.startswith(("\\\\", "//")) or not path.drive))):
        raise ValueError("deployment-path-invalid")
    try:
        for part in (path, *path.parents):
            info = part.lstat()
            if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("deployment-reparse-path")
        if path.resolve(strict=True) != path or (not path.is_dir() if directory else not path.is_file()):
            raise ValueError("deployment-path-invalid")
    except OSError as exc:
        raise ValueError("deployment-path-unavailable") from exc
    return path


def load(path, sha256):
    if type(sha256) is not str or not HASH.fullmatch(sha256):
        raise ValueError("deployment-hash-invalid")
    path = plain_path(str(path))
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > 32768:
            raise ValueError("deployment-size-invalid")
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    if len(raw) != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("deployment-size-or-drift")
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("deployment-hash-mismatch")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("deployment-json-invalid")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("deployment-json-invalid") from exc
    if (type(value) is not dict or type(value.get("format_version")) is not int
            or type(value.get("installation_id")) is not str
            or not UUID.fullmatch(value["installation_id"])):
        raise ValueError("deployment-contract-invalid")
    version = value["format_version"]
    strategy = value.get("strategy")
    if version == 1 and strategy == "legacy-account":
        if set(value) != FIELDS or value.get("account_name") != "AGLocalLab":
            raise ValueError("deployment-contract-invalid")
        path_fields, file_fields = PATH_FIELDS, FILE_FIELDS
    elif version == 2 and strategy == "current-user-lightweight":
        if set(value) != CURRENT_USER_FIELDS:
            raise ValueError("deployment-contract-invalid")
        if (type(value["registry_key"]) is not str
                or value["registry_key"] != f"Software\\AGLocal\\Instances\\{value['installation_id']}\\PlayerPrefs"):
            raise ValueError("deployment-registry-key-invalid")
        if not _valid_sid(value["current_user_sid"]):
            raise ValueError("deployment-sid-invalid")
        path_fields, file_fields = CURRENT_USER_PATH_FIELDS, CURRENT_USER_FILE_FIELDS
    else:
        raise ValueError("deployment-strategy-unsupported")
    paths = {key: plain_path(value[key], directory=key not in file_fields) for key in path_fields}
    if version == 2:
        expected_state_root = paths["data_root"] / "client-state" / value["installation_id"]
        if (not _is_within(paths["state_root"], paths["data_root"], strict=True)
                or paths["state_root"] != expected_state_root
                or not _is_within(paths["adapter_manifest_path"], paths["application_root"])):
            raise ValueError("deployment-path-outside-root")
    return value


def _valid_sid(value):
    if type(value) is not str or not value.isascii() or len(value) > 183:
        return False
    parts = value.split("-")
    if len(parts) < 4 or parts[:2] != ["S", "1"] or len(parts) > 18:
        return False
    if any(not SID_COMPONENT.fullmatch(part) for part in parts[2:]):
        return False
    try:
        authority = int(parts[2])
        subauthorities = [int(part) for part in parts[3:]]
    except ValueError:
        return False
    return authority <= 0xFFFFFFFFFFFF and all(part <= 0xFFFFFFFF for part in subauthorities)


def _is_within(child, parent, *, strict=False):
    try:
        relative = child.relative_to(parent)
    except ValueError:
        return False
    return not strict or relative.parts != ()


def load_adapter_manifest(path, sha256, application_root):
    """Load a bounded adapter manifest and verify every application-root asset."""
    if type(sha256) is not str or not HASH.fullmatch(sha256):
        raise ValueError("adapter-manifest-hash-invalid")
    root = plain_path(str(application_root), directory=True)
    manifest_path = plain_path(str(path))
    if not _is_within(manifest_path, root, strict=True):
        raise ValueError("adapter-manifest-outside-application")
    manifest_raw = _read_stable(manifest_path, ADAPTER_MANIFEST_MAX_BYTES)
    if hashlib.sha256(manifest_raw).hexdigest() != sha256:
        raise ValueError("adapter-manifest-hash-mismatch")
    try:
        value = json.loads(manifest_raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("adapter-manifest-json-invalid")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("adapter-manifest-json-invalid") from exc
    if type(value) is not dict or type(value.get("format_version")) is not int:
        raise ValueError("adapter-manifest-contract-invalid")
    version = value["format_version"]
    expected_fields = ADAPTER_MANIFEST_FIELDS if version == 1 else (
        ADAPTER_MANIFEST_V2_FIELDS if version == 2 else None
    )
    if (expected_fields is None or set(value) != expected_fields
            or type(value.get("tuple")) is not str or value["tuple"] != "5.3.1-307-321"
            or type(value.get("abi_version")) is not int or value["abi_version"] != 1
            or type(value.get("client_sha256")) is not str or not HASH.fullmatch(value["client_sha256"])
            or type(value.get("qualification_sha256")) is not str
            or not HASH.fullmatch(value["qualification_sha256"])):
        raise ValueError("adapter-manifest-contract-invalid")
    if version == 2:
        network_policy = value["network_policy"]
        if (type(network_policy) is not dict or set(network_policy) != {"mode", "receipt_sha256"}
                or network_policy.get("mode") != PROCESS_NETWORK_POLICY
                or type(network_policy.get("receipt_sha256")) is not str
                or not HASH.fullmatch(network_policy["receipt_sha256"])):
            raise ValueError("adapter-manifest-network-policy-invalid")
    for name in ("broker", "adapter", "policy"):
        spec = value[name]
        if (type(spec) is not dict or set(spec) != ADAPTER_ASSET_FIELDS
                or type(spec["path"]) is not str or type(spec["sha256"]) is not str
                or not HASH.fullmatch(spec["sha256"])):
            raise ValueError("adapter-manifest-asset-invalid")
        asset_path = _application_relative_file(root, spec["path"])
        if _sha256_stable_file(asset_path, ADAPTER_ASSET_MAX_BYTES) != spec["sha256"]:
            raise ValueError("adapter-manifest-asset-hash-mismatch")
    if value["policy"]["path"] != "tools/lab/login_state_policy.py":
        raise ValueError("adapter-manifest-policy-path-invalid")
    return value


def _client_relative_file(root, relative):
    if (type(relative) is not str or not relative or "\x00" in relative
            or "\\" in relative or ":" in relative or relative.startswith("/")):
        raise ValueError("process-network-client-path-invalid")
    parts = relative.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("process-network-client-path-invalid")
    candidate = root.joinpath(*parts)
    if not _is_within(candidate, root, strict=True):
        raise ValueError("process-network-client-path-invalid")
    try:
        return plain_path(str(candidate))
    except (OSError, ValueError) as exc:
        raise ValueError("process-network-client-path-invalid") from exc


def identify_client_images(client_root, expected_client_sha256):
    """Return the pinned supported build and image hashes from a canonical client root."""
    if type(expected_client_sha256) is not str or not HASH.fullmatch(expected_client_sha256):
        raise ValueError("process-network-client-hash-invalid")
    root = plain_path(str(client_root), directory=True)
    images = {}
    for relative, expected in CLIENT_IMAGE_COMMON.items():
        actual = _sha256_stable_file(_client_relative_file(root, relative), ADAPTER_ASSET_MAX_BYTES)
        if actual != expected:
            raise ValueError("process-network-client-image-mismatch")
        images[relative] = actual
    if images.get("AetherGazer.exe") != expected_client_sha256:
        raise ValueError("process-network-client-executable-mismatch")

    variant = None
    variant_images = None
    for name, pins in CLIENT_IMAGE_VARIANTS.items():
        observed = {}
        for relative, expected in pins.items():
            actual = _sha256_stable_file(_client_relative_file(root, relative), ADAPTER_ASSET_MAX_BYTES)
            observed[relative] = actual
            if actual != expected:
                break
        else:
            variant = name
            variant_images = observed
            break
    if variant is None or variant_images is None:
        raise ValueError("process-network-client-variant-unsupported")
    images.update(variant_images)
    return {"client_build": variant, "client_images": dict(sorted(images.items()))}


def validate_process_network_config(value, client_root, client_sha256, adapter_sha256, broker_sha256):
    """Validate an in-memory process-owned network receipt and the selected client files."""
    if (type(value) is not dict or set(value) != PROCESS_NETWORK_CONFIG_FIELDS
            or type(value.get("format_version")) is not int or value["format_version"] != 2
            or value.get("policy") != PROCESS_NETWORK_POLICY
            or type(value.get("client_build")) is not str
            or type(value.get("client_images")) is not dict
            or type(value.get("configuration_lifetime")) is not str
            or value["configuration_lifetime"] != "owned-client-process"):
        raise ValueError("process-network-config-contract-invalid")
    for expected in (client_sha256, adapter_sha256, broker_sha256):
        if type(expected) is not str or not HASH.fullmatch(expected):
            raise ValueError("process-network-config-hash-invalid")
    root = plain_path(str(client_root), directory=True)
    if type(value.get("client_root")) is not str or value["client_root"] != str(root):
        raise ValueError("process-network-config-client-root-mismatch")
    if value.get("adapter_sha256") != adapter_sha256 or value.get("broker_sha256") != broker_sha256:
        raise ValueError("process-network-config-adapter-binding-mismatch")
    identified = identify_client_images(root, client_sha256)
    if (value["client_build"] != identified["client_build"]
            or value["client_images"] != identified["client_images"]):
        raise ValueError("process-network-config-client-images-mismatch")
    return value


def load_process_network_config(path, receipt_sha256, client_root, client_sha256,
                                adapter_sha256, broker_sha256):
    """Load a receipt bound to the deployment and verify its exact selected client image set."""
    if type(receipt_sha256) is not str or not HASH.fullmatch(receipt_sha256):
        raise ValueError("process-network-config-hash-invalid")
    raw = _read_stable(path, PROCESS_NETWORK_CONFIG_MAX_BYTES)
    if hashlib.sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError("process-network-config-hash-mismatch")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("process-network-config-json-invalid")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("process-network-config-json-invalid") from exc
    return validate_process_network_config(value, client_root, client_sha256, adapter_sha256, broker_sha256)


def _application_relative_file(root, relative):
    if (type(relative) is not str or not relative
            or "\x00" in relative or "\\" in relative or ":" in relative or relative.startswith("/")):
        raise ValueError("adapter-manifest-path-invalid")
    parts = relative.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("adapter-manifest-path-invalid")
    candidate = root.joinpath(*parts)
    if not _is_within(candidate, root, strict=True):
        raise ValueError("adapter-manifest-path-invalid")
    try:
        return plain_path(str(candidate))
    except (OSError, ValueError) as exc:
        raise ValueError("adapter-manifest-path-invalid") from exc


def _read_stable(path, limit):
    path = plain_path(str(path))
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_size < 0 or before.st_size > limit:
                raise ValueError("adapter-manifest-size-invalid")
            raw = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
        final = path.lstat()
        if (_stat_identity(before) != _stat_identity(after)
                or _stat_identity(before) != _stat_identity(final)
                or len(raw) != before.st_size):
            raise ValueError("adapter-manifest-size-or-drift")
        plain_path(str(path))
        return raw
    except OSError as exc:
        raise ValueError("adapter-manifest-file-unavailable") from exc


def _sha256_stable_file(path, limit):
    path = plain_path(str(path))
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_size < 0 or before.st_size > limit:
                raise ValueError("adapter-manifest-asset-size-invalid")
            digest = hashlib.sha256()
            remaining = before.st_size
            while remaining:
                block = stream.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError("adapter-manifest-asset-size-or-drift")
                digest.update(block)
                remaining -= len(block)
            if stream.read(1):
                raise ValueError("adapter-manifest-asset-size-or-drift")
            after = os.fstat(stream.fileno())
        final = path.lstat()
        if _stat_identity(before) != _stat_identity(after) or _stat_identity(before) != _stat_identity(final):
            raise ValueError("adapter-manifest-asset-size-or-drift")
        plain_path(str(path))
        return digest.hexdigest()
    except OSError as exc:
        raise ValueError("adapter-manifest-asset-unavailable") from exc


def _stat_identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
