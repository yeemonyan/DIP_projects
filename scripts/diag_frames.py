"""诊断: 点云按"来源帧号"着色 + 每帧点云的包围盒, 用来定位错位的帧。

用法: python scripts/diag_frames.py --seq data/tum/fr1_desk --count 20
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import features, match, rgbd, viz  # noqa: E402
from dip.tum import TUMSequence  # noqa: E402
from scripts.spike_recon import build_pairs  # noqa: E402


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="data/tum/fr1_desk")
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--stride", type=int, default=3)
    args = ap.parse_args(argv)

    seq = TUMSequence(args.seq)
    pairs = build_pairs(seq, args.count)
    K = rgbd.K_FR1
    frames = [{"idx": i, "img": seq.load(i), "depth": rgbd.load_depth(p), "gray": features.to_gray(seq.load(i))}
              for i, p in pairs]

    poses = [np.eye(4)]
    cache = {}
    for k in range(1, len(frames)):
        a, b = frames[k - 1], frames[k]
        for f in (a, b):
            if f["idx"] not in cache:
                cache[f["idx"]] = features.detect("sift", f["gray"])
        ms = match.match_pair(cache[b["idx"]], cache[a["idx"]], ratio=0.8, mutual=True)
        st = rgbd.pose_from_pnp(ms.src_pts, a["depth"], ms.dst_pts, K)
        poses.append(rgbd.compose(poses[-1], st.R, st.t) if (st and st.ok) else poses[-1].copy())

    allp, allc = [], []
    for k, f in enumerate(frames):
        p, _ = rgbd.cloud_from_frame(f["img"], f["depth"], K, stride=args.stride)
        w = rgbd.apply_transform(poses[k], p)
        # 按帧号着色: 蓝 -> 红 渐变
        t = k / max(len(frames) - 1, 1)
        col = np.tile(np.array([[int(255 * t), 60, int(255 * (1 - t))]], np.uint8), (len(w), 1))
        allp.append(w)
        allc.append(col)

    pts = np.vstack(allp)
    cols = np.vstack(allc)
    pts, cols = rgbd.voxel_downsample(pts, cols, voxel=0.01)
    pts, cols = rgbd.density_filter(pts, cols, voxel=0.04, min_count=6)

    c = pts.mean(axis=0)
    r = float(np.percentile(np.linalg.norm(pts - c, axis=1), 90))
    views = []
    for az, el, name in [(35, 18, "斜视"), (20, 55, "俯视")]:
        a_, e_ = np.deg2rad(az), np.deg2rad(el)
        d = np.array([np.sin(a_) * np.cos(e_), -np.sin(e_), np.cos(a_) * np.cos(e_)])
        R, tv = rgbd.look_at(c + r * 2.4 * d, c)
        views.append(rgbd.render_points(pts, cols, K, R, tv, size=(640, 480), radius=1))
    viz.save(ROOT / "out" / "diag_frames.png",
             viz.stack_h([viz._banner(views[0], "按帧号着色(蓝=前, 红=后)", size=18),
                          viz._banner(views[1], f"{len(frames)} 帧 {len(pts)} 点", size=18)], gap=6))

    print("帧号  点数        中心(x,y,z)              范围")
    for k, f in enumerate(frames):
        w = allp[k]
        if len(w) == 0:
            continue
        cen = w.mean(axis=0)
        ext = np.ptp(w, axis=0)
        print(f"{f['idx']:>3}  {len(w):>7}  "
              f"({cen[0]:6.2f},{cen[1]:6.2f},{cen[2]:6.2f})  "
              f"({ext[0]:5.2f},{ext[1]:5.2f},{ext[2]:5.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
