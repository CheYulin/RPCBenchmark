"""Verify the frozen inputs and links named in the relocation manifest."""

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def check(repo):
    manifest = json.loads((repo / "repro/relocation.json").read_text())
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported reproduction manifest schema")
    missing = []
    modified = []
    for destination in manifest["active_entrypoints"].values():
        if not (repo / destination).is_file():
            missing.append(destination)
    for kind in ("frozen_artifacts", "source_aliases"):
        for item in manifest[kind]:
            path = repo / item["path"]
            if not path.is_file() or (kind == "source_aliases" and not path.is_symlink()):
                missing.append(item["path"])
            elif hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
                modified.append(item["path"])
    return {
        "baseline": manifest["previous_revision"],
        "frozen_files": len(manifest["frozen_artifacts"]),
        "source_aliases": len(manifest["source_aliases"]),
        "missing": missing,
        "modified": modified,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    args = parser.parse_args()
    result = check(args.repo.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["missing"] or result["modified"]))


if __name__ == "__main__":
    raise SystemExit(main())
