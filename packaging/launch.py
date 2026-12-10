"""Entry point used by PyInstaller. Relative imports need a package, not __main__."""

from file_teleporter.app import main

if __name__ == "__main__":
    raise SystemExit(main())
