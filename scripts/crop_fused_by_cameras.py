"""用相机环绕的中心裁出物体，再对裁剪后的点云做泊松网格。

思路：拍摄时相机绕着物体转，所以物体就在相机位置的中心附近。
用稀疏模型的相机中心求个球，把球外的点（桌面、背景）全部丢掉，再重建。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import open3d as o3d
import pycolmap

from dip import plyio


def cam_centers(model_dir: Path) -> np.ndarray:
    rec = pycolmap.Reconstruction(str(model_dir))
    return np.array([np.asarray(im.projection_center(), float) for im in rec.images.values()])


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "obj3"
    frac = float(sys.argv[2]) if len(sys.argv) > 2 else 0.55
    depth = int(sys.argv[3]) if len(sys.argv) > 3 else 9
    trim = float(sys.argv[4]) if len(sys.argv) > 4 else 0.25
    tag = name.replace("obj", "model")          # obj3 -> model3
    cam_model = ROOT / "data" / f"handoff_{tag}" / "sparse" / "0"

    C = cam_centers(cam_model)
    center = C.mean(axis=0)
    orbit_r = float(np.median(np.linalg.norm(C - center, axis=1)))
    R = orbit_r * frac
    print(f"[相机] {len(C)} 个  环绕半径 {orbit_r:.2f}  裁剪半径 {R:.2f}")

    src = ROOT / "data" / "meshes" / f"{name}_fused.ply"
    d = plyio.read_ply(src)
    V = d["vertices"].astype(np.float64)
    cols = d["colors"] if d["colors"] is not None else np.full((len(V), 3), 190, np.uint8)
    dist = np.linalg.norm(V - center, axis=1)
    keep = dist <= R
    print(f"[裁剪] {len(V):,} -> {int(keep.sum()):,} 点（保留 {keep.mean():.1%}）")

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(V[keep])
    pcd.colors = o3d.utility.Vector3dVector(cols[keep] / 255.0)
    pcd = pcd.voxel_down_sample(0.006)
    pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.0)
    print(f"[降采样] {len(pcd.points):,} 点")

    pcd.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=0.02, max_nn=30))
    pcd.orient_normals_consistent_tangent_plane(30)

    t0 = time.time()
    mesh, dens = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=depth)
    dens = np.asarray(dens)
    mesh.remove_vertices_by_mask(dens < np.quantile(dens, trim))
    print(f"[泊松] 顶点 {len(mesh.vertices):,} 面 {len(mesh.triangles):,}  {time.time()-t0:.0f}s")

    if len(mesh.triangles) > 400000:
        mesh = mesh.simplify_quadric_decimation(400000)
    mesh.compute_vertex_normals()

    # 颜色
    tree = o3d.geometry.KDTreeFlann(pcd)
    Vs = np.asarray(mesh.vertices)
    col = np.zeros((len(Vs), 3), np.uint8)
    src_col = np.asarray(pcd.colors) * 255.0
    for i in range(len(Vs)):
        _, idx, _ = tree.search_knn_vector_3d(Vs[i], 1)
        col[i] = np.clip(src_col[idx[0]], 0, 255).astype(np.uint8)

    out = ROOT / "data" / "meshes" / f"{name}_smooth.ply"
    plyio.write_ply(out, np.asarray(mesh.vertices, np.float32), col,
                    np.asarray(mesh.triangles, np.uint32),
                    np.asarray(mesh.vertex_normals, np.float32))
    print(f"[输出] {out}  {out.stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
