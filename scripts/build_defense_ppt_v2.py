"""按网页顺序重排的答辩 PPT。

顺序：图像配准 → 实时匹配 → 三维重建 → 手机录像建模 → 成果展示
每个部分都回答：怎么从上一部分扩展来的 / 用了什么技术 / 遇到什么问题 / 怎么解决。
用法: python scripts/build_defense_ppt_v2.py → 交付/答辩_PPT.pptx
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
OUT = ROOT / "交付" / "答辩_PPT.pptx"
FIG = ROOT / "docs" / "figures"
SHOT = FIG / "slides"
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


def add_lead(slide, text):
    """标题下方的一行小字：这个部分是从哪一部分扩展来的。"""
    tb = slide.shapes.add_textbox(Inches(1.72), Inches(1.06), Inches(10.6), Inches(0.34))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.text = "↳  " + text
    p = tf.paragraphs[0]
    for r in p.runs:
        set_run(r, size=12.5, bold=True, color=ORANGE)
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


def content_slide(prs, section, title, lead=None, notes=""):
    s = prs.slides.add_slide(find_layout(prs, "内页样式1-常规"))
    add_title(s, title)
    add_number(s, section)
    if lead:
        add_lead(s, lead)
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


def load_eval():
    d = json.loads((EVAL / "summary.json").read_text(encoding="utf-8"))
    rows = {(r["detector"], r["gap"]): r for r in d["summary"]}
    with open(EVAL / "ratio_summary.csv", encoding="utf-8-sig") as f:
        ratios = list(csv.DictReader(f))
    return d, rows, ratios


# --------------------------------------------------------------------------- #
def build():
    prs = Presentation(str(TPL))
    slides = list(prs.slides)
    for s in [slides[1], slides[3], slides[4]]:
        delete_slide(prs, s)

    tmp = OUT.parent / "_tmp_v2.pptx"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(tmp))
    prs = Presentation(str(tmp))

    # ---------------- 封面 ----------------
    cover = prs.slides[0]
    for sh in cover.shapes:
        if sh.name == "标题 1":
            shape_text(sh, "基于特征点检测与匹配的三维重建系统",
                       size=38, bold=True, color=RGBColor(0, 0, 0), line=1.1, space_after=0)
        elif sh.name == "文本占位符 2":
            shape_text(sh, "—— 从一张图的配准，一步步走到手机录像建模",
                       size=14, color=GRAY, space_after=0)
        elif sh.name == "文本占位符 3":
            shape_text(sh, "答辩人：孟庆汉　　导　师：＿＿＿　　时间：2026/12/29",
                       size=13, color=DARK, space_after=0)
    add_notes(cover, "老师好，我汇报的是选题三，以及沿着它的四个页面一步步往下做的东西。")

    # ---------------- 目录 ----------------
    toc = prs.slides[1]
    want = {
        "组合 18": "图像配准",
        "组合 17": "实时匹配",
        "组合 16": "三维重建",
        "组合 15": "手机录像建模",
        "组合 19": "成果展示",
    }
    for sh in toc.shapes:
        if sh.shape_type == 6 and sh.name in want:
            for c in sh.shapes:
                if c.has_text_frame and not c.text_frame.text.strip().isdigit() and c.text_frame.text.strip():
                    shape_text(c, want[sh.name], size=24, bold=True, color=RGBColor(0, 0, 0))
    add_notes(toc, "按网页里四个页面的顺序讲：图像配准 → 实时匹配 → 三维重建 → 手机录像建模，最后是成果展示。")

    d, rows, ratios = load_eval()

    # ================= 1 图像配准 =================
    s = content_slide(prs, 1, "图像配准：起点的选择",
                      lead="起点：五个选题里为什么选它",
                      notes="任务是把两张图找到对应、估计单应、把 B 配准到 A。选选题三是因为它最贴课、最稳；"
                            "但只做完只能算良好，所以定题时就想好要往下游走。")
    add_bullets(s, 1.72, 1.62, 6.45, 4.5, [
        ("任务：两张图 → 找对应 → 剔除误匹配 → 估计单应 → 把 B 配准到 A", ""),
        ("五个题按四个维度打分（贴合 / 风险 / 创新 / 演示），选选题三", ""),
        ("两条硬约束：课程鼓励传统方法；本机核显，跑不动训练", ""),
        ("自己写 Harris、归一化 DLT、RANSAC；其余调 OpenCV", ""),
        ("但只做基本要求大概就是个良好 → 定题时就想往三维延伸", ""),
    ], size=12.5, gap=8)
    s.shapes.add_picture(str(SHOT / "pair.png"), Inches(8.35), Inches(1.62), width=Inches(4.0))

    s = content_slide(prs, 1, "图像配准：用了什么技术",
                      lead="同一条流水线：检测 → 匹配 → 几何估计 → 配准",
                      notes="四检测器对比表；匹配用 KNN+比值+双向；几何用归一化 DLT 加自适应 RANSAC。")
    body_rows = []
    for det in ["harris", "sift", "orb", "akaze"]:
        r = []
        for g in (1, 10, 30, 60):
            row = rows[(det, g)]
            r.append(f"{row['matches']:.0f} / {row['inlier_ratio']*100:.0f}%")
        body_rows.append([DET_CN[det]] + r + [f"{rows[(det,1)]['t_ms']:.0f} ms"])
    add_table(s, 1.72, 1.62, 10.5, 2.35, ["检测器", "gap=1", "gap=10", "gap=30", "gap=60", "耗时"],
              body_rows, font=12, col_widths=[1.5, 1.9, 1.9, 1.9, 1.9, 1.4])
    add_bullets(s, 1.72, 4.35, 10.4, 2.1, [
        ("检测：Harris 手写（自相关矩阵 + NMS）；SIFT / ORB / AKAZE 调 OpenCV", ""),
        ("匹配：KNN + Lowe 比值 0.75 + 双向交叉验证", ""),
        ("几何：归一化 DLT（4 对点）+ 自适应 RANSAC（3 px，N = log(1−p)/log(1−w⁴)）", ""),
        ("验证：自实现单应与 cv2 对比，网格点位移中位数 0.32%–0.51%", ""),
    ], size=12.5, gap=7)

    s = content_slide(prs, 1, "图像配准：遇到的问题与解决",
                      lead="三个坑，都是数据说话之后才发现的",
                      notes="Harris 不抗尺度，gap=20 成功率归零，换 SIFT；比值阈值 0.75 偏保守，放 0.80 成功率反而升；"
                            "误匹配用 RANSAC 剔除，NCC 从 0.629 到 0.897。")
    s.shapes.add_picture(str(FIG / "fig4_剔误前后.png"), Inches(1.72), Inches(1.62), width=Inches(6.1))
    add_bullets(s, 8.05, 1.65, 4.3, 4.3, [
        ("Harris 不抗尺度：gap=20 成功率归零 → 换 SIFT（尺度+方向），gap=60 仍有 28% 内点率", ""),
        ("比值阈值 0.75 偏保守：放到 0.80，ORB 成功率 81%→88%、AKAZE 88%→94%（有 RANSAC 兜底）", ""),
        ("误匹配把最小二乘拉偏：加 RANSAC，NCC 0.629 → 0.897", ""),
    ], size=11.5, gap=9)
    add_textbox(s, 1.72, 5.10, 6.2, 0.4, "112 次实验：4 检测器 × 7 档帧间隔 × 4 起始帧",
                size=12.5, bold=True, color=GREEN, space_after=0)

    # ================= 2 实时匹配 =================
    s = content_slide(prs, 2, "实时匹配：从两张图到连续帧",
                      lead="承接图像配准：离线的一对图 → 摄像头的连续帧",
                      notes="配准一次只处理一对图；视频流每帧都在变，于是把同一套算法搬到在线：每帧匹配参考图，"
                            "用单应把参考图贴到当前画面。每 4 帧匹配一次保证帧率。")
    add_bullets(s, 1.72, 1.62, 6.45, 4.5, [
        ("扩展点：配准一次只处理一对图；视频流每帧都在变", ""),
        ("做法：每帧与参考图匹配 → 单应用把参考图「贴」到当前画面（AR 叠加）", ""),
        ("技术：同一套检测 / 匹配 / RANSAC；每 4 帧做一次匹配，中间帧复用上一帧", ""),
        ("实测：5.3 fps、300 ms/帧、内点率 49%（见截图右侧）", ""),
        ("没有摄像头时，用数据集序列做「模拟输入」演示", ""),
    ], size=12.5, gap=8)
    s.shapes.add_picture(str(SHOT / "cam.png"), Inches(8.35), Inches(1.62), width=Inches(4.0))

    s = content_slide(prs, 2, "实时匹配：问题与解决",
                      lead="同一套算法，搬到在线之后多了三个新问题",
                      notes="帧率不够就跳帧；画面抖动就判锁定；没有摄像头就做模拟输入。")
    add_bullets(s, 1.72, 1.62, 6.6, 4.3, [
        ("帧率不够：全流程约 200 ms/帧 → 改成每 4 帧匹配一次，其余帧复用上一帧结果", ""),
        ("画面抖动：单应逐帧跳变 → 用内点数 / 内点率阈值判定「已锁定」，未锁定不贴图", ""),
        ("没有摄像头：提供「模拟输入」，用数据集序列当视频源", ""),
        ("实测状态：内点 19、内点率 49%、耗时 300 ms、5.3 fps", ""),
    ], size=12.5, gap=9)
    s.shapes.add_picture(str(SHOT / "cam_stats.png"), Inches(9.1), Inches(1.70), width=Inches(2.45))

    # ================= 3 三维重建 =================
    s = content_slide(prs, 3, "三维重建：从二维对应到三维结构",
                      lead="承接实时匹配：只能给出 2D→2D 的单应，想知道场景的三维形状",
                      notes="配准只给 2D 变换。给每个像素深度，二维点变成三维点，就能用 PnP 求相机位姿、把各帧点云拼起来。")
    add_bullets(s, 1.72, 1.62, 6.45, 4.5, [
        ("扩展点：深度反投影后，每个像素都有 3D 坐标，2D 对应变成 2D–3D 对应", ""),
        ("技术：solvePnPRansac 求相对位姿 → 位姿链累积 → 各帧点云合并", ""),
        ("后处理：体素降采样 8 mm + 密度过滤；深度边缘按 5×5 极差 > 3 cm 丢弃", ""),
        ("结果：4 个序列位姿全成功（39/39、59/59、39/39、39/39），重投影 0.52–1.09 px", ""),
    ], size=12.5, gap=8)
    s.shapes.add_picture(str(SHOT / "recon.png"), Inches(8.35), Inches(1.62), width=Inches(4.0))

    s = content_slide(prs, 3, "三维重建：问题与解决",
                      lead="这里有一个指标看不出来的错，靠反渲染才发现",
                      notes="深度边缘渗色要过滤；匹配方向反了 PnP 照样收敛；点云像泡沫改成面片刷；网格化尝试全部失败。")
    add_bullets(s, 1.72, 1.62, 6.45, 4.5, [
        ("深度边缘渗色 → 5×5 邻域深度极差 > 3 cm 直接丢弃", ""),
        ("匹配对方向反了：PnP 照样收敛、误差照样小，但点云拉成拖影 → 靠「反渲染与原图对比」才发现", ""),
        ("点云像泡沫 → 圆形面片刷 + 深度明暗，观感接近实体", ""),
        ("想变成网格：泊松鼓包、TSDF 接口不可用、深度图连三角面碎片化 → 回退到点云", ""),
    ], size=12.5, gap=8)
    s.shapes.add_picture(str(FIG / "fig8_mesh.png"), Inches(8.35), Inches(1.62), width=Inches(4.0))
    add_textbox(s, 8.35, 4.35, 4.0, 0.3, "唯一留下的网格：物体 3 裁剪后（40 万面）",
                size=10, color=GRAY, space_after=0)

    s = content_slide(prs, 3, "三维重建：结果",
                      lead="四个序列，位姿全部解出来，重投影在 1 像素上下",
                      notes="桌子、房间、平移、办公室四个序列，位姿都成功，重投影 0.5 到 1.1 px。")
    add_table(s, 1.72, 1.75, 10.4, 2.25, ["序列", "输入帧", "位姿成功", "重投影误差", "融合后点数"],
              [["fr1_desk", 40, "39/39", "1.09", "243,667"],
               ["fr1_room", 60, "59/59", "0.91", "391,460"],
               ["fr2_xyz", 40, "39/39", "0.61", "82,314"],
               ["fr3_office", 40, "39/39", "0.52", "282,080"]],
              font=12.5, col_widths=[2.2, 1.5, 1.8, 2.0, 2.6])
    add_bullets(s, 1.72, 4.30, 10.4, 1.6, [
        ("每段第一帧没有前一帧，所以是 39/39；重投影误差比二维配准略高，因为叠加了深度噪声", ""),
        ("网页里可以选序列、调帧数与深度截断，重建一次约 3 秒", ""),
    ], size=12.5, gap=7)

    # ================= 4 手机录像建模 =================
    s = content_slide(prs, 4, "手机录像建模：从有深度到只有视频",
                      lead="承接三维重建：靠 RGB-D 才拿得到深度 → 想只用手机拍",
                      notes="Kinect 不是人人有。手机只有彩色视频，于是用单目多视图——相机自己动，靠视差恢复结构。")
    add_bullets(s, 1.72, 1.62, 6.45, 4.4, [
        ("为什么扩展：深度传感器不普及；手机只有彩色视频", ""),
        ("思路：单目多视图 SfM —— 相机绕物体动，靠视差恢复结构", ""),
        ("路线：视频抽帧 → 稀疏 SfM → 稠密 → 泊松 → 相机环绕裁剪 → 网页查看", ""),
        ("分工：COLMAP 做稀疏 / 稠密（课程允许成熟工具）；抽帧、裁剪、渲染、对接都是自己写的", ""),
    ], size=12.5, gap=8)
    s.shapes.add_picture(str(FIG / "fig9_phone.jpg"), Inches(8.35), Inches(1.75), width=Inches(4.0))

    s = content_slide(prs, 4, "手机录像建模：抽帧与稀疏重建",
                      lead="第一步：把 30 fps 的视频变成能配对的关键帧",
                      notes="固定阈值筛模糊只剩 7 帧；改成时间窗取最清晰，稳定 50 帧。连续 50 帧只注册 5 张，改等间隔。")
    add_bullets(s, 1.72, 1.62, 10.4, 1.7, [
        ("抽帧：固定阈值筛模糊（65 帧只剩 7 帧）→ 改成「按时间窗取最清晰」", ""),
        ("连续 50 帧基线太小，只注册 5 张 → 改成等间隔抽帧（每 3 帧取 1）", ""),
        ("三轮素材全部 100/100 注册；重拍后物体占画面一半以上，点云形态明显更好", ""),
    ], size=12.5, gap=6)
    s.shapes.add_picture(str(FIG / "fig10_sparse.png"), Inches(1.72), Inches(3.30), width=Inches(5.9))
    add_table(s, 8.05, 3.35, 4.4, 1.9, ["素材", "注册", "三维点"],
              [["第一轮（1）", "100/100", "11,730"],
               ["第一轮（2）", "100/100", "15,171"],
               ["第三轮（3）", "100/100", "12,807"]],
              font=11, col_widths=[1.8, 1.3, 1.4])
    add_textbox(s, 1.72, 5.38, 6.4, 0.6, "左：旧素材（物体只占 1/8）　右：重拍（占 1/2 以上）",
                size=10.5, color=GRAY, space_after=0)

    s = content_slide(prs, 4, "手机录像建模：稠密重建与物体裁剪",
                      lead="第二步：一万个稀疏点 → 一百多万稠密点 → 一个物体网格",
                      notes="PatchMatch 要 CUDA，借了显卡机器跑。整场景泊松会把桌面闭合，用相机环绕中心裁剪后才看到人形。")
    s.shapes.add_picture(str(FIG / "fig11_compare.png"), Inches(1.72), Inches(1.70), width=Inches(6.0))
    add_bullets(s, 8.10, 1.70, 4.2, 4.0, [
        ("稠密：PatchMatch 跑两遍（第二遍开几何一致性）→ 130 万点", ""),
        ("整场景泊松会把桌面也闭合 → 用「相机环绕中心」球体裁剪（半径 55%）", ""),
        ("130 万点 → 27 万点 → 重网格 40 万面", ""),
        ("限制：高光塑料反光，稠密点缺失，表面仍有空洞", ""),
    ], size=11.5, gap=8)
    add_textbox(s, 1.72, 3.85, 6.4, 0.5, "左：整场景泊松（桌面被闭合）　右：裁剪后重网格",
                size=10.5, color=GRAY, space_after=0)

    s = content_slide(prs, 4, "手机录像建模：踩过的坑",
                      lead="两头机器 + 四次失败，每一次都让流程跑不通",
                      notes="连续帧、文件名、目录残留、PatchMatch 两遍、物体太小。每个都写清楚了现象和处理。")
    add_table(s, 1.72, 1.62, 10.5, 3.5, ["问题", "现象", "处理"], [
        ["连续 50 帧", "只注册 5 张", "改等间隔抽帧（每 3 帧取 1）"],
        ["文件名不匹配", "模型记 frame_*.jpg，目录是 img_*.png", "本机重建稀疏，名字天然一致"],
        ["dense 目录残留", "50 张里只有 5 张有深度图", "每次先删目录 + 每步数量校验"],
        ["PatchMatch 只跑一遍", "融合 0 个点", "跑两遍，第二遍开几何一致性"],
        ["物体占画面 1/8", "网格碎片化", "重拍：靠近 + 移走背景笔记本"],
    ], font=11.5, col_widths=[2.6, 4.2, 3.9])

    # ================= 5 成果展示 =================
    s = content_slide(prs, 5, "成果展示：四个页面",
                      lead="对应 demo 视频里录的四段",
                      notes="四张都是 demo 视频的截图：配准、实时匹配、三维重建、手机模型的点云页。")
    s.shapes.add_picture(str(SHOT / "pair.png"), Inches(1.75), Inches(1.42), width=Inches(4.0))
    s.shapes.add_picture(str(SHOT / "cam.png"), Inches(7.45), Inches(1.42), width=Inches(4.0))
    s.shapes.add_picture(str(SHOT / "recon.png"), Inches(1.75), Inches(3.95), width=Inches(4.0))
    s.shapes.add_picture(str(SHOT / "model.png"), Inches(7.45), Inches(3.95), width=Inches(4.0))
    add_textbox(s, 1.75, 3.68, 4.0, 0.24, "① 图像配准", size=10, bold=True, color=GREEN, space_after=0)
    add_textbox(s, 7.45, 3.68, 4.0, 0.24, "② 实时匹配", size=10, bold=True, color=GREEN, space_after=0)
    add_textbox(s, 1.75, 6.21, 4.0, 0.24, "③ 三维重建", size=10, bold=True, color=GREEN, space_after=0)
    add_textbox(s, 7.45, 6.21, 4.0, 0.24, "④ 手机模型", size=10, bold=True, color=GREEN, space_after=0)

    s = content_slide(prs, 5, "成果与反思",
                      lead="最后回到两个问题：做了什么、哪些能算自己的",
                      notes="数字：112 次实验、四个序列、100/100 注册、130 万点到 40 万面。反思三条。")
    add_textbox(s, 1.72, 1.62, 4.6, 0.4, "数字", size=16, bold=True, color=GREEN, space_after=0)
    add_bullets(s, 1.72, 2.05, 4.7, 2.6, [
        ("112 次配准实验；4 个序列的 RGB-D 重建", ""),
        ("3 轮手机素材，100/100 帧注册", ""),
        ("130 万稠密点 → 27 万裁剪 → 40 万面", ""),
    ], size=12.5, gap=8)
    add_textbox(s, 6.95, 1.62, 4.9, 0.4, "能算自己的", size=16, bold=True, color=GREEN, space_after=0)
    add_bullets(s, 6.95, 2.05, 4.9, 2.6, [
        ("配准引擎复用到三维：同一套匹配只换 2D 点为 3D 点", ""),
        ("相机环绕中心球裁剪：130 万 → 27 万点", ""),
        ("两台机器分工：稠密只跑 CPU 做不了的那一段", ""),
    ], size=12.5, gap=8)
    add_textbox(s, 1.72, 4.65, 10.4, 0.4, "教训", size=16, bold=True, color=ORANGE, space_after=0)
    add_bullets(s, 1.72, 5.05, 10.4, 1.3, [
        ("误差小不等于结果对（匹配方向反了也照样收敛）；带病往下跑最浪费时间；采集比算法重要", ""),
    ], size=12.5, gap=6)

    # ---------------- 尾页 ----------------
    tail = find_layout(prs, "封面样式2-尾页")
    s = prs.slides.add_slide(tail)
    add_textbox(s, 3.6, 6.45, 6.1, 0.5, "谢谢！请老师批评指正", size=20, bold=True, color=WHITE,
                align=PP_ALIGN.CENTER, space_after=0)
    add_notes(s, "我的汇报就到这里，请老师批评指正。")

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
