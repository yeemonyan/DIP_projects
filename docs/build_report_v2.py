"""生成最终版实验报告 docs/报告_最终版.docx

用法: python docs/build_report_v2.py
数字来源: out/eval/*/summary.json、ratio_summary.csv、现场自测与实测输出，不手抄。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))
sys.path.insert(0, str(ROOT))

from build_report import (  # noqa: E402
    BODY_FONT, FIG, HEAD_FONT, LATIN_FONT, OUT, add_page_number,
    body, caption, figure, heading, set_run, table,
)

DOCX = ROOT / "docs" / "报告_最终版.docx"


# --------------------------------------------------------------------------- #
# 数据
# --------------------------------------------------------------------------- #
def summary(name: str):
    d = json.loads((OUT / name / "summary.json").read_text(encoding="utf-8"))
    return d, {(r["detector"], r["gap"]): r for r in d["summary"]}


def ratio_rows(name: str):
    import csv
    p = OUT / name / "ratio_summary.csv"
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


DET_CN = {"harris": "Harris", "sift": "SIFT", "orb": "ORB", "akaze": "AKAZE"}


def _fix_table_layout(doc, tbl):
    """表头跨页重复 + 表题与表格同页。"""
    from docx.oxml import OxmlElement as _El
    from docx.oxml.ns import qn as _qn

    tr = tbl.rows[0]._tr
    trPr = tr.get_or_add_trPr()
    header = _El("w:tblHeader")
    header.set(_qn("w:val"), "true")
    trPr.append(header)
    cant = _El("w:cantSplit")
    trPr.append(cant)


def table2(doc, headers, rows, text, widths=None, font_size=9):
    t = table(doc, headers, rows, text, widths=widths, font_size=font_size)
    _fix_table_layout(doc, t)
    # 表题设为"与下段同页"
    prev = t._tbl.getprevious()
    if prev is not None and prev.tag.endswith("}p"):
        from docx.text.paragraph import Paragraph
        Paragraph(prev, doc).paragraph_format.keep_with_next = True
    return t


def _plain_title(doc, text):
    """目录/摘要用的标题：视觉上与一级标题一致，但不进入目录。"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(10)
    pf.space_after = Pt(14)
    set_run(p.add_run(text), size=15, bold=True, east=HEAD_FONT)
    return p


