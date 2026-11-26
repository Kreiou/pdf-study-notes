#!/usr/bin/env python3
"""Local PDF indexing and source-traceable pixel crops; no remote API calls."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def utf8_console():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def select_pages(value, count):
    if not value:
        return list(range(1, count + 1))
    pages = set()
    for part in value.split(","):
        bounds = part.strip().split("-")
        if len(bounds) == 1:
            start = end = int(bounds[0])
        elif len(bounds) == 2:
            start, end = map(int, bounds)
        else:
            raise ValueError("页码应为 1,3-5；使用 PDF 文件中的 1 起始物理页码")
        if start < 1 or end < start or end > count:
            raise ValueError(f"页码超出范围 1..{count}: {part}")
        pages.update(range(start, end + 1))
    return sorted(pages)


def page_image(doc, number, dpi):
    if not 1 <= number <= len(doc):
        raise ValueError(f"物理页码超出范围: {number}")
    if not 36 <= dpi <= 600:
        raise ValueError("DPI 应在 36..600")
    page = doc[number - 1]
    try:
        width, height = page.get_size()
        if width * height * (dpi / 72) ** 2 > 100_000_000:
            raise ValueError("页面过大，请降低 DPI")
        bitmap = page.render(scale=dpi / 72)
        try:
            return bitmap.to_pil().convert("RGB").copy(), {
                "page_size_units": [width, height], "rotation": page.get_rotation()
            }
        finally:
            bitmap.close()
    finally:
        page.close()


def render(pdf_path, number, output, dpi=144):
    pdf_path, output = Path(pdf_path), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix.lower() != ".png":
        raise ValueError("预览输出必须为 .png")
    with pdfium.PdfDocument(str(pdf_path)) as doc:
        image, geometry = page_image(doc, number, dpi)
        label = doc.get_page_label(number - 1)
    image.save(output, dpi=(dpi, dpi))
    meta = {
        "schema_version": 1, "source_name": pdf_path.name,
        "source_sha256": digest(pdf_path), "pdf_page": number,
        "pdf_page_label": label, "printed_page": None,
        "dpi": dpi, "pixel_size": list(image.size),
        "coordinate_system": "rendered PNG pixels; origin top-left; bbox x0,y0,x1,y1",
        "preview_sha256": digest(output), **geometry,
    }
    write_json(output.with_suffix(".json"), meta)
    return meta


def ocr_page(image, language):
    executable = shutil.which("tesseract")
    if not executable:
        raise ValueError("需要 Tesseract OCR 及对应语言包；也可由平台视觉工具识别原页")
    result = subprocess.run(
        [executable, str(image), "stdout", "-l", language, "tsv"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=180,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Tesseract OCR 失败")
    lines = {}
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t"):
        text = (row.get("text") or "").strip()
        if text:
            key = tuple(row.get(k) for k in ("page_num", "block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(text)
    return "\n".join(" ".join(words) for words in lines.values())


def index_pdf(args):
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    source = Path(args.pdf)
    manifest = {"schema_version": 1, "source_name": source.name,
                "source_sha256": digest(source), "pages": []}
    with pdfium.PdfDocument(str(source)) as doc:
        manifest["page_count"] = len(doc)
        for number in select_pages(args.pages, len(doc)):
            page = doc[number - 1]
            try:
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_bounded()
                finally:
                    textpage.close()
            finally:
                page.close()
            short = len(re.sub(r"\s", "", text)) < 30
            record = {"pdf_page": number, "pdf_page_label": doc.get_page_label(number - 1),
                      "text_file": f"page-{number:04}.txt", "method": "native",
                      "status": "low_text" if short else "available"}
            if args.ocr == "always" or (args.ocr == "auto" and short):
                image_path = output / f"ocr-page-{number:04}.png"
                image, _ = page_image(doc, number, 200)
                image.save(image_path)
                try:
                    ocr_text = ocr_page(image_path, args.ocr_lang)
                    # Preserve native text when OCR adds no useful content.
                    if ocr_text.strip():
                        text = ocr_text
                        record.update(method="ocr", status="needs_visual_check")
                    else:
                        record["ocr_error"] = "OCR 未识别出文字"
                        record["status"] = "needs_visual_check"
                except (ValueError, subprocess.TimeoutExpired) as error:
                    record.update(status="needs_ocr", ocr_error=str(error))
            (output / record["text_file"]).write_text(text, encoding="utf-8")
            record["characters"] = len(text)
            manifest["pages"].append(record)
    write_json(output / "index.json", manifest)
    return {"index": str(output / "index.json"), "pages": len(manifest["pages"]),
            "attention_pages": [p["pdf_page"] for p in manifest["pages"] if p["status"] != "available"]}


def figure_pattern(label):
    label = unicodedata.normalize("NFKC", label).strip()
    match = re.fullmatch(r"(?:图|fig(?:ure)?\.?)\s*(\d+(?:[.\-]\d+)*)", label, re.I)
    if not match:
        raise ValueError("图号格式示例: 图3.1、图3-1、Fig. 3.1、Figure 3")
    parts = re.split(r"[.\-]", match.group(1))
    number = r"\s*[.\-–]\s*".join(re.escape(p) for p in parts)
    return re.compile(r"(?:图|fig(?:ure)?\.?)\s*" + number + r"(?![0-9A-Za-z]|\s*[.\-–]\s*\d)", re.I)


def find_figure(args):
    index = read_json(args.index)
    pattern = figure_pattern(args.label)
    hits = []
    for page in index["pages"]:
        text = unicodedata.normalize("NFKC", (Path(args.index).parent / page["text_file"]).read_text(encoding="utf-8"))
        for match in pattern.finditer(text):
            line_start = text.rfind("\n", 0, match.start()) + 1
            prefix = text[line_start:match.start()].strip()
            hits.append({"pdf_page": page["pdf_page"], "pdf_page_label": page["pdf_page_label"],
                         "kind": "caption_candidate" if not prefix else "mention",
                         "context": text[max(0, match.start()-90):match.end()+160],
                         "text_method": page["method"], "status": page["status"]})
    return {"label": args.label, "hits": hits,
            "unresolved_pages": [p["pdf_page"] for p in index["pages"] if p["status"] != "available"],
            "note": "候选仅用于定位，须查看原页确认实际图题和边界。无命中不代表图不存在。"}


def crop_figure(args):
    preview, output = Path(args.preview), Path(args.out)
    if output.suffix.lower() != ".png":
        raise ValueError("裁切输出必须为 .png")
    meta = read_json(preview.with_suffix(".json"))
    if digest(preview) != meta["preview_sha256"]:
        raise ValueError("预览已更改，请从原 PDF 重新 render 后定位")
    image = Image.open(preview).convert("RGB")
    width, height = image.size
    if [width, height] != meta["pixel_size"]:
        raise ValueError("预览尺寸与来源记录不一致")
    if len(args.bbox) != 4 or not all(math.isfinite(n) for n in args.bbox):
        raise ValueError("bbox 必须为四个有限数值")
    x0, y0, x1, y1 = args.bbox
    if not 0 <= x0 < x1 <= width or not 0 <= y0 < y1 <= height:
        raise ValueError(f"bbox 超出原始预览范围 {width}x{height}；不得用缩略显示尺寸")
    bbox = [math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1)]
    output.parent.mkdir(parents=True, exist_ok=True)
    image.crop(bbox).save(output, dpi=(meta["dpi"], meta["dpi"]))
    overlay = image.copy()
    ImageDraw.Draw(overlay).rectangle(bbox, outline="red", width=max(2, width//400))
    overlay_path = output.with_name(output.stem + ".overlay.png")
    overlay.save(overlay_path)
    record = {**meta, "figure_label": args.label, "printed_page": args.printed_page,
              "bbox_pixels": bbox, "crop_sha256": digest(output),
              "review_status": "pending", "review_note": "", "verified_crop_sha256": None}
    write_json(output.with_suffix(".json"), record)
    return {"image": str(output), "overlay": str(overlay_path), "review_status": "pending"}


def review_figure(args):
    path = Path(args.image)
    record = read_json(path.with_suffix(".json"))
    if digest(path) != record["crop_sha256"]:
        raise ValueError("裁切图片已修改，应重新裁切并复核")
    if not args.note.strip():
        raise ValueError("请记录可观察的复核结果，如子图、图题、图内文字和边缘完整性")
    record.update(review_status="verified", review_note=args.note,
                  verified_crop_sha256=digest(path))
    write_json(path.with_suffix(".json"), record)
    return {"review_status": "verified", "image": str(path),
            "note": "这是复核声明记录；脚本不能代替查看图片。"}


def main():
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("index")
    p.add_argument("pdf")
    p.add_argument("--out", required=True)
    p.add_argument("--pages", help="1,3-5；PDF 物理页码")
    p.add_argument("--ocr", choices=["off", "auto", "always"], default="auto")
    p.add_argument("--ocr-lang", default="chi_sim+eng")
    p.set_defaults(func=index_pdf)
    p = sub.add_parser("find")
    p.add_argument("index")
    p.add_argument("--label", required=True)
    p.set_defaults(func=find_figure)
    p = sub.add_parser("render")
    p.add_argument("pdf")
    p.add_argument("--page", required=True, type=int)
    p.add_argument("--out", required=True)
    p.add_argument("--dpi", type=int, default=200)
    p.set_defaults(func=lambda a: render(a.pdf, a.page, a.out, a.dpi))
    p = sub.add_parser("crop")
    p.add_argument("preview")
    p.add_argument("--bbox", nargs=4, type=float, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--printed-page", default=None)
    p.add_argument("--out", required=True)
    p.set_defaults(func=crop_figure)
    p = sub.add_parser("review")
    p.add_argument("image")
    p.add_argument("--note", required=True)
    p.set_defaults(func=review_figure)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False, indent=2))
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
