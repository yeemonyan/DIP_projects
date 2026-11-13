"""去掉工作区脚本/前端文件里的 UTF-8 BOM(PowerShell 的 Set-Content 会写 BOM)。

用法: python scripts/strip_bom.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP = {"data", "out", ".tools", ".tmp", ".git"}
PATS = ("*.py", "*.js", "*.css", "*.html", "*.md", "*.txt")


def main() -> int:
    n = 0
    for pat in PATS:
        for p in ROOT.rglob(pat):
            if any(part.startswith(".") for part in p.parts) or p.parts[0].split("\\")[-1] in SKIP:
                continue
            try:
                b = p.read_bytes()
            except OSError:
                continue
            if b.startswith(b"\xef\xbb\xbf"):
                p.write_bytes(b[3:])
                print("stripped", p.relative_to(ROOT))
                n += 1
    print(f"[ok] 去 BOM {n} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
