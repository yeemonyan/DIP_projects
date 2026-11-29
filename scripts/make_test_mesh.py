"""生成一个带面片的 PLY 用于测试模型查看器。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dip import mesh as mesh_mod
from dip import plyio, recon as recon_mod
from dip.tum import TUMSequence


def main() -> int:
    seq = TUMSequence("data/tum/fr1_room")
    res = recon_mod.reconstruct(seq, count=20, stride=2, voxel=0.008, max_depth=3.0)
    m = mesh_mod.depth_mesh(res.frames, res.poses, res.K, stride=8, max_depth=3.0, max_frames=20)
    out = ROOT / "data" / "meshes" / "room_mesh.ply"
    plyio.write_ply(out, m.vertices, m.colors, m.faces, m.normals)
    print(f"[ok] {out}  顶点 {m.n_vertices} 面 {m.n_faces}  {out.stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
