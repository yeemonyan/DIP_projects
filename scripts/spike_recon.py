"""RGB-D 点云重建(命令行): 位姿链 + 多帧融合 + 多视角渲染。

计算部分在 dip/recon.py, 本脚本只负责参数解析、出图与导出。

用法:
    python scripts/spike_recon.py --seq data/tum/fr1_desk --count 40 --stride 2 --max-depth 2.2
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import recon as recon_mod  # noqa: E402
from dip import rgbd, viz  # noqa: E402
from dip.tum import TUMSequence  # noqa: E402

# 兼容旧引用
build_pairs = recon_mod.build_pairs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="data/tum/fr1_desk")
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--stride", type=int, default=2, help="点云抽样步长(像素)")
    ap.add_argument("--voxel", type=float, default=0.006, help="体素降采样边长(米)")
    ap.add_argument("--ratio", type=float, default=0.8)
    ap.add_argument("--max-depth", type=float, default=2.2, help="只重建该距离内的点(米)")
    ap.add_argument("--out", default="out/recon")
    args = ap.parse_args(argv)

    seq = TUMSequence(args.seq)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    res = recon_mod.reconstruct(seq, count=args.count, stride=args.stride, voxel=args.voxel,
                                max_depth=args.max_depth, ratio=args.ratio)
    pts, cols, frames, poses, stats = res.points, res.colors, res.frames, res.poses, res.stats
    print(f"[info] 帧 {stats['frames']}  位姿 {stats['pose_ok']}/{stats['pose_total']}  "
          f"内点中位 {stats['inlier_median']:.0f}  RMS 中位 {stats['rms_median']:.2f}px")
    print(f"[info] 点云 {stats['points_raw']} -> {stats['points']} 点  "
          f"相邻帧位移中位 {stats['step_cm_median']}cm")

    K = res.K if res.K is not None else rgbd.intrinsics_for(seq.name)
    c = pts.mean(axis=0)
    radius = float(np.percentile(np.linalg.norm(pts - c, axis=1), 90)) or 1.0

    def view(az, el, dist=2.4, size=(640, 480)):
        a, e = np.deg2rad(az), np.deg2rad(el)
        d = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
        R, tv = rgbd.look_at(c + radius * dist * d, c)
        return rgbd.render_points(pts, cols, K, R, tv, size=size, radius=1)

    v1, v2, v3 = view(35, 18), view(20, 55), view(0, 5, 2.2)
    viz.save(out / "02_cloud_views.png", viz.stack_h([
        viz._banner(v1, f"斜视 35°  {len(pts)} 点", size=18),
        viz._banner(v2, "俯视 60°", size=18),
        viz._banner(v3, "正视 0°", size=18)], gap=6))

    tiles = [viz._banner(view(k * 60, 20, size=(520, 400)), f"水平 {k*60}°", size=16) for k in range(6)]
    viz.save(out / "05_turntable.png",
             viz.stack_v([viz.stack_h(tiles[:3], gap=4), viz.stack_h(tiles[3:], gap=4)], gap=4))

    base = rgbd.render_points(pts, cols, K, np.eye(3), np.zeros(3), size=(640, 480), radius=1)
    viz.save(out / "04_identity.png", viz.stack_h([
        viz._banner(frames[0]["img"], "原始第 0 帧", size=18),
        viz._banner(base, "点云从第 0 帧视角渲染", size=18)], gap=6))

    # 俯视轨迹
    traj = np.array([p[:3, 3] for p in poses])
    top = np.zeros((480, 640, 3), np.uint8)
    top[:] = (12, 14, 18)
    lo = np.array([min(traj[:, 0].min(), pts[:, 0].min()), min(traj[:, 2].min(), pts[:, 2].min())])
    hi = np.array([max(traj[:, 0].max(), pts[:, 0].max()), max(traj[:, 2].max(), pts[:, 2].max())])
    scale = 0.8 * min(600 / max(hi[0] - lo[0], 1e-6), 420 / max(hi[1] - lo[1], 1e-6))

    def to_px(x, z):
        return int(20 + (x - lo[0]) * scale), int(440 - (z - lo[1]) * scale)

    for p in pts[::7]:
        cv2.circle(top, to_px(p[0], p[2]), 1, (60, 70, 80), -1)
    for k in range(1, len(traj)):
        cv2.line(top, to_px(*traj[k - 1][[0, 2]]), to_px(*traj[k][[0, 2]]), (0, 200, 255), 2)
    cv2.circle(top, to_px(*traj[0][[0, 2]]), 5, (0, 255, 0), -1)
    viz.save(out / "03_traj.png", viz._banner(top, "俯视图: 相机轨迹(黄) + 点云投影(灰)", size=18))

    thumbs = [viz.fit_width(viz._banner(f["img"], f"#{f['idx']}", size=16), 240)
              for f in frames[:: max(1, len(frames) // 8)]]
    viz.save(out / "01_frames.png", viz.stack_h(thumbs, gap=4))

    rgbd.save_ply(out / "cloud.ply", pts, cols)
    stats["elapsed_s"] = round(time.time() - t0, 1)
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out}  用时 {stats['elapsed_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
