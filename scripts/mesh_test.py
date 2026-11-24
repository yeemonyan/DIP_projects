"""网格重建试跑：RGB-D 点云 -> 网格，并渲染预览。

用法:
    python scripts/mesh_test.py tsdf fr1_room 50        # TSDF 融合（推荐）
    python scripts/mesh_test.py poisson fr1_room 50 9   # 泊松重建（对照）
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import mesh as mesh_mod
from dip import recon as recon_mod
from dip.tum import TUMSequence


def render_mesh(m, size=(620, 460), az=25, el=18):
    """画家算法渲染网格预览。"""
    import cv2

    V, F, N, C = m.vertices, m.faces, m.normals, m.colors.astype(np.float32)
    c = V.mean(axis=0)
    r = float(np.percentile(np.linalg.norm(V - c, axis=1), 90)) or 1.0
    a, e = np.deg2rad(az), np.deg2rad(el)
    d = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
    eye = c + r * 2.6 * d
    z = (c - eye); z /= np.linalg.norm(z)
    x = np.cross([0.0, -1.0, 0.0], z); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z], axis=1)

    Xc = (R.T @ (V - eye).T).T
    W, H = size
    f = 1.1 * min(W, H)
    u = (W / 2 + f * Xc[:, 0] / Xc[:, 2]).astype(np.int32)
    v = (H / 2 - f * Xc[:, 1] / Xc[:, 2]).astype(np.int32)
    depth = Xc[:, 2]

    img = np.full((H, W, 3), 246, np.uint8)
    order = np.argsort(-depth[F].mean(axis=1))
    light = np.array([0.35, -0.45, -0.82]); light /= np.linalg.norm(light)
    Nc = (R.T @ N.T).T
    for fi in order:
        tri = F[fi]
        if np.any(depth[tri] <= 0.01):
            continue
        p = np.stack([u[tri], v[tri]], axis=1)
        if p[:, 0].max() < 0 or p[:, 0].min() >= W or p[:, 1].max() < 0 or p[:, 1].min() >= H:
            continue
        n = Nc[tri].mean(axis=0)
        n /= (np.linalg.norm(n) + 1e-9)
        shade = 0.35 + 0.65 * max(0.0, float(-n @ light))
        col = (C[tri].mean(axis=0) * shade).clip(0, 255)
        cv2.fillConvexPoly(img, p, (float(col[2]), float(col[1]), float(col[0])), cv2.LINE_AA)
    return img


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "tsdf"
    seq_name = sys.argv[2] if len(sys.argv) > 2 else "fr1_room"
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 50
    param = int(sys.argv[4]) if len(sys.argv) > 4 else 9

    seq = TUMSequence(f"data/tum/{seq_name}")
    t0 = time.time()
    res = recon_mod.reconstruct(seq, count=count, stride=2, voxel=0.008, max_depth=3.0)
    print(f"[recon] 帧 {res.stats['frames']}  位姿 {res.stats['pose_ok']}/{res.stats['pose_total']}  {time.time()-t0:.1f}s")

    if mode == "poisson3d":
        pts, cols = recon_mod.subsample(res.points, res.colors, max_n=250000)
        t1 = time.time()
        m = mesh_mod.poisson_o3d(pts, cols, depth=param, target_faces=150000)
        print(f"[poisson3d] 顶点 {m.n_vertices}  面 {m.n_faces}  {time.time()-t1:.1f}s")
    elif mode == "tsdf":
        t1 = time.time()
        m = mesh_mod.tsdf_mesh(res.frames, res.poses, res.K, voxel=0.01, sdf_trunc=0.04,
                               max_depth=3.0, target_faces=150000)
        print(f"[tsdf] 顶点 {m.n_vertices}  面 {m.n_faces}  {time.time()-t1:.1f}s")
    else:
        pts, cols = recon_mod.subsample(res.points, res.colors, max_n=200000)
        t1 = time.time()
        m = mesh_mod.poisson_mesh(pts, cols, depth=param, target_faces=120000)
        print(f"[poisson] 顶点 {m.n_vertices}  面 {m.n_faces}  {time.time()-t1:.1f}s")

    out = ROOT / "out" / "mesh_test"
    out.mkdir(parents=True, exist_ok=True)
    mesh_mod.save_obj(out / f"{seq_name}_{mode}.obj", m)

    import cv2
    imgs = [render_mesh(m, az=az, el=el) for az, el in [(25, 18), (110, 18), (25, -30)]]
    cv2.imwrite(str(out / f"{seq_name}_{mode}.png"), np.hstack(imgs))

    V = m.vertices
    print("bbox", np.ptp(V, axis=0).round(2), "center", V.mean(axis=0).round(2))
    print(f"[done] {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
