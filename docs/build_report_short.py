"""生成简明版报告 docs/报告_简版.docx（3000 字以内，偏口语）。

用法: python docs/build_report_short.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))

from build_report import BODY_FONT, HEAD_FONT, LATIN_FONT, add_page_number, set_run  # noqa: E402

DOCX = ROOT / "docs" / "报告_简版.docx"

TITLE = "从图像配准到三维重建"
SUBTITLE = "—— 选题三的这一个月"

REPO = "https://github.com/yeemonyan/DIP_projects"

SECTIONS: list[tuple[str, list[str]]] = [
    ("一、选题：先算了一遍账", [
        "课程给了五个题目，我挨个在四个方面打了分：和课堂内容贴得紧不紧、做砸的风险大不大、"
        "能不能做出自己的东西、演示好不好看。",
        "打分之前先有两个硬约束。一是评分细则写明优先鼓励传统方法，现成深度模型只能当辅助；"
        "二是我的笔记本是核显轻薄本，跑不动训练和推理。这两条一叠加，深度学习那条路基本就断了。",
        "五个题里选题三最稳：梯度、自相关矩阵、描述子、SVD 解齐次方程、RANSAC，全是课上讲过的，"
        "出了问题能一步步查，不用猜。但它有个问题——只把基本要求做完，大概就是个良好。"
        "所以定题的时候就想好了：主体按选题三做扎实，再往下游延伸一步做三维重建。"
        "这样既有保底的分数，也有能写的东西。",
    ]),
    ("二、过程：改了三次主意", [
        "第一阶段是把作业本身做完。Harris 自己写，SIFT、ORB、AKAZE 调库，匹配加比值检验和双向验证，"
        "单应矩阵用归一化 DLT 加自适应 RANSAC，没调 cv2.findHomography。然后设计实验："
        "4 种检测器、7 档帧间隔、4 个起始帧，一共 112 次配准。",
        "数据出来以后有两件事和预想的不一样。一是 Harris 崩得比想象中快，帧间隔到 20 就基本配不上了；"
        "二是比值阈值——书上都说 0.75，我试到 0.80 甚至 0.85，配准成功率反而更高。"
        "原因是后面有 RANSAC 兜底，多引进来的误匹配会被剔除，而多出来的正确匹配让几何估计更稳。"
        "这说明经验值是跟「有没有鲁棒估计」绑在一起的，不能单独拿出来说。",
        "第二阶段做三维。TUM 自带深度图，就先拿它把链路打通：相邻帧匹配，用上一帧的深度把点抬成三维，"
        "PnP 求位姿，位姿逐帧累积，点云合并。四个序列都跑通了，重投影误差在 0.5 到 1.1 像素之间。",
        "但点云在浏览器里看着像一层泡沫。为了让它像实体，我试了三种办法：MeshLab 的泊松、"
        "Open3D 的泊松、直接从深度图连三角面。前两种在开放场景上会鼓成气泡，第三种碎片化很严重。"
        "还试过 Open3D 的 TSDF，结果那个版本的 integrate 是坏的，静默返回空。最后只能回退，"
        "把点刷放大、加个光照，用最笨的办法把缝隙填上。",
        "第三阶段是手机。一开始我判断这条路不可行，还专门写了一篇分析文档，结论是「没有深度硬件、"
        "没有算力」。过了两周回头看，这个判断有一半是错的：真正卡住的确实只有硬件和算力两条，"
        "而这两条能靠换设备解决，我却把「工期紧」也当成技术障碍写了进去。",
        "条件变了之后这条路重新启动：用 COLMAP 做稀疏和稠密，笔记本跑稀疏，"
        "另一台有 4070 Ti Super 的机器只跑 GPU 那一段稠密。中间踩了四个坑，都是低级错误："
        "给了连续 50 帧（基线太小，只注册上 5 张）、模型里的文件名和图片目录对不上（一张图都读不到）、"
        "工作目录里留着上一次的结果、PatchMatch 少跑了一遍。",
        "打通之后开始拍素材。第一轮为了把一张 A4 纸框进画面，退到一米以外，物体只占画面八分之一。"
        "结果特征全落在背景的笔记本上，物体本身的点不够，网格还是一团碎片。"
        "第三轮把笔记本移走、靠近拍，同样的 100 帧、同样的流程，点云形态完全不一样了。",
    ]),
    ("三、创新在哪，也在哪不在", [
        "先说清楚：算法层面没有创新。SIFT、AKAZE、单应矩阵、泊松重建、COLMAP 都是现成的，"
        "我不打算把调库包装成自研。",
        "能算自己的东西有三点。",
        "一是把二维配准的引擎直接复用到三维，没有另起一套。求位姿用的还是同一套特征匹配代码，"
        "只是把输入的二维点换成了带深度的三维点。省了大量重复工作，也让前后两段能连成一个故事。",
        "二是用拍摄方式本身的几何性质做物体裁剪。COLMAP 对整个场景做泊松，会把桌面也闭合进去，"
        "模型像一块漂浮的毯子。我想到相机是绕着物体转的，那物体必然在所有相机位置的中心附近。"
        "于是取 100 个相机中心求均值当球心，环绕半径的 55% 当球半径，把球外的点全丢掉。"
        "130 万点裁到 27 万点，剩下的几乎全在物体上，重做网格才第一次看得到人形。"
        "这一步不是从论文里抄的，是从「我们是怎么拍的」反推出来的。",
        "三是分工方式。COLMAP 的稠密重建只有 CUDA 实现，笔记本跑不了。我没有把整个项目搬到那台机器，"
        "而是让它只做一段离线计算，通过图片包和模型文件交换。两台机器各干各擅长的，改动最小。",
        "也要说清楚哪些不算创新：把点云渲染得好看、换个浅色界面，这些是工程活，不是想法。",
    ]),
    ("四、做出了什么", [
        "算法部分：112 次配准实验，四个序列的 RGB-D 重建，三轮手机素材的稀疏重建，注册率都是 100%。",
        "模型部分：手机拍的物体做了稠密重建，130 万点，泊松后 32 万面；用相机中心裁剪重做后是 40 万面。",
        "系统部分：一个本地网页，四个页面。配准页可以上传图片、切检测器、拖滑杆实时重算；"
        "实时匹配页打开摄像头做 AR 式叠加；三维重建页选序列跑重建并给出同视角校验；"
        "模型页是通用的 PLY 查看器，网格和点云都能打开，鼠标拖着转。",
    ]),
    ("五、三件想记下来的事", [
        "第一件，误差小不等于结果对。求位姿的时候我把匹配对的源点和目标点搞反了，PnP 照样收敛，"
        "重投影误差照样很低，但点云被拉成一片拖影。最后是靠「从原始视角反渲染、跟原图并排看」"
        "才发现的。之后我给自己定了条规矩：优化目标之外的检查手段一定要有。",
        "第二件，带病往下跑最浪费时间。COLMAP 那几次失败，每次都是前一步已经错了还继续执行，"
        "最后只能看到一堆零和泊松的假报错。后来每一步都加了数量校验，不对就停。",
        "第三件，采集比算法重要。同样的算法、同样的帧数，物体占画面八分之一和占一半，结果差一个档次。"
        "真正决定上限的是素材，不是参数。",
    ]),
]

TAIL = [
    "完整版报告（18 页，含数据表、实验图与踩坑记录）和全部源代码在：",
    REPO,
    "最终版本在 v5-final 分支，完整版报告是 docs/报告_最终版.docx。",
]


def _para(doc, text, size=11, indent=True, space_after=8):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_after = Pt(space_after)
    if indent:
        pf.first_line_indent = Pt(size * 2)
    set_run(p.add_run(text), size=size)
    return p


def build():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(2.8)
    add_page_number(sec)

    normal = doc.styles["Normal"]
    normal.font.name = LATIN_FONT
    normal.font.size = Pt(11)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), BODY_FONT)

    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p.add_run(TITLE), size=22, bold=True, east=HEAD_FONT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    set_run(p.add_run(SUBTITLE), size=12, east=HEAD_FONT)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    set_run(p.add_run("数字图像处理 大作业　选题三：特征点检测与匹配"), size=10.5, east=BODY_FONT)

    for _ in range(2):
        doc.add_paragraph()

    total = 0
    for head, paras in SECTIONS:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(14)
        p.paragraph_format.space_after = Pt(6)
        set_run(p.add_run(head), size=13, bold=True, east=HEAD_FONT)
        for t in paras:
            _para(doc, t)
            total += len(t)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    for i, t in enumerate(TAIL):
        if i == 1:
            q = doc.add_paragraph()
            q.paragraph_format.space_after = Pt(4)
            set_run(q.add_run(t), size=11)
        else:
            _para(doc, t, size=10.5, indent=(i == 0))
        total += len(t)

    doc.save(DOCX)
    return DOCX, total


if __name__ == "__main__":
    path, n = build()
    print(f"[ok] {path}  正文约 {n} 字")
