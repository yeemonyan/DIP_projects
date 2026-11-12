"""从 HuggingFace 镜像按帧下载 TUM RGB-D 序列(只取需要的帧, 不必下 448MB 的整包)。

用法:
    python scripts/fetch_tum_hf.py --seq rgbd_dataset_freiburg1_desk --start 0 --count 200

镜像: https://hf-mirror.com/datasets/voviktyl/TUM_RGBD-SLAM
产出: data/tum/<短名>/{rgb.txt, groundtruth.txt, depth.txt, rgb/*.png}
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
BASE = "https://hf-mirror.com/datasets/voviktyl/TUM_RGBD-SLAM/resolve/main"
SHORT = {
    "rgbd_dataset_freiburg1_desk": "fr1_desk",
    "rgbd_dataset_freiburg1_desk2": "fr1_desk2",
    "rgbd_dataset_freiburg1_room": "fr1_room",
    "rgbd_dataset_freiburg2_xyz": "fr2_xyz",
    "rgbd_dataset_freiburg3_long_office_household": "fr3_office",
}
CTX = ssl._create_unverified_context()


def get(url: str, retries: int = 3, timeout: int = 40) -> bytes:
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=timeout, context=CTX) as r:
                return r.read()
        except Exception as e:  # 网络抖动重试
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"下载失败 {url}: {last}")


def get_json(url: str):
    return json.loads(get(url).decode("utf-8"))


def download_frame(seq: str, rel: str, dst: Path) -> int:
    if dst.exists() and dst.stat().st_size > 0:
        return 0
    data = get(f"{BASE}/{seq}/{rel}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return len(data)


API = "https://hf-mirror.com/api/datasets/voviktyl/TUM_RGBD-SLAM/tree/main"


def list_rgb(seq: str) -> list[str]:
    """列 rgb/ 下的文件名(按时间戳排序)。rgb.txt 在该镜像上会 403, 故走目录 API。"""
    url = f"{API}/{seq}/rgb"
    entries = json.loads(get(url).decode("utf-8"))
    names = sorted(e["path"].rsplit("/", 1)[-1] for e in entries if e.get("type") == "file")
    return names


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", default="rgbd_dataset_freiburg1_desk")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    seq = args.seq
    out = args.out or ROOT / "data" / "tum" / SHORT.get(seq, seq.replace("rgbd_dataset_", ""))
    out.mkdir(parents=True, exist_ok=True)

    # 1) 帧列表: 优先 rgb.txt, 失败则用目录 API
    txt = out / "rgb.txt"
    names: list[str] = []
    if txt.exists() and txt.stat().st_size > 0:
        names = sorted(l.split()[1].rsplit("/", 1)[-1]
                       for l in txt.read_text(encoding="utf-8", errors="ignore").splitlines()
                       if l.strip() and not l.startswith("#"))
    if not names:
        names = list_rgb(seq)
        txt.write_text("".join(f"{n[:-4]}\trgb/{n}\n" for n in names), encoding="utf-8")
    total = len(names)
    print(f"[info] {seq}: 共 {total} 帧")

    # 2) groundtruth(可选, 403 时跳过)
    for name in ("groundtruth.txt", "depth.txt"):
        dst = out / name
        if dst.exists() and dst.stat().st_size > 0:
            continue
        try:
            dst.write_bytes(get(f"{BASE}/{seq}/{name}"))
            print(f"[idx ] {name}")
        except Exception as e:
            print(f"[warn] {name} 跳过 ({str(e)[:60]})")

    end = min(args.start + args.count, total)
    rels = [f"rgb/{n}" for n in names[args.start:end]]
    print(f"[get ] 帧 {args.start}..{end-1} 共 {len(rels)} 张, workers={args.workers}")

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(download_frame, seq, rel, out / rel): rel for rel in rels}
        for fut in as_completed(futs):
            done += 1
            try:
                fut.result()
            except Exception as e:
                print(f"[err ] {futs[fut]}: {str(e)[:80]}")
            if done % 20 == 0 or done == len(rels):
                dt = time.time() - t0
                print(f"  {done}/{len(rels)}  {dt:5.0f}s  {done/max(dt,1e-6):4.2f} 帧/s", flush=True)

    have = len(list((out / "rgb").glob("*.png")))
    print(f"[ok  ] {out}  rgb 帧数={have}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
