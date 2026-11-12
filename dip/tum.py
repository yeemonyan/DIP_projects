"""TUM RGB-D 序列读取。

每个序列目录包含:
    rgb.txt / depth.txt   一行一条: <时间戳> <相对路径>
    groundtruth.txt       一行一条: <时间戳> <tx ty tz> <qx qy qz qw>
    rgb/*.png  depth/*.png

本模块只依赖 numpy 与 OpenCV, 提供"按帧号取图"和"按间隔构造图像对"两个入口。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

import cv2
import numpy as np


@dataclass
class Frame:
    index: int
    stamp: float
    path: Path


def _read_index(txt: Path) -> list[tuple[float, str]]:
    if not txt.exists():
        return []
    out: list[tuple[float, str]] = []
    for line in txt.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            out.append((float(parts[0]), parts[1]))
        except ValueError:
            continue
    return out


class TUMSequence:
    """一个 TUM 序列。默认取 fr1/xyz 这类由 rgb/ 与 rgb.txt 构成的目录。"""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.rgb: list[Frame] = [
            Frame(i, ts, self.root / rel) for i, (ts, rel) in enumerate(_read_index(self.root / "rgb.txt"))
        ]
        self.depth: list[Frame] = [
            Frame(i, ts, self.root / rel) for i, (ts, rel) in enumerate(_read_index(self.root / "depth.txt"))
        ]
        self.gt: np.ndarray | None = self._load_gt()
        if not self.rgb:
            raise FileNotFoundError(f"{self.root} 下没找到可用的 rgb.txt / rgb 目录")

    # ---------- 基本信息 ----------
    def __len__(self) -> int:
        return len(self.rgb)

    def __iter__(self) -> Iterator[Frame]:
        return iter(self.rgb)

    @property
    def name(self) -> str:
        return self.root.name

    def _load_gt(self) -> np.ndarray | None:
        rows: list[list[float]] = []
        for ts, rest in _read_index_raw(self.root / "groundtruth.txt"):
            rows.append([ts] + rest)
        if not rows:
            return None
        return np.asarray(rows, dtype=np.float64)

    # ---------- 取图 ----------
    def load(self, i: int, color: str = "rgb") -> np.ndarray:
        """读第 i 帧, 返回 BGR uint8 (OpenCV 习惯)。color='gray' 时返回灰度。"""
        frame = (self.rgb if color != "depth" else self.depth)[i]
        img = cv2.imread(str(frame.path), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise FileNotFoundError(frame.path)
        if img.ndim == 3 and img.shape[2] == 3:
            pass
        return img

    def load_gray(self, i: int) -> np.ndarray:
        img = self.load(i)
        if img.ndim == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return img

    # ---------- 图像对 ----------
    def pairs(self, gap: int = 30, start: int = 0, stride: int = 1, max_pairs: int | None = None) -> list[tuple[int, int]]:
        """按帧间隔 gap 构造图像对 (i, i+gap)。

        gap 越小重叠越大, 越大重叠越少 —— 这是本作业控制"匹配难度"的主要旋钮。
        """
        if gap <= 0:
            raise ValueError("gap 必须为正")
        idx = list(range(start, len(self.rgb) - gap, stride))
        pairs = [(i, i + gap) for i in idx]
        if max_pairs is not None:
            pairs = pairs[:max_pairs]
        return pairs

    def describe(self) -> str:
        gt = "无" if self.gt is None else f"{len(self.gt)} 行"
        return f"{self.name}: rgb {len(self.rgb)} 帧, depth {len(self.depth)} 帧, groundtruth {gt}"


def _read_index_raw(txt: Path) -> list[tuple[float, list[float]]]:
    if not txt.exists():
        return []
    out: list[tuple[float, list[float]]] = []
    for line in txt.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        try:
            out.append((float(parts[0]), [float(v) for v in parts[1:]]))
        except ValueError:
            continue
    return out


def load_pair(seq: TUMSequence, i: int, j: int, max_width: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """返回 (A, B) 两张 BGR 图, A 为参考帧, B 为待配准帧。"""
    a, b = seq.load(i), seq.load(j)
    if max_width and a.shape[1] > max_width:
        s = max_width / a.shape[1]
        size = (int(round(a.shape[1] * s)), int(round(a.shape[0] * s)))
        a = cv2.resize(a, size, interpolation=cv2.INTER_AREA)
        b = cv2.resize(b, size, interpolation=cv2.INTER_AREA)
    return a, b
