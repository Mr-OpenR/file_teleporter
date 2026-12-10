"""Allow ``python -m file_teleporter``."""

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
