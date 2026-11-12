"""实验矩阵: 检测器 × 帧间隔 × 起始帧, 批量统计并出图。

用法:
    python -m dip.evaluate --seq data/tum/fr1_desk
    python -m dip.evaluate --seq data/tum/fr1_desk --gaps 1,5,10,20,30,40,60 --starts 0,40,80,120
    python -m dip.evaluate --seq data/tum/fr1_desk --ratios 0.6,0.7,0.75,0.8   # 比值阈值消融

产出(out/eval/):
    runs.csv            每一次运行的明细
    summary.csv         按 检测器×间隔 聚合(均值/标准差/成功率)
    consistency.json    自实现 DLT+RANSAC 与 cv2.findHomography 的一致性
    fig1_inlier.png ... 报告用插图
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np

from dip import chart, features, homography, match, register
from dip.tum import TUMSequence, load_pair

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DETECTORS = ["harris", "sift", "orb", "akaze"]
DEFAULT_GAPS = [1, 5, 10, 20, 30, 40, 60]


def _est_row(a, b, ra, rb, ratio, thresh, model, det, gap, start) -> dict:
    t0 = time.perf_counter()
    ms = match.match_pair(ra, rb, ratio=ratio, mutual=True)
    t_match = (time.perf_counter() - t0) * 1e3

    t0 = time.perf_counter()
    est = homography.ransac(ms.src_pts, ms.dst_pts, model=model, thresh=thresh, seed=0, min_inliers=8)
    t_ransac = (time.perf_counter() - t0) * 1e3

    ncc = None
    if est.ok:
        H3 = np.vstack([est.model, [0.0, 0.0, 1.0]]) if np.asarray(est.model).shape == (2, 3) else est.model
        warped = register.warp_b_to_a(b, H3, a.shape[:2])
        m, _ = register.overlap(a, warped)
        v = register.ncc(features.to_gray(a), features.to_gray(warped), m)
        ncc = None if not np.isfinite(v) else round(float(v), 4)

    return {
        "detector": det, "gap": gap, "start": start, "ratio": ratio, "thresh": thresh, "model": model,
        "kp_a": len(ra), "kp_b": len(rb), "matches": len(ms),
        "inliers": est.n_inliers, "inlier_ratio": round(float(est.inlier_ratio), 4),
        "rms": None if not np.isfinite(est.rms) else round(float(est.rms), 3),
        "ncc": ncc, "ok": bool(est.ok), "reason": est.reason,
        "t_match_ms": round(t_match, 2), "t_ransac_ms": round(t_ransac, 2),
    }


def run_matrix(seq, detectors, gaps, starts, ratio, thresh, model, max_width) -> list[dict]:
    cache: dict[tuple[str, int], object] = {}
    rows: list[dict] = []

    def detect(det: str, idx: int):
        key = (det, idx)
        if key not in cache:
            cache[key] = features.detect(det, features.to_gray(seq.load(idx)))
        return cache[key]

    for det in detectors:
        for gap in gaps:
            for s in starts:
                if s + gap >= len(seq):
                    continue
                a, b = load_pair(seq, s, s + gap, max_width=max_width)
                ra, rb = detect(det, s), detect(det, s + gap)
                rows.append(_est_row(a, b, ra, rb, ratio, thresh, model, det, gap, s))
    return rows


def summarize(rows: list[dict], gaps: list[int], detectors: list[str]) -> list[dict]:
    out = []
    for det in detectors:
        for gap in gaps:
            sel = [r for r in rows if r["detector"] == det and r["gap"] == gap]
            if not sel:
                continue
            ir = [r["inlier_ratio"] for r in sel]
            ncc = [r["ncc"] for r in sel if r["ncc"] is not None]
            out.append({
                "detector": det, "gap": gap, "n": len(sel),
                "matches": round(float(np.median([r["matches"] for r in sel])), 1),
                "inlier_ratio": round(float(np.median(ir)), 4),
                "inlier_ratio_std": round(float(np.std(ir)), 4),
                "ncc": round(float(np.median(ncc)), 4) if ncc else None,
                "success": round(sum(r["ok"] for r in sel) / len(sel), 3),
                # 中位数: 排除首帧冷启动(SIFT/ORB 首次调用有初始化开销)
                "t_ms": round(float(np.median([r["t_match_ms"] + r["t_ransac_ms"] for r in sel])), 2),
            })
    return out


def consistency(seq, detectors, gaps, starts, ratio, max_width, thresh=3.0) -> dict:
    """自实现单应与 cv2.findHomography 在同一批匹配上的差异。

    比较的是"图像内网格点"的位移(内插区), 而不是四角外推 —— 匹配点集中在画面一隅时,
    单应在外推区极其病态, 两个都正确的解也会差出上百像素。同时只在条件数良好的样本上统计。
    """
    res: dict[str, dict] = {}
    for det in detectors:
        diffs, inl_gap = [], []
        for gap in gaps:
            for s in starts:
                if s + gap >= len(seq):
                    continue
                a, b = load_pair(seq, s, s + gap, max_width=max_width)
                ra = features.detect(det, features.to_gray(a))
                rb = features.detect(det, features.to_gray(b))
                ms = match.match_pair(ra, rb, ratio=ratio, mutual=True)
                if len(ms) < 12:
                    continue
                est = homography.ransac(ms.src_pts, ms.dst_pts, thresh=thresh, seed=0)
                if not est.ok:
                    continue
                cmp = homography.compare_with_opencv(ms.src_pts, ms.dst_pts, thresh=thresh, seed=0)
                H2 = cmp.get("cv2_H")
                if not cmp.get("cv2_ok") or H2 is None:
                    continue
                H1 = np.vstack([est.model, [0, 0, 1.0]]) if np.asarray(est.model).shape == (2, 3) else est.model
                if np.linalg.cond(H1) > 1e5 or np.linalg.cond(H2) > 1e5:
                    continue  # 病态解不参与一致性统计
                h, w = a.shape[:2]
                gx, gy = np.meshgrid(np.linspace(0, w - 1, 17), np.linspace(0, h - 1, 13))
                grid = np.stack([gx.ravel(), gy.ravel()], axis=1)
                p1 = homography.apply_h(H1, grid)
                p2 = homography.apply_h(H2, grid)
                d = float(np.linalg.norm(p1 - p2, axis=1).mean()) / float(np.hypot(w, h))
                if np.isfinite(d):
                    diffs.append(d)
                    inl_gap.append(abs(est.n_inliers - cmp["cv2_inliers"]))
        if diffs:
            res[det] = {
                "pairs": len(diffs),
                "grid_diff_rel_median": round(float(np.median(diffs)), 5),
                "grid_diff_rel_p90": round(float(np.percentile(diffs, 90)), 5),
                "inlier_count_diff_mean": round(float(np.mean(inl_gap)), 2),
            }
    return res


def ratio_ablation(seq, ratios, gaps, starts, detectors, thresh, model, max_width) -> list[dict]:
    rows = []
    for det in detectors:
        for gap in gaps:
            for s in starts:
                if s + gap >= len(seq):
                    continue
                a, b = load_pair(seq, s, s + gap, max_width=max_width)
                ra = features.detect(det, features.to_gray(a))
                rb = features.detect(det, features.to_gray(b))
                for r in ratios:
                    row = _est_row(a, b, ra, rb, r, thresh, model, det, gap, s)
                    rows.append(row)
    return rows


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _series(summary, key):
    out = {}
    for r in summary:
        out.setdefault(r["detector"], [[], []])
        out[r["detector"]][0].append(r["gap"])
        v = r[key]
        out[r["detector"]][1].append(np.nan if v is None else v)
    return [(d, xs, ys) for d, (xs, ys) in out.items()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="实验矩阵")
    ap.add_argument("--seq", type=Path, required=True)
    ap.add_argument("--gaps", default=",".join(map(str, DEFAULT_GAPS)))
    ap.add_argument("--detectors", default=",".join(DEFAULT_DETECTORS))
    ap.add_argument("--starts", default="0,40,80,120")
    ap.add_argument("--ratios", default=None, help="给定时改跑比值阈值消融")
    ap.add_argument("--ratio", type=float, default=0.75)
    ap.add_argument("--thresh", type=float, default=3.0)
    ap.add_argument("--model", default="homography", choices=["homography", "affine"])
    ap.add_argument("--max-width", type=int, default=640)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--no-consistency", action="store_true")
    args = ap.parse_args(argv)

    seq = TUMSequence(args.seq)
    gaps = [int(g) for g in args.gaps.split(",") if g.strip()]
    dets = [d.strip() for d in args.detectors.split(",") if d.strip()]
    starts = [int(s) for s in args.starts.split(",") if s.strip()]
    out = args.out or ROOT / "out" / "eval" / seq.name
    out.mkdir(parents=True, exist_ok=True)
    print(seq.describe())

    t0 = time.time()
    # 预热: 首次调用 SIFT/ORB 有初始化开销, 不计入统计
    pts = np.random.default_rng(0).random((30, 2)) * 100
    homography.ransac(pts, pts + 4.0, thresh=3.0)
    features.detect(dets[0], features.to_gray(seq.load(0)))

    if args.ratios:
        ratios = [float(r) for r in args.ratios.split(",") if r.strip()]
        rows = ratio_ablation(seq, ratios, gaps, starts, dets, args.thresh, args.model, args.max_width)
        _write_csv(out / "ratio_runs.csv", rows)
        agg: dict[tuple[str, float], list[dict]] = {}
        for r in rows:
            agg.setdefault((r["detector"], r["ratio"]), []).append(r)
        summary = []
        for (d, rr), v in sorted(agg.items()):
            summary.append({
                "detector": d, "ratio": rr, "n": len(v),
                "matches": round(float(np.median([x["matches"] for x in v])), 1),
                "inliers": round(float(np.median([x["inliers"] for x in v])), 1),
                "inlier_ratio": round(float(np.median([x["inlier_ratio"] for x in v])), 4),
                "success": round(sum(x["ok"] for x in v) / len(v), 3),
            })
        _write_csv(out / "ratio_summary.csv", summary)
        for s in summary:
            print(f"{s['detector']:>7} ratio={s['ratio']:.2f}  match={s['matches']:>5}  "
                  f"inliers={s['inliers']:>5}  inlier_ratio={s['inlier_ratio']*100:5.1f}%  "
                  f"ok={s['success']*100:3.0f}%")
        # 内点数量 vs 阈值: 放宽阈值会放入更多坏匹配, 但内点数先升后降, 拐点即合适阈值
        ser = []
        for det in dets:
            sub = [s for s in summary if s["detector"] == det]
            if sub:
                ser.append((det, [s["ratio"] for s in sub], [s["inliers"] for s in sub]))
        if ser:
            chart.line_chart(ser, out / "fig6_ratio.png", "Lowe 比值阈值对 RANSAC 内点数量的影响",
                             "比值检验阈值", "内点数(中位数)", show_values=False)
        print(f"[done] {out/'ratio_summary.csv'}")
        return 0

    rows = run_matrix(seq, dets, gaps, starts, args.ratio, args.thresh, args.model, args.max_width)
    summary = summarize(rows, gaps, dets)
    _write_csv(out / "runs.csv", rows)
    _write_csv(out / "summary.csv", summary)

    for s in summary:
        ncc = "-" if s["ncc"] is None else f"{s['ncc']:.3f}"
        print(f"{s['detector']:>7} gap={s['gap']:>2}  match={s['matches']:>5}  "
              f"inlier={s['inlier_ratio']*100:5.1f}%±{s['inlier_ratio_std']*100:4.1f}  "
              f"ncc={ncc:>5}  ok={s['success']*100:3.0f}%  t={s['t_ms']:5.0f}ms")

    # 图
    chart.line_chart(_series(summary, "inlier_ratio"),
                     out / "fig1_inlier_ratio.png", "内点率随帧间隔的变化",
                     "帧间隔 gap(帧)", "内点率", ylim=(0, 1.05), value_fmt="{:.2f}")
    chart.line_chart(_series(summary, "matches"),
                     out / "fig2_matches.png", "匹配数量随帧间隔的变化",
                     "帧间隔 gap(帧)", "匹配对数")
    chart.line_chart(_series(summary, "ncc"),
                     out / "fig3_ncc.png", "配准后重叠区 NCC 随帧间隔的变化",
                     "帧间隔 gap(帧)", "NCC", ylim=(0.5, 1.02))
    chart.line_chart(_series(summary, "success"),
                     out / "fig4_success.png", "配准成功率随帧间隔的变化",
                     "帧间隔 gap(帧)", "成功率", ylim=(0, 1.05))
    # 耗时柱状图(全 gap 平均)
    labels, vals = [], []
    for det in dets:
        sel = [r["t_match_ms"] + r["t_ransac_ms"] for r in rows if r["detector"] == det]
        if sel:
            labels.append(det)
            vals.append(float(np.mean(sel)))
    chart.bar_chart(labels, vals, out / "fig5_time.png", "匹配 + RANSAC 耗时中位数(640x480, 纯 CPU)",
                    "毫秒", unit=" ms")

    payload = {"seq": seq.name, "gaps": gaps, "detectors": dets, "starts": starts,
               "ratio": args.ratio, "thresh": args.thresh, "model": args.model,
               "summary": summary, "elapsed_s": round(time.time() - t0, 1)}
    if not args.no_consistency:
        cons = consistency(seq, dets, gaps, starts, args.ratio, args.max_width, args.thresh)
        payload["consistency"] = cons
        print("\n[一致性] 自实现 vs cv2.findHomography (图像内网格点相对位移, 越小越一致)")
        for k, v in cons.items():
            print(f"  {k:>7}  pairs={v['pairs']:>3}  median={v['grid_diff_rel_median']*100:.3f}% "
                  f"p90={v['grid_diff_rel_p90']*100:.3f}%  内点数差={v['inlier_count_diff_mean']}")
    (out / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[done] {out}  用时 {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
