"""Verify the relocated files and frozen input identities."""

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def check(repo):
    repo = repo.resolve()
    manifest = json.loads((repo / "repro/relocation.json").read_text())
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported reproduction manifest schema")
    missing = []
    modified = []
    alias_drift = []
    moved_paths = (
        *manifest["active_entrypoints"].values(),
        *manifest.get("documentation_paths", {}).values(),
        *manifest.get("retired_paths", {}).values(),
    )
    for destination in moved_paths:
        if not (repo / destination).is_file():
            missing.append(destination)
    for kind in ("frozen_artifacts", "source_aliases"):
        for item in manifest[kind]:
            path = repo / item["path"]
            if not path.is_file() or (kind == "source_aliases" and not path.is_symlink()):
                missing.append(item["path"])
                continue
            if "archive" in item:
                archive_name = f"repro/frozen-sources/{item['sha256']}.source"
                archive = repo / archive_name
                if (item["archive"] != archive_name or not path.is_symlink() or archive.is_symlink()
                        or path.resolve() != archive):
                    modified.append(item["path"])
                    continue
            if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
                changes = alias_drift if kind == "source_aliases" and "archive" not in item else modified
                changes.append(item["path"])
    return {
        "baseline": manifest["previous_revision"],
        "frozen_files": len(manifest["frozen_artifacts"]),
        "source_aliases": len(manifest["source_aliases"]),
        "missing": missing,
        "modified": modified,
        "alias_drift_since_migration": alias_drift,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--check-alias-bytes", action="store_true", help="Require active link targets to match the migration baseline")
    args = parser.parse_args()
    result = check(args.repo)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["missing"] or result["modified"]
                    or (args.check_alias_bytes and result["alias_drift_since_migration"])))


if __name__ == "__main__":
    raise SystemExit(main())
