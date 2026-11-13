"""可行性验证: 两视图稀疏重建(本质矩阵 + 位姿恢复 + 三角化)。

只回答一个问题: 用我们现有的特征匹配结果, 能不能恢复出几何上说得通的 3D 点。
不做标定、不做 BA、不做稠密化 —— 这是一个 spike, 不是产物。

运行: python scripts/spike_sfm.py --seq data/tum/fr1_desk --i 0 --j 10
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import features, match  # noqa: E402
from dip.tum import TUMSequence  # noqa: E402

# TUM freiburg1 的标定内参(官方给出的固定值)
K_FR1 = np.array([[517.306408, 0.0, 318.643040],
                  [0.0, 516.469215, 255.313989],
                  [0.0, 0.0, 1.0]])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="data/tum/fr1_desk")
    ap.add_argument("--i", type=int, default=0)
    ap.add_argument("--j", type=int, default=10)
    ap.add_argument("--detector", default="sift")
    ap.add_argument("--ratio", type=float, default=0.8)
    args = ap.parse_args(argv)

    seq = TUMSequence(args.seq)
    a = features.to_gray(seq.load(args.i))
    b = features.to_gray(seq.load(args.j))
    K = K_FR1

    ra = features.detect(args.detector, a)
    rb = features.detect(args.detector, b)
    ms = match.match_pair(ra, rb, ratio=args.ratio, mutual=True)
    print(f"关键点 {len(ra)}/{len(rb)}  匹配 {len(ms)}")

    # 匹配点是 (B -> A) 的顺序, 这里按 (A, B) 用
    pts_a = ms.dst_pts.astype(np.float64)
    pts_b = ms.src_pts.astype(np.float64)
    if len(pts_a) < 12:
        print("匹配太少, 放弃")
        return 1

    E, inl = cv2.findEssentialMat(pts_b, pts_a, K, method=cv2.RANSAC, prob=0.999, threshold=1.0)
    print(f"本质矩阵内点 {int(inl.sum())}/{len(pts_a)}")

    n_in, R, t, mask_pose = cv2.recoverPose(E, pts_b, pts_a, K, mask=inl.copy())
    print(f"位姿内点 {n_in}  基线 |t| = {np.linalg.norm(t):.3f} (归一化尺度)")

    # recoverPose(E, points1=B, points2=A) 给出的是「A 相对 B」的位姿,
    # 因此 P1 对应相机 B(原点), P2 对应相机 A(R, t)。三角化时点的顺序必须与投影矩阵一致。
    P1 = K @ np.hstack([np.eye(3), np.zeros((3, 1))])
    P2 = K @ np.hstack([R, t])

    sel = (mask_pose.ravel() > 0)
    pb_sel, pa_sel = pts_b[sel].T, pts_a[sel].T
    X = cv2.triangulatePoints(P1, P2, pb_sel, pa_sel)
    X = (X[:3] / X[3]).T

    def reproj(P, X, uv):
        x = (P @ np.hstack([X, np.ones((len(X), 1))]).T).T
        x = x[:, :2] / x[:, 2:3]
        return np.linalg.norm(x - uv, axis=1)

    err_b = reproj(P1, X, pts_b[sel])
    err_a = reproj(P2, X, pts_a[sel])
    depth_b = X[:, 2]
    depth_a = (R @ X.T + t).T[:, 2]
    front = (depth_b > 0) & (depth_a > 0)

    print(f"三角化点 {len(X)}  两相机前方 {front.sum()} ({front.mean()*100:.1f}%)")
    print(f"重投影误差中位数: A {np.median(err_a):.2f}px  B {np.median(err_b):.2f}px")
    d = depth_a[front]
    print(f"深度范围(相机 A 坐标系) {np.percentile(d,5):.2f} ~ {np.percentile(d,95):.2f} m, 中位 {np.median(d):.2f} m")
    print(f"重投影<2px 的点占比 {np.mean((err_a < 2) & (err_b < 2))*100:.1f}%")

    # 粗略看形状: 前视投影散点
    ok = front & (err_a < 3) & (err_b < 3)
    P = X[ok]
    print(f"可用于建图的点 {len(P)}")
    if len(P) > 20:
        print(f"点云包围盒(米): {np.ptp(P, axis=0).round(2)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
