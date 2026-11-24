"""调试 TSDF 融合：检查深度数据与位姿方向。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import open3d as o3d

from dip import recon as recon_mod
from dip.tum import TUMSequence


def main() -> int:
    seq = TUMSequence("data/tum/fr1_room")
    res = recon_mod.reconstruct(seq, count=20, stride=2, voxel=0.008, max_depth=3.0)
    f = res.frames[0]
    d = f["depth"]
    print("深度 dtype", d.dtype, "范围", float(np.nanmin(d)), float(np.nanmax(d)))
    print("有效深度像素", int(((d > 0.3) & (d < 3.0)).sum()), "/", d.size)
    print("图像尺寸", f["img"].shape, "内参\n", res.K)

    T = res.poses[0]
    print("T[0] 前两行:\n", np.round(T[:2], 3))

    H, W = d.shape[:2]
    intr = o3d.camera.PinholeCameraIntrinsic(W, H, res.K[0, 0], res.K[1, 1], res.K[0, 2], res.K[1, 2])

    def build(extrinsic, tag):
        vol = o3d.pipelines.integration.ScalableTSDFVolume(
            voxel_length=0.01, sdf_trunc=0.04,
            color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
        n = 0
        for fr, P in zip(res.frames[:10], res.poses[:10]):
            rgb = cv2.cvtColor(fr["img"], cv2.COLOR_BGR2RGB)
            dm = np.where((fr["depth"] > 0.3) & (fr["depth"] < 3.0), fr["depth"] * 1000.0, 0).astype(np.uint16)
            rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
                o3d.geometry.Image(rgb), o3d.geometry.Image(dm),
                depth_scale=1000.0, depth_trunc=3.0, convert_rgb_to_intensity=False)
            ext = np.linalg.inv(P) if extrinsic == "inv" else P
            vol.integrate(rgbd, intr, ext)
            n += 1
        mesh = vol.extract_triangle_mesh()
        print(f"[{tag}] 帧 {n}  -> 顶点 {len(mesh.vertices)} 面 {len(mesh.triangles)}")

    # 先验证 RGBD 本身能不能变成点云
    fr = res.frames[0]
    rgb = cv2.cvtColor(fr["img"], cv2.COLOR_BGR2RGB)
    dm = np.where((fr["depth"] > 0.3) & (fr["depth"] < 3.0), fr["depth"] * 1000.0, 0).astype(np.uint16)
    rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
        o3d.geometry.Image(rgb), o3d.geometry.Image(dm),
        depth_scale=1000.0, depth_trunc=3.0, convert_rgb_to_intensity=False)
    dep = np.asarray(rgbd.depth)
    print("rgbd.depth 有效像素", int((dep > 0).sum()), "范围", float(dep[dep > 0].min()) if (dep > 0).any() else 0, float(dep.max()))
    pc = o3d.geometry.PointCloud.create_from_rgbd_image(rgbd, intr, np.eye(4))
    print("单帧点云点数", len(pc.points))

    build("inv", "world->camera = inv(T)")
    build("raw", "直接用 T")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
