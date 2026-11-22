from scripts.paths import data_root, project_root


def test_explicit_dataset_directory_wins_over_package_location(tmp_path, monkeypatch):
    data = tmp_path / "external corpus"
    data.mkdir()
    monkeypatch.setenv("DATA_DIR", str(data))
    assert data_root() == data


def test_packaged_script_uses_project_working_directory(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='fixture'\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert project_root() == tmp_path
    assert data_root() == tmp_path / "data"


def test_env_file_relative_directory_resolves_against_project(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='fixture'\n")
    (tmp_path / ".env").write_text("DATA_DIR=approved-documents\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert data_root() == tmp_path / "approved-documents"
