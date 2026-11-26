#!/usr/bin/env python3
"""Optional LibreOffice DOCX render and explicit visual-review receipt."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium

from pdf_tools import digest, page_image, read_json, select_pages, write_json, utf8_console


def render_word(args):
    source, output = Path(args.docx).resolve(), Path(args.out).resolve()
    executable = args.soffice or shutil.which("soffice") or shutil.which("soffice.exe")
    if not executable:
        raise ValueError("未找到 LibreOffice；安装后用 --soffice 指定路径，或使用平台现有 Word 渲染器")
    output.mkdir(parents=True, exist_ok=True)
    # Isolated conversion directory prevents stale PDF reuse and profile conflicts.
    with tempfile.TemporaryDirectory(prefix="docx-render-", dir=output) as temp:
        temp = Path(temp)
        converted = temp / "converted"
        converted.mkdir()
        command = [str(executable), "-env:UserInstallation=" + (temp / "profile").as_uri(),
                   "--headless", "--convert-to", "pdf", "--outdir", str(converted), str(source)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        generated = converted / (source.stem + ".pdf")
        if result.returncode or not generated.is_file():
            raise ValueError("Word 转 PDF 失败: " + result.stdout + result.stderr)
        target = output / "rendered.pdf"
        shutil.copyfile(generated, target)
    pages = []
    with pdfium.PdfDocument(str(target)) as doc:
        for number in range(1, len(doc) + 1):
            image, _ = page_image(doc, number, 144)
            path = output / f"page-{number:04}.png"
            image.save(path)
            pages.append({"page": number, "file": path.name, "sha256": digest(path)})
    report = {"docx_name": source.name, "docx_sha256": digest(source),
              "page_count": len(pages), "pages": pages, "layout_review": "pending"}
    write_json(output / "render.json", report)
    audit_path = source.with_suffix(".audit.json")
    if audit_path.exists():
        audit = read_json(audit_path)
        if audit.get("docx_sha256") == report["docx_sha256"]:
            audit["layout_review"] = "pending"
            audit.pop("layout_review_note", None)
            write_json(audit_path, audit)
    return report


def review_word(args):
    source, folder = Path(args.docx), Path(args.render_dir)
    report = read_json(folder / "render.json")
    if report["docx_sha256"] != digest(source):
        raise ValueError("Word 已更改，须重新渲染后逐页复核")
    pages = select_pages(args.pages, report["page_count"])
    if pages != list(range(1, report["page_count"] + 1)):
        raise ValueError("须检查所有页面后再完成视觉复核记录")
    if not args.note.strip():
        raise ValueError("请记录版式复核结果")
    for page in report["pages"]:
        if digest(folder / page["file"]) != page["sha256"]:
            raise ValueError("渲染图片已更改，须重新渲染")
    report.update(layout_review="visually_verified", review_note=args.note)
    write_json(folder / "render.json", report)
    audit_path = source.with_suffix(".audit.json")
    if audit_path.exists():
        audit = read_json(audit_path)
        if audit["docx_sha256"] != report["docx_sha256"]:
            raise ValueError("审计记录与 Word 不一致")
        audit.update(layout_review="visually_verified", layout_review_note=args.note)
        write_json(audit_path, audit)
    return {"layout_review": report["layout_review"], "pages": pages,
            "note": "复核声明仅在实际查看每页后记录；脚本不自动判断版式。"}


def main():
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("render")
    p.add_argument("docx")
    p.add_argument("--out", required=True)
    p.add_argument("--soffice")
    p.set_defaults(func=render_word)
    p = sub.add_parser("review")
    p.add_argument("docx")
    p.add_argument("--render-dir", required=True)
    p.add_argument("--pages", required=True, help="实际已查看的全部页码，如 1-8")
    p.add_argument("--note", required=True)
    p.set_defaults(func=review_word)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False, indent=2))
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
