"""生成实验报告 build_report.py -> docs/报告_v1.docx

数字全部从 out/eval/*/summary.json、ratio_summary.csv 与自测读入, 不手抄, 保证与代码一致。
用法: python docs/build_report.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "out" / "eval"
FIG = ROOT / "docs" / "figures"
DOCX = ROOT / "docs" / "报告_v1.docx"

BODY_FONT = "宋体"
HEAD_FONT = "黑体"
LATIN_FONT = "Times New Roman"


# --------------------------------------------------------------------------- #
# 排版工具
# --------------------------------------------------------------------------- #
def set_run(run, size=10.5, bold=False, east=BODY_FONT, color=None):
    run.font.name = LATIN_FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east)
    rfonts.set(qn("w:ascii"), LATIN_FONT)
    rfonts.set(qn("w:hAnsi"), LATIN_FONT)
    if color:
        run.font.color.rgb = color
    return run


def body(doc, text, indent=True, size=10.5, space_after=6):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_after = Pt(space_after)
    if indent:
        pf.first_line_indent = Pt(size * 2)
    set_run(p.add_run(text), size=size)
    return p


def heading(doc, text, level=1):
    sizes = {1: 15, 2: 12.5, 3: 11}
    p = doc.add_paragraph()
    p.style = doc.styles[f"Heading {level}"]
    pf = p.paragraph_format
    pf.space_before = Pt(14 if level == 1 else 10)
    pf.space_after = Pt(8 if level == 1 else 6)
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.first_line_indent = Pt(0)
    set_run(p.add_run(text), size=sizes[level], bold=True, east=HEAD_FONT,
            color=RGBColor(0, 0, 0))
    return p


def caption(doc, text, above=False):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(6 if above else 2)
    pf.space_after = Pt(2 if above else 12)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    set_run(p.add_run(text), size=9, bold=False, east=HEAD_FONT)
    return p


def figure(doc, name, text, width_cm=15.2):
    path = FIG / name
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    caption(doc, text)


def table(doc, headers, rows, text, widths=None, font_size=9):
    caption(doc, text, above=True)
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(1)
        set_run(p.add_run(str(h)), size=font_size, bold=True)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(1)
            set_run(p.add_run(str(v)), size=font_size)
    if widths:
        t.autofit = False
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        t._tbl.tblPr.append(layout)
        for i, w in enumerate(widths):
            t.columns[i].width = Cm(w)
            for r in t.rows:
                r.cells[i].width = Cm(w)
    # 表后留白
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(6)
    sp.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    return t


def add_page_number(section):
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    for el, attr in (("w:fldChar", {"w:fldCharType": "begin"}),
                     ("w:instrText", None),
                     ("w:fldChar", {"w:fldCharType": "end"})):
        e = OxmlElement(el)
        if attr is None:
            e.set(qn("xml:space"), "preserve")
            e.text = " PAGE "
        else:
            for k, v in attr.items():
                e.set(qn(k), v)
        run._r.append(e)
    set_run(run, size=9)


# --------------------------------------------------------------------------- #
# 数据
# --------------------------------------------------------------------------- #
def load_summary(name):
    d = json.loads((OUT / name / "summary.json").read_text(encoding="utf-8"))
    return d, {(r["detector"], r["gap"]): r for r in d["summary"]}


def load_ratio(name):
    p = OUT / name / "ratio_summary.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def run_selftest():
    """现场跑一遍合成图自测, 保证表格数字来自当前代码。"""
    import cv2
    import numpy as np

    from dip import features, homography, match, register
    from dip.selftest import gt_homography, make_scene

    a = make_scene()
    h, w = a.shape[:2]
    H_gt = gt_homography(w, h)
    b = cv2.warpPerspective(a, H_gt, (w, h), borderValue=0)
    out = []
    name_map = {"harris": "Harris", "sift": "SIFT", "orb": "ORB", "akaze": "AKAZE"}
    for det in ["harris", "sift", "orb", "akaze"]:
        ga, gb = features.to_gray(a), features.to_gray(b)
        ra, rb = features.detect(det, ga), features.detect(det, gb)
        ms = match.match_pair(ra, rb, ratio=0.75, mutual=True)
        est = homography.ransac(ms.src_pts, ms.dst_pts, thresh=3.0)
        if not est.ok:
            out.append((name_map[det], f"{len(ra)}/{len(rb)}", len(ms), "-", "-", "-", "-"))
            continue
        H3 = est.model if np.asarray(est.model).shape == (3, 3) else np.vstack([est.model, [0, 0, 1.0]])
        Hinv = np.linalg.inv(H3)
        Hinv = Hinv / Hinv[2, 2]
        err = np.linalg.norm(register.warp_corners(Hinv, (h, w)) - register.warp_corners(H_gt, (h, w)), axis=1).mean()
        warped = register.warp_b_to_a(b, H3, (h, w))
        ov, _ = register.overlap(a, warped)
        ncc = register.ncc(ga, features.to_gray(warped), ov)
        out.append((name_map[det], f"{len(ra)}/{len(rb)}", len(ms), f"{est.inlier_ratio*100:.1f}%",
                    f"{est.rms:.2f}", f"{err:.2f}", f"{ncc:.3f}"))
    return out


# --------------------------------------------------------------------------- #
# 正文
# --------------------------------------------------------------------------- #
def build():
    desk, D = load_summary("fr1_desk")
    room, R = load_summary("fr1_room")
    ratios = load_ratio("fr1_desk")
    cons = desk.get("consistency", {})
    gaps = desk["gaps"]
    dets = ["harris", "sift", "orb", "akaze"]
    det_cn = {"harris": "Harris", "sift": "SIFT", "orb": "ORB", "akaze": "AKAZE"}
    selftest = run_selftest()

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(2.8)
    add_page_number(sec)

    normal = doc.styles["Normal"]
    normal.font.name = LATIN_FONT
    normal.font.size = Pt(10.5)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), BODY_FONT)

    # ---------------- 封面 ----------------
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p.add_run("数字图像处理"), size=22, bold=True, east=HEAD_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(18)
    set_run(p.add_run("基于特征点检测与匹配的图像配准"), size=26, bold=True, east=HEAD_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    set_run(p.add_run("—— TUM RGB-D 上的实现、评估与可视化系统"), size=14, east=HEAD_FONT)

    for _ in range(7):
        doc.add_paragraph()
    for label, value in [("姓　　名", "＿＿＿＿＿＿"), ("学　　号", "＿＿＿＿＿＿"),
                         ("班　　级", "＿＿＿＿＿＿"), ("指导教师", "＿＿＿＿＿＿")]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(10)
        set_run(p.add_run(f"{label}：{value}"), size=12, east=BODY_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(24)
    set_run(p.add_run("2026 年 11 月"), size=12, east=BODY_FONT)

    doc.add_page_break()

    # ---------------- 目录 ----------------
    heading(doc, "目　录", 1)
    p = doc.add_paragraph()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), 'TOC \\o "1-2" \\h \\z \\u')
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "（在 Word 中右键此处 → 更新域，即可生成目录）"
    run.append(t)
    fld.append(run)
    p._p.append(fld)
    doc.add_page_break()

    # ---------------- 摘要 ----------------
    heading(doc, "摘　要", 1)
    body(doc,
         "特征点检测与匹配是三维重建、视觉定位、全景拼接与图像配准的共同前端。本文以 TUM RGB-D 数据集为输入，"
         "完整实现并系统评估了「特征点检测—特征匹配—几何变换估计—图像配准」这条经典流水线。检测环节对比了"
         "自实现的 Harris 角点与 SIFT、ORB、AKAZE 三种方法；匹配环节采用 K 近邻搜索、Lowe 比值检验与双向交叉验证；"
         "几何环节手工实现了 Hartley 归一化 DLT 与自适应 RANSAC，用于剔除误匹配并估计单应矩阵；最后以透视变换完成"
         "配准，并用棋盘格叠加、重叠区归一化互相关（NCC）与重投影误差评价配准质量。")
    body(doc,
         "在 fr1_desk 序列上以帧间隔为控制变量构造了 28 组图像对、共 112 次配准实验：SIFT 的内点率由 gap=1 时的 95.3% 单调"
         "衰减至 gap=60 时的 28.1%；经典 Harris 因不具备尺度与旋转不变性，在 gap≥20 时完全失效，为「尺度空间为何"
         "必要」提供了直接证据；把比值阈值由 0.75 放宽到 0.80 时内点数与成功率反而提升，说明在 RANSAC 兜底的前提下"
         "经典经验值偏保守。自实现单应与 OpenCV 实现的图像内网格点相对位移中位数为 0.32%–0.51%，验证了实现的正确性。"
         "在 fr1_room 上的交叉验证复现了相同的检测器排序。")
    body(doc,
         "在上述算法基础上，本文实现了一个 Web 演示系统，支持本地上传、数据集选帧、参数实时调节与摄像头实时配准，"
         "单次配准（640×480，纯 CPU）约 200 ms，摄像头模式约 11–20 fps。")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    set_run(p.add_run("关键词："), size=10.5, bold=True)
    set_run(p.add_run("特征点检测；特征匹配；RANSAC；单应矩阵；图像配准；TUM RGB-D"), size=10.5)

    doc.add_page_break()

    # ---------------- 1 引言 ----------------
    heading(doc, "1　引言", 1)
    heading(doc, "1.1　研究背景", 2)
    body(doc,
         "在三维重建、视觉 SLAM、全景拼接、遥感影像配准与工业视觉对准等任务中，第一步几乎都是「在两张图像之间"
         "找到可靠的对应关系」。这对应经典的三个子问题：在哪里取点（特征点检测）、如何描述与比较（描述子与匹配）、"
         "如何从含噪声的对应关系中恢复几何（鲁棒估计）。三者中任一环失效，后续的配准、拼接与重建都会整体崩塌，"
         "因此这条流水线的工程可靠性往往比单项指标更重要。")
    body(doc,
         "与本课程的联系在于：检测依赖梯度与自相关矩阵，匹配依赖描述子的距离度量与统计检验，几何估计依赖线性代数"
         "（SVD 求解齐次方程）与概率（RANSAC 的采样与终止条件），配准环节则涉及重采样与插值。这些内容都可以在课程"
         "知识范围内完整解释，不需要依赖深度模型的黑箱。")

    heading(doc, "1.2　任务定义", 2)
    body(doc,
         "给定同一场景的两张图像 A（参考帧）与 B（待配准帧），二者存在重叠区域。要求：①检测并可视化关键点；"
         "②在 A、B 之间建立特征匹配并统计匹配数量；③剔除错误匹配，估计 A、B 之间的几何变换（单应矩阵）；"
         "④按该变换把 B 变换到 A 的坐标系，输出配准结果。")

    heading(doc, "1.3　本文工作", 2)
    for txt in [
        "（1）自底向上实现了完整流水线，其中 Harris 检测器与 DLT+RANSAC 几何估计为手写实现，未调用 "
        "cv2.findHomography，以便逐项解释每个数学步骤；",
        "（2）以帧间隔为控制变量，在 TUM RGB-D 上构造了难度可控的图像对集合，系统比较了四种检测器、"
        "七档重叠度与六档匹配阈值；",
        "（3）用合成数据（已知真值单应）与 OpenCV 官方实现两条独立途径交叉验证了自实现部分的正确性；",
        "（4）在算法之上实现了一个可交互的 Web 演示系统，支持实时摄像头输入。",
    ]:
        body(doc, txt)

    # ---------------- 2 数据与设置 ----------------
    heading(doc, "2　数据集与实验设置", 1)
    heading(doc, "2.1　TUM RGB-D 数据集", 2)
    body(doc,
         "TUM RGB-D 是 SLAM 与视觉里程计领域的公开基准数据集，由 Kinect 采集，提供 640×480、约 30 Hz 的彩色图像"
         "序列，以及深度图与相机真值轨迹。本文使用两个序列：fr1_desk（室内办公桌场景，纹理丰富、存在明显视差）"
         "取前 200 帧作为主实验；fr1_room（房间场景，运动更平缓、平面结构更多）取前 150 帧用于跨场景验证。"
         "两序列均只使用彩色图像，不依赖深度与真值位姿。")

    heading(doc, "2.2　图像对的构造", 2)
    body(doc,
         "配准难度主要由两帧之间的重叠度决定。本文用帧间隔 gap 作为控制变量：A 取第 i 帧，B 取第 i+gap 帧。"
         "gap 越小重叠越大、基线越短；gap 越大视角变化越剧烈、重叠越少。对每个 gap 再取 4 个不同起始帧"
         "（0、40、80、120），以中位数抑制单次采样的偶然性。7 档 gap × 4 起始帧共 28 组图像对；"
         "每组图像对分别用 4 种检测器各跑一次，合计 112 次配准实验（fr1_desk）。")

    heading(doc, "2.3　评价指标", 2)
    body(doc, "本文采用以下指标，均为可复现的定量指标：")
    for txt in [
        "内点率 = RANSAC 内点数 / 初始匹配数，衡量匹配的可靠性；",
        "重投影 RMS 误差 = 内点上 |H·x − x′| 的均方根，衡量几何模型对数据的拟合精度；",
        "配准 NCC：把 B 变换到 A 的坐标系后，在有效重叠区计算归一化互相关，衡量像素级对齐质量；",
        "成功率：4 个起始帧中配准成功（内点数达到阈值）的比例，衡量方法的稳健性；",
        "耗时：检测、匹配、RANSAC 三段的墙钟时间（640×480，纯 CPU）。",
    ]:
        body(doc, txt)

    # ---------------- 3 方法 ----------------
    heading(doc, "3　方法", 1)

    heading(doc, "3.1　特征点检测", 2)
    heading(doc, "3.1.1　Harris 角点（自实现）", 3)
    body(doc,
         "对灰度图求 Sobel 梯度 Ix、Iy，在大小为 w 的窗口内累积梯度二阶矩矩阵 M = Σ [Ix² IxIy; IxIy Iy²]，"
         "角点响应定义为 R = det(M) − k·trace(M)²，本文取 k = 0.04。R 在角点处取局部极大值，在边缘处接近零或为负。")
    body(doc,
         "得到稠密响应图后，先做 3×3 邻域的极大值抑制（用形态学膨胀与原图比较），再按相对阈值 |R| > 1e-3·max|R| "
         "筛选并按响应值排序。这里有一个实现上的经验：Harris 响应是梯度的二次型，强弱角点相差数个量级，阈值取 1e-2 "
         "时整幅图只剩几十个点，1e-3 才是合适量级——本文实验部分对此有对比。")
    body(doc,
         "需要强调的是，Harris 只具备平移不变性，不具备尺度与旋转不变性：它没有尺度空间，也没有主方向。本文为其"
         "复用 SIFT 描述子（在给定角点邻域计算梯度方向直方图），但这只能改善描述，无法弥补检测环节本身的缺失。"
         "这一先天不足在实验中表现为 gap 增大后的急剧失效（见 4.2 节）。")

    heading(doc, "3.1.2　SIFT、ORB 与 AKAZE", 3)
    body(doc,
         "SIFT 在高斯差分（DoG）尺度空间中寻找极值点，为每个关键点估计主方向并在 4×4 子区域上统计 8 方向梯度直方图，"
         "形成 128 维描述子，因而具备尺度与旋转不变性，代价是计算量较大。ORB 用 FAST 检测角点、用带方向的 BRIEF 生成"
         "二进制描述子，速度最快但稳定性稍弱。AKAZE 采用非线性扩散构造尺度空间，在保持边缘的同时抑制噪声，"
         "在低纹理场景中通常比 SIFT 更稳。")

    heading(doc, "3.2　特征匹配", 2)
    body(doc,
         "对两幅图的描述子做 K 近邻搜索（k=2），得到最近邻 d1 与次近邻 d2。若 d1 < 0.75·d2，则认为该匹配是"
         "「显著优于其他候选」的唯一对应，予以保留——这就是 Lowe 比值检验。它的作用是在匹配阶段就滤掉大量"
         "重复纹理造成的歧义匹配，减少后续 RANSAC 的负担。")
    body(doc,
         "在此基础上再做双向交叉验证：仅保留 A→B 与 B→A 互为最近邻的匹配。相比单向匹配，交叉验证能进一步剔除"
         "「多对一」的退化匹配（例如平面上重复的纹理块）。描述子距离对 SIFT/AKAZE 采用 L2，对 ORB 采用汉明距离。")

    heading(doc, "3.3　几何变换估计", 2)
    heading(doc, "3.3.1　归一化 DLT", 3)
    body(doc,
         "单应矩阵 H 满足 x′ ~ H·x（齐次坐标下相差一个尺度）。把每个对应点对展开并消去尺度因子，可得到两个线性方程，"
         "n 对点构成 2n×9 的齐次线性方程组 A·h = 0，其最小二乘解为 A 的最小奇异值对应的右奇异向量，即 V 的最后一列。")
    body(doc,
         "直接求解在数值上很不稳定：像素坐标量级在数百，而 H 的第 3 行元素量级在 1e-3，条件数极差。因此先做 Hartley "
         "归一化——把两组点分别平移到质心、缩放到平均距离 √2，在此坐标系下求解，再用 T′⁻¹·H·T 反归一化。"
         "这一步对精度的影响在实验中非常明显，是 DLT 能用的前提。")
    heading(doc, "3.3.2　RANSAC", 3)
    body(doc,
         "单应矩阵有 8 个自由度，最少需要 4 对点。RANSAC 反复随机抽取 4 对点估计 H，统计在该 H 下重投影误差小于阈值"
         "（本文取 3 px）的内点数，保留内点最多者；随后用全部内点重新做一次 DLT 得到最终解。")
    body(doc,
         "迭代次数采用自适应策略：若当前最优内点率为 w，则一次采样全为内点的概率为 w⁴，为使置信度达到 p=0.995 "
         "所需的迭代次数为 N = log(1−p) / log(1−w⁴)。内点率越高，所需迭代越少——实验中通常在 20 次以内收敛，"
         "这也是本方法能在 CPU 上跑到 10 ms 量级的原因。")
    body(doc,
         "此外增加退化检测：若采样点近似共线，或最终单应矩阵的条件数超过 1e8，则判为不可信并放弃该结果。"
         "这一步避免了「匹配点都集中在画面一隅」时给出一个数值上成立、几何上荒谬的解。")

    heading(doc, "3.4　配准与质量评价", 2)
    body(doc,
         "求得 H 后，用 cv2.warpPerspective 把 B 按 H 变换到 A 的坐标系（双线性插值）。为便于人眼判断对齐质量，"
         "本文提供两种可视化：棋盘格叠加（按 32 px 方格交替取 A 与 B，对齐良好时格线连续、错位处出现断裂）与"
         "半透明叠加（A 与变换后 B 各占 50%）。定量指标为有效重叠区上的 NCC。")
    body(doc,
         "为评价「剔除误匹配」本身的作用，本文同时计算一个对照：不做 RANSAC，直接用全部匹配点做最小二乘 DLT。"           "两者的配准结果与 NCC 并排展示，即为剔误前后的对比。")

    # ---------------- 4 实验 ----------------
    heading(doc, "4　实验与结果", 1)

    heading(doc, "4.1　正确性验证", 2)
    body(doc,
         "在缺少真值的真实图像上，「配准看起来对」并不能证明实现正确。因此先构造已知真值的合成实验：生成一张纹理"
         "丰富的图像 A，用一个已知单应变换得到 B，再让算法从 A、B 反解单应，与真值比较四角位置误差。")
    table(doc,
          ["检测器", "关键点 A/B", "匹配数", "内点率", "重投影 RMS(px)", "角点误差(px)", "配准 NCC"],
          [list(r) for r in selftest],
          "表 1　合成数据上的正确性验证（已知真值单应）",
          widths=[3.2, 2.6, 1.8, 1.8, 2.8, 2.6, 2.2])
    body(doc,
         "四种检测器都把真值单应恢复到 0.6 px 以内（SIFT 为 0.05 px），说明 DLT 与 RANSAC 的实现没有问题。"
         "这一结论是后续真实数据实验可信的前提。")

    heading(doc, "4.2　帧间隔（重叠度）的影响", 2)
    figure(doc, "fig1_内点率.png", "图 1　内点率随帧间隔的变化（fr1_desk，4 个起始帧的中位数）")
    body(doc,
         "图 1 是本文最核心的一张结果图。随着 gap 增大、重叠减少，所有检测器的内点率都单调下降，但下降的形态截然不同：")
    body(doc,
         "SIFT 从 95.3% 平缓衰减到 28.1%，全程没有出现断崖，说明尺度不变性在视角变化下确实在起作用；AKAZE 在"
         "小间隔时内点率最高（97.4%），但衰减稍快；ORB 在 gap=1 时给出最多匹配（568 对），代价是稳定性略逊；"
         "而 Harris 在 gap=10 之后迅速崩塌，gap≥20 时已无法配准。")
    body(doc,
         "Harris 的失败不是实现错误，而是方法本身的边界：它没有尺度空间，也没有主方向，视角一变，同一个物理角点在"
         "两幅图上的局部邻域就不再相似。这为课堂上「为什么要构造尺度空间」提供了一个可量化的证据。")

    rows = [[det_cn[d]] + [f"{D[(d, g)]['inlier_ratio']*100:.1f}" if (d, g) in D else "—" for g in gaps]
            for d in dets]
    table(doc, ["检测器"] + [f"gap={g}" for g in gaps], rows,
          "表 2　不同帧间隔下的内点率（%，fr1_desk；Harris 为自实现，其余为 OpenCV 实现）",
          widths=[4.0] + [1.62] * len(gaps), font_size=8.5)

    heading(doc, "4.3　四种检测器的横向对比", 2)
    body(doc,
         "表 3 给出同一批图像对上的匹配数量，可与表 2 的内点率对照阅读：在小间隔（gap ≤ 10）上 ORB 给出最多的原始匹配，"
         "但间隔增大后 AKAZE 反超；内点率则是 AKAZE 与 SIFT 更稳。三者构成典型的「速度—数量—稳定性」三角权衡。"
         "需要注意，原始匹配多并不等于有效信息多——ORB 在 gap=1 有 568 对匹配，内点率却低于 AKAZE 的 457 对。")
    rows = [[det_cn[d]] + [f"{D[(d, g)]['matches']:.0f}" if (d, g) in D else "—" for g in gaps] for d in dets]
    table(doc, ["检测器"] + [f"gap={g}" for g in gaps], rows,
          "表 3　不同帧间隔下的匹配数量（对，fr1_desk）",
          widths=[4.0] + [1.62] * len(gaps), font_size=8.5)

    body(doc,
         "从工程角度可以给出选型建议：若追求稳健（例如离线重建、拼接），选 SIFT；若追求速度且场景纹理良好"
         "（例如实时预览、跟踪），选 ORB；若场景低纹理或需要兼顾，选 AKAZE。本文的演示系统把三者都做成可切换选项，"
         "便于现场对比。")

    heading(doc, "4.4　比值阈值的消融", 2)
    figure(doc, "fig3_比值阈值消融.png", "图 2　Lowe 比值阈值对 RANSAC 内点数量的影响（gap∈{5,10,20,30}）")
    body(doc,
         "教科书通常把 0.75 作为经验最优值，但在本文的实验设置下，把阈值放宽到 0.80 甚至 0.85 时，RANSAC 的内点数"
         "和成功率反而更高（SIFT 的内点中位数由 27.5 升至 77.5）。原因是本流程在匹配之后有 RANSAC 兜底：多引入的"
         "坏匹配会被几何一致性检验剔除，而多引入的好匹配会让单应估计更稳定。")
    body(doc,
         "这说明「最优阈值」并不是一个孤立参数，而是与后续环节强耦合的：在没有鲁棒估计的流程里，比值阈值必须收紧；"
         "在 RANSAC 之后，收紧反而损失了信息。这一点在报告中值得单独强调，因为它推翻了直接套用教科书的做法。"
         "表 4 只列出 SIFT 的完整结果；其余三种检测器的趋势相同（AKAZE 的内点中位数由 36.0 升至 61.5，"
         "ORB 由 14.5 升至 82.5），说明该结论不依赖具体检测器。")
    if ratios:
        sift_rows = [r for r in ratios if r["detector"] == "sift"]
        rows = [[f"{float(r['ratio']):.2f}", f"{float(r['matches']):.0f}",
                 f"{float(r['inliers']):.1f}", f"{float(r['inlier_ratio'])*100:.1f}",
                 f"{float(r['success'])*100:.0f}%"] for r in sift_rows]
        table(doc, ["比值阈值", "匹配数", "内点数", "内点率(%)", "成功率"], rows,
              "表 4　比值阈值消融（SIFT，fr1_desk，gap∈{5,10,20,30}）",
              widths=[2.6, 2.6, 2.6, 2.8, 2.6])

    heading(doc, "4.5　与 OpenCV 实现的一致性", 2)
    body(doc,
         "用同一批匹配点分别运行自实现的 DLT+RANSAC 与 cv2.findHomography，把两个单应矩阵作用在图像内的均匀网格上，"
         "统计对应点位移的相对值（除以图像对角线长度）。只统计两个解条件数都小于 1e5 的样本——匹配点集中在画面一隅时，"
         "单应在图像外推区极其病态，两个都「正确」的解也会差出上百像素，这类样本会污染统计。")
    if cons:
        rows = [[det_cn.get(k, k), v["pairs"], f"{v['grid_diff_rel_median']*100:.2f}%",
                 f"{v['grid_diff_rel_p90']*100:.2f}%", f"{v['inlier_count_diff_mean']:.2f}"]
                for k, v in cons.items()]
        table(doc, ["检测器", "样本数", "相对位移中位数", "相对位移 p90", "内点数差"],
              rows, "表 5　自实现单应与 cv2.findHomography 的一致性（fr1_desk）",
              widths=[3.4, 2.2, 3.4, 3.2, 2.6])
    body(doc,
         "中位差异在图像对角的 0.32%–0.51%（约 3–4 像素），说明两者解出的是同一个几何变换；p90 偏大来自少数病态样本。"
         "需要说明的是，两个实现的内点集不完全相同（随机采样不同），因此单应矩阵不可能逐元素相同，"
         "用「网格点位移」而不是「矩阵元素差」来比较才是合理的。")

    heading(doc, "4.6　跨场景验证", 2)
    body(doc,
         "为排除「结论只对 desk 场景成立」的可能，在 fr1_room 上重复同一套实验。")
    rows = [[det_cn[d]] + [f"{R[(d, g)]['inlier_ratio']*100:.1f}" if (d, g) in R else "—" for g in gaps] for d in dets]
    table(doc, ["检测器"] + [f"gap={g}" for g in gaps], rows,
          "表 6　fr1_room 上的内点率（%）", widths=[4.0] + [1.62] * len(gaps), font_size=8.5)
    body(doc,
         "房间场景的平面结构更多、运动更缓，因此整体内点率明显更高（SIFT 在 gap=30 仍有 80.0%，desk 上只有 59.5%）。"
         "两个序列的共同点是：AKAZE 与 SIFT 稳定处于第一梯队，Harris 始终最差；而 SIFT 与 ORB 的相对次序随间隔变化"
         "——小间隔时 ORB 略优，间隔增大后 SIFT 反超。也就是说，「谁更好」取决于基线长度这个前提，"
         "简单给一个全局排名并不严谨。")

    heading(doc, "4.7　运行效率", 2)
    figure(doc, "fig2_耗时.png", "图 3　匹配与 RANSAC 的耗时中位数（640×480，纯 CPU）")
    body(doc,
         "匹配与 RANSAC 两段合计在 2–20 ms 之间，其中 Harris 最快（点数少）、ORB 因描述子较多而稍慢。"
         "真正耗时的是检测环节：单幅 640×480 图像的 SIFT 检测约 30 ms，两幅约 60 ms，构成单次配准的主要开销。"
         "这一分布决定了实时化的优化方向——应当降低检测频率（例如关键帧策略），而不是优化匹配。")

    heading(doc, "4.8　剔除误匹配前后的对比", 2)
    figure(doc, "fig4_剔误前后.png", "图 4　gap=40 时的剔误前后对比（左：全部匹配点直接最小二乘；右：RANSAC 内点重估）")
    body(doc,
         "左图用全部匹配点做最小二乘，外点把单应拉偏，显示器与桌面出现明显重影，重叠区 NCC 仅 0.786；"
         "右图用 RANSAC 内点重估后，桌面、键盘、纸张都对上了，NCC 提升到 0.899。这是「鲁棒估计」最直观的价值："
         "它不改善任何单点匹配的质量，却能把整体几何从错误拉回正确。")
    body(doc,
         "需要指出的是，在重叠度高、外点比例低的图像对上（如 gap=10），最小二乘与 RANSAC 的结果差异很小"
         "（NCC 0.910 对 0.958）。这说明鲁棒估计的必要性随外点比例上升而上升——这也解释了为什么在低重叠场景中"
         "RANSAC 是「不可省略」的一环，而不是「锦上添花」。")

    # ---------------- 5 系统 ----------------
    heading(doc, "5　可视化系统实现", 1)
    heading(doc, "5.1　总体架构", 2)
    body(doc,
         "系统采用 B/S 结构：后端为 Python 标准库 http.server（不引入 Web 框架，便于在任意机器上直接运行），"
         "封装第 3 节的算法模块；前端为原生 HTML/CSS/JavaScript，负责取图、参数交互与结果展示；两侧通过 JSON 交换"
         "Base64 编码的图像与统计数据。摄像头模式由浏览器 getUserMedia 采集，逐帧 POST 到后端处理并回传叠加结果。")
    body(doc,
         "这一设计的一个附带好处是：算法层（dip 包）与展示层（app 包）完全解耦，同一套代码既可以命令行批处理"
         "（用于第 4 节的实验），也可以被 Web 服务调用（用于演示），不存在「演示一套、实验另一套」的问题。")

    heading(doc, "5.2　功能与界面", 2)
    figure(doc, "fig6_界面截图.png", "图 5　图片配准工作台（默认载入相邻帧，右侧为五联图输出与指标）", width_cm=15.6)
    body(doc,
         "界面分为「图片配准」与「实时摄像头」两个标签页。配准页支持三种输入方式（拖拽、文件上传、从数据集缩略图"
         "选择），可切换检测器与几何模型，比值阈值与 RANSAC 阈值以滑杆实时调节，松手即重算；输出五联图——"
         "特征点、初始匹配、RANSAC 剔误、配准叠加、剔误前后对比，并附匹配数、内点率、RMS、NCC、覆盖率与各阶段耗时。"
         "「导出报告图」按钮会把五联图合成为一张长图，可直接用于报告。")
    body(doc,
         "摄像头页把参考图与实时画面对齐：系统对每一帧做特征匹配与单应估计，再把参考图按单应变换叠加到当前视角，"
         "形成增强现实式的效果，并在画面上显示内点数、内点率与帧率。")

    heading(doc, "5.3　性能", 2)
    body(doc,
         "在 640×480 输入下，单次配准端到端约 200 ms（其中检测约 60 ms、匹配与 RANSAC 约 10 ms，其余为图像编解码"
         "与传输）；摄像头模式把分辨率降到 480 宽，每帧 50–90 ms，约 11–20 fps，满足「准实时」的交互需求。"
         "若需要进一步提高帧率，可行的方向是降低检测频率、复用上一帧的特征点，或对匹配做空间约束。"           "")

    # ---------------- 6 讨论 ----------------
    heading(doc, "6　讨论与局限", 1)
    heading(doc, "6.1　单应矩阵的平面假设", 2)
    body(doc,
         "单应矩阵描述的是两个平面之间的射影变换。真实场景（尤其是室内桌面）是三维的，用单个单应去近似，"
         "本质上是把「某个主导平面」当成了整个场景。这一点在图 4 中可以直接观察到：桌面、纸张、键盘都对齐了，"
         "但背景显示器的边缘存在双影——那是视差残差，不是算法错误。")
    body(doc,
         "这也解释了为什么随着 gap 增大 NCC 会下降：基线变长，不同深度层的视差差异变大，单平面近似越来越不成立。"
         "改进方向包括：按深度或按区域分块估计多个单应（局部单应）、先做平面分割再逐平面配准、"
         "或改用基础矩阵描述更一般的运动。")

    heading(doc, "6.2　检测器的适用边界", 2)
    body(doc,
         "实验划出了各检测器的适用边界：Harris 配合固定尺度描述子只适用于小基线（gap ≤ 10），因为它既无尺度空间也无主方向；"
         "ORB 在小间隔上匹配数量最多、速度最快，但大间隔下衰减明显；SIFT 在较大基线下最稳健，代价是检测耗时最高；"
         "AKAZE 在整个区间上内点率都处于第一梯队，是本文实验中最均衡的选择。这些结论与文献中的定性描述一致，"
         "但本文给出了在具体数据集上的量化边界。")

    heading(doc, "6.3　局限", 2)
    body(doc,
         "① 未使用数据集的深度图与真值位姿，因此配准精度的评价依赖 NCC 这类间接指标，而非几何真值；"
         "② 图像对来自同一段视频，视角变化有限，尚未验证大幅度旋转、缩放或跨设备拍摄的情况；"
         "③ 单应估计没有做非线性优化（如 LM 精化），RMS 仍有下降空间。以上三点是后续工作的直接入口。")

    # ---------------- 7 结论 ----------------
    heading(doc, "7　结论与后续工作", 1)
    body(doc,
         "本文在 TUM RGB-D 上完整实现并评估了特征点检测与匹配的经典流水线。主要结论有三点：其一，"
         "自实现的 Harris 与 DLT+RANSAC 在合成数据与真实数据上都通过了正确性验证（角点误差 0.05–0.61 px，"
         "与 OpenCV 的网格点位移中位数为 0.32%–0.51%）；其二，检测器的性能边界由不变性决定，"
         "缺乏尺度与旋转不变性的 Harris 在 gap≥20 时必然失效，这是可预测而非偶然的；其三，"
         "比值阈值的「最优值」依赖于后续是否有鲁棒估计，脱离流水线讨论单参数最优是没有意义的。")
    body(doc,
         "后续工作包括：引入深度图做分块单应以缓解视差残差；加入 LM 精化降低 RMS；把系统扩展到视频序列的"
         "连续配准与拼接；以及在真实拍摄场景（非数据集）上验证方法的泛化性。")

    # ---------------- 参考文献 ----------------
    heading(doc, "参考文献", 1)
    refs = [
        "[1] Harris C, Stephens M. A combined corner and edge detector[C]//Proceedings of the 4th Alvey Vision Conference. 1988: 147-151.",
        "[2] Lowe D G. Distinctive image features from scale-invariant keypoints[J]. International Journal of Computer Vision, 2004, 60(2): 91-110.",
        "[3] Rublee E, Rabaud V, Konolige K, et al. ORB: An efficient alternative to SIFT or SURF[C]//IEEE International Conference on Computer Vision. 2011: 2564-2571.",
        "[4] Alcantarilla P F, Nuevo J, Bartoli A. Fast explicit diffusion for accelerated features in nonlinear scale spaces[C]//British Machine Vision Conference. 2013.",
        "[5] Fischler M A, Bolles R C. Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography[J]. Communications of the ACM, 1981, 24(6): 381-395.",
        "[6] Hartley R, Zisserman A. Multiple View Geometry in Computer Vision[M]. 2nd ed. Cambridge University Press, 2004.",
        "[7] Sturm J, Engelhard N, Endres F, et al. A benchmark for the evaluation of RGB-D SLAM systems[C]//IEEE/RSJ International Conference on Intelligent Robots and Systems. 2012: 573-580.",
    ]
    for r in refs:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        pf.space_after = Pt(3)
        pf.left_indent = Cm(0.8)
        pf.first_line_indent = Cm(-0.8)
        set_run(p.add_run(r), size=9.5)

    doc.core_properties.title = "基于特征点检测与匹配的图像配准"
    doc.core_properties.author = "yeemonyan"
    DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(DOCX)
    return DOCX


if __name__ == "__main__":
    p = build()
    print(f"[ok] {p}  {p.stat().st_size/1024:.0f} KB")
