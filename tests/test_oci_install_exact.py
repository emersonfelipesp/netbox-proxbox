"""Behavior of the OCI appliance's bounded exact-release install helper."""

from pathlib import Path
import os
import shutil
import subprocess

import pytest


ROOT = Path(__file__).parents[1]
HELPER = ROOT / "oci" / "bin" / "proxbox-stack-install-exact"
NOT_VISIBLE = (
    "  × No solution found when resolving dependencies:\n"
    "  ╰─▶ Because there is no version of netbox-proxbox==9.9.9 and you\n"
    "      require netbox-proxbox==9.9.9, we can conclude that your\n"
    "      requirements are unsatisfiable.\n"
)

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="requires sh")


def _fake_uv(tmp_path: Path, outcomes: list[tuple[int, str]]) -> Path:
    """Write a stub ``uv`` that returns one scripted outcome per call."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for index, (status, output) in enumerate(outcomes, start=1):
        (tmp_path / f"outcome-{index}.status").write_text(str(status), encoding="utf-8")
        (tmp_path / f"outcome-{index}.output").write_text(output, encoding="utf-8")
    script = bin_dir / "uv"
    script.write_text(
        "#!/bin/sh\n"
        f'state="{tmp_path}"\n'
        'count=$(cat "$state/calls" 2>/dev/null || echo 0)\n'
        "count=$((count + 1))\n"
        'echo "$count" > "$state/calls"\n'
        'printf "%s\\n" "$*" >> "$state/argv"\n'
        'cat "$state/outcome-$count.output"\n'
        'exit "$(cat "$state/outcome-$count.status")"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bin_dir


def _run(
    tmp_path: Path,
    bin_dir: Path,
    *args: str,
    attempts: str = "3",
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "PYPI_INSTALL_ATTEMPTS": attempts,
        "PYPI_INSTALL_RETRY_SECONDS": "0",
    }
    return subprocess.run(
        ["sh", str(HELPER), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=30,
    )


def _calls(tmp_path: Path) -> int:
    return int((tmp_path / "calls").read_text(encoding="utf-8"))


def test_installs_on_first_attempt_with_fresh_index(tmp_path: Path) -> None:
    bin_dir = _fake_uv(tmp_path, [(0, "Installed 1 package\n")])

    result = _run(tmp_path, bin_dir, "/venv/bin/python", "netbox-proxbox==9.9.9")

    assert result.returncode == 0
    assert "Installed 1 package" in result.stdout
    assert _calls(tmp_path) == 1
    assert (tmp_path / "argv").read_text(encoding="utf-8").strip() == (
        "pip install --refresh --python /venv/bin/python netbox-proxbox==9.9.9"
    )


def test_retries_while_the_release_is_not_visible(tmp_path: Path) -> None:
    bin_dir = _fake_uv(
        tmp_path,
        [(1, NOT_VISIBLE), (1, NOT_VISIBLE), (0, "Installed 1 package\n")],
    )

    result = _run(tmp_path, bin_dir, "/venv/bin/python", "netbox-proxbox==9.9.9")

    assert result.returncode == 0
    assert _calls(tmp_path) == 3
    assert "attempt 1 of 3" in result.stderr
    assert "attempt 2 of 3" in result.stderr


def test_fails_after_the_attempt_limit(tmp_path: Path) -> None:
    bin_dir = _fake_uv(tmp_path, [(1, NOT_VISIBLE)] * 2)

    result = _run(
        tmp_path, bin_dir, "/venv/bin/python", "netbox-proxbox==9.9.9", attempts="2"
    )

    assert result.returncode == 1
    assert _calls(tmp_path) == 2
    assert "still not visible to the installer after 2 attempts" in result.stderr


def test_other_install_failures_stop_at_once(tmp_path: Path) -> None:
    bin_dir = _fake_uv(tmp_path, [(2, "error: network unreachable\n")])

    result = _run(tmp_path, bin_dir, "/venv/bin/python", "netbox-proxbox==9.9.9")

    assert result.returncode == 2
    assert _calls(tmp_path) == 1
    assert "network unreachable" in result.stderr
    assert "retrying" not in result.stderr


@pytest.mark.parametrize(
    ("args", "attempts", "message"),
    [
        (("/venv/bin/python", "netbox-proxbox"), "3", "must pin one exact version"),
        (("/venv/bin/python", "netbox-proxbox>=1"), "3", "must pin one exact version"),
        (("/venv/bin/python",), "3", "usage:"),
        (("/venv/bin/python", "netbox-proxbox==9.9.9"), "0", "positive integer"),
        (("/venv/bin/python", "netbox-proxbox==9.9.9"), "x", "positive integer"),
    ],
)
def test_rejects_invalid_input_without_installing(
    tmp_path: Path, args: tuple[str, ...], attempts: str, message: str
) -> None:
    bin_dir = _fake_uv(tmp_path, [(0, "unexpected\n")])

    result = _run(tmp_path, bin_dir, *args, attempts=attempts)

    assert result.returncode == 2
    assert message in result.stderr
    assert not (tmp_path / "calls").exists()
