"""深度图直接构网的试跑与预览。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2

from dip import mesh as mesh_mod
from dip import recon as recon_mod
from dip.tum import TUMSequence
from scripts.mesh_test import render_mesh


def main() -> int:
    seq_name = sys.argv[1] if len(sys.argv) > 1 else "fr1_room"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    stride = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    max_depth = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0

    seq = TUMSequence(f"data/tum/{seq_name}")
    t0 = time.time()
    res = recon_mod.reconstruct(seq, count=count, stride=2, voxel=0.008, max_depth=max_depth)
    t1 = time.time()
    m = mesh_mod.depth_mesh(res.frames, res.poses, res.K, stride=stride, max_depth=max_depth,
                            max_frames=count)
    print(f"[depthmesh] 顶点 {m.n_vertices}  面 {m.n_faces}  用时 {time.time()-t1:.1f}s")

    out = ROOT / "out" / "mesh_test"
    out.mkdir(parents=True, exist_ok=True)
    mesh_mod.save_obj(out / f"{seq_name}_depthmesh.obj", m)
    imgs = [render_mesh(m, az=az, el=el) for az, el in [(25, 18), (110, 18), (25, -30)]]
    cv2.imwrite(str(out / f"{seq_name}_depthmesh.png"), np.hstack(imgs))
    print(f"[done] {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
