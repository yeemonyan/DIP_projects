"""点云 → 三角网格（泊松表面重建）。

用 MeshLab 的 screened Poisson 实现（pymeshlab 自带）：
    1. 估计点云法线（泊松重建必须要有法线）
    2. 泊松重建得到闭合曲面
    3. 把点云颜色迁移到网格顶点
    4. 二次误差简化到可控面数，便于浏览器渲染

输出的顶点/法线/颜色/索引可直接喂给 three.js。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Mesh:
    vertices: np.ndarray      # (V,3) float32
    faces: np.ndarray         # (F,3) uint32
    normals: np.ndarray       # (V,3) float32
    colors: np.ndarray        # (V,3) uint8

    @property
    def n_vertices(self) -> int:
        return len(self.vertices)

    @property
    def n_faces(self) -> int:
        return len(self.faces)


def depth_mesh(
    frames: list,
    poses: list,
    K: np.ndarray,
    stride: int = 5,
    min_depth: float = 0.3,
    max_depth: float = 3.0,
    max_frames: int = 40,
) -> Mesh:
    """直接由深度图连三角面（每帧的深度图本身就是规则网格）。

    相比泊松/TSDF：不假设闭合曲面，几何忠实于原始深度，边缘不会"鼓包"。
    代价是顶点不跨帧共享，面数偏大——用 stride 控制密度即可。
    """
    H, W = frames[0]["depth"].shape[:2]
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]

    vs, fs, cs = [], [], []
    base = 0
    for f, T in list(zip(frames, poses))[:max_frames]:
        d = f["depth"]
        img = f["img"]
        vv, uu = np.meshgrid(np.arange(0, H, stride), np.arange(0, W, stride), indexing="ij")
        z = d[vv, uu]
        valid = (z > min_depth) & (z < max_depth)

        # 顶点（相机系 -> 世界系）
        zc = np.where(valid, z, 0.0)
        Xc = np.stack([(uu - cx) / fx * zc, (vv - cy) / fy * zc, zc], axis=-1).reshape(-1, 3)
        Xw = (T[:3, :3] @ Xc.T).T + T[:3, 3]
        n_here = len(Xw)
        vs.append(Xw.astype(np.float32))
        cs.append(img[vv, uu].reshape(-1, 3)[:, ::-1].astype(np.uint8))   # BGR->RGB

        # 索引：invalid 用 -1 占位
        idx = np.arange(n_here, dtype=np.int64).reshape(vv.shape)
        idx = np.where(valid, idx + base, -1)

        a = idx[:-1, :-1]; b = idx[:-1, 1:]; c = idx[1:, :-1]; e = idx[1:, 1:]
        ok = (a >= 0) & (b >= 0) & (c >= 0) & (e >= 0)

        # 深度突变的四邻域不连线: 否则物体会被拉出长长的"尖刺"
        za, zb, zc_, ze = (z[:-1, :-1], z[:-1, 1:], z[1:, :-1], z[1:, 1:])
        quad = np.stack([za, zb, zc_, ze], axis=-1)
        zmax = quad.max(axis=-1)
        zmin = quad.min(axis=-1)
        cont = (zmax - zmin) < np.maximum(0.02, 0.02 * zmax)   # 2cm 或 2% 相对阈值
        ok &= cont

        tri1 = np.stack([a[ok], b[ok], e[ok]], axis=1)
        tri2 = np.stack([a[ok], e[ok], c[ok]], axis=1)
        fs.append(np.vstack([tri1, tri2]).astype(np.uint32))
        base += n_here

    V = np.vstack(vs)
    C = np.vstack(cs)
    F = np.vstack(fs)
    N = _vertex_normals(V, F)
    return Mesh(V, F, N, C)


def poisson_o3d(
    pts: np.ndarray,
    cols: np.ndarray,
    depth: int = 9,
    target_faces: int = 150000,
    normal_radius: float = 0.05,
    camera_hint=None,
    trim_quantile: float = 0.04,
) -> Mesh:
    """Open3D 泊松重建（先统一法线朝向相机，避免出现"鼓包"）。

    关键点：泊松要求法线一致朝外。原始的估计法线方向是随机的，
    必须先 orient_normals_towards_camera_location，否则重建会变成一堆气泡。
    """
    import open3d as o3d

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(np.asarray(pts, np.float64))
    pcd.colors = o3d.utility.Vector3dVector(np.asarray(cols, np.float64) / 255.0)
    pcd.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=normal_radius, max_nn=30))
    cam = np.zeros(3) if camera_hint is None else np.asarray(camera_hint, np.float64)
    pcd.orient_normals_towards_camera_location(cam)

    mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=int(depth))
    dens = np.asarray(densities)
    if trim_quantile > 0 and len(dens):
        keep = dens > np.quantile(dens, trim_quantile)
        mesh.remove_vertices_by_mask(~keep)

    if target_faces and len(mesh.triangles) > target_faces:
        mesh = mesh.simplify_quadric_decimation(int(target_faces))

    V = np.asarray(mesh.vertices, dtype=np.float32)
    F = np.asarray(mesh.triangles, dtype=np.uint32)
    mesh.compute_vertex_normals()
    N = np.asarray(mesh.vertex_normals, dtype=np.float32)

    # 顶点颜色：从原点云取最近点
    tree = o3d.geometry.KDTreeFlann(pcd)
    src = np.asarray(pcd.colors)
    C = np.full((len(V), 3), 190, np.uint8)
    for i in range(len(V)):
        _, idx, _ = tree.search_knn_vector_3d(V[i].astype(np.float64), 1)
        C[i] = np.clip(src[idx[0]] * 255.0, 0, 255).astype(np.uint8)

    return Mesh(V, F, N, C)


def tsdf_mesh(
    frames: list,
    poses: list,
    K: np.ndarray,
    voxel: float = 0.01,
    sdf_trunc: float = 0.04,
    min_depth: float = 0.3,
    max_depth: float = 3.0,
    target_faces: int = 150000,
) -> Mesh:
    """用 TSDF 融合 RGB-D 帧，得到带颜色的三角网格。

    相比"先把各帧点云拼成点云再泊松重建"，TSDF 是 RGB-D 的标准做法：
    深度图是规则网格，投影式融合天然闭合、表面连续，不会出现泊松那种鼓包。
    """
    import cv2
    import open3d as o3d

    H, W = frames[0]["depth"].shape[:2]
    intr = o3d.camera.PinholeCameraIntrinsic(W, H, float(K[0, 0]), float(K[1, 1]), float(K[0, 2]), float(K[1, 2]))
    vol = o3d.pipelines.integration.ScalableTSDFVolume(
        voxel_length=float(voxel),
        sdf_trunc=float(sdf_trunc),
        color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8,
    )

    for f, T in zip(frames, poses):
        rgb = cv2.cvtColor(f["img"], cv2.COLOR_BGR2RGB)
        d = f["depth"]
        d_mm = np.where((d > min_depth) & (d < max_depth), d * 1000.0, 0.0).astype(np.uint16)
        rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
            o3d.geometry.Image(rgb), o3d.geometry.Image(d_mm),
            depth_scale=1000.0, depth_trunc=float(max_depth), convert_rgb_to_intensity=False,
        )
        vol.integrate(rgbd, intr, np.linalg.inv(T))   # Open3D 要 world->camera

    mesh = vol.extract_triangle_mesh()
    mesh.compute_vertex_normals()
    if target_faces and len(mesh.triangles) > target_faces:
        mesh = mesh.simplify_quadric_decimation(int(target_faces))
        mesh.compute_vertex_normals()

    V = np.asarray(mesh.vertices, dtype=np.float32)
    F = np.asarray(mesh.triangles, dtype=np.uint32)
    N = np.asarray(mesh.vertex_normals, dtype=np.float32)
    C = np.clip(np.asarray(mesh.vertex_colors) * 255.0, 0, 255).astype(np.uint8)
    return Mesh(V, F, N, C)


def poisson_mesh(
    pts: np.ndarray,
    cols: np.ndarray,
    depth: int = 9,
    target_faces: int = 120000,
    normal_k: int = 20,
    threads: int = 8,
) -> Mesh:
    """从点云重建网格。

    depth        : 泊松八叉树深度，越大越细（8–10 一般够用），内存与时间随之上升
    target_faces : 简化后的面数上限，浏览器端控制在 20 万以内比较稳
    """
    import pymeshlab

    pts = np.asarray(pts, dtype=np.float64)
    rgba = np.ones((len(pts), 4), dtype=np.float64)          # pymeshlab 的颜色需要 RGBA
    rgba[:, :3] = np.asarray(cols, dtype=np.float64)[:, :3] / 255.0

    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(vertex_matrix=pts, v_color_matrix=rgba), "cloud")

    # 1) 法线
    ms.compute_normal_for_point_clouds(k=normal_k, smoothiter=2)

    # 2) 泊松重建
    ms.generate_surface_reconstruction_screened_poisson(
        depth=depth, samplespernode=1.5, preclean=True, threads=threads
    )

    # 3) 颜色迁移（失败则保留灰白，不影响几何）
    try:
        ms.transfer_attributes_per_vertex(sourcemesh="cloud", targetmesh="Mesh")
    except Exception:
        pass

    # 4) 简化
    if target_faces and ms.current_mesh().face_number() > target_faces:
        ms.meshing_decimation_quadric_edge_collapse(
            targetfacenum=int(target_faces), preserveboundary=True
        )

    m = ms.current_mesh()
    V = np.asarray(m.vertex_matrix(), dtype=np.float32)
    F = np.asarray(m.face_matrix(), dtype=np.uint32)
    try:
        N = np.asarray(m.vertex_normal_matrix(), dtype=np.float32)
    except Exception:
        N = _vertex_normals(V, F)
    try:
        C = np.clip(np.asarray(m.vertex_color_matrix())[:, :3] * 255.0, 0, 255).astype(np.uint8)
    except Exception:
        C = np.full((len(V), 3), 190, np.uint8)

    return Mesh(V, F, N, C)


def _vertex_normals(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    """按面法线累加求顶点法线（渲染需要）。"""
    n = np.zeros_like(V, dtype=np.float32)
    if len(F) == 0:
        return n
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    fn = np.cross(b - a, c - a)
    for k in range(3):
        np.add.at(n, F[:, k], fn)
    norm = np.linalg.norm(n, axis=1, keepdims=True)
    norm[norm == 0] = 1.0
    return (n / norm).astype(np.float32)


def save_obj(path, mesh: Mesh) -> None:
    """导出 OBJ（含顶点色），可用 MeshLab / Blender 打开。"""
    with open(path, "w", encoding="utf-8") as f:
        f.write("# point-cloud mesh\n")
        for (x, y, z), (r, g, b) in zip(mesh.vertices, mesh.colors):
            f.write(f"v {x:.6f} {y:.6f} {z:.6f} {r/255:.4f} {g/255:.4f} {b/255:.4f}\n")
        for (a, b, c) in mesh.faces:
            f.write(f"f {a+1} {b+1} {c+1}\n")
