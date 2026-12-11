import pytest
import os
import subprocess
import sys

from app import config, db
from app.__main__ import main


def test_sample_pipeline_and_real_isolation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    assert main(["sample", "--end-date", "2026-09-07", "--top", "2"]) == 0
    assert "SAMPLE" in capsys.readouterr().out
    assert (tmp_path / "data/sample.db").exists()
    assert not (tmp_path / "data/naver_trends.db").exists()
    assert main(["calculate", "--sample"]) == 0
    assert main(["report", "--sample", "--top", "1"]) == 0
    assert main(["daily", "--sample"]) == 0
    assert main(["init-db"]) == 0
    assert main(["seed"]) == 0
    assert main(["keyword-add", "추가 키워드"]) == 0
    assert main(["keyword-disable", "추가 키워드"]) == 0
    assert main(["keyword-enable", "추가 키워드"]) == 0
    assert main(["keyword-list"]) == 0


def test_missing_credentials_friendly_error(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    for name in ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET", "NAVER_API_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    assert main(["daily"]) == 1
    assert "NAVER_CLIENT_ID" in caplog.text


def test_invalid_cli_args_before_mutation(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    assert main(["sample", "--top", "0"]) == 1
    assert not (tmp_path / "data").exists()
    assert main(["sample", "--end-date", "2010-01-01"]) == 1


def test_credentials_only_project_dotenv(tmp_path, monkeypatch):
    child = tmp_path / "project"
    child.mkdir()
    (tmp_path / ".env").write_text("NAVER_CLIENT_ID=parent\nNAVER_CLIENT_SECRET=parent\n")
    monkeypatch.setattr(config, "ROOT", child)
    monkeypatch.delenv("NAVER_CLIENT_ID", raising=False)
    monkeypatch.delenv("NAVER_CLIENT_SECRET", raising=False)
    with pytest.raises(ValueError):
        config.credentials()


def test_windows_pipe_encoding():
    env = dict(os.environ, PYTHONIOENCODING="cp949")
    result = subprocess.run([sys.executable, "-m", "app", "--help"],
                            capture_output=True, env=env)
    assert result.returncode == 0
    assert "키워드" in result.stdout.decode("utf-8")
