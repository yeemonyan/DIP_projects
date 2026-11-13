"""RGB-D 点云重建: 位姿链 + 多帧融合 + 多视角渲染。

用法:
    python scripts/spike_recon.py --seq fr1_desk --count 60 --stride 4 --voxel 0.01

产出(out/recon/):
    01_frames.png   参与的帧(缩略)
    02_cloud_views.png  三个视角的点云渲染
    03_traj.png     相机轨迹与点云俯视图
    cloud.ply       点云(可用 MeshLab 打开)
    stats.json      位姿内点、RMS、点数等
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

from dip import features, match, rgbd, viz  # noqa: E402
from dip.tum import TUMSequence  # noqa: E402


def build_pairs(seq: TUMSequence, count: int, tol: float = 0.02):
    """按时间戳把彩色帧与深度帧配对(深度帧数量少于彩色帧)。"""
    depth_txt = seq.root / "depth.txt"
    if not depth_txt.exists():
        raise FileNotFoundError("缺少 depth.txt, 先跑 scripts/fetch_tum_depth.py")
    depth = []
    for line in depth_txt.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ts, rel = line.split("\t")
        depth.append((float(ts), seq.root / rel))

    rgb_ts = np.array([f.stamp for f in seq.rgb])
    pairs = []
    for ts, path in sorted(depth):
        i = int(np.argmin(np.abs(rgb_ts - ts)))
        if abs(rgb_ts[i] - ts) <= tol:
            pairs.append((i, path))
    pairs.sort(key=lambda x: x[0])
    return pairs[:count]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="data/tum/fr1_desk")
    ap.add_argument("--count", type=int, default=60)
    ap.add_argument("--stride", type=int, default=4, help="点云抽样步长(像素)")
    ap.add_argument("--voxel", type=float, default=0.01, help="体素降采样边长(米)")
    ap.add_argument("--ratio", type=float, default=0.8)
    ap.add_argument("--max-depth", type=float, default=4.0, help="只重建该距离内的点(米)")
    ap.add_argument("--out", default="out/recon")
    args = ap.parse_args(argv)

    seq = TUMSequence(args.seq)
    pairs = build_pairs(seq, args.count)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    print(f"[info] 可用 RGB-D 帧对 {len(pairs)} 个")
    if len(pairs) < 3:
        print("帧太少")
        return 1

    K = rgbd.K_FR1
    t0 = time.time()
    frames = []
    for idx, dpath in pairs:
        img = seq.load(idx)
        depth = rgbd.load_depth(dpath)
        frames.append({"idx": idx, "img": img, "depth": depth, "gray": features.to_gray(img)})
    print(f"[info] 读入 {len(frames)} 帧, {time.time()-t0:.1f}s")

    # ---------- 位姿链 ----------
    poses = [np.eye(4)]
    steps = [{"from": 0, "to": 0, "inliers": 0, "matches": 0, "rms": 0.0, "ok": True}]
    det_cache = {}
    for k in range(1, len(frames)):
        a, b = frames[k - 1], frames[k]
        for f in (a, b):
            if f["idx"] not in det_cache:
                det_cache[f["idx"]] = features.detect("sift", f["gray"])
        ms = match.match_pair(det_cache[b["idx"]], det_cache[a["idx"]], ratio=args.ratio, mutual=True)
        # match_pair(res_a, res_b) 中 src_pts 属于第二个参数(上一帧 a), dst_pts 属于当前帧 b
        step = rgbd.pose_from_pnp(ms.src_pts, a["depth"], ms.dst_pts, K)
        if step is None or not step.ok:
            steps.append({"from": a["idx"], "to": b["idx"], "inliers": 0,
                          "matches": len(ms), "rms": 0.0, "ok": False})
            poses.append(poses[-1].copy())   # 失败则沿用上一帧位姿
            continue
        poses.append(rgbd.compose(poses[-1], step.R, step.t))
        steps.append({"from": a["idx"], "to": b["idx"], "inliers": step.inliers,
                      "matches": len(ms), "rms": round(step.rms, 3), "ok": True})

    ok_steps = [s for s in steps if s["ok"] and s["to"] != 0]
    print(f"[info] 位姿成功 {len(ok_steps)}/{len(steps)-1}  "
          f"内点中位 {np.median([s['inliers'] for s in ok_steps]):.0f}  "
          f"RMS 中位 {np.median([s['rms'] for s in ok_steps]):.2f}px")

    # ---------- 点云融合 ----------
    all_pts, all_cols = [], []
    for k, f in enumerate(frames):
        pts, cols = rgbd.cloud_from_frame(f["img"], f["depth"], K, stride=args.stride, max_depth=args.max_depth)
        all_pts.append(rgbd.apply_transform(poses[k], pts))
        all_cols.append(cols)
    pts = np.vstack(all_pts)
    cols = np.vstack(all_cols)
    raw_n = len(pts)
    pts, cols = rgbd.voxel_downsample(pts, cols, voxel=args.voxel)
    pts, cols = rgbd.density_filter(pts, cols, voxel=max(args.voxel * 4, 0.03), min_count=6)
    print(f"[info] 点云 {raw_n} -> 降采样+去孤立点后 {len(pts)} 点")

    # 轨迹平滑度: 相邻帧平移量
    trans = [np.linalg.norm(poses[k][:3, 3] - poses[k - 1][:3, 3]) for k in range(1, len(poses))]
    trans = [x for x in trans if x > 1e-6]
    print(f"[info] 相邻帧平移中位 {np.median(trans)*100:.1f} cm  最大 {max(trans)*100:.1f} cm")

    # ---------- 渲染 ----------
    c = pts.mean(axis=0)
    radius = float(np.percentile(np.linalg.norm(pts - c, axis=1), 90))
    views = []
    for name, az, el, dist in [("斜视 35°", 35, 18, 2.4), ("俯视 60°", 20, 55, 2.6), ("正视 0°", 0, 5, 2.2)]:
        a, e = np.deg2rad(az), np.deg2rad(el)
        d = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
        eye = c + radius * dist * d
        R, tv = rgbd.look_at(eye, c)
        im = rgbd.render_points(pts, cols, K, R, tv, size=(640, 480), radius=1)
        im = viz._banner(im, f"{name}   {len(pts)} 点", size=18)
        views.append(im)
        if name.startswith("斜视"):
            rgbd.save_ply(out / "cloud.ply", pts, cols)
    viz.save(out / "02_cloud_views.png", viz.stack_h(views[:2] + [views[2]], gap=6))

    # 第 0 帧视角渲染, 与原始帧并排对照, 用来检查颜色与几何是否对齐
    base = rgbd.render_points(pts, cols, K, np.eye(3), np.zeros(3), size=(640, 480), radius=1)
    side = viz.stack_h([viz._banner(frames[0]["img"], "原始第 0 帧", size=18),
                        viz._banner(base, "点云从第 0 帧视角渲染", size=18)], gap=6)
    viz.save(out / "04_identity.png", side)

    # 环绕视角(转盘), 每 60° 一张
    tiles = []
    for k in range(6):
        az = k * 60
        a, e = np.deg2rad(az), np.deg2rad(20)
        d = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
        R, tv = rgbd.look_at(c + radius * 2.3 * d, c)
        im = rgbd.render_points(pts, cols, K, R, tv, size=(520, 400), radius=1)
        tiles.append(viz._banner(im, f"水平 {az}°", size=16))
    viz.save(out / "05_turntable.png",
             viz.stack_v([viz.stack_h(tiles[:3], gap=4), viz.stack_h(tiles[3:], gap=4)], gap=4))

    # 俯视轨迹
    traj = np.array([p[:3, 3] for p in poses])
    top = np.zeros((480, 640, 3), np.uint8)
    top[:] = (12, 14, 18)
    xs, zs = traj[:, 0], traj[:, 2]
    lo = np.array([min(xs.min(), pts[:, 0].min()), min(zs.min(), pts[:, 2].min())])
    hi = np.array([max(xs.max(), pts[:, 0].max()), max(zs.max(), pts[:, 2].max())])
    scale = 0.8 * min(600 / max(hi[0] - lo[0], 1e-6), 420 / max(hi[1] - lo[1], 1e-6))

    def to_px(x, z):
        return (int(20 + (x - lo[0]) * scale), int(440 - (z - lo[1]) * scale))

    for p in pts[::7]:
        cv2.circle(top, to_px(p[0], p[2]), 1, (60, 70, 80), -1)
    for k in range(1, len(traj)):
        cv2.line(top, to_px(*traj[k - 1][[0, 2]]), to_px(*traj[k][[0, 2]]), (0, 200, 255), 2)
    cv2.circle(top, to_px(*traj[0][[0, 2]]), 5, (0, 255, 0), -1)
    top = viz._banner(top, "俯视图: 相机轨迹(黄) + 点云投影(灰)", size=18)
    viz.save(out / "03_traj.png", top)

    # 参与帧缩略
    thumbs = [viz.fit_width(viz._banner(f["img"], f"#{f['idx']}", size=16), 240) for f in frames[:: max(1, len(frames) // 8)]]
    viz.save(out / "01_frames.png", viz.stack_h(thumbs, gap=4))

    stats = {
        "seq": seq.name, "frames": len(frames), "stride": args.stride, "voxel": args.voxel,
        "pose_ok": len(ok_steps), "pose_total": len(steps) - 1,
        "inlier_median": float(np.median([s["inliers"] for s in ok_steps])) if ok_steps else 0,
        "rms_median": float(np.median([s["rms"] for s in ok_steps])) if ok_steps else None,
        "points_raw": raw_n, "points": len(pts),
        "bbox_m": np.round(np.ptp(pts, axis=0), 3).tolist(),
        "step_cm_median": float(np.median(trans) * 100) if trans else None,
        "step_cm_max": float(max(trans) * 100) if trans else None,
        "elapsed_s": round(time.time() - t0, 1),
        "steps": steps,
    }
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out}  用时 {stats['elapsed_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
