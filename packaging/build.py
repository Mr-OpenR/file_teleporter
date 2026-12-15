"""Build a standalone, fully offline bundle for the current OS.

The result runs without Python and without internet access. Settings and logs
are written to ``data/`` beside the executable, so the folder can be copied
anywhere.

Usage (from the repository root)::

    python packaging/build.py            # build and smoke-test
    python packaging/build.py --no-test  # skip the startup test

Output:

* ``dist/FileTeleporter/``: the application folder
* ``dist/FileTeleporter-<os>-<arch>.zip`` (Windows) or ``.tar.gz`` (Linux, macOS)

Size reduction:

* PyInstaller excludes Qt modules and Python packages the app never imports.
* Unused Qt plugins (Wayland, EGL, GTK theme, image formats, ...) are removed.
* On Linux, native libraries that nothing references any more are removed too.
* Remaining binaries are stripped and bytecode is optimised.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List, Set

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "FileTeleporter"
IS_WINDOWS = platform.system() == "Windows"
IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"

# Modules the app never imports. Excluding them stops PyInstaller from collecting
# their binaries in the first place.
EXCLUDE_MODULES = [
    "tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "PySide6.QtNetwork",
    "PySide6.QtDBus",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtHelp",
    "PySide6.QtDesigner",
    "PySide6.QtPrintSupport",
    "PySide6.QtCharts",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
]

# Qt plugin folders the app never needs (relative to PySide6/Qt/plugins).
UNUSED_PLUGIN_DIRS = [
    "platformthemes",  # GTK / desktop theme plugins pull in GTK
    "wayland-decoration-client",
    "wayland-graphics-integration-client",
    "wayland-shell-integration",
    "egldeviceintegrations",
    "xcbglintegrations",
    "networkinformation",
    "tls",
    "generic",
    "iconengines",
    "imageformats",  # the app uses no image files
]

# Qt modules whose native libraries are not needed (name without the Qt6 prefix).
UNUSED_QT_LIBS = [
    "Network",
    "OpenGL",
    "OpenGLWidgets",
    "Svg",
    "SvgWidgets",
    "Qml",
    "Quick",
    "QuickWidgets",
    "Pdf",
    "PdfWidgets",
    "Multimedia",
    "MultimediaWidgets",
    "Sql",
    "Test",
    "Xml",
    "Help",
    "Designer",
    "PrintSupport",
    "Charts",
    "WebEngineCore",
    "WebEngineWidgets",
    "WaylandClient",
    "WlShellIntegration",
    "EglFSDeviceIntegration",
    "EglFsKmsGbmSupport",
    "EglFsKmsSupport",
]

# Qt platform plugins the app can use. Desktop Linux uses xcb. offscreen is used
# by the automated tests and the smoke test. Everything else (Wayland, EGLFS,
# VNC, Windows-only and embedded backends) is removed.
KEEP_PLATFORM_PLUGINS = {
    "libqxcb.so",
    "libqoffscreen.so",
    "qwindows.dll",
    "qoffscreen.dll",
    "libqcocoa.dylib",  # macOS: Qt names its plugins with a lib prefix
    "libqoffscreen.dylib",
}

# Python extension modules the app needs. Every other Qt*.so/.pyd is removed.
KEEP_PYSIDE_MODULES = {"QtCore", "QtGui", "QtWidgets"}

# Libraries that are loaded by the loader or by name, never by a NEEDED entry.
ALWAYS_KEEP_PREFIXES = (
    "libpython",
    "libc.",
    "libm.",
    "libdl.",
    "ld-linux",
    "libpthread",
)


def run_pyinstaller() -> Path:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--paths",
        str(ROOT),
        "--collect-submodules",
        "file_teleporter",
        "--optimize",
        "2",
    ]
    if IS_LINUX:
        cmd.append("--strip")
    for module in EXCLUDE_MODULES:
        cmd += ["--exclude-module", module]
    cmd.append(str(ROOT / "packaging" / "launch.py"))

    env = dict(os.environ, PYTHONHASHSEED="0")
    subprocess.run(cmd, cwd=ROOT, check=True, env=env)
    return ROOT / "dist" / APP_NAME


def folder_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def prune_qt(app_dir: Path) -> List[str]:
    """Remove unused Qt plugins, bindings and libraries. Returns what was removed."""
    removed: List[str] = []
    internal = app_dir / "_internal" if (app_dir / "_internal").is_dir() else app_dir
    pyside = internal / "PySide6"
    if not pyside.is_dir():
        return removed

    plugins = pyside / "Qt" / "plugins"
    for name in UNUSED_PLUGIN_DIRS:
        target = plugins / name
        if target.exists():
            shutil.rmtree(target)
            removed.append(f"plugin dir {name}")

    # Qt's own UI strings are English-only in this app; translations are not loaded.
    translations = pyside / "Qt" / "translations"
    if translations.is_dir():
        shutil.rmtree(translations)
        removed.append("Qt translations")

    platforms = plugins / "platforms"
    if platforms.is_dir():
        for plugin in platforms.iterdir():
            if plugin.is_file() and plugin.name not in KEEP_PLATFORM_PLUGINS:
                plugin.unlink()
                removed.append(f"platform plugin {plugin.name}")

    for module in pyside.glob("Qt*.*"):
        if (
            module.suffix in (".so", ".pyd")
            and module.name.split(".")[0] not in KEEP_PYSIDE_MODULES
        ):
            module.unlink()
            removed.append(f"module {module.name}")

    libdirs = [pyside / "Qt" / "lib", internal]
    for libdir in libdirs:
        if not libdir.is_dir():
            continue
        for qt_module in UNUSED_QT_LIBS:
            for candidate in libdir.glob(f"*Qt6{qt_module}*"):
                if candidate.is_file():
                    candidate.unlink()
                    removed.append(f"library {candidate.name}")

    # Top-level symlinks pointed at the libraries removed above. Drop dangling ones.
    for link in internal.iterdir():
        if link.is_symlink() and not link.exists():
            link.unlink()
            removed.append(f"dangling link {link.name}")
    return removed


def _is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def needed_libs(path: Path, readelf: str) -> Set[str]:
    try:
        out = subprocess.run(
            [readelf, "-d", str(path)], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return set()
    return set(re.findall(r"\(NEEDED\).*?\[(.+?)\]", out))


def tree_shake_linux(app_dir: Path) -> List[str]:
    """Delete bundled shared libraries that nothing left in the bundle needs.

    Roots are every ELF file that is not a candidate library (executables,
    Python extension modules, Qt plugins). A candidate survives while a root or
    another surviving candidate lists it in NEEDED. Repeats until nothing changes.
    """
    readelf = shutil.which("readelf")
    if not readelf:
        print("readelf not found; skipping native library pruning")
        return []

    internal = app_dir / "_internal" if (app_dir / "_internal").is_dir() else app_dir
    lib_dirs = [
        d for d in {internal, internal / "PySide6" / "Qt" / "lib"} if d.is_dir()
    ]
    candidates = {
        p
        for d in lib_dirs
        for p in d.iterdir()
        if p.is_file()
        and p.name.startswith("lib")
        and ".so" in p.name
        and not p.name.startswith(ALWAYS_KEEP_PREFIXES)
    }
    candidate_names = {c.name for c in candidates}
    roots = [
        p
        for p in app_dir.rglob("*")
        if p.is_file() and p.name not in candidate_names and _is_elf(p)
    ]

    needed_cache = {}
    for binary in roots:
        needed_cache[binary] = needed_libs(binary, readelf)

    removed: List[str] = []
    surviving = set(candidates)
    while True:
        referenced: Set[str] = set()
        for binary in roots:
            referenced |= needed_cache[binary]
        for lib in surviving:
            if lib not in needed_cache:
                needed_cache[lib] = needed_libs(lib, readelf)
            referenced |= needed_cache[lib]
        unused = {lib for lib in surviving if lib.name not in referenced}
        if not unused:
            break
        for lib in unused:
            lib.unlink()
            removed.append(f"unreferenced {lib.name}")
        surviving -= unused
    return removed


def ensure_xcb_libs(app_dir: Path) -> List[str]:
    """Copy xcb/xkb libraries the Qt xcb plugin needs but PyInstaller did not collect.

    PyInstaller's detection is not reliable across build machines (the Qt plugin
    loads libxcb-cursor and friends indirectly). The NEEDED entries of the Qt xcb
    plugin are read, and any missing xcb or xkbcommon library is copied from the
    system. Returns the names copied.
    """
    readelf = shutil.which("readelf")
    ldconfig = shutil.which("ldconfig") or "/sbin/ldconfig"
    internal = app_dir / "_internal" if (app_dir / "_internal").is_dir() else app_dir
    plugin_dirs = list(app_dir.rglob("libqxcb.so")) + list(
        app_dir.rglob("libQt6XcbQpa.so.6")
    )
    if not readelf or not plugin_dirs:
        return []
    wanted: Set[str] = set()
    for plugin in plugin_dirs:
        wanted |= needed_libs(plugin, readelf)
    wanted = {n for n in wanted if n.startswith(("libxcb", "libxkbcommon"))}

    try:
        cache = subprocess.run(
            [ldconfig, "-p"], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return []
    system = {}
    for line in cache.splitlines():
        if "=>" in line:
            name, _, path = line.strip().partition(" (")
            system.setdefault(name.strip(), line.rsplit("=>", 1)[1].strip())

    for plugin in plugin_dirs:
        ldd = subprocess.run(["ldd", str(plugin)], capture_output=True, text=True)
        missing = [ln.strip() for ln in ldd.stdout.splitlines() if "not found" in ln]
        print(f"ldd {plugin.name}: {missing or 'all dependencies found'}")

    copied: List[str] = []
    for name in sorted(wanted):
        if (internal / name).exists() or any(app_dir.rglob(name)):
            continue
        source = system.get(name)
        if source and Path(source).exists():
            shutil.copy2(source, internal / name)
            copied.append(name)
    return copied


def add_docs(app_dir: Path) -> None:
    for name in ("README.md", "LICENSE", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md"):
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, app_dir / name)
    (app_dir / "data").mkdir(exist_ok=True)


def expected_platform_plugin() -> str:
    """The Qt window-system plugin this OS needs at run time."""
    if IS_WINDOWS:
        return "qwindows.dll"
    if IS_MACOS:
        return "libqcocoa.dylib"
    return "libqxcb.so"


def smoke_test(app_dir: Path) -> None:
    """Start the bundled app briefly and check it stays up and logs its start.

    The real window-system plugin is used on Windows and macOS (their runners
    have a desktop) and on Linux under xvfb-run when it is installed. Only
    otherwise is the offscreen platform used. The plugin file itself must be
    present, so pruning can never silently remove it.
    """
    plugin = expected_platform_plugin()
    if not any(app_dir.rglob(plugin)):
        raise SystemExit(f"Platform plugin {plugin} is missing from the bundle.")

    exe = app_dir / (f"{APP_NAME}.exe" if IS_WINDOWS else APP_NAME)
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, FILE_TELEPORTER_HOME=home, QT_DEBUG_PLUGINS="1")
        real_display = IS_WINDOWS or IS_MACOS or bool(shutil.which("xvfb-run"))
        if not real_display:
            env["QT_QPA_PLATFORM"] = "offscreen"
        command = [str(exe)]
        if IS_LINUX and shutil.which("xvfb-run"):
            command = ["xvfb-run", "-a", str(exe)]
            env.pop("QT_QPA_PLATFORM", None)
        proc = subprocess.Popen(
            command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        try:
            proc.wait(timeout=8)
            output = proc.stdout.read().decode(errors="replace") if proc.stdout else ""
            raise SystemExit(f"Bundle exited early (code {proc.returncode}):\n{output}")
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        log = Path(home) / "logs" / "file_teleporter.log"
        if not log.exists() or "Starting File Teleporter" not in log.read_text(
            errors="replace"
        ):
            raise SystemExit("Bundle started but did not write its log file.")
    if IS_LINUX and shutil.which("xvfb-run"):
        platform_used = "xcb under xvfb"
    elif real_display:
        platform_used = plugin
    else:
        platform_used = "offscreen"
    print(f"Smoke test passed: the bundle starts and logs ({platform_used}).")


def archive(app_dir: Path) -> Path:
    system = platform.system().lower()
    arch = platform.machine().lower() or "unknown"
    base = ROOT / "dist" / f"{APP_NAME}-{system}-{arch}"
    if IS_WINDOWS:
        result = shutil.make_archive(
            str(base), "zip", root_dir=app_dir.parent, base_dir=app_dir.name
        )
    else:
        # tar keeps the executable bit, which zip archives do not on Linux and macOS.
        result = shutil.make_archive(
            str(base), "gztar", root_dir=app_dir.parent, base_dir=app_dir.name
        )
    return Path(result)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-test", action="store_true", help="skip the startup test")
    args = parser.parse_args(list(argv) if argv is not None else None)

    app_dir = run_pyinstaller()
    before = folder_size(app_dir)

    removed = prune_qt(app_dir)
    if IS_LINUX:
        restored = ensure_xcb_libs(app_dir)
        if restored:
            print(f"Copied missing xcb libraries: {', '.join(restored)}")
        removed += tree_shake_linux(app_dir)
    after = folder_size(app_dir)

    add_docs(app_dir)
    print(f"Pruned {len(removed)} items: {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB")
    print(f"Application folder: {app_dir}")

    if not args.no_test:
        smoke_test(app_dir)

    print(f"Archive: {archive(app_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
