#!/usr/bin/env python3
"""Build beginner/review notes from structured JSON with verified PDF crops and OMML math."""
import argparse
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pypdfium2 as pdfium
from PIL import Image
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from math_omml import find_unformatted_math, latex_to_omml, parse_rich_segments
from pdf_tools import digest, read_json, review_record_fingerprint, write_json, utf8_console

CALLOUT_THEMES = {
    "info": ("2B579A", "F4F7FA"),
    "warn": ("C55A11", "FDF6F0"),
    "tip": ("2E7D32", "F3F9F4"),
}
PRINT_CALLOUT_THEMES = {
    "info": ("404040", "F2F2F2"),
    "warn": ("1F1F1F", "EAEAEA"),
    "tip": ("595959", "F5F5F5"),
}
LEARNING_LEVEL_LABELS = {
    "beginner": "零基础精讲",
    "standard": "系统梳理",
    "review": "考前复习",
    "advanced": "进阶研读",
}
_FAKE_PAGE_REF_RE = re.compile(r"(?i)(?:^|[\s\[\(·])(?:PDF\s*)?P\s*\d+|第\s*\d+\s*页")


def local_asset(base, name):
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("图片须位于笔记 JSON 所在文件夹内，不能引用外部路径")
    if not path.is_file():
        raise ValueError(f"图片不存在: {name}")
    return path


def set_font(style, size, east_asia="宋体", color=(0, 0, 0)):
    style.font.name = "Calibri"
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(*color)
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), east_asia)


def validate_source(ref, sources):
    source = sources.get(ref.get("id"))
    if source is None:
        raise ValueError(f"未知来源 ID: {ref.get('id')}")
    pages = ref.get("pdf_pages", [])
    if not pages or any(type(n) is not int or not 1 <= n <= source["page_count"] for n in pages):
        raise ValueError("source.pdf_pages 必须为有效的 1 起始 PDF 物理页码列表")
    return source, pages


def source_text(ref, sources):
    source, pages = validate_source(ref, sources)
    prefix = f"[{source['code']}] " if source.get("code") else ""
    return f"{prefix}{source['title']}，PDF 第 {', '.join(map(str, pages))} 页"


def format_page_ranges(pages):
    nums = sorted(set(pages))
    ranges = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}" if start == prev else f"{start}–{prev}")
            start = prev = n
    ranges.append(f"{start}" if start == prev else f"{start}–{prev}")
    return "P" + ", ".join(ranges)


def format_multi_source_badge(source_pages_map, sources, *, pdf_prefix=False):
    """Format {source_id: set(pages)} into '[P17–19]' (single) or '[A·P17–19; B·P38]' (multi)."""
    parts = []
    for sid in sources:
        pages = source_pages_map.get(sid)
        if not pages:
            continue
        rng = format_page_ranges(pages)
        code = sources[sid].get("code")
        if code:
            parts.append(f"{code}·{rng}")
        else:
            parts.append(f"PDF {rng}" if pdf_prefix else rng)
    return "; ".join(parts)


def validate_page_ref(page_ref):
    if not page_ref:
        return None
    text = str(page_ref).strip()
    if _FAKE_PAGE_REF_RE.search(text):
        raise ValueError(
            f"page_ref='{text}' 不能用于手动填写未校验页码；请改用 source: {{id, pdf_pages}} 字段"
        )
    return text


def add_source(doc, ref, sources, compact=False):
    if not ref:
        return
    text = source_text(ref, sources)
    if not compact:
        doc.add_paragraph("来源：" + text, style="Source")


def add_rich_content(paragraph, text, *, check_math=True, default_bold=False,
                     size_pt=None, color=None, stats=None):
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
                    if size_pt is not None:
                        run.font.size = Pt(size_pt)
                    if color is not None:
                        run.font.color.rgb = RGBColor(*color)
        elif kind == "math":
            xml = latex_to_omml(content)
            paragraph._p.append(parse_xml(xml))
            if stats is not None:
                stats["inline_math_count"] += 1


