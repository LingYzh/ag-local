"""Create a fresh local-only SDK cache seed artifact with exclusive file creation."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.local_sdk_cache_seed import make_seed, serialize_seed


OUTPUT_DIRECTORY = ROOT / "qa" / "h05" / "local-token-20261014-a"
LAB_COPY_PATH = Path(r"D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json")
REPARSE_POINT_FLAG = 0x400


class SeedPathError(ValueError):
    """A requested output path is outside the narrow artifact destination."""


def _path_lstat(path: Path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def _reject_reparse_components(path: Path) -> None:
    for candidate in (path, *path.parents):
        try:
            state = _path_lstat(candidate)
        except OSError as exc:
            raise SeedPathError("could not inspect output path") from exc
        if state is None:
            continue
        if getattr(state, "st_file_attributes", 0) & REPARSE_POINT_FLAG or stat.S_ISLNK(state.st_mode):
            raise SeedPathError("reparse path refused")


def _validate_new_file(path: Path, allowed_directory: Path, *, exact_path: Path | None = None) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise SeedPathError("absolute path without parent traversal required")
    _reject_reparse_components(path)

    try:
        allowed_resolved = allowed_directory.resolve(strict=True)
        parent_resolved = path.parent.resolve(strict=True)
    except OSError as exc:
        raise SeedPathError("output directory must already exist") from exc
    if not path.parent.is_dir() or parent_resolved != allowed_resolved:
        raise SeedPathError("output must be a direct child of its approved directory")

    if exact_path is not None:
        expected = os.path.normcase(os.path.normpath(str(exact_path)))
        actual = os.path.normcase(os.path.normpath(str(path)))
        if actual != expected:
            raise SeedPathError("lab-copy destination is fixed")

    if _path_lstat(path) is not None:
        raise SeedPathError("output already exists")


def _write_create_new(path: Path, payload: bytes) -> None:
    """Write bytes only when the target does not already exist."""
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--lab-copy", type=Path)
    args = parser.parse_args(argv)

    try:
        _validate_new_file(args.output, OUTPUT_DIRECTORY)
        if args.lab_copy is not None:
            _validate_new_file(args.lab_copy, LAB_COPY_PATH.parent, exact_path=LAB_COPY_PATH)
            if os.path.normcase(os.path.normpath(str(args.output))) == os.path.normcase(
                os.path.normpath(str(args.lab_copy))
            ):
                raise SeedPathError("output destinations must differ")

        seed = make_seed()
        artifact = serialize_seed(seed)
        _write_create_new(args.output, artifact)
        if args.lab_copy is not None:
            _write_create_new(args.lab_copy, artifact)
    except (OSError, SeedPathError, TypeError, ValueError):
        print("Local SDK cache seed generation failed.", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "seed_id": seed.seed_id,
                "artifact_bytes": len(artifact),
                "artifact_sha256": hashlib.sha256(artifact).hexdigest(),
            },
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
