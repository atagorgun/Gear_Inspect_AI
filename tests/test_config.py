from pathlib import Path

from gearinspect.app import config


def test_explicit_dir_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(config.DATA_DIR_ENV, str(tmp_path / "env"))
    assert config.resolve_data_root(tmp_path / "cli") == (tmp_path / "cli").resolve()


def test_env_dir_used(tmp_path, monkeypatch):
    monkeypatch.setenv(config.DATA_DIR_ENV, str(tmp_path / "env"))
    assert config.resolve_data_root() == (tmp_path / "env").resolve()


def test_windows_default_uses_localappdata(monkeypatch):
    monkeypatch.delenv(config.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(config.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\test\AppData\Local")
    root = config.default_data_root()
    assert root.name == "GearInspectAI_Data" and "GearInspectAI" in root.parts
    assert str(root).startswith(r"C:\Users\test\AppData\Local")


def test_default_is_not_install_folder(monkeypatch):
    monkeypatch.delenv(config.DATA_DIR_ENV, raising=False)
    pkg_dir = Path(config.__file__).resolve().parents[1]
    assert pkg_dir not in config.default_data_root().parents


def test_data_paths_accepts_str(tmp_path):
    paths = config.DataPaths(str(tmp_path)).ensure()
    assert paths.database_file == tmp_path / "database" / "inspection.db"
