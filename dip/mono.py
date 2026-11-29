"""单目（无深度）三维重建：手机视频 → 关键帧 → SfM → 稀疏点云。

设计取舍：
    - 相机标定、特征提取与匹配、增量式 SfM、光束法平差都交给 COLMAP（pycolmap）。
      课程不要求自研算法，重点在应用；这些环节 COLMAP 的实现远比自己写的稳。
    - 我们自己负责"手机视频 → 关键帧"的筛选（模糊剔除、按视差取帧），
      以及重建结果的渲染与交互（复用 dip/rgbd.py 的渲染器）。

尺度：单目重建的尺度是任意的。若画面中放了已知尺寸的参照物，
可调用 apply_reference_scale() 把它折算成米。
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from dip import rgbd


@dataclass
class Frames:
    paths: list[Path]
    kept: int
    dropped_blur: int
    total: int


@dataclass
class SfMResult:
    points: np.ndarray            # (N,3) float32，COLMAP 的任意尺度
    colors: np.ndarray            # (N,3) uint8 RGB
    poses: dict = field(default_factory=dict)   # image_name -> 4x4 相机位姿
    stats: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# 视频 → 关键帧
# --------------------------------------------------------------------------- #
def select_keyframes(
    video: str | Path,
    out_dir: str | Path,
    max_frames: int = 50,
    sample_fps: float = 10.0,
    min_sharp: float = 8.0,
    max_width: int = 1280,
) -> Frames:
    """把视频切成若干时间窗，每窗取最清晰的一帧。

    比"固定阈值筛模糊"稳：手持拍摄整体清晰度都偏低时，阈值法会一张不剩；
    按窗口挑最清晰的，则无论画质如何都能均匀取到 N 帧。
    """
    video, out_dir = Path(video), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in out_dir.glob("*.jpg"):
        p.unlink()

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(f"打不开视频: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    stride = max(1, int(round(fps / max(1.0, sample_fps))))

    # 第一遍：只算清晰度
    idx = 0
    scored: list[tuple[int, float]] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % stride == 0:
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            scored.append((idx, float(cv2.Laplacian(g, cv2.CV_64F).var())))
        idx += 1
    cap.release()

    if not scored:
        raise RuntimeError("视频读不出帧")

    # 切成 max_frames 个时间窗，每窗取最清晰的一帧
    n = min(max_frames, len(scored))
    picks: list[int] = []
    for k in range(n):
        lo = int(k * len(scored) / n)
        hi = max(lo + 1, int((k + 1) * len(scored) / n))
        window = scored[lo:hi]
        best = max(window, key=lambda t: t[1])
        if best[1] >= min_sharp:
            picks.append(best[0])

    # 第二遍：按帧号取出并保存
    cap = cv2.VideoCapture(str(video))
    kept: list[Path] = []
    for i, target in enumerate(picks):
        cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        ok, frame = cap.read()
        if not ok:
            continue
        if frame.shape[1] > max_width:
            s = max_width / frame.shape[1]
            frame = cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        dst = out_dir / f"img_{i:03d}.jpg"
        cv2.imwrite(str(dst), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        kept.append(dst)
    cap.release()

    dropped = len(scored) - len(picks)
    return Frames(kept, len(kept), dropped, len(scored))


def extract_frames(
    video: str | Path,
    out_dir: str | Path,
    every: int = 5,
    max_frames: int = 80,
    min_sharp: float = 60.0,
    max_width: int = 1280,
) -> Frames:
    """按固定间隔取帧，剔除模糊帧，控制总帧数与分辨率。

    every      : 每 N 帧取一张（30fps 视频取 5 ≈ 每秒 6 张）
    min_sharp  : 拉普拉斯方差阈值，低于此值判为运动模糊
    """
    video = Path(video)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in out_dir.glob("*.jpg"):
        p.unlink()

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(f"打不开视频: {video}")

    kept, dropped, idx, total = [], 0, 0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % every == 0:
            total += 1
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if sharp < min_sharp:
                dropped += 1
            else:
                if frame.shape[1] > max_width:
                    s = max_width / frame.shape[1]
                    frame = cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
                name = out_dir / f"frame_{len(kept):05d}.jpg"
                cv2.imwrite(str(name), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
                kept.append(name)
        idx += 1
    cap.release()

    # 帧太多会拖慢匹配，按等间隔二次抽样
    if len(kept) > max_frames:
        step = len(kept) / max_frames
        picked = [kept[int(i * step)] for i in range(max_frames)]
        for p in kept:
            if p not in picked:
                p.unlink()
        kept = picked

    return Frames(kept, len(kept), dropped, total)


def extract_frames_from_dir(src_dir: str | Path, out_dir: str | Path, max_frames: int = 80) -> Frames:
    """从已有图片目录取帧（用于用数据集模拟手机视频）。"""
    src_dir, out_dir = Path(src_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in out_dir.glob("*.jpg"):
        p.unlink()
    imgs = sorted(src_dir.glob("*.png")) + sorted(src_dir.glob("*.jpg"))
    if len(imgs) > max_frames:
        step = len(imgs) / max_frames
        imgs = [imgs[int(i * step)] for i in range(max_frames)]
    kept = []
    for i, p in enumerate(imgs):
        img = cv2.imread(str(p))
        if img is None:
            continue
        dst = out_dir / f"frame_{i:05d}.jpg"
        cv2.imwrite(str(dst), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        kept.append(dst)
    return Frames(kept, len(kept), 0, len(imgs))


# --------------------------------------------------------------------------- #
# SfM
# --------------------------------------------------------------------------- #
def run_sfm(
    image_dir: str | Path,
    work_dir: str | Path,
    camera_model: str = "SIMPLE_RADIAL",
    single_camera: bool = True,
    matcher: str = "exhaustive",
) -> SfMResult:
    """用 COLMAP 跑增量式 SfM，返回稀疏点云与统计。"""
    import pycolmap

    image_dir = Path(image_dir).resolve()
    work_dir = Path(work_dir).resolve()
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    db = work_dir / "database.db"
    sparse = work_dir / "sparse"
    sparse.mkdir(exist_ok=True)

    reader = pycolmap.ImageReaderOptions(camera_model=camera_model, default_focal_length_factor=1.2)
    pycolmap.extract_features(
        str(db), str(image_dir),
        camera_mode=pycolmap.CameraMode.SINGLE if single_camera else pycolmap.CameraMode.PER_IMAGE,
        reader_options=reader,
        sift_options=pycolmap.SiftExtractionOptions(max_num_features=8192),
        device=pycolmap.Device.cpu,
    )

    if matcher == "sequential":
        pycolmap.match_sequential(str(db), device=pycolmap.Device.cpu)
    else:
        pycolmap.match_exhaustive(str(db), device=pycolmap.Device.cpu)

    recs = pycolmap.incremental_mapping(str(db), str(image_dir), str(sparse))
    if not recs:
        raise RuntimeError("SfM 失败：没有可用的重建结果（画面重叠不足或纹理太弱）")

    rec = recs[0] if isinstance(recs, dict) else recs
    pts = np.array([p.xyz for p in rec.points3D.values()], dtype=np.float32)
    cols = np.array([[p.color[0], p.color[1], p.color[2]] for p in rec.points3D.values()], dtype=np.uint8)

    poses = {}
    for img in rec.images.values():
        T = np.eye(4)
        T[:3, :3] = img.cam_from_world().rotation.matrix()
        T[:3, 3] = img.cam_from_world().translation
        poses[img.name] = T

    stats = {
        "images": len(rec.images),
        "registered": len(rec.registered_images) if hasattr(rec, "registered_images") else len(rec.images),
        "points": int(len(pts)),
        "mean_reproj": round(float(rec.compute_mean_reprojection_error()), 3),
        "mean_track": round(float(rec.compute_mean_track_length()), 2),
        "work_dir": str(work_dir),
    }
    return SfMResult(pts, cols, poses, stats)


# --------------------------------------------------------------------------- #
# 后处理
# --------------------------------------------------------------------------- #
def filter_cloud(pts: np.ndarray, cols: np.ndarray, min_track: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """去掉离群的稀疏点（按到中心的距离做鲁棒截断）。"""
    if len(pts) < 20:
        return pts, cols
    c = np.median(pts, axis=0)
    d = np.linalg.norm(pts - c, axis=1)
    keep = d < np.percentile(d, 99) * 1.5
    return pts[keep], cols[keep]


def apply_reference_scale(pts: np.ndarray, factor: float):
    """单目重建的尺度是任意的；把已知参照物的真实尺寸换算成米。"""
    return (pts * float(factor)).astype(np.float32)


def render_preview(pts: np.ndarray, cols: np.ndarray, size=(640, 480), radius: int = 2):
    """用虚拟相机渲染三视图，便于快速判断重建质量。"""
    if len(pts) == 0:
        raise ValueError("点云为空")
    c = pts.mean(axis=0)
    r = float(np.percentile(np.linalg.norm(pts - c, axis=1), 90)) or 1.0
    K = np.array([[1.15 * size[0], 0, size[0] / 2],
                  [0, 1.15 * size[0], size[1] / 2],
                  [0, 0, 1]], dtype=np.float64)
    views = []
    for az, el in [(25, 15), (115, 15), (25, -35)]:
        a, e = np.deg2rad(az), np.deg2rad(el)
        d = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
        R, t = rgbd.look_at(c + r * 2.6 * d, c)
        views.append(rgbd.render_points(pts, cols, K, R, t, size=size, radius=radius))
    return views
