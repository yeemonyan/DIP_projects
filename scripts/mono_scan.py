"""单目重建（手机视频 / 图片目录）→ 稀疏点云。

用法:
    python scripts/mono_scan.py --video phone.mp4 --out out/scan_phone
    python scripts/mono_scan.py --frames-dir data/tum/fr1_desk/rgb --max-frames 40 --out out/scan_desk
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import mono, rgbd, viz  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", type=Path, help="手机视频")
    src.add_argument("--frames-dir", type=Path, help="已有图片目录")
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "scan")
    ap.add_argument("--every", type=int, default=6, help="视频每 N 帧取一张")
    ap.add_argument("--max-frames", type=int, default=60)
    ap.add_argument("--min-sharp", type=float, default=60.0)
    ap.add_argument("--camera-model", default="SIMPLE_RADIAL")
    ap.add_argument("--matcher", default="exhaustive", choices=["exhaustive", "sequential"])
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / "frames"

    t0 = time.time()
    if args.video:
        fr = mono.extract_frames(args.video, frames_dir, every=args.every,
                                 max_frames=args.max_frames, min_sharp=args.min_sharp)
    else:
        fr = mono.extract_frames_from_dir(args.frames_dir, frames_dir, max_frames=args.max_frames)
    print(f"[frames] 保留 {fr.kept} 张（原始采样 {fr.total}，模糊剔除 {fr.dropped_blur}），"
          f"{time.time()-t0:.1f}s")

    t1 = time.time()
    res = mono.run_sfm(frames_dir, out / "sfm", camera_model=args.camera_model, matcher=args.matcher)
    print(f"[sfm] 注册 {res.stats['registered']} 张，点 {res.stats['points']}，"
          f"重投影 {res.stats['mean_reproj']} px，轨迹长 {res.stats['mean_track']}，{time.time()-t1:.1f}s")

    pts, cols = mono.filter_cloud(res.points, res.colors)
    print(f"[cloud] 过滤后 {len(pts)} 点")

    views = mono.render_preview(pts, cols, size=(560, 420), radius=2)
    tiles = [viz._banner(v, f"视角 {i+1}  {len(pts)} 点", size=16) for i, v in enumerate(views)]
    viz.save(out / "preview.png", viz.stack_h(tiles, gap=6))
    rgbd.save_ply(out / "cloud.ply", pts, cols)

    stats = dict(res.stats)
    stats.update({"frames_kept": fr.kept, "frames_dropped_blur": fr.dropped_blur,
                  "points_filtered": int(len(pts)), "elapsed_s": round(time.time() - t0, 1),
                  "source": str(args.video or args.frames_dir)})
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out}  总用时 {stats['elapsed_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