def add_rich_paragraph(doc, text, *, style=None, check_math=True, default_bold=False,
                       size_pt=None, color=None, prefix_tag=None, stats=None):
    paragraph = doc.add_paragraph(style=style)
    if prefix_tag:
        r = paragraph.add_run(prefix_tag + " ")
        r.font.size = Pt(9.0)
        r.font.bold = True
        r.font.color.rgb = RGBColor(100, 100, 100)
    add_rich_content(paragraph, text, check_math=check_math, default_bold=default_bold,
                     size_pt=size_pt, color=color, stats=stats)
    return paragraph


def append_page_badge(paragraph, text):
    if not text:
        return
    run = paragraph.add_run(f"  [{text}]")
    run.font.size = Pt(8.5)
    run.font.bold = False
    run.font.color.rgb = RGBColor(115, 115, 115)


def add_compact_spacer(doc, pts=3):
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(pts)
    spacer.paragraph_format.line_spacing = 0.5


def add_callout(doc, block, *, content_width_cm, check_math, compact, is_print, stats):
    tone = block.get("tone", "info")
    themes = PRINT_CALLOUT_THEMES if is_print else CALLOUT_THEMES
    if tone not in themes:
        raise ValueError(f"未知 callout tone: {tone}（支持 info、warn、tip）")
    accent_hex, fill_hex = themes[tone]
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    cell.width = Cm(content_width_cm)
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)
    borders = OxmlElement("w:tcBorders")
    for side, val, sz, color in [
        ("top", "none", "0", "auto"),
        ("right", "none", "0", "auto"),
        ("bottom", "none", "0", "auto"),
        ("left", "single", "18", accent_hex),
    ]:
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), val)
        el.set(qn("w:sz"), sz)
        el.set(qn("w:color"), color)
        borders.append(el)
    tcPr.append(borders)
    margins = OxmlElement("w:tcMar")
    for side, dxa in [("top", 65), ("bottom", 65), ("left", 140), ("right", 110)]:
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(dxa))
        el.set(qn("w:type"), "dxa")
        margins.append(el)
    tcPr.append(margins)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.15 if compact else 1.22
    title = (block.get("title") or "").strip()
    origin = block.get("origin", "source")
    if not title and compact and origin != "source":
        title = "补充解释" if origin == "explanation" else "原创练习"
    body = block["text"]
    combined = f"**【{title}】** {body}" if title else body
    add_rich_content(p, combined, check_math=check_math,
                     size_pt=10.0 if compact else 10.5, stats=stats)
    add_compact_spacer(doc, pts=3 if compact else 5)


def verify_figure_asset(base, rel_path, sources, draft):
    path = local_asset(base, rel_path)
    record = read_json(path.with_suffix(".json"))
    image_hash = digest(path)
    if record.get("crop_sha256") != image_hash:
        raise ValueError(f"图片指纹不一致: {rel_path}")
    expected_record_hash = review_record_fingerprint(record)
    metadata_bound = (
        record.get("verified_record_sha256") == expected_record_hash
        if record.get("verified_record_sha256") is not None
        else False
    )
    verified = (
        record.get("review_status") == "verified"
        and record.get("verified_crop_sha256") == image_hash
        and metadata_bound
        and bool(record.get("review_note", "").strip())
    )
    if not draft and not verified:
        if record.get("review_status") == "verified" and not metadata_bound:
            raise ValueError(
                f"插图复核元数据指纹失效或未绑定（图号/页码/坐标/来源可能已被修改），须重新 review: {rel_path}"
            )
        raise ValueError(f"图片尚未复核: {rel_path}")
    source_id, source = next(
        ((sid, s) for sid, s in sources.items() if s["sha256"] == record["source_sha256"]),
        (None, None),
    )
    if source is None or not 1 <= record["pdf_page"] <= source["page_count"]:
        raise ValueError("插图来源与本次教材不一致")
    return path, record, source_id, source, image_hash, verified


def _figure_page_badge(source, pdf_page):
    code = source.get("code")
    return f"{code}·P{pdf_page}" if code else f"P{pdf_page}"


