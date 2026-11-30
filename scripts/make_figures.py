"""把界面截图裁成报告用图，并拼成对比图。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
FIG = ROOT / "docs" / "figures"

# 1400x1000 截图里画布卡片的相对范围
BOX = (0.043, 0.125, 0.736, 0.790)


def crop(name: str) -> np.ndarray:
    im = cv2.imread(str(OUT / name))
    if im is None:
        raise FileNotFoundError(name)
    h, w = im.shape[:2]
    x0, y0, x1, y1 = BOX
    return im[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]


def hstack(imgs, gap=16, width=980):
    out = []
    for im in imgs:
        s = width / im.shape[1]
        out.append(cv2.resize(im, (width, int(im.shape[0] * s)), interpolation=cv2.INTER_AREA))
    h = max(i.shape[0] for i in out)
    canvas = np.full((h, width * len(out) + gap * (len(out) - 1), 3), 255, np.uint8)
    x = 0
    for im in out:
        canvas[:im.shape[0], x:x + width] = im
        x += width + gap
    return canvas


def main() -> int:
    FIG.mkdir(parents=True, exist_ok=True)

    cv2.imwrite(str(FIG / "fig7_recon.png"), crop("fig_recon.png"))
    cv2.imwrite(str(FIG / "fig8_mesh.png"), crop("res_obj3_object.png"))
    cv2.imwrite(str(FIG / "fig10_sparse.png"),
                hstack([crop("ui_fit_model2_sparse.png"), crop("ui_model3_sparse.png")]))
    cv2.imwrite(str(FIG / "fig11_compare.png"),
                hstack([crop("res_obj3_meshed.png"), crop("res_obj3_object.png")], width=760))

    shots = OUT / "phone_samples.jpg"
    if shots.exists():
        cv2.imwrite(str(FIG / "fig9_phone.jpg"), cv2.imread(str(shots)))

    for p in sorted(FIG.glob("fig[789]*")) + sorted(FIG.glob("fig1[01]*")):
        print(f"  {p.name}  {p.stat().st_size/1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
