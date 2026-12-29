"""生成完整版答辩 PPT（18 页，供删减到 3 分钟）。

用法: python scripts/build_defense_ppt_full.py
输出: 交付/答辩_完整版.pptx
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
TPL = ROOT / "简易模板.pptx"
OUT = ROOT / "交付" / "答辩_完整版.pptx"
FIG = ROOT / "docs" / "figures"
EVAL = ROOT / "out" / "eval" / "fr1_desk"

GREEN = RGBColor(0x00, 0x69, 0x3E)
ORANGE = RGBColor(0xA3, 0x47, 0x13)
DARK = RGBColor(0x1F, 0x24, 0x2B)
GRAY = RGBColor(0x5A, 0x62, 0x6E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT = RGBColor(0xEE, 0xF4, 0xF0)

CN_FONT = "微软雅黑"
DET_CN = {"harris": "Harris", "sift": "SIFT", "orb": "ORB", "akaze": "AKAZE"}


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def set_run(run, size=18, bold=False, color=DARK, font=CN_FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = rpr.makeelement(qn("a:ea"), {})
        rpr.append(ea)
    ea.set("typeface", font)
    lat = rpr.find(qn("a:latin"))
    if lat is not None:
        lat.set("typeface", font)
    return run


def delete_slide(prs, slide):
    lst = prs.slides._sldIdLst
    for el in list(lst):
        if slide.slide_id == int(el.get("id")):
            rid = el.get(qn("r:id"))
            lst.remove(el)
            if rid:
                prs.part.drop_rel(rid)
            return True
    return False


def find_layout(prs, name):
    for m in prs.slide_masters:
        for l in m.slide_layouts:
            if l.name == name:
                return l
    raise KeyError(name)


def shape_text(shape, text, size=18, bold=False, color=DARK,
               align=PP_ALIGN.LEFT, space_after=4, line=1.25):
    tf = shape.text_frame
    tf.word_wrap = True
    lines = text.split("\n")
    tf.text = lines[0]
    for line_txt in lines[1:]:
        p = tf.add_paragraph()
        p.text = line_txt
    for p in tf.paragraphs:
        p.alignment = align
        p.space_after = Pt(space_after)
        p.line_spacing = line
        for r in p.runs:
            set_run(r, size=size, bold=bold, color=color)
    return tf


def add_textbox(slide, left, top, width, height, text, size=18, bold=False,
                color=DARK, align=PP_ALIGN.LEFT, line=1.25, space_after=4):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    shape_text(tb, text, size=size, bold=bold, color=color, align=align,
               space_after=space_after, line=line)
    return tb


def add_bullets(slide, left, top, width, height, items, size=17, gap=10, color=DARK,
                bullet_color=GREEN, line=1.3):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    first = True
    for text, bold_part in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.space_after = Pt(gap)
        p.line_spacing = line
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(Emu(Inches(0.28))))
        pPr.set("indent", str(-Emu(Inches(0.28))))
        r = p.add_run()
        r.text = "•  "
        set_run(r, size=size, color=bullet_color)
        if bold_part:
            rb = p.add_run()
            rb.text = bold_part
            set_run(rb, size=size, bold=True, color=bullet_color)
        r2 = p.add_run()
        r2.text = text
        set_run(r2, size=size, color=color)
    return tb


def add_title(slide, text):
    t = slide.shapes.title
    t.text = text
    for p in t.text_frame.paragraphs:
        for r in p.runs:
            set_run(r, size=24, bold=True, color=RGBColor(0, 0, 0))
    return t


def add_number(slide, n):
    tb = slide.shapes.add_textbox(Inches(0.39), Inches(0.26), Inches(1.06), Inches(0.71))
    tf = tb.text_frame
    tf.text = str(n)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    for r in p.runs:
        set_run(r, size=36, bold=True, color=WHITE, font="Century Gothic")
    return tb


def add_table(slide, left, top, width, height, headers, rows, font=11,
              col_widths=None, header_size=None):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top),
                                   Inches(width), Inches(height))
    tbl = shape.table
    for j, h in enumerate(headers):
        cell = tbl.cell(0, j)
        cell.text = ""
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(h)
        set_run(r, size=header_size or font, bold=True, color=WHITE)
        cell.fill.solid()
        cell.fill.fore_color.rgb = GREEN
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            cell = tbl.cell(i, j)
            cell.text = ""
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(v)
            set_run(r, size=font, color=DARK)
            cell.fill.solid()
            cell.fill.fore_color.rgb = LIGHT if i % 2 == 0 else WHITE
    if col_widths:
        for j, w in enumerate(col_widths):
            tbl.columns[j].width = Inches(w)
    return tbl


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def content_slide(prs, section, title, notes=""):
    s = prs.slides.add_slide(find_layout(prs, "内页样式1-常规"))
    add_title(s, title)
    add_number(s, section)
    if notes:
        add_notes(s, notes)
    return s


def chip(slide, left, top, width, height, text, fill=GREEN, color=WHITE, size=16, bold=True):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top),
                                Inches(width), Inches(height))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    shape_text(sh, text, size=size, bold=bold, color=color, align=PP_ALIGN.CENTER, space_after=0)
    return sh


# --------------------------------------------------------------------------- #
# 数据
# --------------------------------------------------------------------------- #
def load_eval():
    d = json.loads((EVAL / "summary.json").read_text(encoding="utf-8"))
    rows = {(r["detector"], r["gap"]): r for r in d["summary"]}
    with open(EVAL / "ratio_summary.csv", encoding="utf-8-sig") as f:
        ratios = list(csv.DictReader(f))
    return d, rows, ratios


# --------------------------------------------------------------------------- #
# 正文
# --------------------------------------------------------------------------- #
def build():
    prs = Presentation(str(TPL))
    slides = list(prs.slides)
    for s in [slides[1], slides[3], slides[4]]:
        delete_slide(prs, s)

    tmp = OUT.parent / "_tmp_full.pptx"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(tmp))
    prs = Presentation(str(tmp))

    # ---------------- 1 封面 ----------------
    cover = prs.slides[0]
    for sh in cover.shapes:
        if sh.name == "标题 1":
            shape_text(sh, "基于特征点检测与匹配的三维重建系统",
                       size=38, bold=True, color=RGBColor(0, 0, 0), line=1.1, space_after=0)
        elif sh.name == "文本占位符 2":
            shape_text(sh, "—— 选题三：特征点检测与匹配，再往下游延伸一步",
                       size=14, color=GRAY, space_after=0)
        elif sh.name == "文本占位符 3":
            shape_text(sh, "答辩人：孟庆汉　　导　师：＿＿＿　　时间：2026/12/29",
                       size=13, color=DARK, space_after=0)
    add_notes(cover, "【0:00–0:10】老师好，我汇报的是选题三，特征点检测与匹配，以及在这个基础上做的三维重建延伸。")

    # ---------------- 2 目录 ----------------
    toc = prs.slides[1]
    want = {
        "组合 18": "选题与路线",
        "组合 17": "算法与实验",
        "组合 16": "三维重建",
        "组合 15": "手机端与系统",
        "组合 19": "问题与反思",
    }
    for sh in toc.shapes:
        if sh.shape_type == 6 and sh.name in want:
            for c in sh.shapes:
                if c.has_text_frame and not c.text_frame.text.strip().isdigit() and c.text_frame.text.strip():
                    shape_text(c, want[sh.name], size=23, bold=True, color=RGBColor(0, 0, 0))
    add_notes(toc, "【0:10–0:20】汇报分五块：选题和路线、算法与实验、三维重建、手机端与系统、问题与反思。")

    # ================= 第 1 部分：选题与路线 =================
    s = content_slide(prs, 1, "选题：为什么是选题三",
                      "【0:20–0:55】五个题按四个维度打分。两条硬约束：课程鼓励传统方法；我的笔记本是核显，跑不动训练。"
                      "选题三最稳，全是课上内容；但只做完只能算良好，所以定题时就打算往下游做三维。")
    add_bullets(s, 1.72, 1.72, 10.2, 4.3, [
        ("五个题按四个维度打分：贴合度 / 风险 / 创新 / 演示", ""),
        ("两条硬约束：课程鼓励传统方法；本机是核显轻薄本，跑不动训练", ""),
        ("选题三最稳：梯度、自相关矩阵、描述子、SVD、RANSAC 全是课上内容，出了问题能一步步查", ""),
        ("但只把基本要求做完，大概就是个「良好」——所以定题时就打算往三维延伸", ""),
    ], size=18, gap=14)

    s = content_slide(prs, 1, "路线与时间线：三次转向",
                      "【0:55–1:50】四个阶段、三次改主意。11 月上旬做完基础管线；11 月中做三维，"
                      "点云像泡沫、网格化失败后回退；11 月底重启手机路线，打通 COLMAP 稠密。")
    phases = [
        ("11.10 – 11.12", "基础管线", "Harris 手写 + 三种检测器；匹配 + 归一化 DLT + RANSAC；112 次配准实验"),
        ("11.13 – 11.24", "三维重建", "四个序列位姿全成功；点云像泡沫，泊松/TSDF 都不行 → 回退到点云"),
        ("11.27 – 11.30", "手机单目", "先判断不可行 → 条件变了重启 → COLMAP 稠密打通，踩四个坑"),
        ("11.30 – 12.01", "收尾", "报告 18 页、源码打包、网页系统演示"),
    ]
    y = 1.75
    for date, name, desc in phases:
        chip(s, 1.70, y, 1.75, 0.46, date, fill=GREEN, size=12)
        add_textbox(s, 3.58, y - 0.02, 1.55, 0.46, name, size=16, bold=True, color=GREEN, space_after=0)
        add_textbox(s, 5.18, y - 0.02, 7.0, 0.62, desc, size=14, color=DARK, space_after=0, line=1.2)
        y += 1.05

    # ================= 第 2 部分：算法与实验 =================
    s = content_slide(prs, 2, "一条流水线走完配准",
                      "【1:50–2:20】五步：检测、匹配、剔除、估计单应、配准。每一步都有对应的实现，"
                      "Harris、DLT、RANSAC 是手写的。")
    steps = [
        ("① 检测", "Harris（自写）\nSIFT / ORB / AKAZE"),
        ("② 匹配", "KNN + 比值\n + 双向验证"),
        ("③ 剔除", "RANSAC\n迭代自适应"),
        ("④ 单应", "归一化 DLT\nSVD 解方程"),
        ("⑤ 配准", "透视变换\n棋盘 / NCC"),
    ]
    x = 1.70
    for i, (head, body_txt) in enumerate(steps):
        chip(s, x, 1.95, 1.85, 0.62, head, fill=GREEN, size=17)
        add_textbox(s, x - 0.05, 2.70, 1.95, 0.95, body_txt, size=11.5, color=DARK,
                    align=PP_ALIGN.CENTER, space_after=0, line=1.2)
        if i < len(steps) - 1:
            add_textbox(s, x + 1.88, 2.05, 0.35, 0.4, "→", size=20, bold=True, color=GREEN,
                        align=PP_ALIGN.CENTER, space_after=0)
        x += 2.10
    add_textbox(s, 1.72, 4.30, 10.2, 0.9,
                "112 次实验（4 检测器 × 7 档帧间隔 × 4 起始帧），四个指标：匹配数 / 内点率 / 重投影 RMS / 重叠区 NCC。",
                size=15, bold=True, color=GREEN, space_after=0)

    d, rows, ratios = load_eval()
    s = content_slide(prs, 2, "检测器对比：尺度就是分水岭",
                      "Harris 在 gap=20 成功率就归零，因为没有尺度不变性和主方向；SIFT 靠 DoG 金字塔加主方向，"
                      "长间隔还能用。ORB 匹配最多，但内点率掉得最快。")
    body_rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        r = []
        for g in (1, 10, 30, 60):
            row = rows[(det, g)]
            r.append(f"{row['matches']:.0f} / {row['inlier_ratio']*100:.0f}%")
        body_rows.append([DET_CN[det]] + r + [f"{rows[(det,1)]['t_ms']:.0f} ms"])
    add_table(s, 1.70, 1.80, 10.6, 2.6, ["检测器", "gap=1", "gap=10", "gap=30", "gap=60", "耗时"],
              body_rows, font=12, col_widths=[1.5, 1.9, 1.9, 1.9, 1.9, 1.5])
    add_bullets(s, 1.72, 4.70, 10.2, 1.7, [
        ("Harris 约 10 ms，但 gap=20 成功率归零", ""),
        ("SIFT 在 gap=60 仍有 28% 内点率；ORB 最慢（19 ms），但关键点最多", ""),
    ], size=13.5, gap=6)

    s = content_slide(prs, 2, "匹配与误匹配剔除",
                      "匹配三步走：KNN、Lowe 比值、双向交叉验证。最后用 RANSAC 把外点踢掉——"
                      "左边是不剔误直接做最小二乘，右边是剔误后，NCC 从 0.629 提到 0.897。")
    s.shapes.add_picture(str(FIG / "fig4_剔误前后.png"), Inches(1.75), Inches(1.75), width=Inches(6.9))
    add_bullets(s, 8.95, 1.80, 3.4, 3.4, [
        ("KNN + Lowe 比值\n（阈值 0.75）", ""),
        ("双向交叉验证\n去掉多对一", ""),
        ("RANSAC 阈值\n3 px，自适应迭代", ""),
    ], size=12.5, gap=10)
    add_textbox(s, 1.75, 4.90, 6.9, 0.45, "剔除前 NCC 0.629　→　剔除后 NCC 0.897", size=15,
                bold=True, color=GREEN, space_after=0)

    s = content_slide(prs, 2, "几何估计：归一化 DLT 与 RANSAC",
                      "单应 8 自由度、4 对点。归一化 DLT 先平移质心、缩放到平均距离 √2，再 SVD 解；"
                      "RANSAC 迭代次数按 N = log(1−p)/log(1−w⁴) 自适应，阈值 3 px，上限 2000 次。")
    add_bullets(s, 1.72, 1.80, 5.1, 3.6, [
        ("单应矩阵 8 个自由度，4 对点即可求解", ""),
        ("Hartley 归一化：平移质心 + 缩放 √2，解决量级差", ""),
        ("SVD 解齐次方程，最小二乘", ""),
    ], size=14.5, gap=10)
    add_bullets(s, 7.05, 1.80, 5.1, 3.6, [
        ("RANSAC：随机采样 4 对点，统计内点", ""),
        ("迭代次数自适应：N = log(1−p)/log(1−w⁴)", ""),
        ("阈值 3 px、上限 2000 次、退化检测", ""),
    ], size=14.5, gap=10)
    add_textbox(s, 1.72, 5.20, 10.2, 0.5,
                "自实现单应与 OpenCV 对比：网格点相对位移中位数 0.32%–0.51%（约 2–3 px）",
                size=14, bold=True, color=GREEN, space_after=0)

    s = content_slide(prs, 2, "实验一：帧间隔扫描",
                      "四条曲线随 gap 单调下降。Harris 在 gap=20 内点率还有 28% 但只有 4 个匹配、成功率已归零；"
                      "gap=60 时只剩 SIFT 还有 28% 内点率。")
    s.shapes.add_picture(str(FIG / "fig1_内点率.png"), Inches(1.75), Inches(1.70), width=Inches(6.4))
    add_bullets(s, 8.40, 1.75, 4.1, 3.6, [
        ("SIFT：95% → 28%（gap 1→60）", ""),
        ("Harris：gap=20 成功率归零", ""),
        ("成功率：gap≤10 四种都能配，gap=40 只剩 SIFT 25%", ""),
    ], size=12.5, gap=10)

    s = content_slide(prs, 2, "实验二：比值阈值消融",
                      "阈值从 0.6 放宽到 0.85，内点数一路涨，内点率在降，但成功率上升——"
                      "ORB 从 81% 到 88%，AKAZE 从 88% 到 94%，因为有 RANSAC 兜底。")
    s.shapes.add_picture(str(FIG / "fig3_比值阈值消融.png"), Inches(1.75), Inches(1.70), width=Inches(6.4))
    add_bullets(s, 8.40, 1.75, 4.1, 3.6, [
        ("0.80 时内点数最多", ""),
        ("放宽阈值会带进误匹配，内点率下降", ""),
        ("但成功率上升：RANSAC 把它们踢掉了", ""),
    ], size=12.5, gap=10)

    # ================= 第 3 部分：三维重建 =================
    s = content_slide(prs, 3, "RGB-D：位姿链与点云",
                      "相邻帧匹配，用上一帧深度把点抬成三维，PnP 求相对位姿，逐帧累积。"
                      "四个序列位姿全部成功，重投影 0.5–1.1 px。")
    add_textbox(s, 1.72, 1.70, 10.2, 0.4,
                "匹配 → 上一帧深度造 3D 点 → solvePnPRansac → 位姿累积 → 体素 8 mm + 密度过滤",
                size=15, bold=True, color=GREEN, space_after=0)
    add_table(s, 1.70, 2.35, 10.6, 2.2, ["序列", "输入帧", "位姿成功", "重投影误差", "融合后点数"],
              [["fr1_desk", 40, "39/39", "1.09", "243,667"],
               ["fr1_room", 60, "59/59", "0.91", "391,460"],
               ["fr2_xyz", 40, "39/39", "0.61", "82,314"],
               ["fr3_office", 40, "39/39", "0.52", "282,080"]],
              font=12, col_widths=[2.2, 1.5, 1.8, 2.0, 2.6])
    add_textbox(s, 1.72, 4.95, 10.2, 0.5,
                "深度的两个坑：边缘渗色（5×5 极差 > 3 cm 丢弃）、匹配方向反了（误差仍收敛，靠反渲染才发现）",
                size=12.5, color=GRAY, space_after=0)

    s = content_slide(prs, 3, "点云渲染与网格化尝试",
                      "点云一开始像泡沫，改成圆形面片刷 + 深度光照后才像实体。"
                      "为了让点云变网格，试了泊松、TSDF、深度图构网，都失败；这一页是唯一留下的网格结果。")
    add_bullets(s, 1.72, 1.75, 5.2, 3.8, [
        ("点云：Canvas 2D + z-buffer + 面片刷 + 深度明暗", ""),
        ("泊松（MeshLab / Open3D）：开放场景鼓包", ""),
        ("TSDF：本版本接口不可用", ""),
        ("深度图连三角面：帧间不融合、碎片化", ""),
    ], size=13.5, gap=10)
    s.shapes.add_picture(str(FIG / "fig8_mesh.png"), Inches(7.05), Inches(1.80), width=Inches(4.5))
    add_textbox(s, 7.05, 5.02, 4.5, 0.4, "物体 3 裁剪后的网格（40 万面）", size=11, color=GRAY, space_after=0)

    # ================= 第 4 部分：手机端与系统 =================
    s = content_slide(prs, 4, "手机端：抽帧与稀疏重建",
                      "抽帧第一版用固定阈值，65 帧只剩 7 帧；改成时间窗取最清晰后稳定 50 帧。"
                      "三轮素材都 100/100 注册；图左是旧构图，右是重拍后。")
    s.shapes.add_picture(str(FIG / "fig10_sparse.png"), Inches(1.75), Inches(1.60), width=Inches(8.2))
    add_table(s, 6.05, 4.70, 5.6, 1.7, ["素材", "注册", "三维点"],
              [["第一轮（1）", "100/100", "11,730"],
               ["第一轮（2）", "100/100", "15,171"],
               ["第三轮（3）", "100/100", "12,807"]],
              font=11, col_widths=[2.0, 1.6, 1.6])
    add_textbox(s, 1.75, 4.85, 4.1, 0.9,
                "左：旧素材（物体只占 1/8）\n右：重拍（占 1/2 以上）", size=11.5, color=GRAY, space_after=0)

    s = content_slide(prs, 4, "手机端：稠密重建与物体裁剪",
                      "稠密需要 CUDA，借了显卡机器跑。整场景泊松会把桌面闭合进去，"
                      "用相机环绕中心做球体裁剪：130 万点裁到 27 万点，重网格后 40 万面。")
    s.shapes.add_picture(str(FIG / "fig11_compare.png"), Inches(1.75), Inches(1.70), width=Inches(6.9))
    add_bullets(s, 8.95, 1.80, 3.6, 3.4, [
        ("稠密 130 万点（PatchMatch 两遍）", ""),
        ("泊松 32 万面：桌面被闭合", ""),
        ("相机中心球裁剪 55%：27 万点", ""),
        ("重网格 40 万面：单体模型", ""),
    ], size=12, gap=9)
    add_textbox(s, 1.75, 4.85, 6.9, 0.4, "左：整场景泊松　右：裁剪后重网格", size=11, color=GRAY, space_after=0)

    s = content_slide(prs, 4, "演示系统：四个页面",
                      "本地网页，http.server + 原生 JS。配准页可实时调参数，实时页开摄像头，三维页看重建，模型页看网格。")
    s.shapes.add_picture(str(FIG / "fig7_recon.png"), Inches(1.75), Inches(1.75), width=Inches(5.6))
    add_bullets(s, 7.60, 1.80, 4.7, 3.6, [
        ("配准：上传 / 选帧 / 拖滑杆实时重算", ""),
        ("实时匹配：摄像头 AR 叠加", ""),
        ("三维重建：选序列 → 点云 → 同视角校验", ""),
        ("模型：PLY 网格 / 点云，拖拽旋转", ""),
    ], size=12.5, gap=9)
    add_textbox(s, 7.60, 5.10, 4.7, 0.9,
                "单次配准约 200 ms；摄像头 50–90 ms/帧；\n三维重建约 3 s",
                size=11.5, color=GRAY, space_after=0)

    # ================= 第 5 部分：问题与反思 =================
    s = content_slide(prs, 5, "踩过的五个坑",
                      "这五个坑每一个都让整条链路跑不通，处理方式都很具体。其中文件名不匹配和目录残留最费时间。")
    add_table(s, 1.70, 1.70, 10.7, 3.7, ["问题", "现象", "处理"], [
        ["连续 50 帧", "只注册 5 张", "改等间隔抽帧（每 3 帧取 1）"],
        ["文件名不匹配", "模型记 frame_*.jpg，目录是 img_*.png", "本机重建稀疏，名字天然一致"],
        ["dense 目录残留", "50 张里只有 5 张有深度图", "每次先删目录 + 每步数量校验"],
        ["PatchMatch 只跑一遍", "融合 0 个点", "跑两遍，第二遍开几何一致性"],
        ["物体占画面 1/8", "网格碎片化", "重拍：靠近 + 移走背景笔记本"],
    ], font=11.5, col_widths=[2.6, 4.0, 4.1])

    s = content_slide(prs, 5, "创新在哪，也在哪不在",
                      "算法层面没有创新。三件能算自己的：复用配准引擎、相机环绕裁剪、两台机器分工。"
                      "三条教训：调库不是自研、误差小不等于结果对、采集比算法重要。")
    add_textbox(s, 1.70, 1.70, 5.0, 0.35, "能算自己的", size=17, bold=True, color=GREEN, space_after=0)
    add_bullets(s, 1.70, 2.10, 5.05, 3.6, [
        ("配准引擎复用：同一套匹配，只换 2D 点为 3D 点", ""),
        ("相机环绕中心球裁剪：130 万 → 27 万点，才看得到人形", ""),
        ("两台机器分工：稠密只跑 CPU 跑不动的那一段", ""),
    ], size=13.5, gap=10)
    add_textbox(s, 7.05, 1.70, 5.0, 0.35, "不算创新 / 教训", size=17, bold=True, color=ORANGE, space_after=0)
    add_bullets(s, 7.05, 2.10, 5.05, 3.6, [
        ("SIFT、COLMAP 是调库，不包装成自研", ""),
        ("误差小≠结果对：反过来照样收敛", ""),
        ("采集比算法重要：1/8 和 1/2 差一个档次", ""),
    ], size=13.5, gap=10)

    # ---------------- 尾页 ----------------
    tail = find_layout(prs, "封面样式2-尾页")
    s = prs.slides.add_slide(tail)
    add_textbox(s, 3.6, 6.45, 6.1, 0.5, "谢谢！请老师批评指正", size=20, bold=True, color=WHITE,
                align=PP_ALIGN.CENTER, space_after=0)
    add_notes(s, "【结束】我的汇报就到这里，请老师批评指正。")

    prs.save(str(OUT))
    try:
        tmp.unlink()
    except OSError:
        pass
    return OUT


if __name__ == "__main__":
    p = build()
    prs = Presentation(str(p))
    print(f"[ok] {p}  {p.stat().st_size/1024:.0f} KB  共 {len(prs.slides)} 页")
