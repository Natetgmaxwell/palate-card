#!/usr/bin/env python3
"""Subset Maple Mono to only the glyphs this app actually renders.

Source faces live in app/node_modules/@fontsource/maple-mono/files (woff2).
Output: app/src/fonts/maple-{400,500,600,700}.woff2 + maple-400-italic.woff2,
referenced by app/src/fonts.css.

Run after editing dishes/rules data or UI copy:
    python3 scripts/subset-fonts.py
Then rebuild: cd app && bun run build
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
SRC_FILES = [
    APP / "src" / "App.jsx",
    APP / "src" / "styles.css",
    APP / "public" / "dishes.json",
    APP / "public" / "rules.json",
]
FONTSRC = APP / "node_modules" / "@fontsource" / "maple-mono" / "files"
OUTDIR = APP / "src" / "fonts"
FACES = [
    ("400", "maple-mono-latin-400-normal.woff2", "maple-400.woff2"),
    ("500", "maple-mono-latin-500-normal.woff2", "maple-500.woff2"),
    ("600", "maple-mono-latin-600-normal.woff2", "maple-600.woff2"),
    ("700", "maple-mono-latin-700-normal.woff2", "maple-700.woff2"),
    ("400-italic", "maple-mono-latin-400-italic.woff2", "maple-400-italic.woff2"),
]

# Always present: printable ASCII, the accented Latin letters the data uses
# (French / Spanish diacritics), and the typographic symbols rendered by the UI.
BASE_CHARS = (
    "".join(chr(c) for c in range(0x20, 0x7F))
    + "éèêëáàâäíìîïóòôöúùûüñçÉÈÊËÁÀÂÄÍÌÎÏÓÒÔÖÚÙÛÜÑÇ"
    + "★☆½—–‘’“”·…✓→←°×±"
)


def collect_chars() -> set:
    chars = set(BASE_CHARS)
    for path in SRC_FILES:
        if not path.exists():
            print(f"warn: missing {path}", file=sys.stderr)
            continue
        chars.update(path.read_text(encoding="utf-8"))
    # drop control characters (newlines, tabs, etc.)
    return {c for c in chars if ord(c) >= 0x20 and c != "\x7f"}


def main() -> int:
    if not FONTSRC.is_dir():
        print(f"error: {FONTSRC} not found; run `cd app && bun install` first", file=sys.stderr)
        return 1
    chars = collect_chars()
    text = "".join(sorted(chars))
    OUTDIR.mkdir(parents=True, exist_ok=True)
    chars_file = OUTDIR / ".chars.txt"
    chars_file.write_text(text, encoding="utf-8")
    print(f"{len(chars)} unique characters")

    total = 0
    for _key, src_name, out_name in FACES:
        src = FONTSRC / src_name
        if not src.exists():
            print(f"error: missing source face {src}", file=sys.stderr)
            return 1
        out = OUTDIR / out_name
        cmd = [
            sys.executable, "-m", "fontTools.subset", str(src),
            "--flavor=woff2",
            "--layout-features=kern,liga",
            f"--text-file={chars_file}",
            f"--output-file={out}",
            "--no-hinting",
            "--desubroutinize",
            "--name-IDs=1,2,3,4,6",
        ]
        subprocess.run(cmd, check=True)
        size = out.stat().st_size
        total += size
        print(f"  {out_name}: {size:,} B (from {src.stat().st_size:,} B)")
    chars_file.unlink()
    print(f"total: {total:,} B across {len(FACES)} faces")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
