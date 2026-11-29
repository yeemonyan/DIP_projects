"""准备给 N 卡机器的图片包：等间隔抽帧 + 说明文件。

用法: python scripts/prepare_handoff.py --seq fr1_room --step 3 --count 50
产出: data/handoff/images/*.png  +  data/handoff/README.txt
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="fr1_room")
    ap.add_argument("--step", type=int, default=3, help="每隔几帧取一张")
    ap.add_argument("--count", type=int, default=50)
    ap.add_argument("--out", default="data/handoff")
    args = ap.parse_args(argv)

    src = ROOT / "data" / "tum" / args.seq / "rgb"
    dst = ROOT / args.out / "images"
    if not src.is_dir():
        print(f"找不到 {src}")
        return 1
    dst.mkdir(parents=True, exist_ok=True)
    for p in dst.glob("*.png"):
        p.unlink()

    files = sorted(src.glob("*.png"))
    picked = files[:: args.step][: args.count]
    for i, f in enumerate(picked):
        shutil.copy2(f, dst / f"img_{i:03d}.png")

    readme = f"""COLMAP 输入图片包
==================

来源序列 : {args.seq}（TUM RGB-D）
原序列帧 : {len(files)}
抽帧步长 : 每 {args.step} 帧取 1
输出张数 : {len(picked)}
分辨率   : 640 x 480

用法（在 N 卡机器上）：
  1. 把本文件夹里的 images\\ 解压/拷贝到 D:\\colmap_work\\images
  2. 按 docs\\COLMAP稠密重建操作清单.md 从第 4 节开始跑

注意：这些是【等间隔抽帧】，相邻两张之间有足够视差，
      不要再做连续帧截取，否则稀疏重建会只注册上几张。
"""
    (ROOT / args.out / "README.txt").write_text(readme, encoding="utf-8")

    total = sum((dst / f.name).stat().st_size for f in dst.glob("*.png"))
    print(f"[ok] {dst}")
    print(f"     图片 {len(picked)} 张, 共 {total/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
