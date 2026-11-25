"""Source identity for offline validation, including modular production/test code."""
import hashlib
from pathlib import Path

SOURCE_ROOTS = ('src', 'tests', 'benchlib', 'tools', 'experiments', 'supplemental')


def source_snapshot(repo):
    repo = Path(repo)
    files = {p for name in SOURCE_ROOTS for p in (repo / name).rglob('*')
             if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    files.update(p for p in repo.iterdir() if p.is_file())
    return {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(files)}


def changed_sources(before, after):
    return sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
