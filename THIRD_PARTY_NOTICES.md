# Third-party notices

File Teleporter itself is released under the MIT License (see [LICENSE](LICENSE)).
The standalone builds also contain the third-party components below.

| Component | Used for | License |
| --- | --- | --- |
| PySide6 (PySide6-Essentials) | GUI bindings | LGPL-3.0-only, or GPL-2.0-only or GPL-3.0-only at your option. This project uses the LGPL-3.0 option. |
| Qt 6 (bundled with PySide6) | GUI toolkit | LGPL-3.0 |
| PyInstaller (build tool, bootloader) | Packaging the standalone build | GPL-2.0-or-later with a bootloader exception |

## What this means for the standalone bundle

- The bundle stores Qt and PySide6 as separate, replaceable shared libraries (onedir layout). You can replace them with your own build of the same version.
- The LGPL-3.0 text is at https://www.gnu.org/licenses/lgpl-3.0.txt, and the GPL-2.0 and GPL-3.0 texts are at https://www.gnu.org/licenses/.
- Source code for PySide6 and Qt is available from https://pypi.org/project/PySide6/ and https://download.qt.io/.
- The bundled Qt libraries are unmodified. This project removes unused Qt modules and plugins at build time (see `packaging/build.py`), but does not change their code.
