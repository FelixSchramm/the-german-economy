"""Offline test of the release switch and rollback in the VPS data directory.

Runs the real deploy step of ``.github/workflows/etl.yml`` and the rollback command of
``deploy/README.md`` in a temporary directory. ``ssh``, ``rsync`` and ``date`` are
local stand-ins and ``docker`` fails if called, so nothing leaves the machine.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

import duckdb
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PRUNE_SCRIPT = ROOT / "deploy" / "prune_releases.sh"
STAMPS = ("20260101000000", "20260201000000")
MANY_STAMPS = tuple(f"20260{i}01000000" for i in range(1, 9))

#: Shell stand-ins for the external commands of the deploy step.
STUBS = {
    # The remote command is the last argument; run it locally.
    "ssh": 'for command; do :; done; sh -c "$command"',
    "ssh-keyscan": ":",
    # Called as: rsync -e <shell> <source> <host>:<target>
    "rsync": 'cp "$3" "${4#*:}"',
    "date": 'echo "$FAKE_STAMP"',
    "docker": 'echo "unexpected docker call" >&2; exit 1',
}


def _active_release(data_dir: Path) -> tuple[str, str]:
    """Read the active release through the symlink, as the API does.

    :param data_dir: Directory holding ``warehouse.duckdb``.
    :return: Symlink target and the stamp stored in the database behind it.
    """
    link = data_dir / "warehouse.duckdb"
    con = duckdb.connect(str(link), read_only=True)
    try:
        return os.readlink(link), con.execute("SELECT stamp FROM release").fetchone()[0]
    finally:
        con.close()


def _load_deploy_app(db_path: Path, monkeypatch) -> types.ModuleType:
    """Import ``deploy.app`` pointing at ``db_path`` without requiring FastAPI.

    :param db_path: Path to the ``warehouse.duckdb`` symlink.
    :param monkeypatch: Pytest monkeypatch fixture.
    :return: Loaded ``deploy.app`` module instance.
    """
    fake_fastapi = types.ModuleType("fastapi")

    class _FakeApp:
        """Minimal stand-in exposing ``@app.get``."""

        def __init__(self, **_kwargs):
            pass

        def get(self, _path: str):
            """Return a pass-through route decorator."""
            return lambda fn: fn

    class _FakeHTTPException(Exception):
        """Minimal stand-in preserving status code and detail."""

        def __init__(self, status_code: int, detail: str):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    fake_fastapi.FastAPI = _FakeApp
    fake_fastapi.HTTPException = _FakeHTTPException
    monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
    monkeypatch.setenv("WAREHOUSE_DB", str(db_path))
    spec = importlib.util.spec_from_file_location("deploy.app", ROOT / "deploy" / "app.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_api_warehouse(path: Path, asof: str, value: float) -> None:
    """Create a minimal warehouse matching the tables queried by ``deploy.app``.

    :param path: Output DuckDB file path.
    :param asof: ISO date string for ``mart_indicators.asof``.
    :param value: Observation value for the single test indicator.
    """
    con = duckdb.connect(str(path))
    con.execute(
        "CREATE TABLE dim_indicator ("
        "indicator_id VARCHAR, source VARCHAR, indicator_name VARCHAR, "
        "geo VARCHAR, unit VARCHAR, adjustment VARCHAR, update_rhythm VARCHAR)"
    )
    con.execute(
        "INSERT INTO dim_indicator VALUES "
        "('test_ind', 'eurostat', ?, 'DE', '%', 'nsa', 'monthly')",
        [f"Test {asof}"],
    )
    con.execute(
        "CREATE TABLE mart_indicators ("
        "indicator_id VARCHAR, source VARCHAR, time_period DATE, "
        "value DOUBLE, \"asof\" DATE)"
    )
    con.execute(
        "INSERT INTO mart_indicators VALUES "
        "('test_ind', 'eurostat', DATE '2026-01-01', ?, CAST(? AS DATE))",
        [value, asof],
    )
    con.close()


def _deploy_script() -> str:
    """Return the shell script of the workflow's symlink deploy step.

    :return: Raw ``run`` string from ``.github/workflows/etl.yml``.
    """
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "etl.yml").read_text())
    steps = workflow["jobs"]["build-and-deploy"]["steps"]
    return next(step["run"] for step in steps if "ln -sfn" in step.get("run", ""))


def _setup_deploy_env(tmp_path: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    """Create temporary directories, CLI stubs and checkout script for deploy tests.

    :param tmp_path: Pytest temporary directory fixture.
    :return: Tuple of ``(data_dir, bin_dir, checkout, env)``.
    """
    data_dir, bin_dir, checkout = tmp_path / "data", tmp_path / "bin", tmp_path / "checkout"
    for directory in (data_dir, bin_dir, checkout):
        directory.mkdir()
    for name, body in STUBS.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    (checkout / "deploy").mkdir()
    shutil.copy2(PRUNE_SCRIPT, checkout / "deploy" / "prune_releases.sh")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "SSH_DEPLOY_KEY": "dummy",
        "DEPLOY_HOST": "deploy@example.invalid",
        "DEPLOY_PATH": str(data_dir),
        "WAREHOUSE_DIR": str(data_dir),
    }
    return data_dir, bin_dir, checkout, env


def _touch_releases(data_dir: Path, stamps: tuple[str, ...]) -> None:
    """Create empty versioned release files in ``data_dir``.

    :param data_dir: Target directory for release files.
    :param stamps: 14-digit UTC timestamp strings.
    """
    for stamp in stamps:
        (data_dir / f"warehouse.{stamp}.duckdb").write_bytes(b"db")


def test_release_switch_and_rollback(tmp_path):
    """The deploy step links releases relatively and the documented command rolls back."""
    data_dir, _, checkout, env = _setup_deploy_env(tmp_path)

    deploy = _deploy_script()
    readme = (ROOT / "deploy" / "README.md").read_text()
    rollback = next(line for line in readme.splitlines() if "readlink warehouse.duckdb" in line)

    for stamp in STAMPS:
        source = checkout / "warehouse.duckdb"
        source.unlink(missing_ok=True)
        con = duckdb.connect(str(source))
        con.execute("CREATE TABLE release AS SELECT ? AS stamp", [stamp])
        con.close()
        subprocess.run(
            ["bash", "-e", "-c", deploy],
            cwd=checkout,
            env=env | {"FAKE_STAMP": stamp},
            check=True,
        )
        assert _active_release(data_dir) == (f"warehouse.{stamp}.duckdb", stamp)

    # The second run finds nothing older and must keep the oldest release active.
    for _ in range(2):
        subprocess.run(["bash", "-c", rollback], env=env, check=True)
        assert _active_release(data_dir) == (f"warehouse.{STAMPS[0]}.duckdb", STAMPS[0])


def test_api_reads_new_release_without_restart(tmp_path, monkeypatch):
    """``deploy.app`` sees symlink switches and rollbacks without reloading."""
    data_dir, _, checkout, env = _setup_deploy_env(tmp_path)

    deploy = _deploy_script()
    readme = (ROOT / "deploy" / "README.md").read_text()
    rollback = next(line for line in readme.splitlines() if "readlink warehouse.duckdb" in line)

    app_module = _load_deploy_app(data_dir / "warehouse.duckdb", monkeypatch)
    releases = [(STAMPS[0], "2026-01-15", 1.0), (STAMPS[1], "2026-02-15", 2.0)]

    for index, (stamp, asof, value) in enumerate(releases):
        source = checkout / "warehouse.duckdb"
        source.unlink(missing_ok=True)
        _write_api_warehouse(source, asof, value)

        # Keep an open connection on the previous release while switching to the second one.
        old_con = (
            duckdb.connect(str(data_dir / "warehouse.duckdb"), read_only=True) if index else None
        )
        try:
            subprocess.run(
                ["bash", "-e", "-c", deploy],
                cwd=checkout,
                env=env | {"FAKE_STAMP": stamp},
                check=True,
            )
            assert app_module.health()["data_version"] == asof
            assert app_module.indicators()[0]["indicator_name"] == f"Test {asof}"
            assert app_module.series("test_ind")["observations"][0]["value"] == value
        finally:
            if old_con is not None:
                old_con.close()

    subprocess.run(["bash", "-c", rollback], env=env, check=True)
    assert app_module.health()["data_version"] == "2026-01-15"
    assert app_module.indicators()[0]["indicator_name"] == "Test 2026-01-15"
    assert app_module.series("test_ind")["observations"][0]["value"] == 1.0


def test_prune_keeps_all_when_fewer_than_five(tmp_path):
    """Fewer than five releases are all kept untouched."""
    stamps = MANY_STAMPS[:4]
    _touch_releases(tmp_path, stamps)
    (tmp_path / "warehouse.duckdb").symlink_to(f"warehouse.{stamps[-1]}.duckdb")

    subprocess.run(["sh", str(PRUNE_SCRIPT), str(tmp_path), "5"], check=True)

    remaining = {p.name for p in tmp_path.iterdir()}
    assert remaining == {f"warehouse.{s}.duckdb" for s in stamps} | {"warehouse.duckdb"}


@pytest.mark.parametrize(
    ("active_index", "expected_kept_indices"),
    [
        # Active is newest: keep only the 5 newest.
        (7, {3, 4, 5, 6, 7}),
        # Active is older than the 5 newest: keep active, its predecessor, and 5 newest.
        (1, {0, 1, 3, 4, 5, 6, 7}),
        # Active is oldest: no predecessor exists, keep active and 5 newest.
        (0, {0, 3, 4, 5, 6, 7}),
        # Active is oldest of the 5 newest: keep its predecessor too.
        (3, {2, 3, 4, 5, 6, 7}),
    ],
)
def test_prune_keeps_five_newest_active_and_previous(
    tmp_path, active_index, expected_kept_indices
):
    """Prune keeps the five newest releases plus the active one and its predecessor."""
    _touch_releases(tmp_path, MANY_STAMPS)
    (tmp_path / "warehouse.duckdb").symlink_to(f"warehouse.{MANY_STAMPS[active_index]}.duckdb")

    subprocess.run(["sh", str(PRUNE_SCRIPT), str(tmp_path), "5"], check=True)

    expected = {f"warehouse.{MANY_STAMPS[i]}.duckdb" for i in expected_kept_indices}
    assert {p.name for p in tmp_path.iterdir()} == expected | {"warehouse.duckdb"}


def test_prune_ignores_foreign_files(tmp_path):
    """Files, symlinks and directories outside the release format are never deleted."""
    _touch_releases(tmp_path, MANY_STAMPS)
    (tmp_path / "warehouse.duckdb").symlink_to(f"warehouse.{MANY_STAMPS[-1]}.duckdb")

    foreign_files = [
        "notes.txt",
        "warehouse.backup.duckdb",
        "warehouse.20260101.duckdb",
        "warehouse.20260101000000.duckdb.bak",
    ]
    for name in foreign_files:
        (tmp_path / name).write_bytes(b"keep")
    # Symlink and directory whose names look like release timestamps.
    (tmp_path / "warehouse.20250101000000.duckdb").symlink_to("notes.txt")
    (tmp_path / "warehouse.20250102000000.duckdb").mkdir()

    subprocess.run(["sh", str(PRUNE_SCRIPT), str(tmp_path), "5"], check=True)

    expected = (
        {f"warehouse.{s}.duckdb" for s in MANY_STAMPS[-5:]}
        | set(foreign_files)
        | {
            "warehouse.duckdb",
            "warehouse.20250101000000.duckdb",
            "warehouse.20250102000000.duckdb",
        }
    )
    assert {p.name for p in tmp_path.iterdir()} == expected


@pytest.mark.parametrize("link_mode", ["missing", "regular_file", "dangling", "foreign"])
def test_prune_refuses_invalid_active_symlink(tmp_path, link_mode):
    """Prune fails and deletes nothing if ``warehouse.duckdb`` is invalid."""
    _touch_releases(tmp_path, MANY_STAMPS)
    link = tmp_path / "warehouse.duckdb"
    if link_mode == "regular_file":
        link.write_bytes(b"db")
    elif link_mode == "dangling":
        link.symlink_to("warehouse.20990101000000.duckdb")
    elif link_mode == "foreign":
        (tmp_path / "warehouse.manual.duckdb").write_bytes(b"db")
        link.symlink_to("warehouse.manual.duckdb")

    result = subprocess.run(
        ["sh", str(PRUNE_SCRIPT), str(tmp_path), "5"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    for stamp in MANY_STAMPS:
        assert (tmp_path / f"warehouse.{stamp}.duckdb").exists()


@pytest.mark.parametrize("bad_keep", ["", "0", "05", "-1", "abc"])
def test_prune_rejects_invalid_keep_count(tmp_path, bad_keep):
    """Prune fails without deleting anything when ``keep_count`` is invalid."""
    _touch_releases(tmp_path, MANY_STAMPS)
    (tmp_path / "warehouse.duckdb").symlink_to(f"warehouse.{MANY_STAMPS[-1]}.duckdb")

    result = subprocess.run(
        ["sh", str(PRUNE_SCRIPT), str(tmp_path), bad_keep],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert len(list(tmp_path.glob("warehouse.*.duckdb"))) == len(MANY_STAMPS)


def test_prune_rejects_empty_data_dir(tmp_path, monkeypatch):
    """An explicit empty ``data_dir`` fails instead of pruning the current directory."""
    _touch_releases(tmp_path, MANY_STAMPS)
    (tmp_path / "warehouse.duckdb").symlink_to(f"warehouse.{MANY_STAMPS[-1]}.duckdb")
    monkeypatch.chdir(tmp_path)

    result = subprocess.run(
        ["sh", str(PRUNE_SCRIPT), "", "5"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert len(list(tmp_path.glob("warehouse.*.duckdb"))) == len(MANY_STAMPS)


def test_deploy_step_prunes_after_successful_switch(tmp_path):
    """Seven sequential workflow deploys leave only the five newest releases."""
    data_dir, _, checkout, env = _setup_deploy_env(tmp_path)
    deploy = _deploy_script()
    readme = (ROOT / "deploy" / "README.md").read_text()
    rollback = next(line for line in readme.splitlines() if "readlink warehouse.duckdb" in line)

    for stamp in MANY_STAMPS[:7]:
        source = checkout / "warehouse.duckdb"
        source.unlink(missing_ok=True)
        con = duckdb.connect(str(source))
        con.execute("CREATE TABLE release AS SELECT ? AS stamp", [stamp])
        con.close()
        subprocess.run(
            ["bash", "-e", "-c", deploy],
            cwd=checkout,
            env=env | {"FAKE_STAMP": stamp},
            check=True,
        )

    expected = {f"warehouse.{s}.duckdb" for s in MANY_STAMPS[2:7]} | {"warehouse.duckdb"}
    assert {p.name for p in data_dir.iterdir()} == expected
    assert _active_release(data_dir) == (f"warehouse.{MANY_STAMPS[6]}.duckdb", MANY_STAMPS[6])

    subprocess.run(["bash", "-c", rollback], env=env, check=True)
    assert _active_release(data_dir) == (f"warehouse.{MANY_STAMPS[5]}.duckdb", MANY_STAMPS[5])


def test_failed_switch_deletes_nothing(tmp_path):
    """A failing symlink switch aborts the deploy step before pruning any file."""
    data_dir, bin_dir, checkout, env = _setup_deploy_env(tmp_path)
    deploy = _deploy_script()

    existing = MANY_STAMPS[:7]
    _touch_releases(data_dir, existing)
    link = data_dir / "warehouse.duckdb"
    link.symlink_to(f"warehouse.{existing[-1]}.duckdb")

    failing_ln = bin_dir / "ln"
    failing_ln.write_text('#!/bin/sh\necho "simulated ln failure" >&2\nexit 1\n')
    failing_ln.chmod(0o755)

    (checkout / "warehouse.duckdb").write_bytes(b"new-db")
    result = subprocess.run(
        ["bash", "-e", "-c", deploy],
        cwd=checkout,
        env=env | {"FAKE_STAMP": MANY_STAMPS[7]},
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert os.readlink(link) == f"warehouse.{existing[-1]}.duckdb"
    for stamp in existing:
        assert (data_dir / f"warehouse.{stamp}.duckdb").exists()
