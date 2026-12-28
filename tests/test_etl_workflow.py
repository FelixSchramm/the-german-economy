"""Offline tests of the build steps in ``.github/workflows/etl.yml`` (#36).

The real shell scripts of the workflow run in a temporary directory. ``uv``, ``ssh`` and
``rsync`` are local stand-ins, so no source and no server is contacted. The stand-in for
``uv`` adds one line per built source to ``warehouse.duckdb``.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
OPEN_SOURCES = "eurostat ezb bundesbank ifo zew"

STUBS = {
    # Called as: uv run python pipeline/run.py --source <source> [--no-extract]
    "uv": (
        'echo "$5 $6" >> calls\n'
        'for bad in $FAILING; do if [ "$bad" = "$5" ]; then exit 1; fi; done\n'
        'echo "$5 new" >> warehouse.duckdb'
    ),
    # The remote command is the last argument; run it locally.
    "ssh": '[ -z "$SSH_DOWN" ] || exit 255\nfor command; do :; done; sh -c "$command"',
    # Called as: rsync -L -e <shell> <host>:<source> <target>
    "rsync": 'cp -L "${4#*:}" "$5"',
}


def _steps() -> list[dict]:
    """Return the steps of the ETL job.

    :return: Step dictionaries in workflow order.
    """
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "etl.yml").read_text())
    return workflow["jobs"]["build-and-deploy"]["steps"]


def _step(prefix: str) -> dict:
    """Return the only step whose name starts with ``prefix``.

    :param prefix: Start of the step name.
    :return: Step dictionary.
    """
    (step,) = [step for step in _steps() if step.get("name", "").startswith(prefix)]
    return step


@pytest.fixture
def run_step(tmp_path):
    """Return a function that runs one workflow step like GitHub Actions does.

    :param tmp_path: Pytest temporary directory fixture.
    :return: Function ``(prefix, **env) -> CompletedProcess``.
    """
    for name in ("bin", "checkout", "data"):
        (tmp_path / name).mkdir()
    for name, body in STUBS.items():
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / "bin" / name).chmod(0o755)
    base = {
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "DEPLOY_HOST": "deploy@example.invalid",
        "DEPLOY_PATH": str(tmp_path / "data"),
        # GitHub sets an env entry with a missing secret to an empty string.
        "DESTATIS_USER": "",
        "BA_API_KEY": "",
    }

    def run(prefix: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-e", "-c", _step(prefix)["run"]],
            cwd=tmp_path / "checkout",
            env=base | env,
            capture_output=True,
            text=True,
            check=False,
        )

    return run


def _outputs(tmp_path: Path) -> dict[str, str]:
    """Read the step outputs written by the build step.

    :param tmp_path: Directory holding the output file.
    :return: Output names and values.
    """
    return dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())


def _release(tmp_path: Path, content: str) -> None:
    """Create an active release in the data directory of the server.

    :param tmp_path: Directory holding ``data``.
    :param content: File content of the release.
    """
    (tmp_path / "data" / "warehouse.20260101000000.duckdb").write_text(content)
    (tmp_path / "data" / "warehouse.duckdb").symlink_to("warehouse.20260101000000.duckdb")


def test_failing_source_does_not_stop_the_others(run_step, tmp_path):
    """The sources after a failing one are still built, and the failure is recorded."""
    result = run_step("Build every source", FAILING="ifo")

    assert result.returncode == 0, result.stderr
    assert _outputs(tmp_path) == {"built": "eurostat ezb bundesbank zew", "failed": "ifo"}
    assert "::error::Source ifo failed" in result.stdout


def test_all_sources_built(run_step, tmp_path):
    """Without a failure nothing is reported as failed; sources with a login stay out."""
    assert run_step("Build every source").returncode == 0
    assert _outputs(tmp_path) == {"built": OPEN_SOURCES, "failed": ""}


def test_sources_with_login_follow_the_same_rule(run_step, tmp_path):
    """Destatis and BA run with their secrets and do not block each other."""
    result = run_step(
        "Build every source", DESTATIS_USER="user", BA_API_KEY="key", FAILING="destatis"
    )

    assert result.returncode == 0, result.stderr
    assert _outputs(tmp_path) == {"built": f"{OPEN_SOURCES} ba", "failed": "destatis"}


def test_run_stops_when_every_source_fails(run_step):
    """Without any built source there is nothing to publish."""
    assert run_step("Build every source", FAILING=OPEN_SOURCES).returncode == 1


def test_failed_source_keeps_its_released_data(run_step, tmp_path):
    """The successful sources are rebuilt from their raw files on the active release."""
    _release(tmp_path, "ifo old\n")
    warehouse = tmp_path / "checkout" / "warehouse.duckdb"
    warehouse.write_text("zew new\n")

    result = run_step("Keep the released data", BUILT="ezb zew")

    assert result.returncode == 0, result.stderr
    assert warehouse.read_text() == "ifo old\nezb new\nzew new\n"
    calls = (tmp_path / "checkout" / "calls").read_text().splitlines()
    assert calls == ["ezb --no-extract", "zew --no-extract"]


def test_first_release_goes_out_without_the_failed_source(run_step, tmp_path):
    """Without an active release the new build stays as it is."""
    warehouse = tmp_path / "checkout" / "warehouse.duckdb"
    warehouse.write_text("zew new\n")

    result = run_step("Keep the released data", BUILT="zew")

    assert result.returncode == 0, result.stderr
    assert warehouse.read_text() == "zew new\n"
    assert "::warning::" in result.stdout


@pytest.mark.parametrize("env", [{"SSH_DOWN": "1"}, {"FAILING": "zew"}])
def test_nothing_is_published_when_the_release_cannot_be_reused(run_step, tmp_path, env):
    """An unreachable server or a failing rebuild stops the run before the upload."""
    _release(tmp_path, "ifo old\n")

    assert run_step("Keep the released data", BUILT="ezb zew", **env).returncode != 0


def test_run_is_marked_as_failed_after_publishing():
    """The upload and deploy steps come after the build and before the failing step."""
    names = [step.get("name", "") for step in _steps()]
    order = [
        next(i for i, name in enumerate(names) if name.startswith(prefix))
        for prefix in ("Build every", "Set up SSH", "Keep the", "Upload", "Deploy", "Fail the run")
    ]

    assert order == sorted(order)
    assert order[-1] == len(names) - 1
    assert _step("Fail the run")["if"] == "${{ steps.build.outputs.failed != '' }}"


def test_failing_step_names_the_source(run_step):
    """The last step ends the run as failed and names the broken source."""
    result = run_step("Fail the run", FAILED="ifo")

    assert result.returncode == 1
    assert "ifo" in result.stdout
