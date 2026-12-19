#!/usr/bin/env python3
"""Audit chapter completeness: sections, formulas, figures, review status, and exercises vs answers."""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from math_omml import find_unformatted_math, latex_to_omml, parse_rich_segments
from pdf_tools import digest, read_json, review_record_fingerprint, write_json, utf8_console

_CAPTION_HEAD_RE = re.compile(
    r"^\s*((?:图|圖|fig(?:ure)?\.?)\s*\d+(?:\s*[.\-–—−]\s*\d+)*)",
    re.I,
)
_ITEM_NUM_RE = re.compile(r"^\s*(\d+)\s*[.、．\)]")


def normalize_fig_label(label):
    text = unicodedata.normalize("NFKC", str(label)).strip()
    m = re.search(r"(\d+(?:\s*[.\-–—−]\s*\d+)*)", text)
    if not m:
        return text.lower()
    parts = re.split(r"\s*[.\-–—−]\s*", m.group(1).strip())
    return ".".join(parts)


def scan_index_captions(index_path):
    """Extract normalized caption candidates from an index.json directory."""
    index_path = Path(index_path)
    base = index_path.parent
    manifest = read_json(index_path)
    found = {}
    for page in manifest.get("pages", []):
        files = []
        if page.get("native_text_file") and (base / page["native_text_file"]).is_file():
            files.append(page["native_text_file"])
        if page.get("ocr_text_file") and (base / page["ocr_text_file"]).is_file():
            files.append(page["ocr_text_file"])
        if not files and page.get("text_file") and (base / page["text_file"]).is_file():
            files.append(page["text_file"])
        for fname in files:
            content = unicodedata.normalize("NFKC", (base / fname).read_text(encoding="utf-8"))
            for line in content.splitlines():
                m = _CAPTION_HEAD_RE.match(line)
                if m:
                    raw_label = m.group(1).strip()
                    key = normalize_fig_label(raw_label)
                    found.setdefault(key, {"label": raw_label, "pdf_pages": set()})
                    found[key]["pdf_pages"].add(page["pdf_page"])
    return {k: {"label": v["label"], "pdf_pages": sorted(v["pdf_pages"])} for k, v in found.items()}


def _check_text_math(text, loc, stats, errors):
    try:
        bad = find_unformatted_math(str(text))
        if bad:
            errors.append({"location": loc, "error": f"未规范化伪公式: {', '.join(bad[:5])}"})
        for kind, content, _ in parse_rich_segments(str(text)):
            if kind == "math":
                latex_to_omml(content)
                stats["inline_formulas"] += 1
    except Exception as err:
        errors.append({"location": loc, "error": str(err)})


def _check_figure_item(base, rel_path, loc, inserted, unverified, errors):
    path = (base / rel_path).resolve()
    if not path.is_file() or not path.with_suffix(".json").is_file():
        errors.append({"location": loc, "error": f"插图或来源 JSON 缺失: {rel_path}"})
        return
    record = read_json(path.with_suffix(".json"))
    h = digest(path)
    label = record.get("figure_label", rel_path)
    verified = (
        record.get("crop_sha256") == h
        and record.get("review_status") == "verified"
        and record.get("verified_crop_sha256") == h
        and record.get("verified_record_sha256") == review_record_fingerprint(record)
        and bool(record.get("review_note", "").strip())
    )
    entry = {"path": rel_path, "label": label, "norm_key": normalize_fig_label(label),
             "pdf_page": record.get("pdf_page"), "verified": verified}
    inserted.append(entry)
    if not verified:
        unverified.append(entry)


