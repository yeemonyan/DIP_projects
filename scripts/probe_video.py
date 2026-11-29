"""诊断手机视频：清晰度分布 + 抽样帧。"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "model1a"
    path = ROOT / "data" / "phone" / f"{name}.mp4"
    out = ROOT / "out" / f"probe_{name}"
    out.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    idx, sharp, saved = 0, [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % 10 == 0:
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharp.append(float(cv2.Laplacian(g, cv2.CV_64F).var()))
        if idx % 150 == 0 and saved < 6:
            cv2.imwrite(str(out / f"f{idx:05d}.jpg"), cv2.resize(frame, (960, 540)))
            saved += 1
        idx += 1
    cap.release()

    a = np.array(sharp)
    print(f"{name}: 采样 {len(a)} 帧")
    print("  清晰度(拉普拉斯方差) 分位: ",
          {q: round(float(np.percentile(a, q)), 1) for q in (5, 25, 50, 75, 95)})
    print(f"  >60 的比例: {float((a > 60).mean()) * 100:.0f}%   >20: {float((a > 20).mean()) * 100:.0f}%")
    print(f"  样例帧: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
