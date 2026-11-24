"""特征点检测。

支持四种检测器:
    harris  自实现 Harris 角点(含响应图与 NMS) + SIFT 描述子  —— 体现课程知识
    sift    OpenCV SIFT(尺度空间 + DoG + 梯度方向直方图)
    orb     ORB(FAST + BRIEF, 速度快)
    akaze   AKAZE(非线性尺度空间, 低纹理场景更稳)

统一返回 DetectResult, 便于上层做检测器对比实验。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class DetectResult:
    name: str
    keypoints: list = field(default_factory=list)   # list[cv2.KeyPoint]
    descriptors: np.ndarray | None = None           # (N, D) float32 / uint8
    points: np.ndarray | None = None                # (N, 2) 与 keypoints 对齐的 (x, y)
    response: np.ndarray | None = None              # (N,) 每个关键点的响应值
    response_map: np.ndarray | None = None          # (H, W) 稠密响应图, 仅 harris 提供
    norm: int = cv2.NORM_L2                         # 匹配用的距离度量

    def __len__(self) -> int:
        return len(self.keypoints)


# --------------------------------------------------------------------------- #
# Harris
# --------------------------------------------------------------------------- #
def harris_response(gray: np.ndarray, block_size: int = 3, ksize: int = 3, k: float = 0.04) -> np.ndarray:
    """R = det(M) - k * trace(M)^2, M 为窗口内梯度二阶矩矩阵。"""
    g = gray.astype(np.float32) / 255.0
    ix = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=ksize)
    iy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=ksize)

    sxx = cv2.boxFilter(ix * ix, -1, (block_size, block_size))
    syy = cv2.boxFilter(iy * iy, -1, (block_size, block_size))
    sxy = cv2.boxFilter(ix * iy, -1, (block_size, block_size))

    det = sxx * syy - sxy * sxy
    tr = sxx + syy
    return det - k * tr * tr


def nms_peaks(R: np.ndarray, radius: int = 4, rel_thresh: float = 0.01, max_pts: int = 2000) -> tuple[np.ndarray, np.ndarray]:
    """3x3 邻域极大值抑制 + 相对阈值。返回 (N,2) 的 (x,y) 与响应值。"""
    if R.size == 0 or not np.isfinite(R).any():
        return np.zeros((0, 2), np.float32), np.zeros((0,), np.float32)

    win = 2 * radius + 1
    dil = cv2.dilate(R, np.ones((win, win), np.uint8))
    local_max = R >= dil
    thresh = float(np.abs(R).max()) * rel_thresh
    mask = local_max & (R > thresh)
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0,), np.float32)

    resp = R[ys, xs]
    order = np.argsort(-resp)[:max_pts]
    pts = np.stack([xs[order], ys[order]], axis=1).astype(np.float32)
    return pts, resp[order].astype(np.float32)


def detect_harris(
    gray: np.ndarray,
    block_size: int = 3,
    ksize: int = 3,
    k: float = 0.04,
    nms_radius: int = 3,
    rel_thresh: float = 0.001,
    max_pts: int = 1500,
) -> DetectResult:
    """自实现 Harris 检测 + 复用 SIFT 描述子(角点本身不带尺度/方向, 故用其邻域梯度直方图)。

    rel_thresh 是相对响应峰值的阈值: Harris 响应是梯度的二次型, 强弱角点差好几个量级,
    阈值取 1e-2 会只剩几十个点, 1e-3 在 TUM 640x480 上约 300-500 个点, 比较合适。
    """
    R = harris_response(gray, block_size=block_size, ksize=ksize, k=k)
    pts, resp = nms_peaks(R, radius=nms_radius, rel_thresh=rel_thresh, max_pts=max_pts)

    kps = [cv2.KeyPoint(float(x), float(y), 12.0, -1.0, float(r), 0, -1) for (x, y), r in zip(pts, resp)]
    sift = cv2.SIFT_create()
    # 只为提供了坐标的 keypoint 计算描述子; 边界点可能被丢弃, 故按返回结果对齐
    kps2, desc = sift.compute(gray, kps)
    points = np.array([[kp.pt[0], kp.pt[1]] for kp in kps2], dtype=np.float32) if kps2 else np.zeros((0, 2), np.float32)
    kresp = np.array([kp.response for kp in kps2], dtype=np.float32) if kps2 else np.zeros((0,), np.float32)
    return DetectResult("harris", kps2, desc, points, response=kresp, response_map=R, norm=cv2.NORM_L2)


# --------------------------------------------------------------------------- #
# OpenCV 内置检测器
# --------------------------------------------------------------------------- #
def detect_sift(gray: np.ndarray, nfeatures: int = 2000, contrast: float = 0.04, edge: float = 10.0) -> DetectResult:
    det = cv2.SIFT_create(nfeatures=nfeatures, contrastThreshold=contrast, edgeThreshold=edge)
    kps, desc = det.detectAndCompute(gray, None)
    pts = np.array([kp.pt for kp in kps], dtype=np.float32) if kps else np.zeros((0, 2), np.float32)
    resp = np.array([kp.response for kp in kps], dtype=np.float32) if kps else np.zeros((0,), np.float32)
    return DetectResult("sift", list(kps), desc, pts, response=resp, norm=cv2.NORM_L2)


def detect_orb(gray: np.ndarray, nfeatures: int = 2000, scale: float = 1.2, levels: int = 8) -> DetectResult:
    det = cv2.ORB_create(nfeatures=nfeatures, scaleFactor=scale, nlevels=levels)
    kps, desc = det.detectAndCompute(gray, None)
    pts = np.array([kp.pt for kp in kps], dtype=np.float32) if kps else np.zeros((0, 2), np.float32)
    resp = np.array([kp.response for kp in kps], dtype=np.float32) if kps else np.zeros((0,), np.float32)
    return DetectResult("orb", list(kps), desc, pts, response=resp, norm=cv2.NORM_HAMMING)


def detect_akaze(gray: np.ndarray) -> DetectResult:
    if not hasattr(cv2, "AKAZE_create"):
        raise RuntimeError("当前 OpenCV 不含 AKAZE, 需要 opencv-contrib-python")
    det = cv2.AKAZE_create()
    kps, desc = det.detectAndCompute(gray, None)
    pts = np.array([kp.pt for kp in kps], dtype=np.float32) if kps else np.zeros((0, 2), np.float32)
    resp = np.array([kp.response for kp in kps], dtype=np.float32) if kps else np.zeros((0,), np.float32)
    return DetectResult("akaze", list(kps), desc, pts, response=resp, norm=cv2.NORM_HAMMING)


DETECTORS = {
    "harris": detect_harris,
    "sift": detect_sift,
    "orb": detect_orb,
    "akaze": detect_akaze,
}


def detect(kind: str, gray: np.ndarray, **kwargs) -> DetectResult:
    kind = kind.lower()
    if kind not in DETECTORS:
        raise ValueError(f"未知检测器 {kind}, 可选: {', '.join(DETECTORS)}")
    return DETECTORS[kind](gray, **kwargs)


def to_gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