def add_figure_block(doc, base, block, sources, draft, *, content_width_cm,
                     check_math, compact, images, stats):
    path, record, _, source, image_hash, verified = verify_figure_asset(base, block["path"], sources, draft)
    with Image.open(path) as image:
        width, height = image.size
    default_w = 13.5 if compact else 15.0
    max_h = 12.5 if compact else 17.0
    width_cm = min(content_width_cm, float(block.get("width_cm", default_w)), max_h * width / height)
    if width_cm <= 0:
        raise ValueError("图片宽度必须为正数")
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    if compact:
        paragraph.paragraph_format.space_before = Pt(3)
        paragraph.paragraph_format.space_after = Pt(1)
    run = paragraph.add_run()
    shape = run.add_picture(str(path), width=Cm(width_cm))
    plain_caption = block["caption"].replace("$", "")
    shape._inline.docPr.set("descr", record["figure_label"] + " " + plain_caption)
    caption = f"{record['figure_label']}  {block['caption']}"
    if not verified:
        caption += "（待复核）"
    cap_p = add_rich_paragraph(doc, caption, style="Caption", check_math=check_math, stats=stats)
    cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if compact:
        cap_p.paragraph_format.space_before = Pt(0)
        cap_p.paragraph_format.space_after = Pt(5)
        append_page_badge(cap_p, _figure_page_badge(source, record["pdf_page"]))
    else:
        prefix = f"[{source['code']}] " if source.get("code") else ""
        citation = f"来源：{prefix}{source['title']}，PDF 第 {record['pdf_page']} 页"
        if record.get("printed_page"):
            citation += f"，书内页码 {record['printed_page']}"
        doc.add_paragraph(citation, style="Source")
    images.append({
        "path": block["path"], "label": record["figure_label"],
        "source_sha256": record["source_sha256"], "pdf_page": record["pdf_page"],
        "sha256": image_hash, "verified": verified,
    })


def add_figure_row_block(doc, base, block, sources, draft, *, content_width_cm,
                         check_math, compact, images, stats):
    items = block.get("items") or []
    if len(items) != 2:
        raise ValueError("figure_row 块必须包含恰好 2 张插图")
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    table._tbl.tblPr.append(borders)
    col_w = content_width_cm / 2.0
    for cell, item in zip(table.rows[0].cells, items):
        cell.width = Cm(col_w)
        path, record, _, source, image_hash, verified = verify_figure_asset(base, item["path"], sources, draft)
        with Image.open(path) as image:
            width, height = image.size
        max_w = col_w - 0.4
        width_cm = min(max_w, float(item.get("width_cm", max_w - 0.3)), 7.2 * width / height)
        if width_cm <= 0:
            raise ValueError("图片宽度必须为正数")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.keep_with_next = True
        shape = p.add_run().add_picture(str(path), width=Cm(width_cm))
        plain_caption = item["caption"].replace("$", "")
        shape._inline.docPr.set("descr", record["figure_label"] + " " + plain_caption)
        caption = f"{record['figure_label']}  {item['caption']}"
        if not verified:
            caption += "（待复核）"
        cap_p = cell.add_paragraph(style="Caption")
        cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap_p.paragraph_format.space_before = Pt(0)
        cap_p.paragraph_format.space_after = Pt(2)
        add_rich_content(cap_p, caption, check_math=check_math, stats=stats)
        if compact:
            append_page_badge(cap_p, _figure_page_badge(source, record["pdf_page"]))
        else:
            prefix = f"[{source['code']}] " if source.get("code") else ""
            src_p = cell.add_paragraph(f"来源：{prefix}PDF 第 {record['pdf_page']} 页", style="Source")
            src_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        images.append({
            "path": item["path"], "label": record["figure_label"],
            "source_sha256": record["source_sha256"], "pdf_page": record["pdf_page"],
            "sha256": image_hash, "verified": verified,
        })
    add_compact_spacer(doc, pts=3 if compact else 5)


def _extract_block_sources(base, block, sources, draft):
    """Collect validated {source_id: set(pages)} for a single block."""
    found = {}
    kind = block.get("type")
    if block.get("source"):
        _, pages = validate_source(block["source"], sources)
        found.setdefault(block["source"]["id"], set()).update(pages)
    if kind == "figure":
        _, rec, sid, _, _, _ = verify_figure_asset(base, block["path"], sources, draft)
        found.setdefault(sid, set()).add(rec["pdf_page"])
    elif kind == "figure_row":
        for item in block.get("items") or []:
            _, rec, sid, _, _, _ = verify_figure_asset(base, item["path"], sources, draft)
            found.setdefault(sid, set()).add(rec["pdf_page"])
    return found