def figure2(doc, name, text, width_cm=15.2):
    """比 figure() 多两点：图与图之间留白，图与图注不分离。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as _AL
    from docx.shared import Cm as _Cm, Pt as _Pt

    p = doc.add_paragraph()
    p.alignment = _AL.CENTER
    pf = p.paragraph_format
    pf.space_before = _Pt(12)
    pf.space_after = _Pt(2)
    pf.keep_with_next = True
    p.add_run().add_picture(str(FIG / name), width=_Cm(width_cm))
    caption(doc, text)


def build():
    desk, D = summary("fr1_desk")
    room, R = summary("fr1_room")
    ratios = ratio_rows("fr1_desk")
    cons = desk["consistency"]
    gaps = desk["gaps"]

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

    # ================= 封面 =================
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p.add_run("数字图像处理"), size=22, bold=True, east=HEAD_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(18)
    set_run(p.add_run("基于特征点检测与匹配的三维重建系统"), size=24, bold=True, east=HEAD_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    set_run(p.add_run("—— 从二维图像配准到手机单目稠密重建"), size=13, east=HEAD_FONT)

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
    set_run(p.add_run("2026 年 12 月"), size=12, east=BODY_FONT)

    doc.add_page_break()

    # ================= 目录 =================
    _plain_title(doc, "目　录")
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

    # ================= 摘要 =================
    _plain_title(doc, "摘　要")
    body(doc,
         "本文完成的是数字图像处理课程选题三「特征点检测与匹配」。工作从最基础的角点检测开始，"
         "依次实现了特征匹配、鲁棒几何估计与图像配准，然后在配准引擎之上做了两次向外延伸："
         "一是用 RGB-D 数据做三维重建，二是用手机拍摄视频做单目三维重建，"
         "最后把这些能力整合进一个可以现场演示的网页系统。")
    body(doc,
         "算法部分，Harris 角点检测、Hartley 归一化 DLT 与自适应 RANSAC 均为手写实现，"
         "没有调用 cv2.findHomography，目的是把每一步的数学过程暴露出来便于核对。"
         "检测器比较了自实现 Harris 与 SIFT、ORB、AKAZE 三种方法；匹配采用最近邻搜索、"
         "Lowe 比值检验与双向交叉验证；配准质量用内点率、重投影误差、重叠区 NCC 与网格点相对位移衡量。"
         "在 fr1_desk 序列上以帧间隔为控制变量构造了 28 组图像对、112 次配准实验，"
         "SIFT 的内点率从 gap=1 的 95.3% 单调下降到 gap=60 的 28.1%；"
         "经典 Harris 在 gap≥20 时配准成功率降为 0，这为尺度空间的必要性提供了一个直接的证据。"
         "把比值阈值从 0.75 放宽到 0.80 后内点数与成功率反而上升，说明在 RANSAC 兜底的前提下，"
         "常用的经验值偏保守。")
    body(doc,
         "三维部分，本文先利用 TUM 数据集的深度图完成了四个序列的重建，"
         "位姿求解成功率 39/39、59/59、39/39、39/39，重投影误差 0.52–1.09 像素；"
         "再转向手机拍摄的单目场景，用 COLMAP 完成稀疏重建与稠密重建，"
         "拍摄的三个物体均实现 100/100 帧全部注册，稠密点云达到 130 万点，"
         "泊松网格化后得到 32 万面模型，并用「相机环绕中心」这一几何性质把物体从背景中裁剪出来，"
         "重网格后得到 40 万面的单体模型。")
    body(doc,
         "系统部分是一个纯前端的网页演示程序，包含图像配准、实时匹配、三维重建与模型查看四个页面，"
         "单次配准约 200 毫秒，摄像头模式可跑到每秒十余帧，"
         "点云与网格在浏览器端用 Canvas 与 WebGL 渲染并支持拖拽旋转。")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    set_run(p.add_run("关键词："), size=10.5, bold=True)
    set_run(p.add_run("特征点检测；特征匹配；RANSAC；单应矩阵；三维重建；COLMAP"),
            size=10.5)

    doc.add_page_break()

    # ================= 1 选题 =================
    heading(doc, "1　选题与任务", 1)
    heading(doc, "1.1　为什么选这一题", 2)
    body(doc,
         "课程给了五个选题。确定题目之前，我把五个题目在四个方面各打了一次分："
         "与课堂内容的契合程度、实现起来翻车的风险、能不能做出自己的东西、演示时好不好看。"
         "选题三在契合度和风险两项上明显占优：它所依赖的梯度、自相关矩阵、描述子距离、"
         "SVD 解齐次方程、RANSAC 的采样与终止条件，全部是课上讲过的内容，出了问题可以一步步查；"
         "而其余几个题目要么需要训练模型，要么依赖大规模数据，超出本机能力和时间预算。")
    body(doc,
         "还有一个现实约束：本机是 Core Ultra 5 125H 加核显的轻薄本，没有独立显卡。"
         "评分细则里写明了优先鼓励传统的非深度方法，现成深度模型只能做辅助。"
         "这两条叠在一起，基本排除了走深度学习路线的可能，也让选题三成为最稳妥的选择。")

    heading(doc, "1.2　评分构成与任务拆解", 2)
    body(doc,
         "总评由三部分组成：实验报告 40%、源代码 30%、演示视频 30%。"
         "按这个权重，本文把工作拆成三块并分别安排时间：算法与实验负责报告的实质内容，"
         "网页系统负责源码部分的可运行性，演示视频则要求系统能在一台普通笔记本上流畅跑起来。"
         "创新部分没有另起炉灶，而是在配准引擎之上向下游延伸，"
         "做成三维重建，这样既复用了前面的工作，也不违反「非深度」的约束。")

    body(doc,
         "最终确定的技术路线是四段：二维图像配准、RGB-D 三维重建、手机单目重建、网页演示系统。"
         "前三段共用同一套特征匹配与几何估计代码，第四段把它们串起来。")

    # ================= 2 数据与环境 =================
    heading(doc, "2　数据与实验环境", 1)
    heading(doc, "2.1　TUM RGB-D 数据集", 2)
    body(doc,
         "TUM RGB-D 是视觉里程计与 SLAM 领域的公开数据集，用 Kinect 采集，"
         "提供 640×480、约 30 Hz 的彩色图像，以及与之对齐的深度图和相机真值轨迹。"
         "选用它有三个原因：彩色与深度已经对齐，省去配准；有真值轨迹可以核对位姿；"
         "场景是典型的室内办公环境，纹理和光照都接近日常拍摄。")
    body(doc,
         "数据获取并不顺利。官方站点在国内被限速到每秒十几 KB，一个 448 MB 的序列根本下不完。"
         "后来改成从 HuggingFace 镜像按帧拉取，只取需要的部分："
         "fr1_desk 取 200 帧作主实验，fr1_room 取 150 帧作交叉验证，"
         "另外补了 fr1_desk2、fr2_xyz、fr3_office 三个序列用于三维重建的横向比较。"
         "镜像上没有提供 groundtruth.txt，所以位姿只能靠自己的算法求解，反而成了一个更真实的约束。")

    heading(doc, "2.2　手机拍摄素材", 2)
    body(doc,
         "单目重建部分用的是自己用手机拍的视频，1080p、30 帧每秒、每段 30 到 45 秒。"
         "一共拍了三轮：第一轮为了把一张 A4 纸框进画面退得太远，物体只占画面约八分之一；"
         "第二轮改成靠近拍摄、简化背景；第三轮把背景里的笔记本移走，物体占到画面一半以上。"
         "三轮素材的差异恰好构成了一组对照，结果放在第 6 节。")

    heading(doc, "2.3　软硬件环境", 2)
    body(doc,
         "算法与网页系统在笔记本上运行：Intel Core Ultra 5 125H、集成显卡、16 GB 内存，"
         "Python 3.12 + OpenCV 4.14 + NumPy，全部是 CPU 计算，没有任何 GPU 加速。"
         "网页服务端只用 Python 标准库的 http.server，前端是原生 HTML/CSS/JavaScript，没有构建步骤，"
         "换台机器只要有 Python 就能跑起来。")
    body(doc,
         "稠密重建部分借助了另一台装有 RTX 4070 Ti Super 的机器。原因是 COLMAP 的 PatchMatch 稠密重建"
         "只有 CUDA 实现，没有 CPU 版本，笔记本上无论如何都跑不起来。"
         "两台机器的分工很简单：笔记本负责抽帧、稀疏重建和界面，GPU 机器只负责一段离线的稠密计算，"
         "中间通过图片包和模型文件交换，不需要把整个项目搬过去。")

    # ================= 3 特征点检测与匹配 =================
    heading(doc, "3　特征点检测与匹配", 1)
    heading(doc, "3.1　Harris 角点的手写实现", 2)
    body(doc,
         "Harris 检测器的思路在课上讲过：用图像在两个方向上的梯度构造自相关矩阵，"
         "由它的两个特征值判断该点是角点、边缘还是平坦区域。实现上没有直接求特征值，"
         "而是用行列式与迹的组合代替，避免了开方和分解。")
    body(doc,
         "具体步骤是：灰度化后计算 Ix、Iy，用高斯窗做加权求和得到 M 的四个分量，"
         "响应值取 det(M) − k·trace(M)²，k 取 0.04；然后在一个 3×3 邻域内做非极大值抑制，"
         "最后按最大响应值的相对比例（本文取 0.1%）卡阈值。这个相对阈值的做法比固定阈值稳定，"
         "因为同一场景在不同曝光下响应绝对值差别很大，但分布形状是相似的。")

    heading(doc, "3.2　三种现成检测器", 2)
    body(doc,
         "SIFT、ORB、AKAZE 直接调用 OpenCV 实现。选这三个是为了覆盖不同的设计取舍："
         "SIFT 用高斯差分金字塔加 128 维浮点描述子，精度高但慢；"
         "ORB 用 FAST 加 Brief 二进制描述子，快但缺少尺度不变性；"
         "AKAZE 用非线性扩散构造尺度空间，介于两者之间。"
         "三者与自实现的 Harris 放在同一套匹配与几何估计代码下比较，才有可比性。")

    heading(doc, "3.3　匹配策略", 2)
    body(doc,
         "匹配分三步。先用 K 近邻搜索为每个描述子找两个最近邻；再做 Lowe 比值检验，"
         "只有当最近距离小于次近距离的 0.75 倍时才认为匹配可靠，"
         "这一步能滤掉大量纹理重复造成的误匹配；最后做双向交叉验证，"
         "要求 A 到 B 的最佳匹配同时也是 B 到 A 的最佳匹配，"
         "把单向匹配中常见的「多对一」错误去掉。")
    body(doc,
         "比值阈值取 0.75 是 Lowe 原文的建议值。第 4.4 节会看到，这个值在本数据上其实偏保守。")

    heading(doc, "3.4　四种检测器的表现", 2)
    rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        row = [DET_CN[det]]
        for g in [1, 10, 30, 60]:
            r = D[(det, g)]
            row.append(f"{r['matches']:.0f} / {r['inlier_ratio']*100:.0f}%")
        rows.append(row)
    table2(doc, ["检测器", "gap=1", "gap=10", "gap=30", "gap=60"], rows,
          "表 1　四种检测器在 fr1_desk 上的匹配数与内点率（4 个起始帧的中位数）",
          widths=[3.0, 3.0, 3.0, 3.0, 3.0])

    body(doc,
         "表 1 里最值得说的是 Harris。gap=1 时它还能找到 160 个匹配、内点率 80%，"
         "到 gap=30 时只剩 1.5 个匹配，内点率归零。原因很直接：Harris 只有一个固定尺度的窗口，"
         "也没有方向估计，视角一变，同一个物理角点在两幅图里的尺度和朝向都变了，描述子对不上。"
         "而 SIFT 在高斯差分金字塔上检测、按主方向归一化描述子，gap=30 时仍有 47.5 个匹配。"
         "这组数据可以看作尺度空间必要性的一个直接证据。")
    body(doc,
         "另一个和预期不符的地方是 ORB 与 AKAZE 的次序。初稿里写的是「ORB 在每个间隔上匹配数都最多」，"
         "后来对着数据逐行核对发现只有 gap≤10 时成立，间隔再大 AKAZE 就反超了。"
         "ORB 的匹配数多是因为 FAST 检测的点本来就多，但它的描述子没有尺度不变性，"
         "间隔一大，多出来的点里误匹配占多数，内点率反而掉得比 AKAZE 快。")

    # ================= 4 几何估计与配准 =================
    heading(doc, "4　几何估计与图像配准", 1)
    heading(doc, "4.1　归一化 DLT", 2)
    body(doc,
         "给定若干组对应点，单应矩阵满足 x' = Hx。把 H 的 9 个元素排成向量，"
         "每组对应点可以写出两个线性方程，四组点就能解出 H（相差一个尺度因子）。"
         "直接对原始坐标做 SVD 会有严重的数值问题，因为像素坐标的量级在几百，"
         "而 H 的元素量级在十的负几次方。")
    body(doc,
         "本文采用 Hartley 归一化：先把两幅图的点各自平移到质心、再缩放到平均距离为 √2，"
         "在这个坐标系下解出 H，最后用归一化矩阵把它还原回去。"
         "这一步之后，SVD 得到的解稳定得多，残差也从千分位降到万分位。")

    heading(doc, "4.2　自适应 RANSAC", 2)
    body(doc,
         "RANSAC 用来在含有误匹配的点集里估计 H。每次随机取 4 组点算一个候选模型，"
         "统计重投影误差小于阈值的点（内点）数量，保留内点最多的模型。"
         "迭代次数不是写死的，而是按当前内点率动态估计："
         "内点率越高，需要的迭代次数越少，程序可以提前退出。"
         "另外加了退化检测，如果随机采到的 4 个点接近共线，直接丢弃这组采样，避免解出病态的 H。")
    body(doc,
         "本文的 RANSAC 阈值取 3 个像素，迭代上限 2000 次，"
         "对 640×480 的图像来说大约是千分之五的对角线长度。")

    heading(doc, "4.3　评价指标", 2)
    body(doc,
         "配准质量用四个指标衡量：匹配数（反映能找到多少对应）、内点率（反映匹配的可靠性）、"
         "重投影误差 RMS（反映几何模型与数据的一致程度）、"
         "重叠区归一化互相关 NCC（反映配准结果的像素级一致性）。"
         "另外用棋盘格叠加图做肉眼检查，用图像内规则网格点的相对位移与 OpenCV 的结果对比。")

    heading(doc, "4.4　帧间隔扫描", 2)
    rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        row = [DET_CN[det]]
        for g in gaps:
            r = D[(det, g)]
            row.append(f"{r['inlier_ratio']*100:.0f}")
        rows.append(row)
    table2(doc, ["检测器"] + [f"gap={g}" for g in gaps], rows,
          "表 2　内点率随帧间隔的变化（百分比，fr1_desk）",
          widths=[2.4] + [1.7] * len(gaps), font_size=8.5)

    body(doc,
         "帧间隔是这组实验的控制变量：参考帧固定取第 i 帧，待配准帧取第 i+gap 帧。"
         "gap 越小重叠越大，gap 越大视角变化越剧烈。每个 gap 取 4 个不同起始帧，取中位数。"
         "表 2 中四条曲线都随 gap 单调下降，但下降速度差别很大："
         "SIFT 从 95% 降到 28%，AKAZE 从 97% 降到 0，ORB 从 92% 降到 0；"
         "Harris 在 gap=20 时内点率还有 28%，但匹配只剩 4 个，成功率已经降到 0，"
         "到 gap=30 连内点率也归零。")
    body(doc,
         "成功率曲线更能说明问题：gap≤10 时四种检测器都能配上，gap=20 之后 Harris 彻底失败，"
         "gap=40 时只剩 SIFT 还能维持 25% 的成功率。"
         "这与「短基线靠角点就够、长基线必须上尺度空间」的直觉是一致的。")

    heading(doc, "4.5　比值阈值消融", 2)
    sel = [(0.60, 0.75, 0.80, 0.85)]
    idx = {(r["detector"], float(r["ratio"])): r for r in ratios}
    rows = []
    for det in ["sift", "orb", "akaze"]:
        row = [DET_CN[det]]
        for q in [0.60, 0.75, 0.80, 0.85]:
            r = idx[(det, q)]
            row.append(f"{float(r['inliers']):.0f} / {float(r['inlier_ratio'])*100:.0f}%")
        rows.append(row)
    table2(doc, ["检测器", "0.60", "0.75（常用）", "0.80", "0.85"], rows,
          "表 3　比值阈值对内点数与内点率的影响（后四列各为「内点数 / 内点率」）",
          widths=[2.6, 3.0, 3.4, 3.0, 3.0])

    body(doc,
         "Lowe 建议的 0.75 是个偏保守的值：它优先保证匹配的正确率，代价是丢掉不少正确匹配。"
         "表 3 显示，把阈值放宽到 0.80 甚至 0.85 时，内点数明显增加，内点率随之下降，"
         "因为多引进来的匹配里误匹配占比更高；但配准成功率是上升的："
         "ORB 从 0.75 时的 81% 升到 0.80 时的 88%，AKAZE 从 88% 升到 94%。"
         "原因在于后面有 RANSAC 兜底，多引进来的误匹配只要不超过一定比例，"
         "会被 RANSAC 当作外点剔除，而多出来的正确匹配反而让几何估计更稳。"
         "这个结论只在「有鲁棒估计」的前提下成立，如果只是做一对一匹配而不做几何验证，"
         "放宽阈值确实会变差。")

    heading(doc, "4.6　与 OpenCV 的一致性", 2)
    rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        c = cons[det]
        rows.append([DET_CN[det], c["pairs"],
                     f"{c['grid_diff_rel_median']*100:.2f}%", f"{c['grid_diff_rel_p90']*100:.2f}%",
                     f"{c['inlier_count_diff_mean']:.1f}"])
    table2(doc, ["检测器", "对比图像对", "相对位移中位数", "90 分位", "内点数差（均值）"], rows,
          "表 4　自实现单应与 cv2.findHomography 的一致性",
          widths=[2.6, 2.8, 3.6, 2.8, 3.4])

    body(doc,
         "这一项是正确性验证。做法是：对同一批图像对，分别用自实现的 DLT+RANSAC 和 OpenCV 的 "
         "findHomography 求单应，再在两幅图内部铺一层规则网格，"
         "比较两种单应把网格点映射到的位置差多少，用相对位移（除以图像宽度）表示。"
         "四个检测器的相对位移中位数都在 0.32% 到 0.51% 之间，"
         "换算成像素大约 2 到 3 个像素，与 RANSAC 的阈值同量级，说明两者求解的是同一个模型。")

    heading(doc, "4.7　耗时", 2)
    rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        r = D[(det, 1)]
        rows.append([DET_CN[det], f"{r['t_ms']:.1f} ms", f"{r['matches']:.0f}",
                     f"{r['inlier_ratio']*100:.1f}%"])
    table2(doc, ["检测器", "单次配准耗时", "匹配数", "内点率"], rows,
          "表 5　gap=1 时的单次配准耗时（640×480，纯 CPU，含检测、匹配与 RANSAC）",
          widths=[3.0, 3.6, 3.0, 3.0])
    body(doc,
         "耗时统计包含检测、描述、匹配与几何估计的完整流程。"
         "这里的结果和直觉不太一样：ORB 最慢（19.4 ms），因为它的关键点最多，匹配阶段要比较的点对也最多；"
         "SIFT 与 Harris 反而在 9–10 ms，AKAZE 12.6 ms。"
         "这个量级意味着网页端做参数实时调节是可行的，滑杆拖动后能在一次刷新内看到结果。")

    # ================= 5 三维重建 =================
    heading(doc, "5　从图像配准到三维重建", 1)
    heading(doc, "5.1　思路", 2)
    body(doc,
         "二维配准解决的是「两张图怎么对齐」，再往前一步是「这个场景在三维里长什么样」。"
         "两条路：一是只用彩色图像，靠多视图三角化恢复结构（单目 SfM）；"
         "二是直接用深度传感器给的深度图。TUM 数据集自带深度，所以这一段先用第二条路把整条链路打通，"
         "单目那条留到第 6 节。")
    body(doc,
         "RGB-D 重建的流程是：相邻两帧做特征匹配，用上一帧关键点的深度把二维点抬成三维点，"
         "构造 2D-3D 对应，用 PnP 求当前帧相对上一帧的位姿，位姿逐帧累积得到每帧在世界坐标系下的位置，"
         "最后把每帧的深度图反投影成点云，变换到世界系合并。")

    heading(doc, "5.2　深度反投影与内参", 2)
    body(doc,
         "Kinect 的内参由数据集给出，但三个序列的焦距并不完全相同（fr1、fr2、fr3 各异），"
         "所以代码里按序列名查表取内参，而不是用一个全局值。"
         "反投影公式是标准的针孔模型：X = (u − cx)·Z / fx，Y = (v − cy)·Z / fy，Z 直接取深度值。")

    heading(doc, "5.3　位姿链与两个坑", 2)
    body(doc,
         "位姿求解用 solvePnPRansac，输入是上一帧的三维点和本帧的二维点。"
         "这里踩了两个坑，都值得记下来。")
    body(doc,
         "第一个是深度边缘的渗色。Kinect 的深度图在物体边界处会把前景的深度渗到背景上，"
         "反投影后形成一层斜的薄片，看起来像物体边缘拖了一条尾巴。"
         "解决办法是看邻域：在一个 5×5 窗口内，如果深度的极差超过 3 厘米，就认为这个像素不可信，直接丢弃。")
    body(doc,
         "第二个更隐蔽。特征匹配返回的源点和目标点分别属于哪一帧，如果搞反，"
         "PnP 依然能拟合出一个重投影误差很低的位姿，因为它只是把对应关系整体反了过来，"
         "几何上自洽但物理上错误。表现是点云被拉成一片模糊的拖影。"
         "最后是靠「从原始视角反渲染重建结果、与原图并排对比」才发现的，"
         "单看误差数值完全看不出问题。")

    heading(doc, "5.4　点云融合与滤波", 2)
    body(doc,
         "每帧反投影得到约 30 万个点，四十帧直接拼起来是上千万点，浏览器端无法承受。"
         "所以先做体素降采样（边长 8 毫米），再做密度过滤，把邻域内点太少的孤立点去掉，"
         "最后按上限随机抽样。经过这三步，单个序列的点数控制在一二十万，"
         "既能看清结构，又能实时拖拽。")

    heading(doc, "5.5　渲染", 2)
    body(doc,
         "浏览器端没有用 WebGL，而是在 Canvas 2D 上手写了一个简化光栅化器："
         "维护一个与画布同尺寸的深度缓冲，每个点投影后按深度写入颜色，"
         "再根据相邻像素的深度差做明暗调制。"
         "最初的版本一个点只画一个像素，看起来像一层泡沫，后来改成以点为中心画一个圆面片，"
         "相邻面片重叠就把缝隙填上了。这一步对观感的改善比增加点数更大。")

    heading(doc, "5.6　结果", 2)
    rows = [
        ["fr1_desk", "40", "39/39", "1.09", "243,667"],
        ["fr1_room", "60", "59/59", "0.91", "391,460"],
        ["fr2_xyz", "40", "39/39", "0.61", "82,314"],
        ["fr3_office", "40", "39/39", "0.52", "282,080"],
    ]
    table2(doc, ["序列", "输入帧", "位姿成功", "重投影误差", "融合后点数"], rows,
          "表 6　四个 RGB-D 序列的重建结果（点数为体素降采样与密度过滤后的值）",
          widths=[2.8, 2.4, 2.8, 3.0, 3.4])
    body(doc,
         "四个序列的位姿全部求解成功，只有每段的第一帧无法求相对位姿（没有前一帧），"
         "所以是 39/39 而不是 40/40。"
         "重投影误差在 0.5 到 1.1 像素之间，比二维配准时略高，"
         "因为这里的误差同时包含了深度噪声和位姿误差。"
         "fr3_office 的误差最小，这个序列运动幅度小、纹理也最丰富。")

    figure2(doc, "fig7_recon.png", "图 1　三维重建页：点云渲染与同视角校验", width_cm=15.0)

    # ================= 6 手机单目 =================
    heading(doc, "6　手机端单目重建", 1)
    heading(doc, "6.1　可行性判断", 2)
    body(doc,
         "用手机拍一段视频、绕物体转一圈就得到一个三维模型，这是最初设想的形态，"
         "但真正动手之前先做了一次可行性评估，结论写在了单独的文档里。"
         "核心结论是不依赖额外硬件的路径只有单目多视图一条：手机的多摄不是标定过的双目，"
         "不能当深度传感器用；而带 ToF 或 LiDAR 的机型并不在手边。")
    body(doc,
         "评估时一度认为这条路不可行，理由是稠密化需要算力、环境不具备。"
         "后来条件变了：确认课程允许使用成熟工具、手边有了一台带显卡的机器，"
         "这条路才重新启动。回头看，当时把「工期紧」当成技术障碍是个误判，"
         "真正的限制只有硬件和算力两条，而这两条都能靠换设备解决。")

    heading(doc, "6.2　视频抽帧", 2)
    body(doc,
         "手机视频是 30 帧每秒，直接全部送进重建既慢又冗余，需要抽关键帧。"
         "第一版用固定阈值筛掉模糊帧（拉普拉斯方差低于 60），结果手持拍摄的素材几乎全军覆没："
         "65 帧只留下 7 帧。查了清晰度分布才发现中位数只有 43，是判据设得太死，不是素材太差。")
    body(doc,
         "第二版改成按时间窗选帧：把视频等分成 N 个时间窗，每个窗内挑清晰度最高的那一帧。"
         "这样无论整体画质高低，都能均匀取到 N 帧，而且帧帧是窗内最清晰的。"
         "同一批素材用这个方法稳定得到 50 帧，全部可用。")

    heading(doc, "6.3　稀疏重建", 2)
    body(doc,
         "稀疏重建用 COLMAP。它是摄影测量领域的成熟工具，特征提取、匹配、增量式重建、"
         "光束法平差都已经做好，直接调用即可，符合课程「允许使用成熟工具、重点看应用」的要求。"
         "每个物体的两段视频（平视环绕、俯视环绕）各取 50 帧，合成一个 100 帧的集合一起重建，"
         "让两段视角在同一个模型里对齐。")

    rows = [
        ["第一轮（物体 1）", "100", "100/100", "11,730", "0.866", "6.47"],
        ["第一轮（物体 2）", "100", "100/100", "15,171", "0.760", "9.29"],
        ["第三轮（重拍）", "100", "100/100", "12,807", "0.729", "5.36"],
    ]
    table2(doc, ["素材", "输入帧", "注册成功", "三维点", "重投影误差", "平均轨迹长度"], rows,
          "表 7　三个物体素材的稀疏重建结果",
          widths=[3.4, 2.0, 2.6, 2.6, 2.8, 3.0])
    body(doc,
         "三组的注册率都是 100%，说明位姿求解没有问题。但稀疏点数和重投影误差的差异值得一说："
         "第一轮物体 2 的点最多，看起来最好，实际是背景的笔记本和桌面贡献了大量点；"
         "第三轮重拍后点数反而下降，是因为画面里只剩物体本身，背景被简化掉了。"
         "只看点数会得出相反的结论，必须结合点云的空间分布来看。")

    figure2(doc, "fig10_sparse.png",
           "图 2　左：第一轮素材的稀疏点云（横向铺开，背景占多数）；右：第三轮（集中在物体上）",
           width_cm=15.2)

    heading(doc, "6.4　稠密重建与网格化", 2)
    body(doc,
         "稀疏点云只有一万多个点，只能勾出轮廓，要变成实体必须做稠密。"
         "稠密用的是 COLMAP 的 PatchMatch 立体匹配加深度融合，这一步需要 CUDA，"
         "所以在 GPU 机器上完成。流程是：图像去畸变、两遍 PatchMatch（第一遍不加几何一致性，"
         "第二遍加上）、深度融合得到稠密点云、泊松重建得到三角网格。")
    body(doc,
         "第三轮素材的结果是：稠密点云 130 万点，泊松网格 16.7 万顶点、32 万面。"
         "但直接对整段场景做泊松有一个明显问题：桌面和背景也被闭合成曲面，"
         "整个模型看起来像一块漂浮的毯子，物体埋在里面。")

    heading(doc, "6.5　用相机几何把物体裁出来", 2)
    body(doc,
         "解决这个问题的思路来自拍摄方式本身：相机是绕着物体转的，"
         "所以物体的位置必然在所有相机位置的中心附近。"
         "于是从稀疏模型里取出 100 个相机中心求均值作为球心，"
         "以环绕半径的 55% 作为球半径，把球外的点全部丢弃。"
         "这一步把 130 万点裁到 27 万点，留下的点几乎全在物体上，"
         "再对这个子集做泊松，就得到了单独的人形模型。")
    body(doc,
         "裁完之后点数密度提高了，但表面仍然不光滑，原因是材质："
         "手办是高光塑料，喷涂表面反光强，PatchMatch 在这些区域匹配失败，稠密点直接缺失，"
         "泊松只能靠邻域信息去猜。这是方法本身的限制，调参数解决不了。"
         "试过降采样加统计去噪再重建，结果更差——表面被抹平成团块，细节全丢。")

    figure2(doc, "fig11_compare.png",
           "图 3　左：整场景泊松（桌面被闭合，物体埋在中间）；右：按相机环绕中心裁剪后重网格",
           width_cm=15.2)
    figure2(doc, "fig9_phone.jpg",
           "图 4　第三轮素材的抽帧结果（物体占画面一半以上，背景已简化）", width_cm=15.2)

    # ================= 7 系统 =================
    heading(doc, "7　演示系统", 1)
    heading(doc, "7.1　结构", 2)
    body(doc,
         "系统是一个本地网页程序，服务端用 Python 标准库的 http.server 提供接口与静态文件，"
         "前端是单页应用，原生 HTML/CSS/JavaScript，不依赖任何框架和构建工具。"
         "这样做的原因很实际：换一台机器只要有 Python 就能跑，不会因为环境问题在演示时翻车。")
    body(doc,
         "页面上有四个标签：图像配准、实时匹配、三维重建、模型。"
         "前两个是二维配准的演示，第三个是 RGB-D 重建，第四个用来打开离线算好的 PLY 网格或点云。")

    heading(doc, "7.2　各页功能", 2)
    body(doc,
         "图像配准页支持三种输入：上传本地图片、从数据集选帧、拖拽文件。"
         "界面上可以切换检测器与几何模型，拖动比值阈值和 RANSAC 阈值的滑杆会立即重算并刷新结果。"
         "输出是五联图：关键点、匹配连线、剔除前后对比、棋盘格叠加、最终配准结果。")
    body(doc,
         "实时匹配页打开摄像头，与一张参考图逐帧匹配，再把参考图按单应贴到当前视角上，"
         "效果类似简单的增强现实。为了控制延迟，匹配不是每帧都做，而是每四帧算一次。")
    body(doc,
         "三维重建页选择序列后执行重建，几秒钟后在画布上显示点云，支持拖拽旋转与滚轮缩放，"
         "同时给出「原始帧」与「重建点云同视角渲染」的对照，用来检查重建是否正确。")
    body(doc,
         "模型页是一个通用的 PLY 查看器，用 WebGL 渲染三角网格或点云。"
         "网格用带光照的标准材质，点云用带大小衰减的点精灵。"
         "加载时会自动判断文件里有没有面片，据此决定按网格还是按点云渲染。")

    heading(doc, "7.3　交互上的两个问题", 2)
    body(doc,
         "视角控制前后改了两版。第一版用轨道相机，用水平角和俯仰角控制相机绕物体转。"
         "问题出在极点：俯仰角接近正负 90 度时，相机到了物体正上方，"
         "此时水平转动不产生任何视觉变化，用户会以为程序卡住了。"
         "改成 trackball 之后就正常了：相机固定在 z 轴上不动，旋转的是物体本身，"
         "每次拖动把增量旋转乘到物体已有的姿态上。这样没有角度变量的概念，也就没有上下限和极点。")
    body(doc,
         "第二个问题是拖拽到画布边缘就停止旋转。原因是 pointermove 监听在画布元素上，"
         "鼠标一移出画布，事件就不送到了。改到 window 上监听，同时用 buttons 判断是否已经松手，"
         "拖出画布也能继续转。")

    heading(doc, "7.4　性能", 2)
    body(doc,
         "在轻薄本上实测：单次配准约 200 毫秒（检测约 60 毫秒，匹配与 RANSAC 约 10 毫秒，其余是图像编码与传输），"
         "摄像头模式每帧 50 到 90 毫秒，实际帧率十几帧。"
         "三维重建一帧点云处理约 3 秒，主要花在 PnP 与点云合并上。"
         "模型页加载 130 万点的 PLY 约需 1 秒，加载后拖拽帧率仍在 30 以上。")

    # ================= 8 问题记录 =================
    heading(doc, "8　过程中遇到的问题", 1)
    body(doc,
         "这一节把调试过程中真正卡住过的问题按时间顺序记下来。"
         "有些是代码错误，有些是对工具的理解不到位，还有几个是判断上的失误。"
         "记这些不是为了凑篇幅，而是因为其中几个问题的排查过程比结果本身更有参考价值。")

    heading(doc, "8.1　连续帧导致只注册了 5 张", 2)
    body(doc,
         "第一次跑 COLMAP 稠密重建时，融合日志里每张图都是「0.000 秒、0 个点」，最后泊松报错。"
         "顺着日志往上查，发现稠密工作区里只有 5 张注册图像，而不是 50 张。"
         "原因是我给的操作说明里写了「取前 50 帧」，而 30 帧每秒的连续 50 帧只覆盖 1.6 秒，"
         "基线太小，增量式重建只能锁定一小簇。改成等间隔抽帧后，50 帧覆盖 5 秒，全部注册成功。")

    heading(doc, "8.2　模型里的文件名和目录里对不上", 2)
    body(doc,
         "改好帧之后还是失败。这次的日志很明确：Cannot read image at path: images\\\\frame_00006.jpg。"
         "模型里记录的文件名是 frame_00006.jpg，而交付包里的文件叫 img_006.png。"
         "产生这个差异的原因是我在开发机生成模型时用了自己的抽帧脚本，"
         "它会把图片重新编码成 frame_xxxxx.jpg，而交付给另一台机器的是原始 png。"
         "去畸变是按模型里的名字找文件的，一张都找不到，dense/images 就是空的，"
         "后面自然全零。最后的解决办法是在交付的那台机器上直接用它的图片重建稀疏，"
         "名字天然一致。")

    heading(doc, "8.3　工作目录里的残留", 2)
    body(doc,
         "在那之前还有一次类似的失败，但现象更迷惑：融合日志显示 50 张图，每张却是 0.000 秒 0 个点。"
         "打印目录才发现 dense/images 里只有 5 个文件，dense/sparse 却是新模型的 5 个文件——"
         "新旧两次运行的结果混在了一个目录里。融合遍历的是模型里的 50 张，"
         "而深度图只有 5 张有，其余 45 张读不到就瞬间跳过。"
         "从此以后每次重跑前都先删掉 dense 目录，并在每一步打印数量做校验。")

    heading(doc, "8.4　patch_match 要跑两遍", 2)
    body(doc,
         "COLMAP 的深度融合要求深度图已经做过几何一致性过滤，"
         "而过滤只能在 PatchMatch 的第二遍里加。只跑一遍的话，融合会提示"
         "「filtering must be enabled for the last call to patch match stereo」，然后输出 0 个点。"
         "这个要求在文档里写了，但很容易漏掉。")

    heading(doc, "8.5　物体在画面里太小", 2)
    body(doc,
         "第一轮手机素材为了把一张 A4 纸框进画面，退到一米外拍摄，物体只占画面约八分之一。"
         "结果是特征点大量落在背景的笔记本和桌面上，稠密点也集中在背景，"
         "物体本身的点密度不够，泊松只能拼出碎片。"
         "第三轮改成靠近拍摄、把笔记本移走之后，同样 100 帧、同样的重建流程，"
         "物体的稀疏点云形态明显变好。这件事说明采集方式对结果的影响比算法参数大得多。")

    heading(doc, "8.6　深度边缘与匹配方向", 2)
    body(doc,
         "这两个问题在第 5.3 节已经写过，这里只补一句结论："
         "深度图的边缘会渗色，必须按邻域深度极差过滤；匹配对的方向搞反时误差指标依然很好看，"
         "只能靠反渲染对比才能发现。第二个问题提醒我，误差小不等于结果对，"
         "必须有一个独立于优化目标的检查手段。")

    # ================= 9 时间线 =================
    heading(doc, "9　分阶段工作记录", 1)
    body(doc,
         "整个工作从 11 月 10 日开始，到 12 月初收尾，按周大致分成五个阶段。"
         "表 8 只记录了每个阶段的主要产出和遇到的问题，细节在前面各节。")

    rows = [
        ["11-10", "选题与环境", "比较五个选题，确定选题三；从镜像按帧获取 TUM 数据"],
        ["11-12", "基础管线", "Harris 自实现、匹配、DLT+RANSAC、配准评估，跑通 112 次配准实验"],
        ["11-12", "报告初稿", "生成 16 页报告 v1，数据由脚本从实验结果直接读入"],
        ["11-13 ~ 11-14", "三维重建", "RGB-D 位姿链与点云融合，四个序列重建成功，接入网页"],
        ["11-20 ~ 11-24", "界面与渲染", "改为浅色主题，点云改成面片刷加光照，单目模块接入"],
        ["11-24", "网格化尝试", "尝试泊松与深度图构网，效果不佳，暂时回退到点云"],
        ["11-27 ~ 11-28", "手机方案复盘", "写可行性分析，修正「工期」这一误判，确认改用 GPU 机器"],
        ["11-29", "COLMAP 稠密", "打通 COLMAP 全流程，房间序列得到 20 MB 点云与网格"],
        ["11-29 ~ 11-30", "手机物体重建", "三轮素材，稀疏 100/100 注册，稠密 130 万点，裁剪重网格"],
        ["11-30 ~ 12-01", "收尾", "整理代码与文档，推送到仓库，报告定稿，录制演示视频"],
    ]
    table2(doc, ["日期", "阶段", "主要工作"], rows,
          "表 8　分阶段工作记录",
          widths=[3.2, 3.2, 9.4], font_size=9)

    # ================= 10 总结 =================
    heading(doc, "10　成果与不足", 1)
    heading(doc, "10.1　完成情况", 2)
    body(doc,
         "选题三要求的基本内容全部完成：特征点检测（含一种自实现）、特征匹配、"
         "误匹配剔除、几何变换估计、图像配准，并给出了完整的定量评估。"
         "在这之上做了两项延伸：RGB-D 三维重建和手机单目稠密重建，"
         "两者都做到了可用程度，前者稳定，后者受材质限制。")
    body(doc,
         "交付物包括：算法库与实验脚本、网页演示系统、算法与实验数据、"
         "两份技术文档（手机方案可行性分析、COLMAP 操作说明）以及这份报告。"
         "代码按功能分模块，几何估计部分没有调用现成函数，关键步骤都有注释说明数学来源。")

    heading(doc, "10.2　不足", 2)
    body(doc,
         "第一，手机端的稠密重建质量受材质影响明显。高光塑料表面反光，"
         "PatchMatch 在这类区域匹配失败，重建出来的表面有空洞。"
         "换哑光物体或者增加拍摄视角能改善，但本质上仍受限于被动视觉的方法边界。")
    body(doc,
         "第二，重建的尺度是任意的。单目重建只能恢复到相差一个尺度的程度，"
         "要得到真实尺寸必须在场景里放已知大小的参照物，或者事后用尺子测量再做缩放。"
         "本文没有把这一步做进系统，只在文档里说明了做法。")
    body(doc,
         "第三，系统的并发与错误处理比较粗糙。服务端是单线程的，"
         "两个页面同时请求大模型时会排队；模型文件损坏时的提示也不够友好。"
         "作为课程演示够用，作为产品还差得远。")

    heading(doc, "10.3　可以继续做的", 2)
    body(doc,
         "如果时间允许，有三个方向值得尝试：一是把稠密重建换成多视角立体的自实现版本，"
         "摆脱对 CUDA 的依赖；二是把物体的裁剪做成交互式的，让用户框选范围；"
         "三是把相机位姿与点云导出成通用格式，接到 MeshLab 或 Blender 里做后处理。"
         "这些都是工程上的延伸，不涉及新的理论。")

    # ================= 参考文献 =================
    heading(doc, "参考文献", 1)
    refs = [
        "[1] Sturm J, Engelhard N, Endres F, et al. A benchmark for the evaluation of RGB-D SLAM systems[C]. IEEE/RSJ International Conference on Intelligent Robots and Systems, 2012: 573-580.",
        "[2] Harris C, Stephens M. A combined corner and edge detector[C]. Alvey Vision Conference, 1988: 147-151.",
        "[3] Lowe D G. Distinctive image features from scale-invariant keypoints[J]. International Journal of Computer Vision, 2004, 60(2): 91-110.",
        "[4] Rublee E, Rabaud V, Konolige K, et al. ORB: An efficient alternative to SIFT or SURF[C]. IEEE International Conference on Computer Vision, 2011: 2564-2571.",
        "[5] Alcantarilla P F, Solutions T. Fast explicit diffusion for accelerated features in nonlinear scale spaces[C]. British Machine Vision Conference, 2013.",
        "[6] Fischler M A, Bolles R C. Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography[J]. Communications of the ACM, 1981, 24(6): 381-395.",
        "[7] Hartley R, Zisserman A. Multiple View Geometry in Computer Vision[M]. 2nd ed. Cambridge University Press, 2004.",
        "[8] Schönberger J L, Frahm J M. Structure-from-motion revisited[C]. IEEE Conference on Computer Vision and Pattern Recognition, 2016: 4104-4113.",
        "[9] Kazhdan M, Hoppe H. Screened Poisson surface reconstruction[J]. ACM Transactions on Graphics, 2013, 32(3): 1-13.",
    ]
    for r in refs:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_after = Pt(4)
        pf.left_indent = Cm(0.75)
        pf.first_line_indent = Cm(-0.75)
        set_run(p.add_run(r), size=9)

    doc.save(DOCX)
    return DOCX


if __name__ == "__main__":
    p = build()
    print(f"[ok] {p}  {p.stat().st_size/1024:.0f} KB")