def check_completeness(plan_path, index_path=None):
    plan_path = Path(plan_path)
    base = plan_path.resolve().parent
    plan = read_json(plan_path)

    stats = {
        "chapters": len(plan.get("chapters", [])),
        "headings": 0,
        "knowledge_blocks": 0,
        "display_formulas": 0,
        "inline_formulas": 0,
    }
    pages_covered = {}
    inserted_figures = []
    unverified_figures = []
    formula_errors = []
    exercise_numbers = []
    answer_numbers = []
    unresolved_issues = list(plan.get("unresolved_issues") or [])

    for ch_idx, chapter in enumerate(plan.get("chapters", []), start=1):
        ch_title = chapter.get("title", f"Chapter {ch_idx}")
        section_mode = "content"
        if any(k in ch_title for k in ("答案", "解析")):
            section_mode = "answer"
        elif any(k in ch_title for k in ("练习", "习题", "自测")):
            section_mode = "exercise"

        if chapter.get("source"):
            sid = chapter["source"].get("id")
            pages_covered.setdefault(sid, set()).update(chapter["source"].get("pdf_pages", []))

        for blk_idx, block in enumerate(chapter.get("blocks", []), start=1):
            kind = block.get("type")
            loc = f"第{ch_idx}章「{ch_title}」/第{blk_idx}块({kind})"
            if block.get("source"):
                sid = block["source"].get("id")
                pages_covered.setdefault(sid, set()).update(block["source"].get("pdf_pages", []))

            if kind == "heading":
                stats["headings"] += 1
                htext = block.get("text", "")
                _check_text_math(htext, loc, stats, formula_errors)
                if any(k in htext for k in ("答案", "解析")):
                    section_mode = "answer"
                elif any(k in htext for k in ("练习", "习题", "自测")):
                    section_mode = "exercise"
                else:
                    section_mode = "content"
            elif kind == "paragraph":
                stats["knowledge_blocks"] += 1
                txt = str(block.get("text", ""))
                _check_text_math(txt, loc, stats, formula_errors)
                m = _ITEM_NUM_RE.match(txt)
                if m:
                    num = int(m.group(1))
                    if section_mode == "exercise":
                        exercise_numbers.append(num)
                    elif section_mode == "answer":
                        answer_numbers.append(num)
            elif kind == "bullets":
                stats["knowledge_blocks"] += 1
                for item in block.get("items", []):
                    _check_text_math(item, loc, stats, formula_errors)
                    m = _ITEM_NUM_RE.match(str(item))
                    if m:
                        num = int(m.group(1))
                        if section_mode == "exercise":
                            exercise_numbers.append(num)
                        elif section_mode == "answer":
                            answer_numbers.append(num)
            elif kind == "callout":
                stats["knowledge_blocks"] += 1
                if block.get("title"):
                    _check_text_math(block["title"], loc, stats, formula_errors)
                _check_text_math(block.get("text", ""), loc, stats, formula_errors)
            elif kind == "table":
                stats["knowledge_blocks"] += 1
                for h in block.get("headers", []):
                    _check_text_math(h, loc, stats, formula_errors)
                for row in block.get("rows", []):
                    for cell in row:
                        _check_text_math(cell, loc, stats, formula_errors)
            elif kind == "equation":
                stats["display_formulas"] += 1
                if block.get("latex"):
                    try:
                        latex_to_omml(block["latex"])
                    except Exception as err:
                        formula_errors.append({"location": loc, "error": str(err)})
            elif kind == "figure":
                _check_figure_item(base, block["path"], loc, inserted_figures, unverified_figures, formula_errors)
                _check_text_math(block.get("caption", ""), loc, stats, formula_errors)
            elif kind == "figure_row":
                for item in block.get("items", []):
                    _check_figure_item(base, item["path"], loc, inserted_figures, unverified_figures, formula_errors)
                    _check_text_math(item.get("caption", ""), loc, stats, formula_errors)

    omitted = plan.get("omitted_figures") or []
    omitted_keys = {normalize_fig_label(item["label"] if isinstance(item, dict) else item) for item in omitted}
    inserted_keys = {item["norm_key"] for item in inserted_figures}

    index_captions = {}
    unaccounted_figures = []
    if index_path:
        index_captions = scan_index_captions(index_path)
        for key, info in index_captions.items():
            if key not in inserted_keys and key not in omitted_keys:
                unaccounted_figures.append(info)

    ex_set = sorted(set(exercise_numbers))
    ans_set = sorted(set(answer_numbers))
    missing_answers = sorted(set(ex_set) - set(ans_set))
    extra_answers = sorted(set(ans_set) - set(ex_set))
    exercise_match = (ex_set == ans_set)

    passed = (
        len(unverified_figures) == 0
        and len(formula_errors) == 0
        and exercise_match
        and len(unresolved_issues) == 0
    )

    report = {
        "schema_version": 1,
        "plan_file": plan_path.name,
        "passed": passed,
        "summary": {
            "chapters": stats["chapters"],
            "sub_headings": stats["headings"],
            "knowledge_blocks": stats["knowledge_blocks"],
            "display_formulas": stats["display_formulas"],
            "inline_formulas": stats["inline_formulas"],
            "inserted_figures": len(inserted_figures),
            "verified_figures": len(inserted_figures) - len(unverified_figures),
            "unverified_figures": len(unverified_figures),
            "omitted_figures": len(omitted),
            "index_detected_captions": len(index_captions) if index_path else None,
            "unaccounted_figures": len(unaccounted_figures) if index_path else None,
            "exercises_count": len(ex_set),
            "answers_count": len(ans_set),
            "exercises_answers_matched": exercise_match,
            "formula_errors_count": len(formula_errors),
            "unresolved_issues_count": len(unresolved_issues),
        },
        "pages_covered": {sid: sorted(pages) for sid, pages in pages_covered.items()},
        "unverified_figures": unverified_figures,
        "unaccounted_figures": unaccounted_figures,
        "missing_answers": missing_answers,
        "extra_answers": extra_answers,
        "formula_errors": formula_errors,
        "unresolved_issues": unresolved_issues,
    }
    return report


def main():
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="笔记 JSON 文件路径")
    parser.add_argument("--index", help="可选：pdf_tools.py index 生成的 index.json 路径，用于比对疑似漏图")
    parser.add_argument("--out", help="可选：将检查报告保存为 JSON 文件")
    parser.add_argument("--strict", action="store_true", help="存在未复核图、公式错误、习题答案不匹配或未解决项时返回退出码 1")
    args = parser.parse_args()
    try:
        report = check_completeness(args.plan, args.index)
        if args.out:
            write_json(args.out, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if args.strict and not report["passed"]:
            return 1
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
