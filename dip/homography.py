"""几何变换估计: 自实现 DLT + RANSAC(单应 / 仿射)。

课上讲的流程, 这里不调 cv2.findHomography, 全部手写, 便于报告里逐项解释:
    1. 坐标归一化(Hartley): 去均值 + 缩放到平均距离 sqrt(2), 改善 SVD 数值条件
    2. DLT: 每条对应点贡献 2 行, 解 A h = 0, 取 V^T 最后一行重排为 3x3
    3. RANSAC: 最小样本集 -> 估计 -> 统计内点 -> 自适应终止 -> 内点重估
    4. 退化检测: 样本共线 / 单应矩阵条件数过大时判为不可信
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Estimate:
    model: np.ndarray | None       # 3x3 单应 或 2x3 仿射
    mask: np.ndarray               # (N,) bool 内点标记
    n_inliers: int
    inlier_ratio: float
    rms: float                     # 内点上正变换的重投影 RMS(像素)
    n_iters: int                   # 实际迭代次数
    ok: bool
    reason: str = ""

    def __bool__(self) -> bool:
        return self.ok


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def normalize_points(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Hartley 归一化。返回 (归一化点, 3x3 变换矩阵 T), 满足 pts_n = T @ pts。"""
    pts = np.asarray(pts, dtype=np.float64)
    c = pts.mean(axis=0)
    d = np.sqrt(((pts - c) ** 2).sum(axis=1)).mean()
    s = np.sqrt(2.0) / max(d, 1e-12)
    T = np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]], dtype=np.float64)
    homo = np.hstack([pts, np.ones((len(pts), 1))])
    return (T @ homo.T).T[:, :2], T


