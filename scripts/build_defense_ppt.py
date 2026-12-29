"""生成 3 分钟答辩 PPT：基于「简易模板.pptx」的版式。

用法: python scripts/build_defense_ppt.py
输出: 交付/答辩_3分钟.pptx
"""
from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
TPL = ROOT / "简易模板.pptx"
OUT = ROOT / "交付" / "答辩_3分钟.pptx"
FIG = ROOT / "docs" / "figures"

GREEN = RGBColor(0x00, 0x69, 0x3E)
ORANGE = RGBColor(0xA3, 0x47, 0x13)
DARK = RGBColor(0x1F, 0x24, 0x2B)
GRAY = RGBColor(0x5A, 0x62, 0x6E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

CN_FONT = "微软雅黑"


# --------------------------------------------------------------------------- #
# 基础工具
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
    """删除幻灯片，同时断开关系，避免残留的 slideN.xml 与新幻灯片的编号冲突。"""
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
               align=PP_ALIGN.LEFT, space_after=4, line=1.3):
    tf = shape.text_frame
    tf.word_wrap = True
    lines = text.split("\n")
    tf.text = lines[0]
    for i, line_txt in enumerate(lines[1:], 1):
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
                color=DARK, align=PP_ALIGN.LEFT, line=1.3, space_after=6,
                anchor=None):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    if anchor is not None:
        tf.vertical_anchor = anchor
    shape_text(tb, text, size=size, bold=bold, color=color, align=align,
               space_after=space_after, line=line)
    return tb


def add_number(slide, n):
    tb = slide.shapes.add_textbox(Inches(0.39), Inches(0.26), Inches(1.06), Inches(0.71))
    tf = tb.text_frame
    tf.text = str(n)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    for r in p.runs:
        set_run(r, size=36, bold=True, color=WHITE, font="Century Gothic")
    return tb


def add_bullets(slide, left, top, width, height, items, size=19, gap=14, color=DARK):
    """items: list of (text, bold_prefix) ; 手动加圆点 + 悬挂缩进"""
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    first = True
    for text, bold_part in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.space_after = Pt(gap)
        p.line_spacing = 1.35
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(Emu(Inches(0.30))))
        pPr.set("indent", str(-Emu(Inches(0.30))))
        r = p.add_run()
        r.text = "•  "
        set_run(r, size=size, color=GREEN)
        if bold_part:
            rb = p.add_run()
            rb.text = bold_part
            set_run(rb, size=size, bold=True, color=GREEN)
        r2 = p.add_run()
        r2.text = text
        set_run(r2, size=size, color=color)
    return tb


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


