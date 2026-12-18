#!/usr/bin/env python3
"""Build beginner notes from structured JSON with embedded verified PDF crops."""
import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pypdfium2 as pdfium
from PIL import Image
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from math_omml import find_unformatted_math, latex_to_omml, parse_rich_segments
from pdf_tools import digest, read_json, write_json, utf8_console


def local_asset(base, name):
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("图片须位于笔记 JSON 所在文件夹内，不能引用外部路径")
    if not path.is_file():
        raise ValueError(f"图片不存在: {name}")
    return path


def set_font(style, size, east_asia="宋体"):
    style.font.name = "Calibri"
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(0, 0, 0)
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), east_asia)


def source_text(ref, sources):
    source = sources.get(ref.get("id"))
    if source is None:
        raise ValueError(f"未知来源 ID: {ref.get('id')}")
    pages = ref.get("pdf_pages", [])
    if not pages or any(type(n) is not int or not 1 <= n <= source["page_count"] for n in pages):
        raise ValueError("source.pdf_pages 必须为有效的 1 起始 PDF 物理页码列表")
    return f"{source['title']}，PDF 第 {', '.join(map(str, pages))} 页"


def add_source(doc, ref, sources):
    if ref:
        doc.add_paragraph("来源：" + source_text(ref, sources), style="Source")


def add_rich_content(paragraph, text, *, check_math=True, default_bold=False, stats=None):
    """Populate a paragraph with text, **bold** spans, and inline $...$ OMML math."""
    text = str(text)
    if check_math:
        bad = find_unformatted_math(text)
        if bad:
            sample = "、".join(dict.fromkeys(bad[:5]))
            raise ValueError(
                f"检测到未规范化的纯文本伪公式（{sample}），请使用行内公式 $...$ 表示"
            )
    for kind, content, is_bold in parse_rich_segments(text):
        if kind == "text":
            lines = content.split("\n")
            for idx, line in enumerate(lines):
                if idx > 0:
                    paragraph.add_run().add_break()
                if line:
                    run = paragraph.add_run(line)
                    if is_bold or default_bold:
                        run.bold = True
        elif kind == "math":
            xml = latex_to_omml(content)
            paragraph._p.append(parse_xml(xml))
            if stats is not None:
                stats["inline_math_count"] += 1


def add_rich_paragraph(doc, text, *, style=None, check_math=True, default_bold=False, stats=None):
    paragraph = doc.add_paragraph(style=style)
    add_rich_content(paragraph, text, check_math=check_math, default_bold=default_bold, stats=stats)
    return paragraph


