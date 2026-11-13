"""按 rgb.txt 的时间戳配对下载 TUM 深度图。

TUM 的 rgb 与 depth 由两个传感器采集, 不同步, 官方做法是"最近时间戳 + 阈值"关联
(典型阈值 0.02 s)。这里对每个彩色帧找最近的深度帧, 只下需要的那些。

用法: python scripts/fetch_tum_depth.py --seq fr1_desk --count 60
"""
from __future__ import annotations

import argparse
import json
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://hf-mirror.com/api/datasets/voviktyl/TUM_RGBD-SLAM/tree/main"
BASE = "https://hf-mirror.com/datasets/voviktyl/TUM_RGBD-SLAM/resolve/main"
FULL = {"fr1_desk": "rgbd_dataset_freiburg1_desk",
        "fr1_desk2": "rgbd_dataset_freiburg1_desk2",
        "fr1_room": "rgbd_dataset_freiburg1_room",
        "fr2_xyz": "rgbd_dataset_freiburg2_xyz",
        "fr3_office": "rgbd_dataset_freiburg3_long_office_household"}
CTX = ssl._create_unverified_context()


def get(url: str, retries: int = 3, timeout: int = 40) -> bytes:
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=timeout, context=CTX) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"下载失败 {url}: {last}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="fr1_desk")
    ap.add_argument("--count", type=int, default=60, help="从第 0 帧起配前 N 个彩色帧")
    ap.add_argument("--tol", type=float, default=0.02, help="时间戳关联阈值(秒)")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    short = args.seq.split("/")[-1]
    full = FULL.get(short, short if short.startswith("rgbd") else f"rgbd_dataset_{short}")
    out = ROOT / "data" / "tum" / short
    rgb_index = [l.split("\t") for l in (out / "rgb.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    rgb_ts = [float(a) for a, _ in rgb_index][: args.count]
    print(f"[info] {short}: 彩色帧 {len(rgb_ts)} 个待配对")

    entries = json.loads(get(f"{API}/{full}/depth").decode("utf-8"))
    depth = sorted((float(e["path"].rsplit("/", 1)[-1][:-4]), e["path"].rsplit("/", 1)[-1])
                   for e in entries if e.get("type") == "file")
    print(f"[info] 远程深度帧 {len(depth)} 个")
    dts = [t for t, _ in depth]

    import bisect

    picked = []
    miss = 0
    for t in rgb_ts:
        i = bisect.bisect_left(dts, t)
        cands = [j for j in (i - 1, i) if 0 <= j < len(depth)]
        j = min(cands, key=lambda k: abs(dts[k] - t))
        if abs(dts[j] - t) <= args.tol:
            picked.append((t, dts[j], depth[j][1]))
        else:
            miss += 1
    print(f"[info] 关联成功 {len(picked)}, 超阈值丢弃 {miss}")

    (out / "depth").mkdir(parents=True, exist_ok=True)
    (out / "depth.txt").write_text(
        "".join(f"{dt:.6f}\tdepth/{name}\n" for _, dt, name in picked), encoding="utf-8")

    todo = [(name, out / "depth" / name) for _, _, name in picked if not (out / "depth" / name).exists()]
    print(f"[get ] 需下载 {len(todo)} 张")
    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(lambda n, p: p.write_bytes(get(f"{BASE}/{full}/depth/{n}")), name, path): name
                for name, path in todo}
        for fut in as_completed(futs):
            done += 1
            try:
                fut.result()
            except Exception as e:
                print(f"[err ] {futs[fut]}: {str(e)[:70]}")
            if done % 20 == 0 or done == len(todo):
                print(f"  {done}/{len(todo)}  {time.time()-t0:5.0f}s", flush=True)

    have = len(list((out / "depth").glob("*.png")))
    print(f"[ok  ] {out/'depth'} 共 {have} 张深度图")
    return 0


if __name__ == "__main__":
    sys.exit(main())
