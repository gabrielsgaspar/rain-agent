import pytest

from rain import backends
from rain.backends import BackendError, _windows_rscript, rscript


def _fake_r(base, version):
    exe = base / "R" / f"R-{version}" / "bin" / "Rscript.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    return exe


def test_rain_rscript_comes_first(tmp_path, monkeypatch):
    chosen = tmp_path / "my-rscript"
    chosen.write_text("", encoding="utf-8")
    monkeypatch.setenv("RAIN_RSCRIPT", str(chosen))
    assert rscript() == str(chosen)


def test_rain_rscript_that_does_not_exist_is_an_error_not_a_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("RAIN_RSCRIPT", str(tmp_path / "missing"))
    with pytest.raises(BackendError, match="RAIN_RSCRIPT is set to .*no file is there"):
        rscript()


def test_path_comes_before_program_files(tmp_path, monkeypatch):
    monkeypatch.delenv("RAIN_RSCRIPT", raising=False)
    monkeypatch.setattr(backends.shutil, "which", lambda name: "/on/path/Rscript")
    assert rscript() == "/on/path/Rscript"


def test_newest_program_files_install_wins_by_version_number(tmp_path, monkeypatch):
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    _fake_r(tmp_path, "4.9.1")
    newest = _fake_r(tmp_path, "4.10.0")
    _fake_r(tmp_path, "4.3.3")
    assert _windows_rscript() == str(newest)


def test_nothing_found_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.delenv("RAIN_RSCRIPT", raising=False)
    monkeypatch.setattr(backends.shutil, "which", lambda name: None)
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.setattr(backends, "_windows_rscript", lambda: None)
    with pytest.raises(BackendError) as error:
        rscript()
    assert "RAIN_RSCRIPT" in str(error.value) and "PATH" in str(error.value)
    assert "install.packages" in str(error.value)
