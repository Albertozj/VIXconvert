# VIXconvert

 

**XBOX Save > PengVIn Save converter** — A universal, Tkinter-based Python utility for scanning, verifying, and remapping versioned save game slots from Xbox/COS snapshots into PengVIn profiles without overwriting existing versions.

 **LARC MAY STILL FUNCTION**

> **Unofficial Community Tool:** VIXconvert is not affiliated with, endorsed by, or associated with any game publisher, studio, or platform holder. Use at your own risk and always keep backups.

 

---

 

## Features

 

* **GUI-first workflow (`tkinter`)** with folder pickers, example hints, a **Fill Example** button, slot checkboxes, and live logging.

* **Non-destructive versioning:** Writes converted slots into the next `v<N+1>` directory instead of overwriting existing saves.

* **Integrity & container checks:** Computes SHA-256 checksums, cross-checks `containers/` against `editable/`, validates header/payload sizes, and inspects container magic headers (default: `ASAV`).

* **Flexible slot mapping:** Supports built-in defaults, automatic prefix discovery (`--auto-map` / GUI toggle), or custom JSON maps.

* **Automatic source backup:** Archives the source snapshot as a `.tar.gz` before writing converted files and exports a `last_scan_map.json` report.

 

---

## Quick Start

```bash
git clone [https://github.com/Albertozj/VIXconvert.git](https://github.com/Albertozj/VIXconvert.git)
cd VIXconvert
python3 remap_saves.py
```
## Prerequisites

 

### 1. Python & System `tkinter`

Python 3.10+ is recommended. **`tkinter` cannot be installed via `pip`** because it depends on native Tcl/Tk libraries; install it through your OS package manager:

 

| OS / Distro | Command |

| :--- | :--- |

| **Debian / Ubuntu** | `sudo apt update && sudo apt install -y python3-tk` |

| **Arch / EndeavourOS** | `sudo pacman -S tk` |

| **Fedora** | `sudo dnf install python3-tkinter` |

| **Windows** | Enable *tcl/tk and IDLE* in the official Python installer |

 

> If you use a virtual environment (`venv`), either run with `/usr/bin/python3` or recreate the environment with `--system-site-packages`.

 

### 2. Save Data Requirements

* **Close the game and pause cloud sync** on both the source snapshot and target profile before scanning or converting.

* **Initialize the target profile first** so slot directories (e.g., `Player~...`, `SARC0000~...`) already exist and the next version number can be resolved.

* **Valid source snapshot layout:** Must contain the source slots folder (default: `editable/`) with payload and header files (default: `0000-Save Game Data` and `0001-Save Game Header`, expected header size `296` bytes).

* **Disk space:** Enough free space in the backup folder for the `.tar.gz` archive and JSON scan report.

 

---

 

## LICENSE

MIT License

Copyright (c) 2026 Albert Sobral

Permission is hereby granted, free of charge, to any person obtaining a copy

of this software and associated documentation files (the "Software"), to deal

in the Software without restriction, including without limitation the rights

to use, copy, modify, merge, publish, distribute, sublicense, and/or sell

copies of the Software, and to permit persons to whom the Software is

furnished to do so, subject to the following conditions:


The above copyright notice and this permission notice shall be included in all

copies or substantial portions of the Software.


THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR

IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,

FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE

AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER

LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,

OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE

SOFTWARE.
