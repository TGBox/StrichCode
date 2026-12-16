"""Build helper invoking PyInstaller with StrichCode.spec."""

import sys
from pathlib import Path

import PyInstaller.__main__


def main() -> None:
    """Run PyInstaller using custom CLI args or the project StrichCode.spec file."""
    spec_path = Path(__file__).resolve().parent.parent / "StrichCode.spec"
    args = (
        sys.argv[1:]
        if len(sys.argv) > 1
        else [
            "--noconfirm",
            "--clean",
            str(spec_path),
        ]
    )
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
