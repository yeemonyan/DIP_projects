"""对着 COLMAP 稠密点云重新做泊松网格：法线一致化 + 密度裁剪，尽量只留物体表面。

COLMAP 的 poisson_mesher 是对整段场景（含桌面/背景）做的，背景点会把曲面撕碎。
这里用 Open3D 重做：先做一致朝向的法线，再按密度裁剪掉稀疏区域。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import open3d as o3d

from dip import plyio


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "obj_fused.ply"
    depth = int(sys.argv[2]) if len(sys.argv) > 2 else 9
    keep_ratio = float(sys.argv[3]) if len(sys.argv) > 3 else 0.35

    src = ROOT / "data" / "meshes" / name
    out = ROOT / "data" / "meshes" / f"{Path(name).stem}_poisson.ply"
    t0 = time.time()

    d = plyio.read_ply(src)
    V = d["vertices"].astype(np.float64)
    C = d["colors"] if d["colors"] is not None else np.full((len(V), 3), 190, np.uint8)
    print(f"[读入] {name}: {len(V):,} 点")

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(V)
    pcd.colors = o3d.utility.Vector3dVector(C / 255.0)

    # 一致朝向的法线（比朝向某个点更稳，适合环绕拍摄的物体）
    pcd.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=0.02, max_nn=30))
    try:
        pcd.orient_normals_consistent_tangent_plane(30)
        orient = "consistent_tangent_plane"
    except Exception:
        pcd.orient_normals_towards_camera_location(np.zeros(3))
        orient = "towards_camera"
    print(f"[法线] {orient}")

    mesh, dens = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=depth)
    dens = np.asarray(dens)
    keep = dens > np.quantile(dens, 1.0 - keep_ratio)     # 只保留密度最高的一部分
    mesh.remove_vertices_by_mask(~keep)
    print(f"[泊松] depth={depth} 顶点 {len(mesh.vertices):,} 面 {len(mesh.triangles):,}"
          f"（裁掉 {int((~keep).sum()):,} 个低密度顶点）")

    if len(mesh.triangles) > 250000:
        mesh = mesh.simplify_quadric_decimation(250000)
        print(f"[简化] 面 {len(mesh.triangles):,}")

    mesh.compute_vertex_normals()

    # 颜色：从原点云取最近点
    tree = o3d.geometry.KDTreeFlann(pcd)
    Vs = np.asarray(mesh.vertices)
    colors = np.zeros((len(Vs), 3), np.uint8)
    src_col = np.asarray(pcd.colors) * 255.0
    for i in range(len(Vs)):
        _, idx, _ = tree.search_knn_vector_3d(Vs[i], 1)
        colors[i] = np.clip(src_col[idx[0]], 0, 255).astype(np.uint8)

    plyio.write_ply(out, np.asarray(mesh.vertices, np.float32), colors,
                    np.asarray(mesh.triangles, np.uint32),
                    np.asarray(mesh.vertex_normals, np.float32))
    print(f"[输出] {out}  {out.stat().st_size/1e6:.1f} MB  用时 {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
