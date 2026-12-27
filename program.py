#!/usr/bin/env python3
"""XBOX Save > PengVIn/larc Save converter."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import sys
import tarfile
from datetime import datetime
from pathlib import Path
from typing import Callable

DEFAULT_SLOT_MAP: dict[str, str] = {
    "0000-Player": "Player",
    "0001-SARC0000": "SARC0000",
    "0002-SARC0001": "SARC0001",
    "0003-SARC0002": "SARC0002",
    "0004-SARC0015": "SARC0015",
    "0005-SettingsProfileSettings": "SettingsProfileSettings",
}

EXAMPLE_SOURCE = "/run/media/<user>/COS_202611/2026-12-26_18-44-11_379417"
EXAMPLE_TARGET = "~/.local/share/PengVIn/saves/7952987A"
EXAMPLE_BACKUP = "~/save_remap_backups"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_header(path: Path, magic: bytes) -> dict | None:
    magic_len = len(magic)
    min_size = max(36, magic_len)
    try:
        with path.open("rb") as f:
            hdr = f.read(max(0x28, min_size))
        if len(hdr) < min_size or hdr[:magic_len] != magic:
            return None
        info: dict[str, object] = {
            "magic": magic.decode("ascii", errors="replace"),
            "matched": True,
        }
        if len(hdr) >= 36:
            if magic_len == 4:
                _, ver, typ, flag, off_data, off_hdr, len_a, len_b, tag = struct.unpack(
                    "<4sIIIIIIII", hdr[:36]
                )
            else:
                _, ver, typ, flag, off_data, off_hdr, len_a, len_b, tag = (
                    magic,
                    *struct.unpack("<IIIIIIII", hdr[4:36]),
                )
            info.update({
                "version": ver,
                "type": typ,
                "flag": flag,
                "data_offset": off_data,
                "header_offset": off_hdr,
                "len_a": len_a,
                "len_b": len_b,
                "tag_hex": f"{tag:08x}",
            })
        return info
    except (OSError, struct.error):
        return None


def scan_tree(root: Path, data_names: set[str], magic: bytes) -> list[dict]:
    entries: list[dict] = []
    if not root.exists():
        return entries
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        st = p.stat()
        rec: dict[str, object] = {
            "rel": p.relative_to(root).as_posix(),
            "path": str(p),
            "size": st.st_size,
            "mtime": int(st.st_mtime),
            "sha256": sha256_file(p),
        }
        if p.name in data_names and st.st_size >= len(magic):
            header = inspect_header(p, magic)
            if header:
                rec["header"] = header
        entries.append(rec)
    return entries


def find_target_slots(
    saves_root: Path, allowed_prefixes: set[str], separator: str = "~"
) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for p in sorted(saves_root.rglob("*")):
        if not p.is_dir():
            continue
        prefix = p.name.split(separator, 1)[0] if separator in p.name else p.name
        if prefix in allowed_prefixes and prefix not in found:
            found[prefix] = p
    return found


def auto_discover_slot_map(
    source_editable: Path, target_saves_root: Path, separator: str = "~"
) -> dict[str, str]:
    target_prefixes = {
        p.name.split(separator, 1)[0]
        for p in target_saves_root.rglob("*")
        if p.is_dir() and separator in p.name
    }
    discovered: dict[str, str] = {}
    if not source_editable.is_dir():
        return discovered
    for child in sorted(source_editable.iterdir()):
        if not child.is_dir():
            continue
        candidate = child.name.split("-", 1)[1] if "-" in child.name else child.name
        if candidate in target_prefixes:
            discovered[child.name] = candidate
        elif child.name in target_prefixes:
            discovered[child.name] = child.name
    return discovered


def versions(slot_dir: Path, prefix: str = "v") -> list[tuple[int, Path]]:
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    vs: list[tuple[int, Path]] = []
    for child in slot_dir.iterdir():
        if child.is_dir():
            m = pattern.fullmatch(child.name)
            if m:
                vs.append((int(m.group(1)), child))
    return sorted(vs, key=lambda x: x[0])


def build_manifest_bytes(slot_name: str, fallback: Path | None, label: str = "Save Game") -> bytes:
    if fallback and fallback.is_file():
        return fallback.read_bytes()
    name_b = slot_name.encode("utf-8")
    label_b = label.encode("utf-8")
    return (
        struct.pack("<I", len(name_b))
        + name_b
        + struct.pack("<I", len(name_b))
        + name_b
        + struct.pack("<I", len(label_b))
        + label_b
    )


def backup_directory(src_dir: Path, backup_dir: Path, prefix: str = "xbox") -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    resolved = src_dir.resolve()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = backup_dir / f"{prefix}_{resolved.name}_{ts}.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(resolved, arcname=resolved.name)
    return archive


def load_slot_map(
    map_file: Path | None,
    auto_map: bool,
    source_editable: Path,
    target_saves: Path,
    sep: str,
) -> dict[str, str]:
    if map_file and str(map_file).strip():
        data = json.loads(map_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            raise ValueError("Slot map JSON must be a flat {source_slot: target_slot} object.")
        return data
    if auto_map:
        discovered = auto_discover_slot_map(source_editable, target_saves, sep)
        if discovered:
            return discovered
    return dict(DEFAULT_SLOT_MAP)


def run_remap(
    *,
    source: Path,
    target: Path,
    backup_dir: Path,
    slot_map_file: Path | None = None,
    auto_map: bool = False,
    selected_slots: set[str] | None = None,
    source_subdir: str = "editable",
    target_subdir: str = "saves",
    data_file: str = "0000-Save Game Data",
    header_file: str = "0001-Save Game Header",
    target_data_file: str = "0",
    target_header_file: str = "1",
    manifest_file: str = "manifest",
    slot_sep: str = "~",
    version_prefix: str = "v",
    magic: str = "ASAV",
    expected_header_size: int = 296,
    min_payload_offset: int = 0x180,
    backup_source: bool = True,
    apply: bool = False,
    log: Callable[[str], None] = print,
) -> int:
    source_slots_dir = source / source_subdir
    target_saves_root = target / target_subdir
    if not source_slots_dir.is_dir() or not target_saves_root.is_dir():
        log("ERROR: Invalid source or target folder structure.")
        return 2

    try:
        slot_map = load_slot_map(
            slot_map_file, auto_map, source_slots_dir, target_saves_root, slot_sep
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        log(f"ERROR: Could not load slot map: {exc}")
        return 2

    magic_bytes = magic.encode("ascii", errors="replace")
    data_names = {data_file, target_data_file}

    source_files = scan_tree(source, data_names, magic_bytes)
    target_files = scan_tree(target, data_names, magic_bytes)
    target_slots = find_target_slots(target_saves_root, set(slot_map.values()), slot_sep)
    wanted = selected_slots if selected_slots else set(slot_map.keys())

    container_mismatches = []
    for idx, (src_slot, _) in enumerate(slot_map.items()):
        c_data = source / "containers" / f"{idx:04d}" / "atoms" / "0000.bin"
        e_data = source_slots_dir / src_slot / data_file
        if c_data.is_file() and e_data.is_file() and sha256_file(c_data) != sha256_file(e_data):
            container_mismatches.append(src_slot)

    conversions = []
    for src_slot, dst_prefix in slot_map.items():
        if src_slot not in wanted:
            continue
        src_dir = source_slots_dir / src_slot
        src_data = src_dir / data_file
        src_hdr = src_dir / header_file
        dst_slot = target_slots.get(dst_prefix)

        reasons = []
        if not src_data.is_file():
            reasons.append("missing_data_file")
        if not src_hdr.is_file():
            reasons.append("missing_header_file")
        if not dst_slot:
            reasons.append("missing_target_slot")

        vs = versions(dst_slot, version_prefix) if dst_slot else []
        prev_v = vs[-1][1] if vs else None
        next_num = (vs[-1][0] + 1) if vs else 1
        next_v = (dst_slot / f"{version_prefix}{next_num}") if dst_slot else None

        header_info = inspect_header(src_data, magic_bytes) if src_data.is_file() else None
        hdr_size = src_hdr.stat().st_size if src_hdr.is_file() else None
        data_size = src_data.stat().st_size if src_data.is_file() else None

        if not reasons:
            if expected_header_size > 0 and hdr_size != expected_header_size:
                reasons.append("unexpected_header_size")
            if data_size is None or data_size <= min_payload_offset:
                reasons.append("unexpected_payload_size")

        conversions.append({
            "source_slot": src_slot,
            "target_slot": dst_prefix,
            "status": "SKIP" if reasons else "READY",
            "reasons": reasons,
            "src_data": src_data,
            "src_hdr": src_hdr,
            "dst_slot": dst_slot,
            "prev_v": prev_v,
            "next_v": next_v,
            "header": header_info,
            "data_sha": sha256_file(src_data)[:16] if src_data.is_file() else None,
            "hdr_sha": sha256_file(src_hdr)[:16] if src_hdr.is_file() else None,
        })

    log(
        f"Scanned: XBOX={len(source_files)} files, Target={len(target_files)} files, "
        f"Matched slots={len(target_slots)}/{len(slot_map)}"
    )
    if container_mismatches:
        log(f"Warning: containers/ differs from {source_subdir}/ in: {', '.join(container_mismatches)}")

    log(f"Mode: {'CONVERT' if apply else 'PREVIEW'}")
    for c in conversions:
        tag = c["header"]["tag_hex"] if c["header"] and "tag_hex" in c["header"] else "none"
        prev_name = c["prev_v"].name if c["prev_v"] else "none"
        next_name = c["next_v"].name if c["next_v"] else "none"
        log(
            f"  [{c['status']}] {c['source_slot']} -> {c['target_slot']} ({next_name}, prev={prev_name}, "
            f"tag={tag}, sha={c['data_sha']}:{c['hdr_sha']})"
            + (f" reasons={c['reasons']}" if c["reasons"] else "")
        )

    ready = [c for c in conversions if c["status"] == "READY"]
    if not ready:
        log("No convertible save slots found.")
        return 1

    backup_dir.mkdir(parents=True, exist_ok=True)
    report_path = backup_dir / "last_scan_map.json"

    if not apply:
        report_path.write_text(
            json.dumps(
                {
                    "scanned_at": datetime.now().isoformat(),
                    "mode": "PREVIEW",
                    "source": str(source),
                    "target": str(target),
                    "conversions": [
                        {
                            "source_slot": c["source_slot"],
                            "target_slot": c["target_slot"],
                            "status": c["status"],
                            "reasons": c["reasons"],
                            "target_version": str(c["next_v"]) if c["next_v"] else None,
                            "header": c["header"],
                        }
                        for c in conversions
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        log(f"Preview complete. Report saved to {report_path}")
        return 0

    source_backup = None
    if backup_source:
        source_backup = backup_directory(source, backup_dir, prefix="xbox")
        log(f"XBOX backup created: {source_backup}")

    results = []
    for c in ready:
        nv: Path = c["next_v"]
        prev_manifest = (c["prev_v"] / manifest_file) if c["prev_v"] else None
        try:
            nv.mkdir(parents=True, exist_ok=False)
            shutil.copy2(c["src_data"], nv / target_data_file)
            shutil.copy2(c["src_hdr"], nv / target_header_file)
            (nv / manifest_file).write_bytes(build_manifest_bytes(c["target_slot"], prev_manifest))
            results.append({"slot": c["target_slot"], "target": str(nv), "ok": True})
            log(f"  [OK] {c['source_slot']} -> {nv}")
        except Exception as exc:
            results.append({"slot": c["target_slot"], "target": str(nv), "ok": False, "error": str(exc)})
            log(f"  [FAIL] {c['source_slot']} -> {nv}: {exc}")

    report_path.write_text(
        json.dumps(
            {
                "scanned_at": datetime.now().isoformat(),
                "mode": "CONVERT",
                "source": str(source),
                "target": str(target),
                "xbox_backup": str(source_backup) if source_backup else None,
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0 if all(r["ok"] for r in results) else 1


def launch_gui() -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, scrolledtext, ttk
    except ImportError:
        print(
            "Tkinter is missing. Install your OS package (e.g. python3-tk / python3-tkinter / tk).",
            file=sys.stderr,
        )
        return 2

    root = tk.Tk()
    root.title("XBOX Save > PengVIn/larc Save converter")
    root.minsize(760, 560)
    root.geometry("860x720")

    source_var = tk.StringVar()
    target_var = tk.StringVar()
    backup_var = tk.StringVar(value=str(Path.home() / "save_remap_backups"))
    slot_map_var = tk.StringVar()
    auto_map_var = tk.BooleanVar(value=True)
    backup_source_var = tk.BooleanVar(value=True)
    slot_vars = {slot: tk.BooleanVar(value=True) for slot in DEFAULT_SLOT_MAP}

    pad = {"padx": 8, "pady": (4, 0)}

    ttk.Label(
        root,
        text="Step 1: Pick your XBOX snapshot and target profile folders.  Step 2: Preview.  Step 3: Convert.",
    ).pack(anchor="w", padx=12, pady=(10, 2))

    paths_frame = ttk.LabelFrame(root, text="Folders & Mapping (with examples)")
    paths_frame.pack(fill="x", padx=10, pady=6)
    paths_frame.columnconfigure(1, weight=1)

    def add_path_row(
        row: int,
        label: str,
        var: tk.StringVar,
        example: str,
        is_file: bool = False,
    ) -> None:
        ttk.Label(paths_frame, text=label, width=22).grid(row=row * 2, column=0, sticky="w", **pad)
        entry = ttk.Entry(paths_frame, textvariable=var)
        entry.grid(row=row * 2, column=1, sticky="ew", **pad)

        def browse() -> None:
            chosen = (
                filedialog.askopenfilename(title=label, filetypes=[("JSON", "*.json"), ("All", "*.*")])
                if is_file
                else filedialog.askdirectory(title=label)
            )
            if chosen:
                var.set(chosen)

        ttk.Button(paths_frame, text="Browse", command=browse).grid(row=row * 2, column=2, **pad)
        ttk.Label(
            paths_frame,
            text=f"Example: {example}",
            foreground="#666666",
            font=("TkDefaultFont", 8),
        ).grid(row=row * 2 + 1, column=1, columnspan=2, sticky="w", padx=8, pady=(0, 4))

    add_path_row(
        0,
        "XBOX save folder:",
        source_var,
        f"{EXAMPLE_SOURCE}  (must contain editable/ and containers/)",
    )
    add_path_row(
        1,
        "Target save folder:",
        target_var,
        f"{EXAMPLE_TARGET}  (must contain saves/)",
    )
    add_path_row(
        2,
        "Backup folder:",
        backup_var,
        f"{EXAMPLE_BACKUP}  (stores .tar.gz & last_scan_map.json)",
    )
    add_path_row(
        3,
        "Custom map (optional):",
        slot_map_var,
        '{"0004-SARC0015": "SARC0015"}  (JSON file)',
        is_file=True,
    )

    opts_frame = ttk.LabelFrame(root, text="Save Slots")
    opts_frame.pack(fill="x", padx=10, pady=4)

    ttk.Checkbutton(opts_frame, text="Auto-detect slot names", variable=auto_map_var).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=8, pady=4
    )
    ttk.Checkbutton(opts_frame, text="Backup XBOX saves first", variable=backup_source_var).grid(
        row=0, column=2, columnspan=2, sticky="w", padx=8, pady=4
    )

    for idx, (slot_name, var) in enumerate(slot_vars.items()):
        ttk.Checkbutton(opts_frame, text=slot_name, variable=var).grid(
            row=1 + idx // 3, column=idx % 3, sticky="w", padx=8, pady=2
        )

    log_box = scrolledtext.ScrolledText(root, height=14, state="disabled", font=("TkFixedFont", 9))
    log_box.pack(fill="both", expand=True, padx=10, pady=6)

    def append_log(msg: str) -> None:
        log_box.configure(state="normal")
        log_box.insert("end", msg + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")
        root.update_idletasks()

    def fill_example_paths() -> None:
        source_var.set(EXAMPLE_SOURCE.replace("<user>", Path.home().name))
        target_var.set(str(Path(EXAMPLE_TARGET).expanduser()))
        backup_var.set(str(Path(EXAMPLE_BACKUP).expanduser()))
        append_log("Filled example paths (replace XBOX folder with your real COS_* snapshot).")

    def execute(apply: bool) -> None:
        src = Path(source_var.get().strip()).expanduser()
        dst = Path(target_var.get().strip()).expanduser()
        bak = Path(backup_var.get().strip() or EXAMPLE_BACKUP).expanduser()
        map_raw = slot_map_var.get().strip()

        if not src.is_dir() or not dst.is_dir():
            messagebox.showerror(
                "Missing folders",
                f"Select valid folders.\n\nExample XBOX:\n{EXAMPLE_SOURCE}\n\nExample Target:\n{EXAMPLE_TARGET}",
            )
            return

        selected = {k for k, v in slot_vars.items() if v.get()}
        append_log("-" * 72)
        code = run_remap(
            source=src,
            target=dst,
            backup_dir=bak,
            slot_map_file=Path(map_raw).expanduser() if map_raw else None,
            auto_map=auto_map_var.get(),
            selected_slots=selected or None,
            backup_source=backup_source_var.get(),
            apply=apply,
            log=append_log,
        )
        if apply and code == 0:
            messagebox.showinfo("Done", "Saves converted.")

    btn_frame = ttk.Frame(root)
    btn_frame.pack(fill="x", padx=10, pady=(0, 10))
    ttk.Button(btn_frame, text="Preview Scan", command=lambda: execute(False)).pack(side="left", padx=4)
    ttk.Button(btn_frame, text="Convert Saves", command=lambda: execute(True)).pack(side="left", padx=4)
    ttk.Button(btn_frame, text="Fill Example", command=fill_example_paths).pack(side="left", padx=12)
    ttk.Button(
        btn_frame,
        text="Clear Log",
        command=lambda: (
            log_box.configure(state="normal"),
            log_box.delete("1.0", "end"),
            log_box.configure(state="disabled"),
        ),
    ).pack(side="right", padx=4)

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch_gui())
