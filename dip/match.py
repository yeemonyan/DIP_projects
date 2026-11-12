"""特征匹配: KNN + Lowe 比值检验, 可选交叉验证。"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class MatchSet:
    src_pts: np.ndarray   # (M,2) 图 B 中的点
    dst_pts: np.ndarray   # (M,2) 图 A 中的点
    distances: np.ndarray  # (M,) 描述子距离
    raw: list = None       # 原始 cv2.DMatch, 便于可视化

    def __len__(self) -> int:
        return len(self.src_pts)


def knn_ratio(
    desc_a: np.ndarray,
    desc_b: np.ndarray,
    norm: int = cv2.NORM_L2,
    ratio: float = 0.75,
    mutual: bool = True,
) -> tuple[list[cv2.DMatch], list[cv2.DMatch]]:
    """返回 (a->b 的 matches, b->a 的 matches)。mutual 时用双向结果做交叉验证。"""
    if desc_a is None or desc_b is None or len(desc_a) < 2 or len(desc_b) < 2:
        return [], []

    bf = cv2.BFMatcher(norm)
    ab = bf.knnMatch(desc_a, desc_b, k=2)
    matches_ab = [m for m, n in ab if m.distance < ratio * n.distance]

    matches_ba: list[cv2.DMatch] = []
    if mutual:
        ba = bf.knnMatch(desc_b, desc_a, k=2)
        matches_ba = [m for m, n in ba if m.distance < ratio * n.distance]
        back = {m.queryIdx: m.trainIdx for m in matches_ba}
        matches_ab = [m for m in matches_ab if back.get(m.trainIdx, -1) == m.queryIdx]

    return matches_ab, matches_ba


def to_points(matches: list[cv2.DMatch], kp_src: list, kp_dst: list) -> MatchSet:
    if not matches:
        z = np.zeros((0, 2), np.float32)
        return MatchSet(z, z, np.zeros((0,), np.float32), [])
    src = np.array([kp_src[m.queryIdx].pt for m in matches], dtype=np.float32)
    dst = np.array([kp_dst[m.trainIdx].pt for m in matches], dtype=np.float32)
    dist = np.array([m.distance for m in matches], dtype=np.float32)
    return MatchSet(src, dst, dist, matches)


def match_pair(res_a, res_b, ratio: float = 0.75, mutual: bool = True) -> MatchSet:
    """A 为参考帧, B 为待配准帧。

    返回的 src_pts 属于 B, dst_pts 属于 A —— 即 H 由 src_pts 映射到 dst_pts。
    """
    if res_a.descriptors is None or res_b.descriptors is None:
        z = np.zeros((0, 2), np.float32)
        return MatchSet(z, z, np.zeros((0,), np.float32), [])
    norm = res_a.norm
    m_ba, _ = knn_ratio(res_b.descriptors, res_a.descriptors, norm=norm, ratio=ratio, mutual=mutual)
    return to_points(m_ba, res_b.keypoints, res_a.keypoints)
