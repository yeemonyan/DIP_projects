"""极简图表绘制(纯 PIL), 用于生成报告插图。

不依赖 matplotlib 的原因: 环境体积可控、中文渲染统一、风格可定制。
支持折线图与柱状图, 输出 PNG。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from dip.viz import font

BG = (255, 255, 255)
FG = (60, 60, 60)
GRID = (226, 226, 226)
AXIS = (120, 120, 120)
PALETTE = [
    (31, 119, 180),   # 蓝
    (255, 127, 14),   # 橙
    (44, 160, 44),    # 绿
    (214, 39, 40),    # 红
    (148, 103, 189),  # 紫
    (140, 86, 75),    # 棕
]


def _text(draw: ImageDraw.ImageDraw, xy, s: str, size: int = 20, color=FG, anchor="mm") -> None:
    f = font(size)
    if f is None:
        f = font(20)
    draw.text(xy, s, font=f, fill=color, anchor=anchor)


def _nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        hi = lo + 1
    span = hi - lo
    raw = span / max(n - 1, 1)
    mag = 10 ** np.floor(np.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    else:
        step = 10 * mag
    start = np.floor(lo / step) * step
    ticks = []
    v = start
    while v <= hi + step * 0.5:
        ticks.append(round(float(v), 10))
        v += step
    return ticks


def line_chart(
    series: list[tuple[str, list[float], list[float]]],
    path: str | Path,
    title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    size: tuple[int, int] = (1100, 640),
    ylim: tuple[float, float] | None = None,
    xlog: bool = False,
    value_fmt: str = "{:.2f}",
    show_values: bool = False,
) -> Path:
    """series: [(图例名, xs, ys)], NaN 点自动断开。"""
    W, H = size
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    ml, mr, mt, mb = 100, 40, 104, 80
    pw, ph = W - ml - mr, H - mt - mb

    xs_all = [x for _, xs, _ in series for x in xs if np.isfinite(x)]
    ys_all = [y for _, _, ys in series for y in ys if np.isfinite(y)]
    if not xs_all or not ys_all:
        raise ValueError("没有可绘制的数据")

    tx = [np.log10(x) for x in xs_all] if xlog else xs_all
    x0, x1 = min(tx), max(tx)
    if ylim:
        y0, y1 = ylim
    else:
        y0, y1 = min(ys_all), max(ys_all)
        pad = (y1 - y0) * 0.12 or 1.0
        y0, y1 = y0 - pad, y1 + pad
        if y0 < 0 and min(ys_all) >= 0:
            y0 = 0

    def px(x):
        xx = np.log10(x) if xlog else x
        return ml + (xx - x0) / max(x1 - x0, 1e-12) * pw

    def py(y):
        return mt + ph - (y - y0) / max(y1 - y0, 1e-12) * ph

    # 网格 + y 轴刻度
    yticks = _nice_ticks(y0, y1, 6)
    for t in yticks:
        if not (y0 - 1e-9 <= t <= y1 + 1e-9):
            continue
        y = py(t)
        d.line([(ml, y), (ml + pw, y)], fill=GRID, width=1)
        _text(d, (ml - 14, y), f"{t:g}", 19, AXIS, "rm")

    # x 轴刻度
    if xlog:
        xt = sorted({x for _, xs, _ in series for x in xs})
        for t in xt:
            x = px(t)
            d.line([(x, mt + ph), (x, mt + ph + 6)], fill=AXIS, width=1)
            _text(d, (x, mt + ph + 22), f"{t:g}", 19, AXIS, "mm")
    else:
        for t in _nice_ticks(x0, x1, 8):
            if not (x0 - 1e-9 <= t <= x1 + 1e-9):
                continue
            x = px(t)
            d.line([(x, mt + ph), (x, mt + ph + 6)], fill=AXIS, width=1)
            _text(d, (x, mt + ph + 22), f"{t:g}", 19, AXIS, "mm")

    d.line([(ml, mt + ph), (ml + pw, mt + ph)], fill=AXIS, width=2)
    d.line([(ml, mt), (ml, mt + ph)], fill=AXIS, width=2)

    # 折线
    for i, (label, xs, ys) in enumerate(series):
        color = PALETTE[i % len(PALETTE)]
        pts = [(px(x), py(y)) for x, y in zip(xs, ys) if np.isfinite(y)]
        seg = []
        for x, y in zip(xs, ys):
            if np.isfinite(y):
                seg.append((px(x), py(y)))
            else:
                if len(seg) > 1:
                    d.line(seg, fill=color, width=3, joint="curve")
                seg = []
        if len(seg) > 1:
            d.line(seg, fill=color, width=3, joint="curve")
        for (cx, cy), (x, y) in zip(pts, [(x, y) for x, y in zip(xs, ys) if np.isfinite(y)]):
            d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=color, outline=BG)
            if show_values:
                _text(d, (cx, cy - 16), value_fmt.format(y), 16, color, "mm")

    # 图例: 标题下方横排, 避免压住曲线
    f_leg = font(19)
    widths = []
    for label, _, _ in series:
        try:
            tw = d.textlength(label, font=f_leg)
        except Exception:
            tw = len(label) * 10
        widths.append(34 + tw + 26)
    total = sum(widths)
    x = max((W - total) / 2, ml)
    ly = 62
    for i, (label, _, _) in enumerate(series):
        color = PALETTE[i % len(PALETTE)]
        d.line([(x, ly), (x + 26, ly)], fill=color, width=4)
        _text(d, (x + 32, ly), label, 19, FG, "lm")
        x += widths[i]

    # 标题与轴名
    if title:
        _text(d, (W / 2, 28), title, 27, FG, "mm")
    if xlabel:
        _text(d, (ml + pw / 2, H - 26), xlabel, 22, FG, "mm")
    if ylabel:
        img = img.rotate(0)
        tmp = Image.new("RGBA", (420, 40), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((0, 0), ylabel, font=font(22), fill=FG + (255,), anchor="lt")
        tmp = tmp.rotate(90, expand=True)
        img.paste(tmp, (26, int(mt + ph / 2 - tmp.height / 2)), tmp)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def bar_chart(
    labels: list[str],
    values: list[float],
    path: str | Path,
    title: str = "",
    ylabel: str = "",
    size: tuple[int, int] = (1000, 620),
    value_fmt: str = "{:.0f}",
    unit: str = "",
) -> Path:
    W, H = size
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    ml, mr, mt, mb = 112, 40, 70, 80
    pw, ph = W - ml - mr, H - mt - mb

    vmax = max(values) if values else 1.0
    y0, y1 = 0.0, vmax * 1.18

    def py(y):
        return mt + ph - (y - y0) / max(y1 - y0, 1e-12) * ph

    for t in _nice_ticks(y0, y1, 6):
        if not (y0 - 1e-9 <= t <= y1 + 1e-9):
            continue
        y = py(t)
        d.line([(ml, y), (ml + pw, y)], fill=GRID, width=1)
        _text(d, (ml - 14, y), f"{t:g}", 19, AXIS, "rm")

    n = len(labels)
    slot = pw / max(n, 1)
    bw = slot * 0.5
    for i, (lab, v) in enumerate(zip(labels, values)):
        cx = ml + slot * (i + 0.5)
        color = PALETTE[i % len(PALETTE)]
        d.rectangle([cx - bw / 2, py(v), cx + bw / 2, py(0)], fill=color)
        _text(d, (cx, py(v) - 18), value_fmt.format(v) + unit, 19, color, "mm")
        _text(d, (cx, mt + ph + 24), lab, 20, FG, "mm")

    d.line([(ml, mt + ph), (ml + pw, mt + ph)], fill=AXIS, width=2)
    d.line([(ml, mt), (ml, mt + ph)], fill=AXIS, width=2)
    if title:
        _text(d, (W / 2, 28), title, 27, FG, "mm")
    if ylabel:
        tmp = Image.new("RGBA", (420, 40), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((0, 0), ylabel, font=font(22), fill=FG + (255,), anchor="lt")
        tmp = tmp.rotate(90, expand=True)
        img.paste(tmp, (26, int(mt + ph / 2 - tmp.height / 2)), tmp)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path
