"""Build wheel and source distribution using the declared, already installed backend."""
from __future__ import annotations

from pathlib import Path


def main() -> None:
    from setuptools import build_meta
    destination = Path("dist")
    destination.mkdir(exist_ok=True)
    build_meta.build_wheel(str(destination))
    build_meta.build_sdist(str(destination))


if __name__ == "__main__":
    main()
