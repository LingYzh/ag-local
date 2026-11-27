"""Stage a pinned same-save SQLite runtime refresh; never activate it."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.deploy.prepare_sqlite_instance import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('profile', 'profile-sha', 'catalog', 'catalog-sha', 'baseline-sha', 'expected-commit', 'output'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--expected-revision', required=True, type=int)
    parser.add_argument('--trusted-device-root', help='Reuse an existing verified current-user device certificate bundle.')
    args = parser.parse_args()
    result = prepare(args.profile, args.profile_sha, None, args.output, refresh=True,
                     formal_baseline_sha=args.baseline_sha, formal_catalog=args.catalog, formal_catalog_sha=args.catalog_sha,
                     formal_expected_revision=args.expected_revision, formal_expected_commit=args.expected_commit,
                     trusted_device_root=args.trusted_device_root)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