def build(plan_path, output, draft=False, allow_plain_math=False):
    plan_path, output = Path(plan_path), Path(output)
    base = plan_path.resolve().parent
    plan = read_json(plan_path)
    if not plan.get("title") or not plan.get("chapters") or not plan.get("sources"):
        raise ValueError("笔记需要 title、sources 和非空 chapters")
    if output.suffix.lower() != ".docx":
        raise ValueError("输出必须为 .docx")
    sources = {}
    for item in plan["sources"]:
        path = (base / item["file"]).resolve()
        if item["id"] in sources:
            raise ValueError("来源 ID 不得重复")
        with pdfium.PdfDocument(str(path)) as pdf:
            count = len(pdf)
        sources[item["id"]] = {"title": item["title"], "name": path.name,
                                "sha256": digest(path), "page_count": count}
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin = section.right_margin = Cm(2.2)
    for name, size in [("Normal", 11), ("Title", 22), ("Subtitle", 11),
                       ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 12),
                       ("Heading 4", 11), ("Caption", 9), ("List Bullet", 11)]:
        set_font(doc.styles[name], size, "微软雅黑" if name.startswith("Heading") or name == "Title" else "宋体")
    for name, size in [("Source", 8.5), ("Origin", 9)]:
        doc.styles.add_style(name, 1)
        set_font(doc.styles[name], size)
    normal = doc.styles["Normal"].paragraph_format
    normal.line_spacing, normal.space_after = 1.25, Pt(7)
    doc.styles["Source"].paragraph_format.space_after = Pt(5)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.title = plan["title"]
    check_math = not allow_plain_math
    stats = {"inline_math_count": 0, "display_equation_count": 0}
    add_rich_paragraph(doc, plan["title"] + (" 草稿" if draft else ""), style="Title",
                       check_math=check_math, stats=stats)
    if plan.get("subtitle"):
        add_rich_paragraph(doc, plan["subtitle"], style="Subtitle",
                           check_math=check_math, stats=stats)
    if plan.get("scope"):
        add_rich_paragraph(doc, plan["scope"], check_math=check_math, stats=stats)
    if draft:
        doc.add_paragraph("草稿：图片复核或文档排版可能尚未完成。")
    doc.add_heading("资料与阅读说明", level=1)
    for item in plan["sources"]:
        doc.add_paragraph(f"{item['title']}（{sources[item['id']]['name']}）")
    doc.add_paragraph("来源使用 PDF 文件中的物理页码。补充解释用于帮助理解，原创练习不代表教材原题。")
    page_field = OxmlElement("w:fldSimple")
    page_field.set(qn("w:instr"), "PAGE")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer._p.append(page_field)
    images = []
    for chapter in plan["chapters"]:
        h1 = doc.add_heading("", level=1)
        add_rich_content(h1, chapter["title"], check_math=check_math, stats=stats)
        for block in chapter["blocks"]:
            kind = block["type"]
            ref = block.get("source")
            origin = block.get("origin", "source")
            if origin not in ("source", "explanation", "exercise"):
                raise ValueError(f"未知 origin: {origin}")
            if kind not in ("heading", "figure") and origin == "source" and not ref:
                raise ValueError(f"教材知识块须提供来源: {kind}")
            if origin != "source":
                doc.add_paragraph("补充解释" if origin == "explanation" else "原创练习与解析", style="Origin")
            if kind == "heading":
                level = block.get("level", 2)
                if type(level) is not int or not 2 <= level <= 4:
                    raise ValueError("知识点标题 level 只能为 2..4")
                h = doc.add_heading("", level=level)
                add_rich_content(h, block["text"], check_math=check_math, stats=stats)
            elif kind == "paragraph":
                add_rich_paragraph(doc, block["text"], check_math=check_math, stats=stats)
            elif kind == "bullets":
                for text in block["items"]:
                    add_rich_paragraph(doc, text, style="List Bullet", check_math=check_math, stats=stats)
            elif kind == "table":
                headers, rows = block["headers"], block["rows"]
                if not headers or any(len(row) != len(headers) for row in rows):
                    raise ValueError("表格列数不一致")
                table = doc.add_table(rows=1, cols=len(headers))
                table.style = "Table Grid"
                repeat = OxmlElement("w:tblHeader")
                table.rows[0]._tr.get_or_add_trPr().append(repeat)
                for cell, text in zip(table.rows[0].cells, headers):
                    add_rich_content(cell.paragraphs[0], str(text),
                                     check_math=check_math, default_bold=True, stats=stats)
                    fill = OxmlElement("w:shd")
                    fill.set(qn("w:fill"), "E8EEF4")
                    cell._tc.get_or_add_tcPr().append(fill)
                for row in rows:
                    for cell, text in zip(table.add_row().cells, row):
                        add_rich_content(cell.paragraphs[0], str(text),
                                         check_math=check_math, stats=stats)
            elif kind == "equation":
                # Actual OMML is required: raw TeX is compiled to OMML or explicit OMML is validated.
                has_latex = bool(block.get("latex"))
                has_omml = bool(block.get("omml"))
                if has_latex and has_omml:
                    raise ValueError("equation 块只能提供 latex 或 omml 之一，请勿同时填写")
                if has_latex:
                    xml = latex_to_omml(block["latex"])
                elif has_omml:
                    xml = block["omml"]
                else:
                    raise ValueError("equation 块须提供 latex 或 omml")
                parsed = ET.fromstring(xml)
                if parsed.tag != "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath":
                    raise ValueError("公式根元素必须为 m:oMath")
                paragraph = doc.add_paragraph()
                label = (block.get("label") or "").strip()
                if label:
                    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(8.3), WD_TAB_ALIGNMENT.CENTER)
                    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(16.6), WD_TAB_ALIGNMENT.RIGHT)
                    paragraph.add_run("\t")
                    paragraph._p.append(parse_xml(xml))
                    paragraph.add_run("\t" + label)
                else:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    paragraph._p.append(parse_xml(xml))
                stats["display_equation_count"] += 1
            elif kind == "figure":
                path = local_asset(base, block["path"])
                record = read_json(path.with_suffix(".json"))
                image_hash = digest(path)
                if record.get("crop_sha256") != image_hash:
                    raise ValueError(f"图片指纹不一致: {block['path']}")
                verified = (record.get("review_status") == "verified"
                            and record.get("verified_crop_sha256") == image_hash
                            and bool(record.get("review_note", "").strip()))
                if not draft and not verified:
                    raise ValueError(f"图片尚未复核: {block['path']}")
                source = next((s for s in sources.values() if s["sha256"] == record["source_sha256"]), None)
                if source is None or not 1 <= record["pdf_page"] <= source["page_count"]:
                    raise ValueError("插图来源与本次教材不一致")
                with Image.open(path) as image:
                    width, height = image.size
                # Preserve aspect ratio and leave room for caption and explanation.
                width_cm = min(16.6, float(block.get("width_cm", 15)), 17 * width / height)
                if width_cm <= 0:
                    raise ValueError("图片宽度必须为正数")
                paragraph = doc.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.keep_with_next = True
                run = paragraph.add_run()
                shape = run.add_picture(str(path), width=Cm(width_cm))
                plain_caption = block["caption"].replace("$", "")
                shape._inline.docPr.set("descr", record["figure_label"] + " " + plain_caption)
                caption = f"{record['figure_label']}  {block['caption']}"
                if not verified:
                    caption += "（待复核）"
                cap_p = add_rich_paragraph(doc, caption, style="Caption", check_math=check_math, stats=stats)
                cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                citation = f"来源：{source['title']}，PDF 第 {record['pdf_page']} 页"
                if record.get("printed_page"):
                    citation += f"，书内页码 {record['printed_page']}"
                doc.add_paragraph(citation, style="Source")
                images.append({"path": block["path"], "label": record["figure_label"],
                               "source_sha256": record["source_sha256"], "pdf_page": record["pdf_page"],
                               "sha256": image_hash, "verified": verified})
            else:
                raise ValueError(f"不支持的内容块: {kind}")
            if kind != "figure":
                add_source(doc, ref, sources)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    reopened = Document(output)
    if len(reopened.inline_shapes) != len(images):
        raise ValueError("Word 图片数量与计划不一致")
    report = {"schema_version": 1, "docx_name": output.name, "docx_sha256": digest(output),
              "draft": draft, "embedded_figures": images, "sources": sources,
              "math_stats": stats,
              "structure_check": "passed", "layout_review": "not_performed",
              "note": "结构检查不能替代最终 Word 逐页渲染检查。"}
    write_json(output.with_suffix(".audit.json"), report)
    return report


def main():
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--out", required=True)
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--allow-plain-math", action="store_true",
                        help="允许跳过正文裸下划线伪公式检查（仅用于特殊兼容场景）")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.plan, args.out, args.draft, args.allow_plain_math), ensure_ascii=False, indent=2))
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
