"""无数据集自测: 用已知单应把一张合成纹理图变换成第二张, 再反解回来。

作用:
    1. 在没有下载完 TUM 数据时也能验证 DLT / RANSAC / 配准整条链路
    2. 给出可复现的正确性证据(估计出的 H 与真值 H 的角点误差), 可写进报告

运行: python -m dip.selftest
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from dip import features, homography, match, register, viz

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "selftest"


def make_scene(w: int = 800, h: int = 600, seed: int = 7) -> np.ndarray:
    """一张有足够角点和纹理的"虚拟墙": 底色 + 随机多边形 + 网格 + 文字。"""
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), 210, np.uint8)
    for _ in range(260):
        c = tuple(int(v) for v in rng.integers(20, 230, 3))
        p = rng.integers([0, 0], [w, h], size=(3, 2))
        cv2.fillPoly(img, [p.astype(np.int32)], c, cv2.LINE_AA)
    for x in range(0, w, 80):
        cv2.line(img, (x, 0), (x, h), (40, 40, 40), 1)
    for y in range(0, h, 80):
        cv2.line(img, (0, y), (w, y), (40, 40, 40), 1)
    for i in range(6):
        cv2.putText(img, f"DIP SELFTEST {i}", (30, 60 + i * 70), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (10, 10, 10), 2, cv2.LINE_AA)
    img = cv2.GaussianBlur(img, (3, 3), 0.6)
    return img


def gt_homography(w: int, h: int) -> np.ndarray:
    """一个轻微的透视变换: 四角各挪一点。"""
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    dst = np.float32([[18, 12], [w - 30, -8], [w - 12, h - 20], [-6, h - 2]])
    return cv2.getPerspectiveTransform(src, dst)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    a = make_scene()
    h, w = a.shape[:2]
    H_gt = gt_homography(w, h)
    b = cv2.warpPerspective(a, H_gt, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)

    # H_gt 是 A -> B, 我们的管线求的是 B -> A
    results = {}
    for det in ["harris", "sift", "orb", "akaze"]:
        ga, gb = features.to_gray(a), features.to_gray(b)
        ra = features.detect(det, ga)
        rb = features.detect(det, gb)
        ms = match.match_pair(ra, rb, ratio=0.75, mutual=True)
        est = homography.ransac(ms.src_pts, ms.dst_pts, model="homography", thresh=3.0, seed=0)
        item = {"kp_a": len(ra), "kp_b": len(rb), "matches": len(ms), "ok": bool(est.ok),
                "inliers": est.n_inliers, "inlier_ratio": round(est.inlier_ratio, 4),
                "rms": round(est.rms, 3) if np.isfinite(est.rms) else None}
        if est.ok:
            H = est.model
            H3 = H if np.asarray(H).shape == (3, 3) else np.vstack([H, [0.0, 0.0, 1.0]])
            Hinv = np.linalg.inv(H3)  # B -> A 的逆是 A -> B
            Hinv = Hinv / Hinv[2, 2]
            corners = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
            err = np.linalg.norm(register.warp_corners(Hinv, (h, w)) - register.warp_corners(H_gt, (h, w)), axis=1)
            item["corner_err_px"] = round(float(err.mean()), 3)
            warped = register.warp_b_to_a(b, H3, (h, w))
            ov, cov = register.overlap(a, warped)
            item["coverage"] = round(cov, 4)
            item["ncc"] = round(register.ncc(ga, features.to_gray(warped), ov), 4)
            row_kp = viz.stack_h([
                viz._banner(viz.draw_keypoints(viz.to_gray3(a), ra.points, ra.response), f"A 关键点 {item['kp_a']}"),
                viz._banner(viz.draw_keypoints(viz.to_gray3(b), rb.points, rb.response), f"B 关键点 {item['kp_b']}"),
            ])
            row_match = viz._banner(
                viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, est.mask, max_lines=100), "匹配: 绿=内点 红=外点")
            row_reg = viz._banner(
                viz.draw_quad(register.checker_overlay(a, warped, 32), register.warp_corners(H3, (h, w))),
                f"棋盘格配准: 内点 {est.n_inliers} RMS {est.rms:.2f}px 角点误差 {item['corner_err_px']}px NCC {item['ncc']}")
            viz.save(OUT / f"reg_{det}.png",
                     viz.stack_v([viz.fit_width(row_kp, 1100), viz.fit_width(row_match, 1100), viz.fit_width(row_reg, 1100)]))
        results[det] = item
        print(f"{det:>7}: kp {item['kp_a']}/{item['kp_b']}  match {item['matches']:>4}  "
              f"inlier {item['inliers']:>4} ({item['inlier_ratio']*100:5.1f}%)  "
              f"RMS {item['rms']}  角点误差 {item.get('corner_err_px')}  NCC {item.get('ncc')}")

    viz.save(OUT / "00_input.png", viz.stack_h([viz.fit_width(a, 620), viz.fit_width(b, 620)]))
    good = [k for k, v in results.items() if v["ok"] and (v.get("corner_err_px") or 99) < 3.0]
    print(f"\n通过(<3px)的检测器: {good or '无'}")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
