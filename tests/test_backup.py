import subprocess
from pathlib import Path

import pytest

import backup

SAS = "sv=2021-08-06&sig=abc%2Bdef"


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    (tmp_path / "file.txt").write_text("x")
    return {"BACKUP_ACCOUNT_NAME": "acct123", "BACKUP_CONTAINER": "backups", "GITHUB_WORKSPACE": str(tmp_path)}


def git(cwd: Path, *args: str) -> str:
    identity = [
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
    ]
    return subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def test_default_url(env):
    env["BACKUP_DESTINATION_PREFIX"] = "/owner/repo/"
    config = backup.load_config(env)
    assert config.target() == "https://acct123.blob.core.windows.net/backups/owner/repo"
    assert not config.delete_extraneous


def test_sas_is_appended_after_blob_name(env):
    env["BACKUP_SAS_TOKEN"] = "?" + SAS
    env["BACKUP_DESTINATION_PREFIX"] = "/"
    assert backup.load_config(env).target("a.bundle") == (
        f"https://acct123.blob.core.windows.net/backups/a.bundle?{SAS}"
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ACCOUNT_NAME", ""),
        ("ACCOUNT_NAME", "evil.example/x"),
        ("CONTAINER", "Bad_Name"),
        ("CONTAINER", "a--b"),
        ("DESTINATION_PREFIX", "a/../b"),
        ("DESTINATION_PREFIX", "a?b"),
        ("DESTINATION_PREFIX", "a*"),
        ("MODE", "zip"),
        ("DELETE_EXTRANEOUS", "yes"),
        ("BUNDLE_NAME", "a/b"),
        ("SAS_TOKEN", "not-a-token"),
        ("SOURCE", ".."),
        ("SOURCE", "file.txt"),
        ("ENDPOINT", "https://evil.example"),
        ("ENDPOINT", "https://evilcore.windows.net.example"),
        ("ENDPOINT", "http://acct123.blob.core.windows.net"),
        ("ENDPOINT", "https://acct123.blob.core.windows.net?sig=a"),
        ("ENDPOINT", "http://127.0.0.1:10000/devstoreaccount1"),
    ],
)
def test_invalid_input(env, name, value):
    env[f"BACKUP_{name}"] = value
    with pytest.raises(backup.BackupError):
        backup.load_config(env)


def test_delete_rejected_in_bundle_mode(env):
    env.update(BACKUP_MODE="bundle", BACKUP_DELETE_EXTRANEOUS="true")
    with pytest.raises(backup.BackupError):
        backup.load_config(env)


def test_sovereign_endpoint(env):
    env["BACKUP_ENDPOINT"] = "https://acct123.blob.core.usgovcloudapi.net/"
    assert backup.load_config(env).url == "https://acct123.blob.core.usgovcloudapi.net/backups"


def test_redact():
    assert backup.redact(f"url?{SAS} other sig=zzz&x=1", SAS) == "url?*** other sig=***&x=1"


def fake_run(monkeypatch, calls, returncode=0, stdout="done"):
    def run(command, **kwargs):
        calls.append((command, kwargs["env"]))
        return subprocess.CompletedProcess(command, returncode, stdout)

    monkeypatch.setattr(backup.subprocess, "run", run)
    monkeypatch.setattr(backup.shutil, "which", lambda name: f"/bin/{name}")


def test_oidc_uses_az_cli_login(env, monkeypatch, capsys, tmp_path):
    calls = []
    fake_run(monkeypatch, calls)
    env["GITHUB_OUTPUT"] = str(tmp_path / "out")
    assert backup.main(env) == 0
    command, child = calls[0]
    assert command[:2] == ["/bin/azcopy", "sync"]
    assert "--delete-destination=false" in command
    assert f"--exclude-regex={backup.GIT_DIR_REGEX}" in command
    assert child["AZCOPY_AUTO_LOGIN_TYPE"] == "AZCLI"
    assert Path(env["GITHUB_OUTPUT"]).read_text() == ("destination=https://acct123.blob.core.windows.net/backups\n")


