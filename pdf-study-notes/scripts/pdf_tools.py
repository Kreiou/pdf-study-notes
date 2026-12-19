#!/usr/bin/env python3
"""Local PDF indexing, candidate figure localization, and source-traceable pixel crops."""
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

REVIEW_BOUND_FIELDS = (
    "source_sha256",
    "pdf_page",
    "printed_page",
    "figure_label",
    "bbox_pixels",
    "dpi",
    "crop_sha256",
)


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


def review_record_fingerprint(record):
    """Canonical SHA256 binding all provenance and crop metadata fields to visual review."""
    payload = {field: record.get(field) for field in REVIEW_BOUND_FIELDS}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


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


def ocr_tsv_rows(image, language):
    executable = shutil.which("tesseract")
    if not executable:
        raise ValueError("需要 Tesseract OCR 及对应语言包；也可由平台视觉工具识别原页")
    result = subprocess.run(
        [executable, str(image), "stdout", "-l", language, "tsv"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=180,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Tesseract OCR 失败")
    return list(csv.DictReader(io.StringIO(result.stdout), delimiter="\t"))


def ocr_page(image, language):
    lines = {}
    for row in ocr_tsv_rows(image, language):
        text = (row.get("text") or "").strip()
        if text:
            key = tuple(row.get(k) for k in ("page_num", "block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(text)
    return "\n".join(" ".join(words) for words in lines.values())


def ocr_line_boxes(image, language, scale=1.0):
    lines = {}
    for row in ocr_tsv_rows(image, language):
        text = (row.get("text") or "").strip()
        if not text:
            continue
        key = tuple(row.get(k) for k in ("page_num", "block_num", "par_num", "line_num"))
        left = int(float(row.get("left", 0)))
        top = int(float(row.get("top", 0)))
        w = int(float(row.get("width", 0)))
        h = int(float(row.get("height", 0)))
        entry = lines.setdefault(key, {"words": [], "x0": left, "y0": top, "x1": left + w, "y1": top + h})
        entry["words"].append(text)
        entry["x0"] = min(entry["x0"], left)
        entry["y0"] = min(entry["y0"], top)
        entry["x1"] = max(entry["x1"], left + w)
        entry["y1"] = max(entry["y1"], top + h)
    result = []
    for entry in lines.values():
        result.append({
            "text": " ".join(entry["words"]),
            "bbox": [
                int(round(entry["x0"] * scale)),
                int(round(entry["y0"] * scale)),
                int(round(entry["x1"] * scale)),
                int(round(entry["y1"] * scale)),
            ],
            "source": "ocr",
        })
    return result


def index_pdf(args):
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    source = Path(args.pdf)
    manifest = {"schema_version": 2, "source_name": source.name,
                "source_sha256": digest(source), "pages": []}
    with pdfium.PdfDocument(str(source)) as doc:
        manifest["page_count"] = len(doc)
        for number in select_pages(args.pages, len(doc)):
            page = doc[number - 1]
            try:
                textpage = page.get_textpage()
                try:
                    native_text = textpage.get_text_bounded()
                finally:
                    textpage.close()
            finally:
                page.close()
            short = len(re.sub(r"\s", "", native_text)) < 30
            native_file = f"page-{number:04}.native.txt"
            (output / native_file).write_text(native_text, encoding="utf-8")
            record = {
                "pdf_page": number,
                "pdf_page_label": doc.get_page_label(number - 1),
                "text_file": f"page-{number:04}.txt",
                "native_text_file": native_file,
                "ocr_text_file": None,
                "method": "native",
                "status": "low_text" if short else "available",
            }
            combined_text = native_text
            if args.ocr == "always" or (args.ocr == "auto" and short):
                image_path = output / f"ocr-page-{number:04}.png"
                image, _ = page_image(doc, number, 200)
                image.save(image_path)
                try:
                    ocr_text = ocr_page(image_path, args.ocr_lang)
                    if ocr_text.strip():
                        ocr_file = f"page-{number:04}.ocr.txt"
                        (output / ocr_file).write_text(ocr_text, encoding="utf-8")
                        record["ocr_text_file"] = ocr_file
                        # Preserve BOTH native and OCR layers so OCR errors never erase valid native text.
                        if native_text.strip():
                            combined_text = native_text + "\n\n--- OCR ---\n" + ocr_text
                            record.update(method="native+ocr", status="needs_visual_check")
                        else:
                            combined_text = ocr_text
                            record.update(method="ocr", status="needs_visual_check")
                    else:
                        record["ocr_error"] = "OCR 未识别出文字"
                        record["status"] = "needs_visual_check"
                except (ValueError, subprocess.TimeoutExpired) as error:
                    record.update(status="needs_ocr", ocr_error=str(error))
            (output / record["text_file"]).write_text(combined_text, encoding="utf-8")
            record["characters"] = len(combined_text)
            record["native_characters"] = len(native_text)
            manifest["pages"].append(record)
    write_json(output / "index.json", manifest)
    return {"index": str(output / "index.json"), "pages": len(manifest["pages"]),
            "attention_pages": [p["pdf_page"] for p in manifest["pages"] if p["status"] != "available"]}


def figure_pattern(label):
    """Build strict figure label regex supporting CJK simplified/traditional, dashes, and OCR spaces."""
    label = unicodedata.normalize("NFKC", label).strip()
    match = re.fullmatch(r"(?:图|圖|fig(?:ure)?\.?)\s*(\d+(?:[.\-–—−]\d+)*)", label, re.I)
    if not match:
        raise ValueError("图号格式示例: 图3.1、圖3.1、图3-1、图3—1、Fig. 3.1、Figure 3")
    parts = re.split(r"[.\-–—−]", match.group(1))
    # Allow spaces inside digits/separators from OCR, while strictly forbidding trailing digits
    # (even after spaces, so "图 3 . 1 0" never matches "图3.1") and allowing adjacent letters ("图3.1MOS管").
    digit_parts = [r"\s*".join(re.escape(ch) for ch in p) for p in parts]
    number = r"\s*[.\-–—−]\s*".join(digit_parts)
    return re.compile(
        r"(?:图|圖|fig(?:ure)?\.?)\s*"
        + number
        + r"(?!(?:\s*[.\-–—−]\s*|\s*)\d)",
        re.I,
    )


def find_figure(args):
    index = read_json(args.index)
    pattern = figure_pattern(args.label)
    base = Path(args.index).parent
    hits = []
    for page in index["pages"]:
        layers = []
        if page.get("native_text_file") and (base / page["native_text_file"]).is_file():
            layers.append(("native", page["native_text_file"]))
        if page.get("ocr_text_file") and (base / page["ocr_text_file"]).is_file():
            layers.append(("ocr", page["ocr_text_file"]))
        if not layers:
            layers.append((page.get("method", "native"), page["text_file"]))
        seen_keys = set()
        for layer_name, fname in layers:
            text = unicodedata.normalize("NFKC", (base / fname).read_text(encoding="utf-8"))
            for match in pattern.finditer(text):
                line_start = text.rfind("\n", 0, match.start()) + 1
                prefix = text[line_start:match.start()].strip()
                ctx = text[max(0, match.start() - 90):match.end() + 160]
                dedup = (page["pdf_page"], layer_name, match.start())
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                hits.append({
                    "pdf_page": page["pdf_page"],
                    "pdf_page_label": page["pdf_page_label"],
                    "kind": "caption_candidate" if not prefix else "mention",
                    "context": ctx,
                    "text_layer": layer_name,
                    "text_method": page["method"],
                    "status": page["status"],
                })
    return {
        "label": args.label,
        "hits": hits,
        "unresolved_pages": [p["pdf_page"] for p in index["pages"] if p["status"] != "available"],
        "note": "候选仅用于定位，须查看原页确认实际图题和边界。无命中不代表图不存在。",
    }


def _pdf_box_to_pixels(box, crop_bbox, rotation, dpi, img_w, img_h):
    """Map a PDF user-space (left, bottom, right, top) box to rendered PNG pixel [x0, y0, x1, y1]."""
    bx0, by0, bx1, by1 = crop_bbox
    bw, bh = bx1 - bx0, by1 - by0
    scale = dpi / 72.0
    rot = rotation % 360
    corners = [(box[0], box[1]), (box[0], box[3]), (box[2], box[1]), (box[2], box[3])]
    pxs, pys = [], []
    for x, y in corners:
        lx, ly = x - bx0, y - by0
        if rot == 0:
            vx, vy = lx, bh - ly
        elif rot == 90:
            vx, vy = ly, lx
        elif rot == 180:
            vx, vy = bw - lx, ly
        else:  # 270
            vx, vy = bh - ly, bw - lx
        pxs.append(vx * scale)
        pys.append(vy * scale)
    x0 = max(0, min(img_w, int(math.floor(min(pxs)))))
    y0 = max(0, min(img_h, int(math.floor(min(pys)))))
    x1 = max(0, min(img_w, int(math.ceil(max(pxs)))))
    y1 = max(0, min(img_h, int(math.ceil(max(pys)))))
    return [x0, y0, x1, y1]


def extract_native_line_boxes(pdf_path, page_number, dpi, img_w, img_h):
    """Extract logical text lines with rendered PNG pixel bounding boxes (handles rotation & CropBox)."""
    with pdfium.PdfDocument(str(pdf_path)) as doc:
        page = doc[page_number - 1]
        try:
            crop_bbox = page.get_bbox()
            rotation = page.get_rotation()
            tp = page.get_textpage()
            try:
                count = tp.count_chars()
                full_text = tp.get_text_range(0, count) if count > 0 else ""
                # Cluster in unrotated PDF space so rotated pages keep logical text lines intact.
                raw_lines = []
                for idx in range(min(count, len(full_text))):
                    ch = full_text[idx]
                    if ch in ("\r", "\n"):
                        continue
                    box = tp.get_charbox(idx)
                    if not ch.strip():
                        if raw_lines:
                            raw_lines[-1]["chars"].append(ch)
                        continue
                    if box[2] <= box[0] and box[3] <= box[1]:
                        continue
                    pbox = _pdf_box_to_pixels(box, crop_bbox, rotation, dpi, img_w, img_h)
                    pdf_yc = (box[1] + box[3]) / 2.0
                    pdf_h = max(2.0, box[3] - box[1])
                    placed = False
                    for ln in reversed(raw_lines[-6:]):
                        if abs(pdf_yc - ln["pdf_yc"]) <= max(pdf_h, ln["pdf_h"]) * 0.7:
                            ln["chars"].append(ch)
                            ln["x0"] = min(ln["x0"], pbox[0])
                            ln["y0"] = min(ln["y0"], pbox[1])
                            ln["x1"] = max(ln["x1"], pbox[2])
                            ln["y1"] = max(ln["y1"], pbox[3])
                            ln["pdf_h"] = max(ln["pdf_h"], pdf_h)
                            placed = True
                            break
                    if not placed:
                        raw_lines.append({
                            "chars": [ch],
                            "pdf_yc": pdf_yc, "pdf_h": pdf_h,
                            "x0": pbox[0], "y0": pbox[1], "x1": pbox[2], "y1": pbox[3],
                        })
            finally:
                tp.close()
        finally:
            page.close()
    result = []
    for ln in sorted(raw_lines, key=lambda item: (item["y0"], item["x0"])):
        text = re.sub(r"\s+", " ", "".join(ln["chars"])).strip()
        if text:
            result.append({
                "text": text,
                "bbox": [ln["x0"], ln["y0"], ln["x1"], ln["y1"]],
                "source": "native",
            })
    return result


def _ink_row_profile(gray_img, threshold=235):
    w, h = gray_img.size
    raw = gray_img.tobytes()
    counts = [0] * h
    for y in range(h):
        row = raw[y * w:(y + 1) * w]
        counts[y] = sum(1 for px in row if px < threshold)
    return counts


def _tight_horizontal_bounds(gray_img, y0, y1, threshold=235, margin=16):
    w, h = gray_img.size
    y0, y1 = max(0, y0), min(h, y1)
    if y1 <= y0:
        return 0, w
    crop = gray_img.crop((0, y0, w, y1))
    raw = crop.tobytes()
    ch = y1 - y0
    min_x, max_x = w, 0
    for y in range(ch):
        offset = y * w
        for x in range(w):
            if raw[offset + x] < threshold:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
    if max_x <= min_x:
        return 0, w
    return max(0, min_x - margin), min(w, max_x + margin + 1)


def _find_ink_bands(row_counts, min_ink_px=3, max_gap_px=24):
    """Merge non-empty horizontal ink rows separated by gaps <= max_gap_px into vertical bands."""
    bands = []
    in_band = False
    start = 0
    last_ink = 0
    for y, cnt in enumerate(row_counts):
        if cnt >= min_ink_px:
            if not in_band:
                start = y
                in_band = True
            last_ink = y
        elif in_band and (y - last_ink) > max_gap_px:
            bands.append((start, last_ink + 1))
            in_band = False
    if in_band:
        bands.append((start, last_ink + 1))
    return bands


_SUBFIGURE_LABEL_RE = re.compile(r"(?:^|\s)[\(（][a-zA-Z][\)）]")


def _is_prose_line(ln, page_w):
    txt = ln["text"].strip()
    if _SUBFIGURE_LABEL_RE.search(txt):
        return False
    compact_len = len(re.sub(r"\s+", "", txt))
    return compact_len >= 18 and (ln["bbox"][2] - ln["bbox"][0]) >= page_w * 0.45


def _tight_vertical_bounds(gray_img, x0, x1, threshold=235, margin=16):
    w, h = gray_img.size
    x0, x1 = max(0, x0), min(w, x1)
    if x1 <= x0:
        return 0, h
    crop = gray_img.crop((x0, 0, x1, h))
    cw = x1 - x0
    raw = crop.tobytes()
    min_y, max_y = h, 0
    for y in range(h):
        row = raw[y * cw:(y + 1) * cw]
        if any(px < threshold for px in row):
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
    if max_y <= min_y:
        return 0, h
    return max(0, min_y - margin), min(h, max_y + margin + 1)


def estimate_candidate_bbox(image, lines, caption_line, *, include_caption=False):
    """Estimate figure bounding box around a detected caption using text lines + ink projection."""
    w, h = image.size
    gray = image.convert("L")
    pad = max(12, int(round(min(w, h) * 0.012)))
    cap_x0, cap_y0, cap_x1, cap_y1 = caption_line["bbox"]
    cap_w = max(12, cap_x1 - cap_x0)
    cap_h = max(12, cap_y1 - cap_y0)

    # Rotated vertical caption (e.g. 90/270 degree rotated page): scan left/right of caption
    if cap_h > cap_w * 1.6:
        col_counts = []
        raw = gray.tobytes()
        for x in range(w):
            col_counts.append(sum(1 for y in range(h) if raw[y * w + x] < 235))
        left_end = max(0, cap_x0 - int(cap_w * 0.3))
        right_start = min(w, cap_x1 + int(cap_w * 0.3))
        left_ink = sum(1 for x in range(0, left_end) if col_counts[x] >= 3)
        right_ink = sum(1 for x in range(right_start, w) if col_counts[x] >= 3)
        if right_ink >= left_ink:
            bands = _find_ink_bands(col_counts[right_start:], min_ink_px=3, max_gap_px=int(cap_w * 2.5))
            if bands:
                x0 = max(0, (cap_x0 - pad) if include_caption else (right_start + bands[0][0] - pad))
                x1 = min(w, right_start + bands[0][1] + pad)
            else:
                x0, x1 = (cap_x0 - pad) if include_caption else right_start, w
        else:
            bands = _find_ink_bands(col_counts[:left_end], min_ink_px=3, max_gap_px=int(cap_w * 2.5))
            if bands:
                x0 = max(0, bands[-1][0] - pad)
                x1 = min(w, (cap_x1 + pad) if include_caption else (bands[-1][1] + pad))
            else:
                x0, x1 = 0, (cap_x1 + pad) if include_caption else left_end
        y0, y1 = _tight_vertical_bounds(gray, x0, x1, margin=pad)
        return [max(0, x0), max(0, y0), min(w, x1), min(h, y1)]

    row_counts = _ink_row_profile(gray)
    prose_above = [ln for ln in lines if ln["bbox"][3] < cap_y0 - cap_h * 0.5 and _is_prose_line(ln, w)]
    prose_below = [ln for ln in lines if ln["bbox"][1] > cap_y1 + cap_h * 0.5 and _is_prose_line(ln, w)]

    upper_limit = max((ln["bbox"][3] + int(cap_h * 0.4) for ln in prose_above), default=int(h * 0.04))
    above_end = max(upper_limit, cap_y0 - int(cap_h * 0.25))
    above_ink = sum(1 for y in range(upper_limit, above_end) if row_counts[y] >= 3)

    lower_limit = min((ln["bbox"][1] - int(cap_h * 0.4) for ln in prose_below), default=int(h * 0.96))
    below_start = min(lower_limit, cap_y1 + int(cap_h * 0.25))
    below_ink = sum(1 for y in range(below_start, lower_limit) if row_counts[y] >= 3)

    use_above = above_ink >= max(16, below_ink * 0.5)
    if use_above:
        region_y0, region_y1 = upper_limit, above_end
        sub_bands = _find_ink_bands(row_counts[region_y0:region_y1], min_ink_px=3, max_gap_px=int(cap_h * 2.2))
        if sub_bands:
            b_start, b_end = sub_bands[-1]
            for prev_s, prev_e in reversed(sub_bands[:-1]):
                if (b_start - prev_e) <= int(cap_h * 3.5):
                    b_start = prev_s
                else:
                    break
            y0 = max(0, region_y0 + b_start - pad)
            y1 = min(h, (cap_y1 + pad) if include_caption else (region_y0 + b_end + pad))
        else:
            y0 = max(0, region_y0)
            y1 = min(h, (cap_y1 + pad) if include_caption else cap_y0)
    else:
        region_y0, region_y1 = below_start, lower_limit
        sub_bands = _find_ink_bands(row_counts[region_y0:region_y1], min_ink_px=3, max_gap_px=int(cap_h * 2.2))
        if sub_bands:
            b_start, b_end = sub_bands[0]
            for next_s, next_e in sub_bands[1:]:
                if (next_s - b_end) <= int(cap_h * 3.5):
                    b_end = next_e
                else:
                    break
            y0 = max(0, (cap_y0 - pad) if include_caption else (region_y0 + b_start - pad))
            y1 = min(h, region_y0 + b_end + pad)
        else:
            y0 = max(0, (cap_y0 - pad) if include_caption else cap_y1)
            y1 = min(h, region_y1)

    x0, x1 = _tight_horizontal_bounds(gray, y0, y1, margin=pad)
    if include_caption:
        x0 = min(x0, max(0, cap_x0 - pad))
        x1 = max(x1, min(w, cap_x1 + pad))
    if x1 <= x0 or y1 <= y0:
        return [max(0, cap_x0 - pad), max(0, cap_y0 - pad), min(w, cap_x1 + pad), min(h, cap_y1 + pad)]
    return [x0, y0, x1, y1]


def locate_figure(args):
    """Locate figure caption coordinates and estimate a candidate crop box for visual review."""
    out_base = Path(args.out)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    if args.preview:
        preview_path = Path(args.preview)
        meta = read_json(preview_path.with_suffix(".json"))
        if digest(preview_path) != meta["preview_sha256"]:
            raise ValueError("预览已更改，请重新 render 后再 locate")
        pdf_path = Path(args.pdf) if args.pdf else None
        page_num = meta["pdf_page"]
        dpi = meta["dpi"]
    else:
        if not args.pdf or not args.page:
            raise ValueError("请提供 pdf 与 --page，或提供已有 --preview 路径")
        pdf_path = Path(args.pdf)
        page_num = args.page
        dpi = args.dpi
        preview_path = out_base.with_name(f"page-{page_num:04}.png")
        meta = render(pdf_path, page_num, preview_path, dpi)

    image = Image.open(preview_path).convert("RGB")
    w, h = image.size
    lines = []
    method = "ink_fallback"
    if pdf_path and pdf_path.is_file():
        lines = extract_native_line_boxes(pdf_path, page_num, dpi, w, h)
        if lines:
            method = "native_text+ink"
    if not lines and args.ocr != "off":
        try:
            lines = ocr_line_boxes(preview_path, args.ocr_lang, scale=1.0)
            if lines:
                method = "ocr_tsv+ink"
        except (ValueError, subprocess.TimeoutExpired):
            pass

    pattern = figure_pattern(args.label)
    caption_candidates = []
    for ln in lines:
        norm = unicodedata.normalize("NFKC", ln["text"])
        m = pattern.search(norm)
        if not m:
            continue
        is_start = not norm[:m.start()].strip()
        caption_candidates.append({**ln, "is_line_start": is_start, "match": m.group(0)})

    # Prefer line-start caption hits over in-sentence mentions
    caption_candidates.sort(key=lambda item: (not item["is_line_start"], item["bbox"][1]))
    chosen_caption = caption_candidates[0] if caption_candidates else None
    candidate_bbox = None
    fallback_regions = []

    if chosen_caption:
        candidate_bbox = estimate_candidate_bbox(
            image, lines, chosen_caption, include_caption=args.include_caption
        )
    else:
        # Pure visual ink-band fallback for scanned pages without OCR
        gray = image.convert("L")
        counts = _ink_row_profile(gray)
        bands = _find_ink_bands(counts, min_ink_px=max(4, w // 300), max_gap_px=max(20, h // 80))
        pad = max(12, int(round(w * 0.008)))
        for b0, b1 in bands:
            if (b1 - b0) < h * 0.06:
                continue
            bx0, bx1 = _tight_horizontal_bounds(gray, b0, b1, margin=pad)
            fallback_regions.append([bx0, max(0, b0 - pad), bx1, min(h, b1 + pad)])
        fallback_regions.sort(key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)
        if fallback_regions:
            candidate_bbox = fallback_regions[0]

    overlay = image.copy()
    draw = ImageDraw.Draw(overlay)
    lw = max(3, w // 350)
    if chosen_caption:
        draw.rectangle(chosen_caption["bbox"], outline=(0, 102, 255), width=lw)
    if candidate_bbox:
        draw.rectangle(candidate_bbox, outline=(0, 170, 60), width=lw + 1)
    for region in fallback_regions[1:4]:
        draw.rectangle(region, outline=(255, 140, 0), width=max(2, lw - 1))

    cand_png = out_base.with_suffix(".candidate.png")
    overlay.save(cand_png)
    suggested_cmd = None
    if candidate_bbox:
        bx0, by0, bx1, by1 = candidate_bbox
        suggested_cmd = (
            f'python scripts/pdf_tools.py crop "{preview_path}" '
            f'--bbox {bx0} {by0} {bx1} {by1} --label "{args.label}" --out "notes/assets/fig.png"'
        )
    report = {
        "schema_version": 1,
        "label": args.label,
        "pdf_page": page_num,
        "dpi": dpi,
        "pixel_size": [w, h],
        "preview": str(preview_path),
        "candidate_overlay": str(cand_png),
        "method": method,
        "caption_found": chosen_caption is not None,
        "caption_text": chosen_caption["text"] if chosen_caption else None,
        "caption_bbox": chosen_caption["bbox"] if chosen_caption else None,
        "candidate_bbox": candidate_bbox,
        "fallback_regions": fallback_regions[:4],
        "suggested_crop_command": suggested_cmd,
        "note": "候选框（绿框）与图题框（蓝框）仅用于辅助定位；请先视觉核对 candidate.png，必要时微调 bbox 后再运行 crop 与 review。",
    }
    write_json(out_base.with_suffix(".candidate.json"), report)
    return report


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
    ImageDraw.Draw(overlay).rectangle(bbox, outline="red", width=max(2, width // 400))
    overlay_path = output.with_name(output.stem + ".overlay.png")
    overlay.save(overlay_path)
    record = {
        **meta,
        "figure_label": args.label,
        "printed_page": args.printed_page,
        "bbox_pixels": bbox,
        "crop_sha256": digest(output),
        "review_status": "pending",
        "review_note": "",
        "verified_crop_sha256": None,
        "verified_record_sha256": None,
    }
    write_json(output.with_suffix(".json"), record)
    return {"image": str(output), "overlay": str(overlay_path), "review_status": "pending"}


def review_figure(args):
    path = Path(args.image)
    record = read_json(path.with_suffix(".json"))
    if digest(path) != record["crop_sha256"]:
        raise ValueError("裁切图片已修改，应重新裁切并复核")
    if not args.note.strip():
        raise ValueError("请记录可观察的复核结果，如子图、图题、图内文字和边缘完整性")
    record.update(
        review_status="verified",
        review_note=args.note,
        verified_crop_sha256=digest(path),
        verified_record_sha256=review_record_fingerprint(record),
    )
    write_json(path.with_suffix(".json"), record)
    return {
        "review_status": "verified",
        "image": str(path),
        "verified_record_sha256": record["verified_record_sha256"],
        "note": "复核声明已同时绑定图片指纹与全部来源/图号/页码/坐标元数据；任何字段修改都将失效。脚本不能代替查看图片。",
    }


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
    p = sub.add_parser("locate")
    p.add_argument("pdf", nargs="?")
    p.add_argument("--page", type=int)
    p.add_argument("--preview", help="复用已有 render 生成的 PNG 预览图")
    p.add_argument("--label", required=True)
    p.add_argument("--dpi", type=int, default=200)
    p.add_argument("--ocr", choices=["off", "auto"], default="auto")
    p.add_argument("--ocr-lang", default="chi_sim+eng")
    p.add_argument("--include-caption", action="store_true")
    p.add_argument("--out", required=True, help="输出前缀（生成 .candidate.png 与 .candidate.json）")
    p.set_defaults(func=locate_figure)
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
