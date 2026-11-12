"""下载并解压 TUM RGB-D 序列。

用法:
    python scripts/fetch_tum.py fr1_xyz [fr1_desk ...]

序列名映射到官方 tgz 地址, 下载到 data/_raw/, 解压到 data/tum/<name>/。
已存在则跳过, 支持断点续传(简单的 Range 请求)。
"""
from __future__ import annotations

import os
import ssl
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "_raw"
TUM = ROOT / "data" / "tum"

BASE = "https://cvg.cit.tum.de/rgbd/dataset"
SEQ = {
    "fr1_xyz": f"{BASE}/freiburg1/rgbd_dataset_freiburg1_xyz.tgz",
    "fr1_desk": f"{BASE}/freiburg1/rgbd_dataset_freiburg1_desk.tgz",
    "fr1_room": f"{BASE}/freiburg1/rgbd_dataset_freiburg1_room.tgz",
    "fr2_xyz": f"{BASE}/freiburg2/rgbd_dataset_freiburg2_xyz.tgz",
    "fr3_office": f"{BASE}/freiburg3/rgbd_dataset_freiburg3_long_office_household.tgz",
}


def ssl_ctx() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl._create_unverified_context()


def download(url: str, dst: Path) -> None:
    ctx = ssl_ctx()
    if dst.exists():
        have = dst.stat().st_size
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"})
        try:
            resp = urllib.request.urlopen(req, timeout=60, context=ctx)
        except Exception:
            have, req, resp = 0, urllib.request.Request(url), urllib.request.urlopen(
                urllib.request.Request(url), timeout=60, context=ctx
            )
        total = have + int(resp.headers.get("Content-Length", 0))
        mode = "ab" if have else "wb"
    else:
        req = urllib.request.Request(url)
        resp = urllib.request.urlopen(req, timeout=60, context=ctx)
        total, have, mode = int(resp.headers["Content-Length"]), 0, "wb"

    dst.parent.mkdir(parents=True, exist_ok=True)
    t0, last = time.time(), 0.0
    with open(dst, mode) as f:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            have += len(chunk)
            now = time.time()
            if now - last > 5:
                last = now
                rate = have / max(now - t0, 1e-6) / 1e6
                pct = 100 * have / total if total else 0
                print(
                    f"  {have/1e6:7.1f}/{total/1e6:7.1f} MB  {pct:5.1f}%  {rate:5.1f} MB/s",
                    flush=True,
                )


def main(argv: list[str]) -> int:
    names = argv[1:] or ["fr1_xyz"]
    for name in names:
        if name not in SEQ:
            print(f"未知序列 {name}, 可选: {', '.join(SEQ)}")
            return 2
        tgz = RAW / f"{name}.tgz"
        out = TUM / name
        if (out / "rgb").is_dir() and any((out / "rgb").iterdir()):
            print(f"[skip] {name} 已解压: {out}")
            continue
        print(f"[get ] {name} -> {tgz}")
        download(SEQ[name], tgz)
        print(f"[tar ] 解压 {tgz.name} ({tgz.stat().st_size/1e6:.0f} MB)")
        out.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tgz, "r:gz") as tf:
            prefix = None
            for m in tf.getmembers():
                prefix = m.name.split("/")[0]
                break
            tf.extractall(RAW, filter="data")
        # 官方包解压后是 <prefix>/rgb 等目录, 平移成 data/tum/<name>
        src = RAW / prefix
        if src.exists() and src != out:
            for item in src.iterdir():
                target = out / item.name
                if target.exists():
                    continue
                item.rename(target)
            try:
                src.rmdir()
            except OSError:
                pass
        print(f"[ok  ] {name}: rgb={len(list((out/'rgb').glob('*.png')))} 帧")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