def test_sas_is_masked_and_redacted(env, monkeypatch, capsys):
    calls = []
    fake_run(monkeypatch, calls, 1, f"failed https://x?{SAS}")
    env.update(BACKUP_SAS_TOKEN=SAS, AZCOPY_AUTO_LOGIN_TYPE="AZCLI")
    assert backup.main(env) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"::add-mask::{SAS}"
    assert all(SAS not in line for line in lines[1:])
    assert "::error::azcopy failed with exit code 1" in lines
    assert "AZCOPY_AUTO_LOGIN_TYPE" not in calls[0][1]
    assert "BACKUP_SAS_TOKEN" not in calls[0][1]


def test_missing_azcopy(env, monkeypatch, capsys):
    monkeypatch.setattr(backup.shutil, "which", lambda name: None)
    assert backup.main(env) == 1
    assert "azcopy is not on PATH" in capsys.readouterr().out


def test_empty_source_is_refused(env, tmp_path, capsys):
    (tmp_path / "file.txt").unlink()
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("x")
    env["BACKUP_DELETE_EXTRANEOUS"] = "true"
    assert backup.main(env) == 1
    assert "no files" in capsys.readouterr().out


def test_symlinks_do_not_count_as_files(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "link").symlink_to(tmp_path / "elsewhere")
    assert not backup.has_files(source)
    (source / "real.txt").write_text("x")
    assert backup.has_files(source)


def test_bundle_restores_all_branches_and_tags(tmp_path):
    origin, clone, work = tmp_path / "origin", tmp_path / "clone", tmp_path / "work"
    for path in (origin, work):
        path.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "commit", "-q", "--allow-empty", "-m", "one")
    git(origin, "tag", "v1")
    git(origin, "switch", "-q", "-c", "feature/x")
    git(origin, "commit", "-q", "--allow-empty", "-m", "two")
    git(origin, "switch", "-q", "main")
    git(tmp_path, "clone", "-q", str(origin), str(clone))

    bundle = backup.create_bundle(clone, work, "feature/x")

    restored = tmp_path / "restored.git"
    git(tmp_path, "clone", "-q", "--mirror", str(bundle), str(restored))
    refs = git(restored, "for-each-ref", "--format=%(refname)").split()
    assert {"refs/heads/main", "refs/heads/feature/x", "refs/tags/v1"} <= set(refs)
    assert git(restored, "symbolic-ref", "HEAD").strip() == "refs/heads/feature/x"


def test_bundle_refuses_shallow_and_non_git(tmp_path):
    origin, shallow = tmp_path / "origin", tmp_path / "shallow"
    origin.mkdir()
    with pytest.raises(backup.BackupError, match="root of a git checkout"):
        backup.create_bundle(origin, tmp_path, "main")
    git(origin, "init", "-q", "-b", "main")
    git(origin, "commit", "-q", "--allow-empty", "-m", "one")
    git(origin, "commit", "-q", "--allow-empty", "-m", "two")
    git(tmp_path, "clone", "-q", "--depth=1", origin.as_uri(), str(shallow))
    with pytest.raises(backup.BackupError, match="shallow"):
        backup.create_bundle(shallow, tmp_path, "main")


def test_bundle_keeps_local_branches_when_git_prunes(tmp_path, monkeypatch):
    config = tmp_path / "gitconfig"
    config.write_text("[fetch]\n\tprune = true\n\tpruneTags = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    git(source, "commit", "-q", "--allow-empty", "-m", "one")
    git(source, "tag", "v1")

    bundle = backup.create_bundle(source, tmp_path, "main")

    heads = git(source, "bundle", "list-heads", str(bundle))
    assert "refs/heads/main" in heads
    assert "refs/tags/v1" in heads