def apply_h(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """把点按 H 变换(含齐次归一化)。"""
    pts = np.asarray(pts, dtype=np.float64)
    homo = np.hstack([pts, np.ones((len(pts), 1))])
    out = (H @ homo.T).T
    w = out[:, 2:3]
    w = np.where(np.abs(w) < 1e-12, 1e-12, w)
    return out[:, :2] / w


def reprojection_errors(H: np.ndarray, src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    return np.linalg.norm(apply_h(H, src) - dst, axis=1)


def _collinear(pts: np.ndarray) -> bool:
    """三点近似共线判定(叉积面积相对尺度)。"""
    p = np.asarray(pts, dtype=np.float64)
    if len(p) < 3:
        return False
    v1 = p[1] - p[0]
    v2 = p[2] - p[0]
    area = abs(v1[0] * v2[1] - v1[1] * v2[0])
    return area < 1e-6 * (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-12)


# --------------------------------------------------------------------------- #
# 线性求解
# --------------------------------------------------------------------------- #
def dlt_homography(src: np.ndarray, dst: np.ndarray) -> np.ndarray | None:
    """直接线性变换求单应 dst ~ H @ src。至少 4 对点。"""
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    if len(src) < 4:
        return None

    sn, Ts = normalize_points(src)
    dn, Td = normalize_points(dst)

    x, y = sn[:, 0], sn[:, 1]
    u, v = dn[:, 0], dn[:, 1]
    n = len(src)
    A = np.zeros((2 * n, 9), dtype=np.float64)
    A[0::2, 0] = x
    A[0::2, 1] = y
    A[0::2, 2] = 1.0
    A[0::2, 6] = -u * x
    A[0::2, 7] = -u * y
    A[0::2, 8] = -u
    A[1::2, 3] = x
    A[1::2, 4] = y
    A[1::2, 5] = 1.0
    A[1::2, 6] = -v * x
    A[1::2, 7] = -v * y
    A[1::2, 8] = -v

    try:
        _, _, vt = np.linalg.svd(A)
    except np.linalg.LinAlgError:
        return None
    Hn = vt[-1].reshape(3, 3)
    H = np.linalg.inv(Td) @ Hn @ Ts
    if abs(H[2, 2]) < 1e-12:
        return None
    H = H / H[2, 2]
    return H if np.isfinite(H).all() else None


def dlt_affine(src: np.ndarray, dst: np.ndarray) -> np.ndarray | None:
    """仿射(6 参数)最小二乘, 至少 3 对点。返回 2x3。"""
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    if len(src) < 3:
        return None
    n = len(src)
    A = np.zeros((2 * n, 6), dtype=np.float64)
    b = np.zeros((2 * n,), dtype=np.float64)
    A[0::2, 0] = src[:, 0]
    A[0::2, 1] = src[:, 1]
    A[0::2, 2] = 1.0
    A[1::2, 3] = src[:, 0]
    A[1::2, 4] = src[:, 1]
    A[1::2, 5] = 1.0
    b[0::2] = dst[:, 0]
    b[1::2] = dst[:, 1]
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    M = sol.reshape(2, 3)
    return M if np.isfinite(M).all() else None


# --------------------------------------------------------------------------- #
# RANSAC
# --------------------------------------------------------------------------- #
def _fit(model: str, src: np.ndarray, dst: np.ndarray):
    return dlt_homography(src, dst) if model == "homography" else dlt_affine(src, dst)


def _as_h3(model: str, M: np.ndarray) -> np.ndarray:
    if model == "affine":
        return np.vstack([M, [0.0, 0.0, 1.0]])
    return M


def _apply(model: str, M: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return apply_h(_as_h3(model, M), pts)


def ransac(
    src: np.ndarray,
    dst: np.ndarray,
    model: str = "homography",
    thresh: float = 3.0,
    max_iters: int = 2000,
    conf: float = 0.995,
    min_inliers: int = 8,
    seed: int = 0,
) -> Estimate:
    """鲁棒估计。

    src -> dst 的变换, src 为待配准图(B)上的点, dst 为参考图(A)上的点。
    内点判定用正变换重投影误差, 阈值单位像素。
    """
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    n = len(src)
    sample = 4 if model == "homography" else 3

    if n < sample:
        return Estimate(None, np.zeros(n, bool), 0, 0.0, float("inf"), 0, False, "匹配点不足")

    rng = np.random.default_rng(seed)
    best_mask = np.zeros(n, bool)
    best_count, best_err = 0, np.inf
    iters, need = 0, max_iters

    while iters < min(need, max_iters):
        iters += 1
        idx = rng.choice(n, sample, replace=False)
        if _collinear(src[idx]) or _collinear(dst[idx]):
            continue
        M = _fit(model, src[idx], dst[idx])
        if M is None:
            continue
        err = np.linalg.norm(_apply(model, M, src) - dst, axis=1)
        mask = err < thresh
        count = int(mask.sum())
        if count > best_count:
            best_count, best_mask = count, mask
            best_err = float(np.sqrt((err[mask] ** 2).mean())) if count else np.inf
            w = count / n
            if w > 0:
                # 自适应迭代次数: log(1-conf) / log(1-w^sample)
                denom = np.log1p(-min(w ** sample, 1 - 1e-12))
                need = int(np.ceil(np.log(1 - conf) / denom)) if denom < 0 else max_iters
                need = min(max(need, 1), max_iters)

    if best_count < min_inliers:
        return Estimate(None, best_mask, best_count, best_count / n, best_err, iters, False, "内点不足, 判定为无效匹配")

    # 用全部内点重估一次
    M = _fit(model, src[best_mask], dst[best_mask])
    if M is None:
        return Estimate(None, best_mask, best_count, best_count / n, best_err, iters, False, "内点重估失败")
    err = np.linalg.norm(_apply(model, M, src) - dst, axis=1)
    mask = err < thresh
    count = int(mask.sum())
    rms = float(np.sqrt((err[mask] ** 2).mean())) if count else float("inf")

    ok, reason = True, ""
    if model == "homography":
        cond = float(np.linalg.cond(_as_h3(model, M)))
        if not np.isfinite(cond) or cond > 1e8:
            ok, reason = False, f"单应矩阵病态(cond={cond:.2e})"

    return Estimate(M, mask, count, count / n, rms, iters, ok, reason)


def compare_with_opencv(src: np.ndarray, dst: np.ndarray, thresh: float = 3.0, seed: int = 0):
    """与 cv2.findHomography 交叉验证, 报告里用于说明自实现正确性。"""
    import cv2

    H_ocv, mask_ocv = cv2.findHomography(
        np.asarray(src, np.float32), np.asarray(dst, np.float32), cv2.RANSAC, thresh, maxIters=2000
    )
    est = ransac(src, dst, thresh=thresh, seed=seed)
    out = {"cv2_ok": H_ocv is not None, "cv2_inliers": int(mask_ocv.sum()) if mask_ocv is not None else 0}
    if H_ocv is not None and est.model is not None:
        H_ocv = H_ocv / H_ocv[2, 2]
        H_me = _as_h3("homography", est.model)
        out["H_diff"] = float(np.abs(H_ocv - H_me).max())
    out["cv2_H"] = H_ocv
    out["mine"] = est
    return out
