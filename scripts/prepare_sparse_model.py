"""用 data/handoff/images 里的原始文件名（img_000.png）重建稀疏模型。

之前用 mono_scan.py 生成模型时，它把图片重编码成 frame_xxxxx.jpg，
导致模型里记录的图像名和交付包里的文件名对不上，COLMAP 去畸变时找不到图。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pycolmap

from dip import mono


def main() -> int:
    img_dir = ROOT / "data" / "handoff" / "images"
    work = ROOT / "out" / "handoff_sfm"
    if not img_dir.is_dir():
        print(f"找不到 {img_dir}")
        return 1

    res = mono.run_sfm(img_dir, work, camera_model="SIMPLE_RADIAL", matcher="exhaustive")
    print("[sfm]", res.stats)

    src = work / "sparse" / "0"
    dst = ROOT / "data" / "handoff" / "sparse" / "0"
    dst.mkdir(parents=True, exist_ok=True)
    for f in dst.glob("*"):
        f.unlink()
    for f in src.glob("*"):
        shutil.copy2(f, dst / f.name)

    rec = pycolmap.Reconstruction(str(dst))
    names = sorted(im.name for im in rec.images.values())
    print(f"[model] 图像 {len(rec.images)} 张，3D 点 {len(rec.points3D)}")
    print("[model] 前 3 个名字:", names[:3])

    # 校验：模型里的名字必须都能在 images 目录里找到
    missing = [n for n in names if not (img_dir / n).is_file()]
    if missing:
        print(f"[错误] {len(missing)} 个图像名对不上，例如 {missing[:3]}")
        return 1
    print("[校验] 模型图像名与 images 目录完全匹配 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
