"""Packaging checks for the backend sidecar wheel."""

from pathlib import Path
import tomllib


def test_setuptools_discovers_flopsy_subpackages() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    packages = config["tool"]["setuptools"].get("packages")

    assert isinstance(packages, dict)
    package_find = packages["find"]
    assert "flopsy.*" in package_find["include"]
