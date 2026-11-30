"""检查生成的 docx：结构、标题、图表数量。"""
from __future__ import annotations

from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    d = Document(str(ROOT / "docs" / "报告_最终版.docx"))
    paras = [p for p in d.paragraphs if p.text.strip()]
    print(f"段落 {len(paras)} | 表格 {len(d.tables)} | 图片 {len(d.inline_shapes)}")

    level1 = [p.text for p in d.paragraphs
              if p.style.name == "Heading 1" and p.text.strip()]
    level2 = [p.text for p in d.paragraphs
              if p.style.name == "Heading 2" and p.text.strip()]
    print(f"\n一级标题 {len(level1)} 个:")
    for t in level1:
        print("  ", t)
    print(f"\n二级标题 {len(level2)} 个")

    # 表格规模
    for i, t in enumerate(d.tables, 1):
        print(f"  表{i}: {len(t.rows)} 行 × {len(t.columns)} 列")

    # 检查是否有异常长度或占位符
    bad = [p.text for p in paras if "＿" in p.text and "姓" not in p.text]
    print(f"\n可疑占位文本 {len(bad)} 处")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