def _merge_source_maps(target, addition):
    for sid, pages in addition.items():
        target.setdefault(sid, set()).update(pages)


def collect_chapter_source_badges(base, chapter, sources, draft):
    """Auto-aggregate validated source pages for chapter title and each heading."""
    blocks = chapter["blocks"]
    per_block = [_extract_block_sources(base, blk, sources, draft) for blk in blocks]
    chapter_map = {}
    if chapter.get("source"):
        _, pages = validate_source(chapter["source"], sources)
        chapter_map.setdefault(chapter["source"]["id"], set()).update(pages)
    for bmap in per_block:
        _merge_source_maps(chapter_map, bmap)

    heading_maps = {}
    for idx, blk in enumerate(blocks):
        if blk.get("type") != "heading":
            continue
        level = blk.get("level", 2)
        hmap = {}
        _merge_source_maps(hmap, per_block[idx])
        for j in range(idx + 1, len(blocks)):
            nxt = blocks[j]
            if nxt.get("type") == "heading" and nxt.get("level", 2) <= level:
                break
            _merge_source_maps(hmap, per_block[j])
        heading_maps[idx] = hmap
    return chapter_map, heading_maps


def resolve_layout(plan, cli_layout, cli_mode):
    raw_layout = cli_layout or plan.get("layout")
    raw_mode = cli_mode or plan.get("mode")
    if raw_layout:
        layout = str(raw_layout).strip().lower()
    elif raw_mode:
        m = str(raw_mode).strip().lower()
        if m == "compact":
            layout = "compact"
        elif m == "detailed":
            layout = "comfortable"
        else:
            raise ValueError(f"未知 mode: {m}（仅支持 compact 或 detailed）")
    else:
        layout = "comfortable"
    if layout not in ("compact", "comfortable", "print"):
        raise ValueError(f"未知 layout: {layout}（仅支持 compact、comfortable 或 print）")
    compat_mode = "compact" if layout in ("compact", "print") else "detailed"
    return layout, compat_mode


