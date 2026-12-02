from pathlib import Path

from tremlo import config


def make_project(folder: Path) -> Path:
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "tremlo.rl").write_bytes(b"x")
    return folder


def test_editable_install_uses_the_repo(tmp_path):
    repo = make_project(tmp_path / "repo")
    assert config.find_root(repo, tmp_path / "elsewhere") == repo


def test_plain_install_uses_the_current_folder(tmp_path):
    site = tmp_path / "site-packages"
    site.mkdir()
    project = make_project(tmp_path / "tremlo")
    assert config.find_root(site, project) == project


def test_plain_install_finds_the_project_from_a_subfolder(tmp_path):
    site = tmp_path / "site-packages"
    site.mkdir()
    project = make_project(tmp_path / "tremlo")
    sub = project / "docs" / "img"
    sub.mkdir(parents=True)
    assert config.find_root(site, sub) == project


def test_sample_infra_alone_marks_a_project(tmp_path):
    site = tmp_path / "site-packages"
    site.mkdir()
    (tmp_path / "proj" / "sample-infra").mkdir(parents=True)
    assert config.find_root(site, tmp_path / "proj") == tmp_path / "proj"


def test_tremlo_home_overrides_everything(tmp_path):
    repo = make_project(tmp_path / "repo")
    assert config.find_root(repo, repo, str(tmp_path / "custom")) == (tmp_path / "custom").resolve()


def test_no_project_falls_back_to_the_current_folder(tmp_path):
    site = tmp_path / "site-packages"
    site.mkdir()
    lonely = tmp_path / "lonely"
    lonely.mkdir()
    assert config.find_root(site, lonely) == lonely


def test_this_checkout_is_found():
    assert (config.ROOT / "sample-infra").is_dir()
    assert config.DB_PATH == config.ROOT / "data" / "tremlo.rl" or "TREMLO_DB" in __import__("os").environ
