"""RGB-D 三维重建: 深度反投影、PnP 位姿估计、点云融合与渲染。

流程(经典方法, 不含深度学习):
    1. 由深度图与内参反投影得到每帧的彩色点云      X = ((u-cx)/fx * z, (v-cy)/fy * z, z)
    2. 相邻帧做特征匹配, 用上一帧关键点的深度构造 2D-3D 对应,
       solvePnPRansac 求出相邻帧的相对位姿        X_cur = R X_prev + t
    3. 位姿链累积到世界坐标系, 把各帧点云变换后合并
    4. 体素降采样去重
    5. 用虚拟相机投影渲染(画家算法), 导出 PNG
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

# TUM 各代的官方内参(fx, fy, cx, cy)。fr1/fr2/fr3 是不同的相机, 混用会导致重建变形。
_K_RAW = {
    "fr1": (517.306408, 516.469215, 318.643040, 255.313989),
    "fr2": (520.908620, 521.007327, 325.141442, 249.701764),
    "fr3": (535.4, 539.2, 320.1, 247.6),
}


def intrinsics_for(name: str) -> np.ndarray:
    """按序列名前缀取内参(如 'fr1_desk' -> fr1)。未知前缀按 fr1 处理。"""
    key = str(name)[:3].lower()
    fx, fy, cx, cy = _K_RAW.get(key, _K_RAW["fr1"])
    return np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)


K_FR1 = intrinsics_for("fr1_desk")
DEPTH_SCALE = 5000.0   # TUM 深度图单位为 1/5000 米


# --------------------------------------------------------------------------- #
# 几何工具
# --------------------------------------------------------------------------- #
def look_at(eye: np.ndarray, target: np.ndarray, up=(0.0, -1.0, 0.0)) -> tuple[np.ndarray, np.ndarray]:
    """构造一个 OpenCV 约定(相机看 +z)的视图。返回 (R_view, t_view), 满足 X_cam = R_view^T (X - t_view)。"""
    eye = np.asarray(eye, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    z = target - eye
    z /= (np.linalg.norm(z) + 1e-12)
    up = np.asarray(up, dtype=np.float64)
    x = np.cross(up, z)
    if np.linalg.norm(x) < 1e-9:
        x = np.array([1.0, 0.0, 0.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z], axis=1)
    return R, eye


def load_depth(path, scale: float = DEPTH_SCALE) -> np.ndarray:
    d = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if d is None:
        raise FileNotFoundError(path)
    if d.dtype == np.uint16:
        return d.astype(np.float32) / scale
    return d.astype(np.float32)


def backproject(depth: np.ndarray, K: np.ndarray, min_depth: float = 0.3, max_depth: float = 4.0):
    """深度 -> 相机坐标系点云。返回 (points(N,3), uv(N,2)), 以像素为单位做步长之外的下采样由调用方决定。"""
    h, w = depth.shape[:2]
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    u, v = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    z = depth
    valid = (z > min_depth) & (z < max_depth)
    uu, vv, zz = u[valid], v[valid], z[valid]
    x = (uu - cx) / fx * zz
    y = (vv - cy) / fy * zz
    pts = np.stack([x, y, zz], axis=1).astype(np.float32)
    return pts, np.stack([uu, vv], axis=1).astype(np.float32)


def cloud_from_frame(img_bgr: np.ndarray, depth: np.ndarray, K: np.ndarray, stride: int = 4,
                     min_depth: float = 0.35, max_depth: float = 4.0, max_grad: float = 0.03,
                     max_range: float = 0.03, win: int = 5):
    """生成一帧的彩色点云(按 stride 抽样)。返回 (N,3) float32 与 (N,3) uint8 (RGB)。

    max_grad : 深度梯度阈值(米/像素), 去掉边缘处的单点跳变。
    max_range: 局部窗口内深度极差阈值(米)。物体边缘处深度会在几像素内从前景渐变到背景,
               形成一张斜的"薄片", 单靠梯度阈值挡不住, 用邻域极差更稳。
    """
    h, w = depth.shape[:2]
    u, v = np.meshgrid(np.arange(0, w, stride), np.arange(0, h, stride))
    z = depth[v, u]
    valid = (z > min_depth) & (z < max_depth)

    if max_grad and max_grad > 0:
        gx = cv2.Sobel(depth, cv2.CV_32F, 1, 0, ksize=3) / 8.0
        gy = cv2.Sobel(depth, cv2.CV_32F, 0, 1, ksize=3) / 8.0
        valid &= (np.abs(gx[v, u]) < max_grad) & (np.abs(gy[v, u]) < max_grad)

    if max_range and max_range > 0 and win >= 3:
        kern = np.ones((win, win), np.uint8)
        zf = np.where(depth > 0, depth, 0.0).astype(np.float32)   # 在全分辨率上做邻域统计
        dmax = cv2.dilate(zf, kern)
        dmin = -cv2.dilate(-zf, kern)
        valid &= (dmax[v, u] - dmin[v, u]) < max_range

    uu, vv, zz = u[valid].astype(np.float32), v[valid].astype(np.float32), z[valid]
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    pts = np.stack([(uu - cx) / fx * zz, (vv - cy) / fy * zz, zz], axis=1)
    colors = img_bgr[vv.astype(int), uu.astype(int)][:, ::-1].astype(np.uint8)  # BGR -> RGB
    return pts.astype(np.float32), colors


def density_filter(pts: np.ndarray, colors: np.ndarray | None, voxel: float = 0.04, min_count: int = 6):
    """按"粗体素内的点数"剔除孤立散点, 去掉悬在空中的碎片。"""
    if len(pts) == 0:
        return pts, colors
    keys = np.floor(pts / voxel).astype(np.int64)
    k = (keys[:, 0] - keys[:, 0].min()) * 1_000_003
    k = k * 1_000_003 + (keys[:, 1] - keys[:, 1].min())
    k = k * 1_000_003 + (keys[:, 2] - keys[:, 2].min())
    _, inv, counts = np.unique(k, return_inverse=True, return_counts=True)
    keep = counts[inv] >= min_count
    return pts[keep], (colors[keep] if colors is not None else None)


def depth_at(depth: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """按像素坐标查深度(最近邻)。"""
    h, w = depth.shape[:2]
    u = np.clip(np.round(uv[:, 0]).astype(int), 0, w - 1)
    v = np.clip(np.round(uv[:, 1]).astype(int), 0, h - 1)
    return depth[v, u]


# --------------------------------------------------------------------------- #
# 位姿
# --------------------------------------------------------------------------- #
@dataclass
class PoseStep:
    R: np.ndarray
    t: np.ndarray
    inliers: int
    matches: int
    rms: float
    ok: bool = True


def pose_from_pnp(
    prev_pts2d: np.ndarray,
    prev_depth: np.ndarray,
    cur_pts2d: np.ndarray,
    K: np.ndarray,
    thresh: float = 3.0,
    min_inliers: int = 15,
) -> PoseStep | None:
    """用上一帧的 3D 点与当前帧的 2D 点求相对位姿: X_cur = R X_prev + t。"""
    d = depth_at(prev_depth, prev_pts2d)
    valid = (d > 0.3) & (d < 4.0)
    if valid.sum() < min_inliers:
        return None

    uv = prev_pts2d[valid]
    z = d[valid]
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    obj = np.stack([(uv[:, 0] - cx) / fx * z, (uv[:, 1] - cy) / fy * z, z], axis=1).astype(np.float64)
    img = cur_pts2d[valid].astype(np.float64)

    ok, rvec, tvec, inliers = cv2.solvePnPRansac(
        obj, img, K, None, flags=cv2.SOLVEPNP_ITERATIVE,
        reprojectionError=thresh, iterationsCount=200, confidence=0.999)
    if not ok or inliers is None or len(inliers) < min_inliers:
        return None

    R, _ = cv2.Rodrigues(rvec)
    inl = inliers.ravel()
    proj, _ = cv2.projectPoints(obj[inl], rvec, tvec, K, None)
    rms = float(np.sqrt(((proj.reshape(-1, 2) - img[inl]) ** 2).sum(axis=1).mean()))
    return PoseStep(R, tvec.ravel(), len(inl), int(valid.sum()), rms,
                    ok=len(inl) >= min_inliers and rms < thresh * 1.5)


def compose(T_world_a: np.ndarray, R: np.ndarray, t: np.ndarray) -> np.ndarray:
    """已知 A 的世界位姿与「A -> B」的相对位姿, 求 B 的世界位姿。"""
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = t
    return T_world_a @ np.linalg.inv(M)


def apply_transform(T: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return (T[:3, :3] @ pts.T).T + T[:3, 3]


# --------------------------------------------------------------------------- #
# 融合与渲染
# --------------------------------------------------------------------------- #
def voxel_downsample(pts: np.ndarray, colors: np.ndarray | None, voxel: float = 0.01):
    """体素网格降采样: 每个体素保留一个代表点(取该体素内点的均值)。"""
    if len(pts) == 0:
        return pts, colors
    keys = np.floor(pts / voxel).astype(np.int64)
    # 把三维体素坐标压成一个整数键
    k = (keys[:, 0] - keys[:, 0].min()) * 1_000_003
    k = k * 1_000_003 + (keys[:, 1] - keys[:, 1].min())
    k = k * 1_000_003 + (keys[:, 2] - keys[:, 2].min())
    uniq, inv, counts = np.unique(k, return_inverse=True, return_counts=True)
    out = np.zeros((len(uniq), 3), np.float64)
    np.add.at(out, inv, pts)
    out /= counts[:, None]
    if colors is None:
        return out.astype(np.float32), None
    cout = np.zeros((len(uniq), 3), np.float64)
    np.add.at(cout, inv, colors.astype(np.float64))
    cout /= counts[:, None]
    return out.astype(np.float32), np.clip(cout, 0, 255).astype(np.uint8)


def render_points(pts: np.ndarray, colors: np.ndarray, K: np.ndarray, R: np.ndarray, t: np.ndarray,
                  size=(640, 480), bg=(12, 14, 18), radius: int = 1) -> np.ndarray:
    """把点云投影到虚拟相机, 用画家算法(远->近)覆盖, 得到 BGR 图。"""
    W, H = size
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = bg
    if len(pts) == 0:
        return img
    X = (R.T @ (pts - t).T).T          # 世界 -> 相机
    z = X[:, 2]
    front = z > 1e-3
    if not front.any():
        return img
    X, z, C = X[front], z[front], colors[front]
    u = (K[0, 0] * X[:, 0] / z + K[0, 2])
    v = (K[1, 1] * X[:, 1] / z + K[1, 2])
    ui, vi = np.round(u).astype(np.int32), np.round(v).astype(np.int32)
    inside = (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    ui, vi, z2, C2 = ui[inside], vi[inside], z[inside], C[inside]
    if len(z2) == 0:
        return img
    order = np.argsort(-z2)            # 由远及近
    ui, vi, C2 = ui[order], vi[order], C2[order]
    if radius <= 0:
        img[vi, ui] = C2[:, ::-1]
    else:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                yy = np.clip(vi + dy, 0, H - 1)
                xx = np.clip(ui + dx, 0, W - 1)
                img[yy, xx] = C2[:, ::-1]
    return img


def save_ply(path, pts: np.ndarray, colors: np.ndarray | None = None) -> None:
    """导出二进制小端 PLY, 可用 MeshLab / CloudCompare 打开。"""
    n = len(pts)
    has_c = colors is not None
    header = ["ply", "format binary_little_endian 1.0", f"element vertex {n}",
              "property float x", "property float y", "property float z"]
    if has_c:
        header += ["property uchar red", "property uchar green", "property uchar blue"]
    header.append("end_header")
    with open(path, "wb") as f:
        f.write(("\n".join(header) + "\n").encode("ascii"))
        dtype = [("x", "<f4"), ("y", "<f4"), ("z", "<f4")]
        if has_c:
            dtype += [("r", "u1"), ("g", "u1"), ("b", "u1")]
        arr = np.zeros(n, dtype=dtype)
        arr["x"], arr["y"], arr["z"] = pts[:, 0], pts[:, 1], pts[:, 2]
        if has_c:
            arr["r"], arr["g"], arr["b"] = colors[:, 0], colors[:, 1], colors[:, 2]
        f.write(arr.tobytes())
