"""对已抽好的帧做居中裁剪，让物体占比更大，然后重跑稀疏验证。"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import mono


def main() -> int:
    src = ROOT / "data" / "handoff_model2" / "images"
    out = ROOT / "data" / "handoff_model2_crop"
    img_dir = out / "images"
    if img_dir.exists():
        shutil.rmtree(img_dir)
    img_dir.mkdir(parents=True)

    ratio = float(sys.argv[1]) if len(sys.argv) > 1 else 0.55   # 保留中间的 55%
    files = sorted(src.glob("*.jpg"))
    for f in files:
        im = cv2.imread(str(f))
        h, w = im.shape[:2]
        cw, ch = int(w * ratio), int(h * ratio)
        x0, y0 = (w - cw) // 2, (h - ch) // 2
        crop = im[y0:y0 + ch, x0:x0 + cw]
        cv2.imwrite(str(img_dir / f.name), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(f"[裁剪] {len(files)} 张，保留中心 {ratio:.0%} -> {img_dir}")

    work = ROOT / "out" / "phone_sfm_crop"
    res = mono.run_sfm(img_dir, work, camera_model="SIMPLE_RADIAL", matcher="exhaustive")
    st = res.stats
    print(f"[sfm] 注册 {st['registered']}/{st['images']}  点 {st['points']}  "
          f"重投影 {st['mean_reproj']:.3f} px  轨迹长 {st['mean_track']:.2f}")

    dst = out / "sparse" / "0"
    dst.mkdir(parents=True, exist_ok=True)
    for f in dst.glob("*"):
        f.unlink()
    for f in (work / "sparse" / "0").glob("*"):
        shutil.copy2(f, dst / f.name)
    print("[输出]", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
