from __future__ import annotations

from pathlib import Path

from app.config import Settings


def test_prepare_directories_and_writable(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime",
        snapshot_dir=tmp_path / "runtime" / "snapshots",
        database_path=tmp_path / "runtime" / "yubond.sqlite3",
    )
    settings.prepare_directories()
    assert settings.data_dir.is_dir()
    assert settings.snapshot_dir.is_dir()
    assert settings.database_path.parent.is_dir()
    assert settings.ensure_storage_writable()


def test_unwritable_data_directory(tmp_path: Path) -> None:
    blocking_file = tmp_path / "blocked"
    blocking_file.write_text("not a directory", encoding="utf-8")
    settings = Settings(data_dir=blocking_file)
    assert not settings.ensure_storage_writable()


def test_environment_override(monkeypatch: object) -> None:
    import os

    os.environ["YUBI_ENGINE_VERSION"] = "9.9.9"
    try:
        settings = Settings()
        assert settings.engine_version == "9.9.9"
    finally:
        del os.environ["YUBI_ENGINE_VERSION"]
