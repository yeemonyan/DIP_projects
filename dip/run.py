"""命令行入口: 单对图像配准 / 序列扫描。

用法:
    python -m dip.run --seq data/tum/fr1_xyz --gap 30
    python -m dip.run --seq data/tum/fr1_xyz --gap 30 --detector orb --model affine
    python -m dip.run --img-a a.jpg --img-b b.jpg --out out/pair
    python -m dip.run --seq data/tum/fr1_xyz --sweep 1,5,10,20,30,50,80
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

from dip import features, homography, match, register, viz
from dip.tum import TUMSequence, load_pair

ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
def pipeline(a: np.ndarray, b: np.ndarray, detector: str, model: str, ratio: float,
             thresh: float, seed: int, affine_min: int = 3) -> dict:
    """执行一遍检测 -> 匹配 -> 鲁棒估计。a 为参考帧, b 为待配准帧。"""
    t = {}
    ga, gb = features.to_gray(a), features.to_gray(b)

    t0 = time.perf_counter()
    ra = features.detect(detector, ga)
    rb = features.detect(detector, gb)
    t["detect_ms"] = (time.perf_counter() - t0) * 1e3

    t0 = time.perf_counter()
    ms = match.match_pair(ra, rb, ratio=ratio, mutual=True)
    t["match_ms"] = (time.perf_counter() - t0) * 1e3

    t0 = time.perf_counter()
    est = homography.ransac(ms.src_pts, ms.dst_pts, model=model, thresh=thresh, seed=seed,
                            min_inliers=max(8, affine_min + 5))
    t["ransac_ms"] = (time.perf_counter() - t0) * 1e3

    # 不用 RANSAC 的最小二乘基线(全部匹配点), 用于"剔误前后"对比
    H_all = None
    if len(ms) >= 4:
        H_all = homography.dlt_homography(ms.src_pts, ms.dst_pts) if model == "homography" \
            else homography.dlt_affine(ms.src_pts, ms.dst_pts)

    return {
        "res_a": ra, "res_b": rb, "matches": ms, "est": est, "H_all": H_all, "time": t,
    }


def warp_and_score(a: np.ndarray, b: np.ndarray, H, shape_a) -> dict:
    if H is None:
        return {"cc": None, "coverage": 0.0, "ncc": float("nan"), "warped": None}
    H3 = np.vstack([H, [0.0, 0.0, 1.0]]) if np.asarray(H).shape == (2, 3) else np.asarray(H)
    try:
        warped = register.warp_b_to_a(b, H3, shape_a)
    except cv2.error:
        return {"cc": None, "coverage": 0.0, "ncc": float("nan"), "warped": None}
    m, cov = register.overlap(a, warped)
    ga = features.to_gray(a)
    gw = features.to_gray(warped)
    return {"cc": m, "coverage": cov, "ncc": register.ncc(ga, gw, m), "warped": warped}


def render(a, b, r, gap: int | None, detector: str, model: str, out: Path, max_lines: int = 60) -> None:
    ra, rb, ms, est = r["res_a"], r["res_b"], r["matches"], r["est"]
    H = est.model if est.ok else None
    H3 = None if H is None else (np.vstack([H, [0.0, 0.0, 1.0]]) if np.asarray(H).shape == (2, 3) else H)

    # 01 关键点
    ka = viz.draw_keypoints(viz.to_gray3(a), ra.points, ra.response)
    kb = viz.draw_keypoints(viz.to_gray3(b), rb.points, rb.response)
    ka = viz._banner(ka, f"A 参考帧  关键点 {len(ra)}   检测器 {detector}")
    kb = viz._banner(kb, f"B 待配准帧  关键点 {len(rb)}   帧间隔 {gap if gap else '-'}")
    kp = viz.stack_h([viz.fit_width(ka, 640), viz.fit_width(kb, 640)])
    viz.save(out / "01_keypoints.png", kp)

    # 02 原始匹配
    raw = viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, mask=None, max_lines=max_lines, width_each=640)
    raw = viz._banner(raw, f"初始匹配 {len(ms)} 对(比值检验 + 交叉验证, ratio={r.get('ratio', '-')})")
    viz.save(out / "02_matches_raw.png", raw)

    # 03 RANSAC 后: 内点绿 / 外点红
    masked = viz.match_canvas(a, b, ms.src_pts, ms.dst_pts, mask=est.mask, max_lines=max_lines, width_each=640)
    tag = f"RANSAC 后  内点 {est.n_inliers}/{len(ms)}  内点率 {est.inlier_ratio*100:.1f}%  RMS {est.rms:.2f}px"
    masked = viz._banner(masked, tag)
    viz.save(out / "03_matches_ransac.png", masked)

    # 04 配准结果
    if H3 is not None:
        after = warp_and_score(a, b, H3, a.shape[:2])
        chk = register.checker_overlay(a, after["warped"], tile=32)
        alpha = register.alpha_overlay(a, after["warped"], 0.5)
        corners = register.warp_corners(H3, b.shape[:2])
        q1 = viz.draw_quad(chk, corners)
        q2 = viz.draw_quad(alpha, corners)
        q1 = viz._banner(q1, "棋盘格叠加: 对齐良好时方格连续")
        q2 = viz._banner(q2, "半透明叠加 + B 的边界框")
        viz.save(out / "04_registration.png", viz.stack_h([viz.fit_width(q1, 640), viz.fit_width(q2, 640)]))

        if r["H_all"] is not None:
            before = warp_and_score(a, b, r["H_all"], a.shape[:2])
            if before["warped"] is not None:
                b1 = viz._banner(viz.draw_quad(before["warped"], corners, color=(0, 0, 255)),
                                 f"剔除前: 全部匹配点直接最小二乘  NCC={before['ncc']:.3f}")
                b2 = viz._banner(viz.draw_quad(after["warped"], corners),
                                 f"剔除后: RANSAC 内点重估      NCC={after['ncc']:.3f}")
                viz.save(out / "05_before_after.png",
                         viz.stack_h([viz.fit_width(b1, 640), viz.fit_width(b2, 640)]))
    else:
        fail = viz._banner(viz.to_gray3(b), f"配准失败: {est.reason or '未得到有效变换'}")
        viz.save(out / "04_registration.png", fail)


# --------------------------------------------------------------------------- #
def stats_of(a, b, r, args, gap=None, pair=None) -> dict:
    est, ms, ra, rb = r["est"], r["matches"], r["res_a"], r["res_b"]
    H = est.model if est.ok else None
    if H is not None:
        after = warp_and_score(a, b, H, a.shape[:2])
        before = warp_and_score(a, b, r["H_all"], a.shape[:2]) if r["H_all"] is not None else {"ncc": float("nan"), "coverage": 0.0}
    else:
        after = {"ncc": float("nan"), "coverage": 0.0}
        before = {"ncc": float("nan"), "coverage": 0.0}

    H3 = None if H is None else (np.vstack([H, [0, 0, 1.0]]) if np.asarray(H).shape == (2, 3) else H)
    return {
        "pair": pair, "gap": gap, "detector": args.detector, "model": args.model,
        "ratio_test": args.ratio, "ransac_thresh": args.thresh,
        "kp_a": len(ra), "kp_b": len(rb), "matches": len(ms),
        "inliers": est.n_inliers, "inlier_ratio": round(est.inlier_ratio, 4),
        "rms_px": round(est.rms, 3) if np.isfinite(est.rms) else None,
        "iters": est.n_iters, "ok": bool(est.ok), "reason": est.reason,
        "cond_H": float(np.linalg.cond(H3)) if H3 is not None else None,
        "coverage": round(after.get("coverage", 0.0), 4),
        "ncc_after": None if not np.isfinite(after.get("ncc", np.nan)) else round(after["ncc"], 4),
        "ncc_before": None if not np.isfinite(before.get("ncc", np.nan)) else round(before["ncc"], 4),
        "time": {k: round(v, 2) for k, v in r["time"].items()},
        "H": None if H3 is None else np.round(H3, 8).tolist(),
    }


def _shrink(img: np.ndarray, max_width: int | None) -> np.ndarray:
    if not max_width or img.shape[1] <= max_width:
        return img
    s = max_width / img.shape[1]
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)


def run_one(seq: TUMSequence | None, img_a, img_b, args, pair=None, gap=None) -> dict:
    if seq is not None:
        i, j = pair
        a, b = load_pair(seq, i, j, max_width=args.max_width)
    else:
        a = cv2.imread(str(img_a))
        b = cv2.imread(str(img_b))
        if a is None or b is None:
            raise FileNotFoundError("读取输入图像失败")
        a = _shrink(a, args.max_width)
        b = _shrink(b, args.max_width)

    r = pipeline(a, b, args.detector, args.model, args.ratio, args.thresh, args.seed)
    r["ratio"] = args.ratio
    st = stats_of(a, b, r, args, gap=gap, pair=pair)
    return {"r": r, "a": a, "b": b, "stats": st}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="特征点检测与匹配 / 单应配准")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--seq", type=Path, help="TUM 序列目录")
    src.add_argument("--img-a", type=Path, help="参考图(配合 --img-b)")
    p.add_argument("--img-b", type=Path)
    p.add_argument("--gap", type=int, default=30, help="帧间隔(越小重叠越大)")
    p.add_argument("--index", type=int, default=0, help="起始帧号")
    p.add_argument("--detector", default="sift", choices=list(features.DETECTORS))
    p.add_argument("--model", default="homography", choices=["homography", "affine"])
    p.add_argument("--ratio", type=float, default=0.75, help="Lowe 比值检验阈值")
    p.add_argument("--thresh", type=float, default=3.0, help="RANSAC 重投影阈值(像素)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-width", type=int, default=640, help="输入图像最大宽度, 0 表示不缩放")
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--sweep", default=None, help="逗号分隔的帧间隔, 批量统计并写 CSV")
    args = p.parse_args(argv)

    if args.img_a:
        if not args.img_b:
            p.error("--img-a 需要同时给 --img-b")
        out = args.out or ROOT / "out" / "pair"
        res = run_one(None, args.img_a, args.img_b, args)
        out.mkdir(parents=True, exist_ok=True)
        render(res["a"], res["b"], res["r"], None, args.detector, args.model, out)
        (out / "stats.json").write_text(json.dumps(res["stats"], ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(res["stats"], ensure_ascii=False, indent=2))
        return 0

    seq = TUMSequence(args.seq)
    print(seq.describe())

    if args.sweep:
        gaps = [int(g) for g in args.sweep.split(",") if g.strip()]
        rows = []
        for g in gaps:
            pair = (args.index, args.index + g)
            if pair[1] >= len(seq):
                print(f"[skip] gap={g} 超出序列长度")
                continue
            res = run_one(seq, None, None, args, pair=pair, gap=g)
            row = res["stats"]
            rows.append(row)
            print(f"gap={g:>3}  kp={row['kp_a']:>4}/{row['kp_b']:<4} match={row['matches']:>4} "
                  f"inlier={row['inliers']:>4} ({row['inlier_ratio']*100:5.1f}%) rms={row['rms_px']} "
                  f"ncc={row['ncc_after']} ok={row['ok']}")
        out = args.out or ROOT / "out" / f"sweep_{seq.name}"
        out.mkdir(parents=True, exist_ok=True)
        csv = out / "sweep.csv"
        keys = ["gap", "detector", "model", "kp_a", "kp_b", "matches", "inliers", "inlier_ratio",
                "rms_px", "coverage", "ncc_after", "ncc_before", "ok", "reason"]
        with open(csv, "w", encoding="utf-8-sig", newline="") as f:
            import csv as _csv
            w = _csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for row in rows:
                w.writerow({k: row.get(k) for k in keys})
        (out / "sweep.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[done] {csv}")
        return 0

    pair = (args.index, args.index + args.gap)
    if pair[1] >= len(seq):
        p.error(f"帧号越界: {pair}, 序列共 {len(seq)} 帧")
    out = args.out or ROOT / "out" / f"{seq.name}_g{args.gap}"
    res = run_one(seq, None, None, args, pair=pair, gap=args.gap)
    out.mkdir(parents=True, exist_ok=True)
    render(res["a"], res["b"], res["r"], args.gap, args.detector, args.model, out)
    (out / "stats.json").write_text(json.dumps(res["stats"], ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res["stats"], ensure_ascii=False, indent=2))
    print(f"[done] {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
