"""Snapshot and materialize the named sources for one isolated build."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class Source:
    name: str
    path: Path
    data: bytes
    digest: str


@dataclass(frozen=True)
class SourceBundle:
    sources: tuple[Source, ...]

    @classmethod
    def read(cls, paths: dict[str, Path], *, pinned: dict[str, str] | None = None) -> "SourceBundle":
        pinned = {} if pinned is None else pinned
        if not set(pinned) <= paths.keys():
            raise ValueError("pinned files must be present in the bundle")
        sources = []
        for name, path in paths.items():
            if not name or name == ".." or Path(name).name != name:
                raise ValueError("expected flat staging name: " + name)
            data = path.read_bytes()
            digest = sha256(data)
            if name in pinned and digest != pinned[name]:
                raise ValueError("pinned source mismatch: " + name)
            sources.append(Source(name, path, data, digest))
        return cls(tuple(sources))

    def hashes(self) -> dict[str, str]:
        return {source.name: source.digest for source in self.sources}

    def stage(self, output: Path) -> None:
        if not output.is_dir() or any(output.iterdir()):
            raise ValueError("source staging directory must be empty")
        for source in self.sources:
            with (output / source.name).open("xb") as stream:
                stream.write(source.data)

    def verify(self, output: Path) -> None:
        for source in self.sources:
            if file_sha256(output / source.name) != source.digest:
                raise ValueError("copied sources changed while building: " + source.name)
            if file_sha256(source.path) != source.digest:
                raise ValueError("original source changed while building: " + source.name)
