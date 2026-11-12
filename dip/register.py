"""配准与叠加: 透视变换、棋盘格/半透明叠加、重叠区一致性指标。"""
from __future__ import annotations

import cv2
import numpy as np


def warp_b_to_a(img_b: np.ndarray, H_ba: np.ndarray, shape_a: tuple[int, int], flags: int = cv2.INTER_LINEAR) -> np.ndarray:
    """把 B 变换到 A 的坐标系。shape_a = (h, w)。"""
    h, w = shape_a[:2]
    return cv2.warpPerspective(img_b, np.asarray(H_ba, np.float64), (w, h), flags=flags, borderValue=0)


def valid_mask(img: np.ndarray) -> np.ndarray:
    """非零区域(忽略全黑边界), 用于统计重叠区。"""
    if img.ndim == 3:
        return (img.sum(axis=2) > 0).astype(np.uint8)
    return (img > 0).astype(np.uint8)


def overlap(a: np.ndarray, b_warped: np.ndarray) -> tuple[np.ndarray, float]:
    """A 与变换后 B 的有效重叠区域, 以及重叠面积占 A 的比例。"""
    ma = valid_mask(a)
    mb = valid_mask(b_warped)
    m = ((ma > 0) & (mb > 0)).astype(np.uint8)
    ratio = float(m.sum()) / float(max(ma.sum(), 1))
    return m, ratio


def checker_overlay(a: np.ndarray, b_warped: np.ndarray, tile: int = 32) -> np.ndarray:
    """棋盘格拼接: 交替取 A / B, 直观显示两者是否对齐(错位处线条会断开)。"""
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    pick_b = (((yy // tile) + (xx // tile)) % 2).astype(bool)
    out = a.copy()
    if b_warped.ndim == 2:
        b3 = cv2.cvtColor(b_warped, cv2.COLOR_GRAY2BGR)
    else:
        b3 = b_warped
    m = valid_mask(b_warped) > 0
    sel = pick_b & m
    out[sel] = b3[sel]
    return out


def alpha_overlay(a: np.ndarray, b_warped: np.ndarray, alpha: float = 0.5) -> np.ndarray:
    if b_warped.ndim == 2:
        b_warped = cv2.cvtColor(b_warped, cv2.COLOR_GRAY2BGR)
    m = (valid_mask(b_warped) > 0)[..., None]
    out = a.astype(np.float32)
    blended = a.astype(np.float32) * (1 - alpha) + b_warped.astype(np.float32) * alpha
    out = np.where(m, blended, out)
    return np.clip(out, 0, 255).astype(np.uint8)


def ncc(gray_a: np.ndarray, gray_b: np.ndarray, mask: np.ndarray) -> float:
    """重叠区归一化互相关(NCC), 越接近 1 对齐越好。"""
    m = mask.astype(bool)
    if m.sum() < 100:
        return float("nan")
    x = gray_a[m].astype(np.float64)
    y = gray_b[m].astype(np.float64)
    x -= x.mean()
    y -= y.mean()
    denom = np.linalg.norm(x) * np.linalg.norm(y)
    return float((x * y).sum() / denom) if denom > 0 else float("nan")


def warp_corners(H: np.ndarray, shape_b: tuple[int, int]) -> np.ndarray:
    """B 的四角经 H 变换后的位置(用于在 A 上画定位框)。"""
    h, w = shape_b[:2]
    corners = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float64)
    homo = np.hstack([corners, np.ones((4, 1))])
    out = (np.asarray(H, np.float64) @ homo.T).T
    out = out[:, :2] / out[:, 2:3]
    return out


def stitch(a: np.ndarray, b_warped: np.ndarray, feather: int = 24) -> np.ndarray:
    """简单拼接: 用距离变换做羽化, 让接缝不那么硬。"""
    ma = valid_mask(a).astype(np.float32)
    mb = valid_mask(b_warped).astype(np.float32)
    wa = cv2.distanceTransform((ma > 0).astype(np.uint8), cv2.DIST_L2, 3)
    wb = cv2.distanceTransform((mb > 0).astype(np.uint8), cv2.DIST_L2, 3)
    if feather > 0:
        wa = np.clip(wa / feather, 0, 1)
        wb = np.clip(wb / feather, 0, 1)
    tot = wa + wb + 1e-6
    out = (a.astype(np.float32) * wa[..., None] + b_warped.astype(np.float32) * wb[..., None]) / tot[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)
