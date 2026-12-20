"""Smoke tests for the installable application packages."""

import importlib
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
PACKAGES = ("agent_smith", "agent_mbpp", "agent_swebench")


@pytest.mark.parametrize("package_name", PACKAGES)
def test_application_package_imports_from_src(package_name: str) -> None:
    package = importlib.import_module(package_name)

    assert package.__file__ is not None
    assert Path(package.__file__).resolve().is_relative_to(SRC.resolve())


def test_wheel_contains_application_packages(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["UV_LINK_MODE"] = "copy"
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr

    wheels = list(tmp_path.glob("*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as wheel:
        contents = set(wheel.namelist())

    expected = {f"{package}/__init__.py" for package in PACKAGES}
    assert expected <= contents