# --------------------------------------------------------------------------- #
# 正文
# --------------------------------------------------------------------------- #
def build():
    prs = Presentation(str(TPL))

    # 保留第 1 张（封面）和第 3 张（目录），删掉第 2、4、5 张
    slides = list(prs.slides)
    for s in [slides[1], slides[3], slides[4]]:
        delete_slide(prs, s)

    # 先把删减后的包存盘再打开，清掉残留的 slideN.xml，避免与新幻灯片编号冲突
    tmp = OUT.parent / "_tmp_defense.pptx"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(tmp))
    prs = Presentation(str(tmp))

    # ---------------- 封面 ----------------
    cover = prs.slides[0]
    for sh in cover.shapes:
        if sh.name == "标题 1":
            shape_text(sh, "基于特征点检测与匹配的三维重建系统",
                       size=38, bold=True, color=RGBColor(0x00, 0x00, 0x00), line=1.1, space_after=0)
        elif sh.name == "文本占位符 2":
            shape_text(sh, "—— 选题三：特征点检测与匹配，再往下游延伸一步",
                       size=14, color=GRAY, space_after=0)
        elif sh.name == "文本占位符 3":
            shape_text(sh, "答辩人：孟庆汉　　导　师：＿＿＿　　时间：2026/12/29",
                       size=13, color=DARK, space_after=0)
    add_notes(cover,
              "【0:00-0:10】老师好，我汇报的题目是选题三，特征点检测与匹配，以及在这个基础上做的三维重建延伸。")

    # ---------------- 目录 ----------------
    toc = prs.slides[1]
    want = {
        "组合 18": "选题：先算了一遍账",
        "组合 17": "过程：改了三次主意",
        "组合 16": "做成了什么",
        "组合 15": "创新与反思",
    }
    for sh in list(toc.shapes):
        if sh.shape_type == 6:
            if sh.name in want:
                for c in sh.shapes:
                    if c.has_text_frame and c.text_frame.text.strip() and not c.text_frame.text.strip().isdigit():
                        shape_text(c, want[sh.name], size=24, bold=True, color=RGBColor(0, 0, 0))
            elif sh.name == "组合 19":
                sh._element.getparent().remove(sh._element)
    add_notes(toc, "【0:10-0:20】分四块：选题怎么定、过程中改了几次主意、最后做成了什么、哪些算创新。")

    # ---------------- 内页 1：选题 ----------------
    lay = find_layout(prs, "内页样式1-常规")
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "为什么是选题三"
    for p in s.shapes.title.text_frame.paragraphs:
        for r in p.runs:
            set_run(r, size=24, bold=True, color=RGBColor(0, 0, 0))
    add_number(s, 1)
    add_bullets(s, 1.72, 1.75, 10.2, 4.4, [
        ("五个题按四个维度打分：贴合度 / 风险 / 创新 / 演示", ""),
        ("两条硬约束：优先传统方法、本机没有独立显卡", ""),
        ("选题三最稳：全是课上讲过的内容，出了问题能一步步查", ""),
        ("但只把基本要求做完，大概就是个「良好」——所以定题时就打算往三维延伸", ""),
    ], size=20, gap=16)
    add_notes(s, "【0:20-0:50】五个题我按四个维度打过分。两条硬约束：一是课程鼓励传统方法，二是我的笔记本是核显，深度学习那条路基本断了。"
                "选题三最稳，但只做完只能算良好，所以定题时就决定：主体做扎实，再往下游延伸做三维重建。")

    # ---------------- 内页 2：三次转向 ----------------
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "过程：改了三次主意"
    for p in s.shapes.title.text_frame.paragraphs:
        for r in p.runs:
            set_run(r, size=24, bold=True, color=RGBColor(0, 0, 0))
    add_number(s, 2)

    rows = [
        ("① 配准（11.10–11.12）",
         "112 次实验。Harris 到 gap=20 成功率就归零；比值阈值 0.80 反而比 0.75 好——后面有 RANSAC 兜底，多出来的正确匹配更值钱。"),
        ("② 三维（11.13–11.24）",
         "四个序列位姿全部求解成功，重投影 0.5–1.1 px。但点云看着像泡沫：泊松鼓包、TSDF 接口是坏的，试了一圈只能回退。"),
        ("③ 手机（11.27–11.30）",
         "一开始判断不可行，还写了分析文档；条件变了（有显卡机、允许用成熟工具）重新启动。COLMAP 稠密打通，踩了四个坑，重拍三轮。"),
    ]
    y = 1.72
    for head, body in rows:
        add_textbox(s, 1.70, y, 10.3, 0.36, head, size=19, bold=True, color=GREEN, space_after=2)
        add_textbox(s, 1.70, y + 0.40, 10.3, 0.85, body, size=15.5, color=DARK, line=1.3, space_after=0)
        y += 1.52
    add_notes(s, "【0:50-1:50】第一次是把作业本身做完，发现 Harris 崩得比想象中快，还发现比值阈值 0.80 反而更好，因为 RANSAC 能把误匹配兜住。"
                "第二次是三维：用 TUM 的深度图把链路打通，四个序列都成功，但点云像泡沫，泊松和 TSDF 都试过，最后只能回退。"
                "第三次是手机：先判断不可行，过了两周条件变了重新启动，用 COLMAP 打通稠密，中间踩了四个坑，还重拍了三轮素材。")

    # ---------------- 内页 3：成果 ----------------
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "做成了什么"
    for p in s.shapes.title.text_frame.paragraphs:
        for r in p.runs:
            set_run(r, size=24, bold=True, color=RGBColor(0, 0, 0))
    add_number(s, 3)

    stats = [("112 次", "配准实验，四个序列的 RGB-D 重建"),
             ("100/100", "手机素材帧全部注册成功"),
             ("130 万 → 40 万", "稠密点云 → 裁剪重网格的面片数")]
    y = 1.72
    for num, label in stats:
        add_textbox(s, 1.66, y, 3.55, 0.62, num, size=24, bold=True, color=GREEN, space_after=0)
        add_textbox(s, 1.72, y + 0.55, 3.4, 0.42, label, size=11, color=GRAY, space_after=0)
        y += 1.22

    s.shapes.add_picture(str(FIG / "fig7_recon.png"), Inches(5.25), Inches(1.70), width=Inches(3.55))
    s.shapes.add_picture(str(FIG / "fig11_compare.png"), Inches(5.15), Inches(4.30), width=Inches(4.6))
    add_textbox(s, 5.28, 1.62 - 0.0, 3.5, 0.3, "", size=10)  # 占位不影响
    add_textbox(s, 5.22, 5.95, 4.5, 0.35, "上：RGB-D 重建页　下：物体网格（裁剪前 / 后）",
                size=9.5, color=GRAY, space_after=0)
    add_notes(s, "【1:50-2:30】成果是数字：112 次配准实验，四个序列的 RGB-D 重建；手机拍的素材 100/100 帧注册；稠密点云 130 万点，"
                "裁剪重网格后 40 万面。右边两张图，一张是重建页面，一张是手机物体的网格对比。")

    # ---------------- 内页 4：创新与反思 ----------------
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "创新在哪，也在哪不在"
    for p in s.shapes.title.text_frame.paragraphs:
        for r in p.runs:
            set_run(r, size=24, bold=True, color=RGBColor(0, 0, 0))
    add_number(s, 4)

    add_textbox(s, 1.70, 1.70, 5.0, 0.35, "能算自己的三点", size=17, bold=True, color=GREEN, space_after=0)
    add_bullets(s, 1.70, 2.10, 5.05, 3.6, [
        ("配准引擎直接复用到三维：还是同一套匹配代码，只把 2D 点换成带深度的 3D 点", ""),
        ("用拍摄几何裁物体：相机绕着转，物体就在相机中心附近，球体裁剪后才看得到人形", ""),
        ("两台机器分工：稠密只有 CUDA，只跑那一段，不搬整个项目", ""),
    ], size=14.5, gap=10)

    add_textbox(s, 7.05, 1.70, 5.0, 0.35, "不算创新 / 三条教训", size=17, bold=True, color=ORANGE, space_after=0)
    add_bullets(s, 7.05, 2.10, 5.05, 3.6, [
        ("调库就是调库：SIFT、COLMAP 不是自研，不包装", ""),
        ("误差小≠结果对：匹配方向反了照样收敛，靠反渲染对比才发现", ""),
        ("采集比算法重要：物体占画面 1/8 和 1/2，是两种结果", ""),
    ], size=14.5, gap=10)
    add_notes(s, "【2:30-2:55】创新上，算法层面没有创新，但有三件能算自己的事；也主动写清楚哪些不算创新。"
                "最后是三条教训：误差小不等于结果对、带病往下跑最浪费时间、采集比算法重要。")

    # ---------------- 尾页 ----------------
    tail = find_layout(prs, "封面样式2-尾页")
    s = prs.slides.add_slide(tail)
    add_textbox(s, 3.6, 6.45, 6.1, 0.5, "谢谢！请老师批评指正",
                size=20, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
    add_notes(s, "【2:55-3:00】我的汇报就到这里，请老师批评指正。")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    try:
        tmp.unlink()
    except OSError:
        pass
    return OUT


if __name__ == "__main__":
    p = build()
    print(f"[ok] {p}  {p.stat().st_size/1024:.0f} KB")
