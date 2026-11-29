"""把手机视频抽的帧打包成 COLMAP 输入（可选合并多段），并在本机跑稀疏验证。"""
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
    name = sys.argv[1] if len(sys.argv) > 1 else "model2"
    parts = sys.argv[2].split(",") if len(sys.argv) > 2 else ["model2a", "model2b"]

    out = ROOT / "data" / f"handoff_{name}"
    img_dir = out / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    for p in img_dir.glob("*.jpg"):
        p.unlink()

    total = 0
    for part in parts:
        src = ROOT / "out" / f"phone_{part}" / "frames"
        frames = sorted(src.glob("*.jpg"))
        if not frames:
            print(f"[跳过] {part} 没有帧")
            continue
        tag = part.replace("model", "m")
        for f in frames:
            shutil.copy2(f, img_dir / f"{tag}_{f.name}")
        total += len(frames)
        print(f"[合并] {part}: {len(frames)} 张")

    print(f"[总共] {total} 张 -> {img_dir}")

    work = ROOT / "out" / f"phone_sfm_{name}"
    res = mono.run_sfm(img_dir, work, camera_model="SIMPLE_RADIAL", matcher="exhaustive")
    print("[sfm]", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in res.stats.items() if k != "work_dir"})

    rec = pycolmap.Reconstruction(str(work / "sparse" / "0"))
    print(f"[模型] 图像 {len(rec.images)} / {total}，3D 点 {len(rec.points3D)}")

    dst = out / "sparse" / "0"
    dst.mkdir(parents=True, exist_ok=True)
    for f in dst.glob("*"):
        f.unlink()
    for f in (work / "sparse" / "0").glob("*"):
        shutil.copy2(f, dst / f.name)

    names = sorted(im.name for im in rec.images.values())
    missing = [n for n in names if not (img_dir / n).is_file()]
    print("[校验]", "名字全部匹配 ✓" if not missing else f"{len(missing)} 个不匹配")
    print("[输出]", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
