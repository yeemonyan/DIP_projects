"""最小化 TSDF 测试：单帧、已知位姿，排查 integration 是否生效。"""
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
    res = recon_mod.reconstruct(seq, count=5, stride=2, voxel=0.008, max_depth=3.0)
    fr = res.frames[0]
    H, W = fr["depth"].shape[:2]
    K = res.K
    intr = o3d.camera.PinholeCameraIntrinsic(W, H, K[0, 0], K[1, 1], K[0, 2], K[1, 2])

    rgb = cv2.cvtColor(fr["img"], cv2.COLOR_BGR2RGB)
    dm = np.where((fr["depth"] > 0.3) & (fr["depth"] < 3.0), fr["depth"] * 1000.0, 0).astype(np.uint16)
    rgbd = o3d.geometry.RGBDImage.create_from_color_and_depth(
        o3d.geometry.Image(rgb), o3d.geometry.Image(dm),
        depth_scale=1000.0, depth_trunc=3.0, convert_rgb_to_intensity=False)

    for voxel, trunc in [(0.02, 0.08), (0.01, 0.04), (0.04, 0.16)]:
        vol = o3d.pipelines.integration.ScalableTSDFVolume(
            voxel_length=voxel, sdf_trunc=trunc,
            color_type=o3d.pipelines.integration.TSDFVolumeColorType.RGB8)
        vol.integrate(rgbd, intr, np.eye(4))
        pc = vol.extract_point_cloud()
        m = vol.extract_triangle_mesh()
        print(f"voxel={voxel} trunc={trunc}: 点 {len(pc.points)}  面 {len(m.triangles)}")

    # 经典 TSDFVolume（固定体素网格）
    try:
        vol2 = o3d.pipelines.integration.TSDFVolume(
            0.02, 0.08, o3d.pipelines.integration.TSDFVolumeColorType.RGB8,
            np.array([-1.5, -1.5, 0.0]), 16, 4)
        vol2.integrate(rgbd, intr, np.eye(4))
        print("经典 TSDF: 点", len(vol2.extract_point_cloud().points),
              "面", len(vol2.extract_triangle_mesh().triangles))
    except Exception as e:
        print("经典 TSDF 失败:", type(e).__name__, str(e)[:120])

    # 对照：直接解 RGBD 点云（应约 22 万点）
    pc0 = o3d.geometry.PointCloud.create_from_rgbd_image(rgbd, intr, np.eye(4))
    print("直接解算点数", len(pc0.points))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
