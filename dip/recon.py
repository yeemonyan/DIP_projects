"""RGB-D 序列重建: 帧配对、位姿链、点云融合。

与 scripts/spike_recon.py 的区别: 这里只做计算, 不负责画图/写文件,
方便命令行与 Web 服务共用。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from dip import features, match, rgbd
from dip.tum import TUMSequence


@dataclass
class ReconResult:
    points: np.ndarray
    colors: np.ndarray
    poses: list
    frames: list
    steps: list
    stats: dict = field(default_factory=dict)
    K: np.ndarray | None = None


def build_pairs(seq: TUMSequence, count: int, tol: float = 0.02):
    """按时间戳把彩色帧与深度帧配对(深度帧通常少于彩色帧)。"""
    depth_txt = Path(seq.root) / "depth.txt"
    if not depth_txt.exists():
        raise FileNotFoundError("缺少 depth.txt, 先跑 scripts/fetch_tum_depth.py")
    depth = []
    for line in depth_txt.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ts, rel = line.split("\t")
        depth.append((float(ts), Path(seq.root) / rel))

    rgb_ts = np.array([f.stamp for f in seq.rgb])
    pairs = []
    for ts, path in sorted(depth):
        i = int(np.argmin(np.abs(rgb_ts - ts)))
        if abs(rgb_ts[i] - ts) <= tol:
            pairs.append((i, path))
    pairs.sort(key=lambda x: x[0])
    return pairs[:count]


def reconstruct(
    seq: TUMSequence,
    count: int = 40,
    stride: int = 2,
    voxel: float = 0.006,
    max_depth: float = 2.2,
    ratio: float = 0.8,
    detector: str = "sift",
    K: np.ndarray | None = None,
    progress=None,
) -> ReconResult:
    """从序列重建点云。progress(i, n) 可选, 用于前端显示进度。"""
    pairs = build_pairs(seq, count)
    if len(pairs) < 3:
        raise ValueError(f"可用 RGB-D 帧太少({len(pairs)}), 先下载深度图")

    frames = []
    for i, dpath in pairs:
        img = seq.load(i)
        frames.append({"idx": i, "img": img, "depth": rgbd.load_depth(dpath),
                       "gray": features.to_gray(img)})

    K = K if K is not None else rgbd.intrinsics_for(seq.name)
    poses = [np.eye(4)]
    steps = [{"from": frames[0]["idx"], "to": frames[0]["idx"], "inliers": 0,
              "matches": 0, "rms": 0.0, "ok": True}]
    cache: dict[int, object] = {}

    for k in range(1, len(frames)):
        a, b = frames[k - 1], frames[k]
        for f in (a, b):
            if f["idx"] not in cache:
                cache[f["idx"]] = features.detect(detector, f["gray"])
        ms = match.match_pair(cache[b["idx"]], cache[a["idx"]], ratio=ratio, mutual=True)
        # src_pts 属于上一帧、dst_pts 属于当前帧
        st = rgbd.pose_from_pnp(ms.src_pts, a["depth"], ms.dst_pts, K)
        if st is None or not st.ok:
            steps.append({"from": a["idx"], "to": b["idx"], "inliers": 0,
                          "matches": len(ms), "rms": 0.0, "ok": False})
            poses.append(poses[-1].copy())
        else:
            poses.append(rgbd.compose(poses[-1], st.R, st.t))
            steps.append({"from": a["idx"], "to": b["idx"], "inliers": st.inliers,
                          "matches": len(ms), "rms": round(st.rms, 3), "ok": True})
        if progress:
            progress(k, len(frames) - 1)

    pts_all, col_all = [], []
    for k, f in enumerate(frames):
        p, c = rgbd.cloud_from_frame(f["img"], f["depth"], K, stride=stride, max_depth=max_depth)
        pts_all.append(rgbd.apply_transform(poses[k], p))
        col_all.append(c)
    pts = np.vstack(pts_all)
    cols = np.vstack(col_all)
    raw_n = len(pts)
    pts, cols = rgbd.voxel_downsample(pts, cols, voxel=voxel)
    pts, cols = rgbd.density_filter(pts, cols, voxel=max(voxel * 4, 0.03), min_count=6)

    ok_steps = [s for s in steps if s["ok"] and s["to"] != frames[0]["idx"]]
    trans = [float(np.linalg.norm(poses[k][:3, 3] - poses[k - 1][:3, 3])) for k in range(1, len(poses))]
    trans = [x for x in trans if x > 1e-6]
    stats = {
        "frames": len(frames),
        "pose_ok": len(ok_steps),
        "pose_total": len(steps) - 1,
        "inlier_median": float(np.median([s["inliers"] for s in ok_steps])) if ok_steps else 0,
        "rms_median": float(np.median([s["rms"] for s in ok_steps])) if ok_steps else 0.0,
        "points_raw": raw_n,
        "points": len(pts),
        "bbox_m": np.round(np.ptp(pts, axis=0), 3).tolist(),
        "step_cm_median": round(float(np.median(trans)) * 100, 2) if trans else 0.0,
        "stride": stride, "voxel": voxel, "max_depth": max_depth,
    }
    return ReconResult(pts.astype(np.float32), cols.astype(np.uint8), poses, frames, steps, stats, K)


def subsample(pts: np.ndarray, cols: np.ndarray, max_n: int = 80000, seed: int = 0):
    """随机下采样到 max_n 个点(给浏览器用, 控制传输量与渲染开销)。"""
    n = len(pts)
    if n <= max_n:
        return pts, cols
    rng = np.random.default_rng(seed)
    idx = rng.choice(n, max_n, replace=False)
    return pts[idx], cols[idx]
