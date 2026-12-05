from __future__ import annotations

from pathlib import Path

import pytest

from app.infra.file_store import SnapshotFileError, SnapshotFileStore


def test_snapshot_file_store_round_trip(tmp_path: Path) -> None:
    store = SnapshotFileStore(tmp_path)
    snapshot_id = "a" * 64
    path = store.write(snapshot_id, '{"ok":true}')
    assert path.read_text(encoding="utf-8") == '{"ok":true}'
    assert store.exists(snapshot_id)
    assert store.read(snapshot_id) == '{"ok":true}'
    assert store.write(snapshot_id, '{"ok":true}') == path
    with pytest.raises(SnapshotFileError):
        store.write(snapshot_id, '{"ok":false}')
    with pytest.raises(FileNotFoundError):
        store.read("b" * 64)


def test_snapshot_file_store_rejects_invalid_id(tmp_path: Path) -> None:
    store = SnapshotFileStore(tmp_path)
    with pytest.raises(SnapshotFileError):
        store.write("../escape", "{}")
