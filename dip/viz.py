"""可视化: 关键点 / 匹配连线 / 剔误前后对比 / 配准结果。

所有图都用 OpenCV 画, 中文标注借助 PIL 字体完成(OpenCV 自带 putText 不支持中文)。
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}
_FONT_PATHS = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
]

PALETTE = [(0, 255, 0), (0, 200, 255), (255, 128, 0), (0, 0, 255), (255, 0, 255)]


def font(size: int) -> ImageFont.FreeTypeFont | None:
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for p in _FONT_PATHS:
        if Path(p).exists():
            try:
                f = ImageFont.truetype(p, size)
                _FONT_CACHE[size] = f
                return f
            except OSError:
                continue
    return None


def put_text(img: np.ndarray, text: str, org: tuple[int, int], size: int = 18, color=(0, 255, 0), anchor: str = "lt") -> np.ndarray:
    """在 BGR 图上写中文。anchor: lt/rt/lb/rb。"""
    f = font(size)
    if f is None:
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, size / 30.0, color, 1, cv2.LINE_AA)
        return img
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    ImageDraw.Draw(pil).text(org, text, font=f, fill=(color[2], color[1], color[0]), anchor=anchor)
    return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)


def _banner(img: np.ndarray, text: str, size: int = 20, light: bool = True) -> np.ndarray:
    """在图片上方加一条说明条。light=True 时用白底深字, 与浅色界面一致。"""
    h, w = img.shape[:2]
    bar = np.zeros((size + 14, w, 3), np.uint8)
    bar[:] = (255, 255, 255) if light else (32, 32, 32)
    color = (60, 66, 78) if light else (0, 220, 120)
    bar = put_text(bar, text, (8, 6), size=size, color=color)
    if light:  # 与图片之间加一条细分割线
        bar[-1, :, :] = (228, 231, 236)
    return np.vstack([bar, img])


def fit_width(img: np.ndarray, width: int) -> np.ndarray:
    h, w = img.shape[:2]
    if w == width:
        return img
    s = width / w
    return cv2.resize(img, (width, max(1, int(round(h * s)))), interpolation=cv2.INTER_AREA)


def stack_h(imgs: list[np.ndarray], gap: int = 8, bg=(24, 24, 24)) -> np.ndarray:
    if not imgs:
        raise ValueError("空图像列表")
    h = max(i.shape[0] for i in imgs)
    w = sum(i.shape[1] for i in imgs) + gap * (len(imgs) - 1)
    canvas = np.zeros((h, w, 3), np.uint8)
    canvas[:] = bg
    x = 0
    for i in imgs:
        canvas[: i.shape[0], x : x + i.shape[1]] = i
        x += i.shape[1] + gap
    return canvas


def stack_v(rows: list[np.ndarray], gap: int = 6, bg=(24, 24, 24)) -> np.ndarray:
    """竖向拼接, 宽度不足的行补底色(左对齐)。"""
    if not rows:
        raise ValueError("空图像列表")
    w = max(r.shape[1] for r in rows)
    h = sum(r.shape[0] for r in rows) + gap * (len(rows) - 1)
    canvas = np.zeros((h, w, 3), np.uint8)
    canvas[:] = bg
    y = 0
    for r in rows:
        canvas[y : y + r.shape[0], : r.shape[1]] = r
        y += r.shape[0] + gap
    return canvas


def to_gray3(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img


def draw_keypoints(img: np.ndarray, pts: np.ndarray, resp: np.ndarray | None = None, radius: int = 3, max_pts: int = 1200) -> np.ndarray:
    """按响应值着色画关键点(强响应偏红, 弱响应偏绿)。"""
    out = img.copy()
    if pts is None or len(pts) == 0:
        return out
    n = min(len(pts), max_pts)
    pts = np.asarray(pts)[:n]
    r = np.asarray(resp)[:n] if resp is not None else np.ones(n)
    if r.size and np.isfinite(r).all() and r.max() > r.min():
        rn = (r - r.min()) / (r.max() - r.min())
    else:
        rn = np.zeros(n)
    for (x, y), t in zip(pts, rn):
        color = (int(255 * (1 - t)), int(255 * t), 0)  # BGR: 弱->绿, 强->红
        cv2.circle(out, (int(round(x)), int(round(y))), radius, color, 1, cv2.LINE_AA)
    return out


def match_canvas(
    a: np.ndarray,
    b: np.ndarray,
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
    mask: np.ndarray | None = None,
    max_lines: int = 150,
    width_each: int = 640,
    seed: int = 0,
) -> np.ndarray:
    """左右并排 + 连线。mask 给定时: 内点绿色实线, 外点红色细线。"""
    A = fit_width(to_gray3(a), width_each)
    B = fit_width(to_gray3(b), width_each)
    sa = width_each / a.shape[1]
    sb = width_each / b.shape[1]
    ha, hb = A.shape[0], B.shape[0]
    canvas = np.zeros((max(ha, hb), width_each * 2 + 8, 3), np.uint8)
    canvas[:] = (24, 24, 24)
    canvas[:ha, :width_each] = A
    canvas[:hb, width_each + 8 : width_each + 8 + width_each] = B

    n = len(src_pts)
    if n == 0:
        return canvas
    sel = np.arange(n)
    if n > max_lines:
        rng = np.random.default_rng(seed)
        sel = rng.choice(n, max_lines, replace=False)

    off_b = width_each + 8
    for k in sel:
        xb, yb = src_pts[k] * sb + np.array([off_b, 0])
        xa, ya = dst_pts[k] * sa
        ok = mask[k] if mask is not None else True
        color = (0, 255, 0) if ok else (0, 0, 255)
        thick = 1 if ok else 1
        cv2.line(canvas, (int(xa), int(ya)), (int(xb), int(yb)), color, thick, cv2.LINE_AA)
        cv2.circle(canvas, (int(xa), int(ya)), 2, color, -1, cv2.LINE_AA)
        cv2.circle(canvas, (int(xb), int(yb)), 2, color, -1, cv2.LINE_AA)
    return canvas


def draw_quad(img: np.ndarray, corners: np.ndarray, color=(0, 255, 255), thick: int = 2) -> np.ndarray:
    out = img.copy()
    pts = np.asarray(corners, np.int32).reshape(-1, 1, 2)
    cv2.polylines(out, [pts], True, color, thick, cv2.LINE_AA)
    return out


def save(path: str | Path, img: np.ndarray) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)