def build(plan_path, output, draft=False, allow_plain_math=False, mode=None, layout=None):
    plan_path, output = Path(plan_path), Path(output)
    base = plan_path.resolve().parent
    plan = read_json(plan_path)
    if not plan.get("title") or not plan.get("chapters") or not plan.get("sources"):
        raise ValueError("笔记需要 title、sources 和非空 chapters")
    if output.suffix.lower() != ".docx":
        raise ValueError("输出必须为 .docx")

    resolved_layout, compat_mode = resolve_layout(plan, layout, mode)
    compact = resolved_layout in ("compact", "print")
    is_print = resolved_layout == "print"
    learning_level = plan.get("learning_level")
    if learning_level is not None and learning_level not in LEARNING_LEVEL_LABELS:
        raise ValueError(
            f"未知 learning_level: {learning_level}（支持 {', '.join(LEARNING_LEVEL_LABELS)}）"
        )

    sources = {}
    multi_source = len(plan["sources"]) > 1
    for idx, item in enumerate(plan["sources"]):
        path = (base / item["file"]).resolve()
        if item["id"] in sources:
            raise ValueError("来源 ID 不得重复")
        with pdfium.PdfDocument(str(path)) as pdf:
            count = len(pdf)
        code = (item.get("code") or (chr(ord("A") + idx) if multi_source else "")).strip()
        sources[item["id"]] = {
            "title": item["title"], "name": path.name, "code": code,
            "sha256": digest(path), "page_count": count,
        }

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    if compact:
        section.top_margin = section.bottom_margin = Cm(1.8)
        section.left_margin = section.right_margin = Cm(2.0)
        content_width_cm = 17.0
        h1_col = (0, 0, 0) if is_print else (23, 54, 93)
        h2_col = (20, 20, 20) if is_print else (31, 78, 121)
        style_specs = [
            ("Normal", 10.5, "宋体", (0, 0, 0)),
            ("Title", 18, "微软雅黑", h1_col),
            ("Subtitle", 10, "宋体", (75, 75, 75)),
            ("Heading 1", 14, "微软雅黑", h1_col),
            ("Heading 2", 11.8, "微软雅黑", h2_col),
            ("Heading 3", 10.8, "微软雅黑", (35, 35, 35)),
            ("Heading 4", 10.5, "微软雅黑", (55, 55, 55)),
            ("Caption", 8.8, "宋体", (65, 65, 65)),
            ("List Bullet", 10.2, "宋体", (0, 0, 0)),
        ]
    else:
        section.top_margin = section.bottom_margin = Cm(2.0)
        section.left_margin = section.right_margin = Cm(2.2)
        content_width_cm = 16.6
        style_specs = [
            ("Normal", 11, "宋体", (0, 0, 0)),
            ("Title", 22, "微软雅黑", (0, 0, 0)),
            ("Subtitle", 11, "宋体", (0, 0, 0)),
            ("Heading 1", 16, "微软雅黑", (0, 0, 0)),
            ("Heading 2", 13, "微软雅黑", (0, 0, 0)),
            ("Heading 3", 12, "微软雅黑", (0, 0, 0)),
            ("Heading 4", 11, "微软雅黑", (0, 0, 0)),
            ("Caption", 9, "宋体", (0, 0, 0)),
            ("List Bullet", 11, "宋体", (0, 0, 0)),
        ]
    for name, size, ea_font, color in style_specs:
        set_font(doc.styles[name], size, ea_font, color)
    for name, size in [("Source", 8.5), ("Origin", 9)]:
        doc.styles.add_style(name, 1)
        set_font(doc.styles[name], size, color=(90, 90, 90) if compact else (0, 0, 0))
    normal = doc.styles["Normal"].paragraph_format
    normal.line_spacing = 1.18 if compact else 1.25
    normal.space_after = Pt(4.5 if compact else 7)
    if compact:
        doc.styles["List Bullet"].paragraph_format.line_spacing = 1.16
        doc.styles["List Bullet"].paragraph_format.space_after = Pt(3.5)
    doc.styles["Source"].paragraph_format.space_after = Pt(5)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.title = plan["title"]

    check_math = not allow_plain_math
    stats = {"inline_math_count": 0, "display_equation_count": 0}
    title_p = add_rich_paragraph(doc, plan["title"] + (" 草稿" if draft else ""), style="Title",
                                 check_math=check_math, stats=stats)
    if compact:
        title_p.paragraph_format.space_after = Pt(2)
    if plan.get("subtitle"):
        sub_p = add_rich_paragraph(doc, plan["subtitle"], style="Subtitle",
                                   check_math=check_math, stats=stats)
        if compact:
            sub_p.paragraph_format.space_after = Pt(3)
    if plan.get("scope"):
        add_rich_paragraph(doc, plan["scope"], check_math=check_math, stats=stats)
    if draft:
        doc.add_paragraph("草稿：图片复核或文档排版可能尚未完成。")

    level_note = f"｜学习深度：{LEARNING_LEVEL_LABELS[learning_level]}" if learning_level else ""
    if compact:
        src_parts = []
        for item in plan["sources"]:
            s = sources[item["id"]]
            tag = f"[{s['code']}] " if s["code"] else ""
            src_parts.append(f"{tag}{item['title']}（{s['name']}）")
        src_summary = "；".join(src_parts)
        info_p = doc.add_paragraph(
            f"资料来源：{src_summary}{level_note}。方括号内页码均为 PDF 物理页码，并已自动聚合各节来源；补充说明与原创练习均已标注。",
            style="Source",
        )
        info_p.paragraph_format.space_after = Pt(4)
    else:
        doc.add_heading("资料与阅读说明", level=1)
        for item in plan["sources"]:
            s = sources[item["id"]]
            tag = f"[{s['code']}] " if s["code"] else ""
            doc.add_paragraph(f"{tag}{item['title']}（{s['name']}）")
        doc.add_paragraph(
            f"来源使用 PDF 文件中的物理页码{level_note}。补充解释用于帮助理解，原创练习不代表教材原题。"
        )

    page_field = OxmlElement("w:fldSimple")
    page_field.set(qn("w:instr"), "PAGE")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer._p.append(page_field)

    images = []
    for ch_idx, chapter in enumerate(plan["chapters"], start=1):
        ch_title = chapter["title"]
        try:
            chapter_src_map, heading_src_maps = collect_chapter_source_badges(base, chapter, sources, draft)
            ch_page_ref = validate_page_ref(chapter.get("page_ref"))
        except Exception as err:
            raise ValueError(f"[第 {ch_idx} 章「{ch_title}」]: {err}") from err

        h1 = doc.add_heading("", level=1)
        if compact:
            h1.paragraph_format.space_before = Pt(9)
            h1.paragraph_format.space_after = Pt(3)
        add_rich_content(h1, ch_title, check_math=check_math, stats=stats)
        if compact:
            ch_badge = format_multi_source_badge(chapter_src_map, sources, pdf_prefix=True)
            if ch_badge:
                append_page_badge(h1, ch_badge)
            elif ch_page_ref:
                append_page_badge(h1, ch_page_ref)

        in_exercise_section = any(k in ch_title for k in ("练习", "习题", "答案", "解析", "自测"))
        for blk_idx, block in enumerate(chapter["blocks"], start=1):
            kind = block.get("type")
            try:
                ref = block.get("source")
                origin = block.get("origin", "source")
                if origin not in ("source", "explanation", "exercise"):
                    raise ValueError(f"未知 origin: {origin}")
                if kind not in ("heading", "figure", "figure_row") and origin == "source" and not ref:
                    raise ValueError(f"教材知识块须提供来源: {kind}")
                if not compact and origin != "source":
                    doc.add_paragraph(
                        "补充解释" if origin == "explanation" else "原创练习与解析",
                        style="Origin",
                    )

                if kind == "heading":
                    level = block.get("level", 2)
                    if type(level) is not int or not 2 <= level <= 4:
                        raise ValueError("知识点标题 level 只能为 2..4")
                    h_text = block["text"]
                    h_page_ref = validate_page_ref(block.get("page_ref"))
                    in_exercise_section = any(k in h_text for k in ("练习", "习题", "答案", "解析", "自测"))
                    h = doc.add_heading("", level=level)
                    if compact:
                        h.paragraph_format.space_before = Pt(6 if level == 2 else 4)
                        h.paragraph_format.space_after = Pt(2.5)
                    add_rich_content(h, h_text, check_math=check_math, stats=stats)
                    if compact:
                        h_badge = format_multi_source_badge(heading_src_maps.get(blk_idx - 1, {}), sources)
                        if h_badge:
                            append_page_badge(h, h_badge)
                        elif h_page_ref:
                            append_page_badge(h, h_page_ref)
                elif kind == "paragraph":
                    txt = str(block["text"])
                    prefix_tag = None
                    if compact and origin == "explanation" and not re.match(r"^(?:\*\*)?【?(?:补充|勘误|提示)", txt.strip()):
                        prefix_tag = "【补充】"
                    elif compact and origin == "exercise" and not in_exercise_section and "原创" not in txt[:12]:
                        prefix_tag = "【原创练习】"
                    add_rich_paragraph(doc, txt, check_math=check_math, prefix_tag=prefix_tag, stats=stats)
                elif kind == "bullets":
                    for item_idx, text in enumerate(block["items"]):
                        prefix_tag = None
                        if compact and item_idx == 0 and origin == "explanation" and not re.match(r"^(?:\*\*)?【?补充", str(text).strip()):
                            prefix_tag = "【补充】"
                        add_rich_paragraph(doc, text, style="List Bullet", check_math=check_math,
                                           prefix_tag=prefix_tag, stats=stats)
                elif kind == "callout":
                    add_callout(doc, block, content_width_cm=content_width_cm,
                                check_math=check_math, compact=compact, is_print=is_print, stats=stats)
                elif kind == "table":
                    headers, rows = block["headers"], block["rows"]
                    if not headers or any(len(row) != len(headers) for row in rows):
                        raise ValueError("表格列数不一致")
                    table = doc.add_table(rows=1, cols=len(headers))
                    table.style = "Table Grid"
                    if compact:
                        table.alignment = WD_TABLE_ALIGNMENT.CENTER
                    repeat = OxmlElement("w:tblHeader")
                    table.rows[0]._tr.get_or_add_trPr().append(repeat)
                    hdr_pt = 9.5 if compact else None
                    cell_pt = 9.2 if compact else None
                    hdr_fill = "E6E6E6" if is_print else "E8EEF4"
                    for cell, text in zip(table.rows[0].cells, headers):
                        p = cell.paragraphs[0]
                        if compact:
                            p.paragraph_format.space_before = Pt(2)
                            p.paragraph_format.space_after = Pt(2)
                        add_rich_content(p, str(text), check_math=check_math,
                                         default_bold=True, size_pt=hdr_pt, stats=stats)
                        fill = OxmlElement("w:shd")
                        fill.set(qn("w:fill"), hdr_fill)
                        cell._tc.get_or_add_tcPr().append(fill)
                    for row in rows:
                        for cell, text in zip(table.add_row().cells, row):
                            p = cell.paragraphs[0]
                            if compact:
                                p.paragraph_format.space_before = Pt(2)
                                p.paragraph_format.space_after = Pt(2)
                                p.paragraph_format.line_spacing = 1.12
                            add_rich_content(p, str(text), check_math=check_math,
                                             size_pt=cell_pt, stats=stats)
                    if compact:
                        add_compact_spacer(doc, pts=3)
                elif kind == "equation":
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
                    if compact:
                        paragraph.paragraph_format.space_before = Pt(2)
                        paragraph.paragraph_format.space_after = Pt(4)
                    label = (block.get("label") or "").strip()
                    if label:
                        paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(content_width_cm / 2.0), WD_TAB_ALIGNMENT.CENTER)
                        paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(content_width_cm), WD_TAB_ALIGNMENT.RIGHT)
                        paragraph.add_run("\t")
                        paragraph._p.append(parse_xml(xml))
                        lbl_run = paragraph.add_run("\t" + label)
                        if compact:
                            lbl_run.font.size = Pt(9.5)
                            lbl_run.font.color.rgb = RGBColor(80, 80, 80)
                    else:
                        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        paragraph._p.append(parse_xml(xml))
                    stats["display_equation_count"] += 1
                elif kind == "figure":
                    add_figure_block(doc, base, block, sources, draft,
                                     content_width_cm=content_width_cm,
                                     check_math=check_math, compact=compact,
                                     images=images, stats=stats)
                elif kind == "figure_row":
                    add_figure_row_block(doc, base, block, sources, draft,
                                         content_width_cm=content_width_cm,
                                         check_math=check_math, compact=compact,
                                         images=images, stats=stats)
                else:
                    raise ValueError(f"不支持的内容块: {kind}")

                if kind not in ("figure", "figure_row", "heading"):
                    add_source(doc, ref, sources, compact=compact)
                elif kind == "heading" and not compact:
                    add_source(doc, ref, sources, compact=False)
            except Exception as err:
                raise ValueError(f"[第 {ch_idx} 章「{ch_title}」/ 第 {blk_idx} 块 ({kind})]: {err}") from err

    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    reopened = Document(output)
    if len(reopened.inline_shapes) != len(images):
        raise ValueError("Word 图片数量与计划不一致")
    report = {
        "schema_version": 2,
        "docx_name": output.name,
        "docx_sha256": digest(output),
        "mode": compat_mode,
        "layout": resolved_layout,
        "learning_level": learning_level,
        "draft": draft,
        "embedded_figures": images,
        "sources": sources,
        "math_stats": stats,
        "structure_check": "passed",
        "layout_review": "not_performed",
        "note": "结构检查不能替代最终 Word 逐页渲染检查。",
    }
    write_json(output.with_suffix(".audit.json"), report)
    return report


def main():
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--out", required=True)
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--layout", choices=["compact", "comfortable", "print"],
                        help="排版布局：compact（紧凑高密度）、comfortable（宽松阅读）或 print（黑白打印）")
    parser.add_argument("--mode", choices=["compact", "detailed"],
                        help="向后兼容排版参数（等价于 --layout compact / comfortable）")
    parser.add_argument("--allow-plain-math", action="store_true",
                        help="允许跳过正文裸下划线伪公式检查（仅用于特殊兼容场景）")
    args = parser.parse_args()
    try:
        print(json.dumps(
            build(args.plan, args.out, args.draft, args.allow_plain_math, args.mode, args.layout),
            ensure_ascii=False, indent=2,
        ))
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
