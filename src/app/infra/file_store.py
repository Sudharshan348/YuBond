from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

_ID_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class SnapshotFileError(ValueError):
    pass


class SnapshotFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, snapshot_id: str) -> Path:
        if not _ID_PATTERN.fullmatch(snapshot_id):
            raise SnapshotFileError("invalid snapshot id")
        return self.root / f"{snapshot_id}.json"

    def write(self, snapshot_id: str, canonical_payload: str) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(snapshot_id)
        if path.exists():
            existing = path.read_text(encoding="utf-8")
            if existing != canonical_payload:
                raise SnapshotFileError("existing snapshot content differs")
            return path
        temporary = self.root / f".{snapshot_id}.{uuid.uuid4().hex}.tmp"
        try:
            with temporary.open("w", encoding="utf-8") as handle:
                handle.write(canonical_payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return path

    def read(self, snapshot_id: str) -> str:
        return self._path(snapshot_id).read_text(encoding="utf-8")

    def exists(self, snapshot_id: str) -> bool:
        return self._path(snapshot_id).exists()
