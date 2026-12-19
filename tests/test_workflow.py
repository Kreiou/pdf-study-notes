"""Observable workflow checks using original synthetic PDFs, never user textbooks."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zipfile import ZipFile

import pypdfium2 as pdfium
from PIL import Image
from docx import Document
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "pdf-study-notes" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import pdf_tools  # noqa: E402


def make_pdf(folder):
    original = folder / "original.pdf"
    c = canvas.Canvas(str(original), pagesize=(420, 300))
    c.drawString(24, 280, "Chapter 3 Linear resistors")
    c.drawString(24, 260, "See Fig. 3.1 in the explanation. Do not use Fig. 3.10.")
    c.setFillColorRGB(0.9, 0.1, 0.1)
    c.rect(40, 100, 140, 120, fill=1)
    c.setFillColorRGB(0.1, 0.2, 0.9)
    c.rect(220, 100, 140, 120, fill=1)
    c.setFillColorRGB(0, 0, 0)
    c.drawString(70, 80, "(a) Voltage")
    c.drawString(250, 80, "(b) Current")
    c.drawString(70, 55, "Fig. 3.1 Two complete panels")
    c.drawString(24, 25, "Fig. 3.10 A different figure number")
    c.showPage()
    # True image-only page, so native extraction cannot silently pass.
    image = Image.new("RGB", (800, 500), "white")
    from PIL import ImageDraw
    ImageDraw.Draw(image).text((40, 40), "Figure 4.2 Scanned page", fill="black")
    c.drawImage(ImageReader(image), 20, 20, width=380, height=250)
    c.showPage()
    c.setFillColorRGB(0.2, 0.8, 0.2)
    c.rect(40, 60, 150, 120, fill=1)
    c.setFillColorRGB(0, 0, 0)
    c.drawString(40, 40, "Figure 5.1 Rotated page")
    c.showPage()
    c.setFillColorRGB(0.8, 0.5, 0.1)
    c.rect(70, 60, 160, 130, fill=1)
    c.drawString(70, 40, "Figure 6.1 Offset CropBox")
    c.save()
    final = folder / "source.pdf"
    with pdfium.PdfDocument(str(original)) as doc:
        page = doc[2]
        page.set_rotation(90)
        page.close()
        page = doc[3]
        page.set_cropbox(40, 30, 380, 270)
        page.close()
        doc.save(str(final))
    return final


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".test-", dir=ROOT)
        self.folder = Path(self.temp.name)
        self.pdf = make_pdf(self.folder)

    def tearDown(self):
        self.temp.cleanup()

    def call(self, script, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                                capture_output=True, encoding="utf-8", errors="replace")
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def create_crop(self, number=1):
        preview = self.folder / f"page-{number}.png"
        self.call("pdf_tools.py", "render", self.pdf, "--page", number,
                  "--dpi", 144, "--out", preview)
        with Image.open(preview) as image:
            w, h = image.size
        bbox = [60, 50, w - 60, h - 50]
        crop = self.folder / "assets" / f"fig-{number}.png"
        self.call("pdf_tools.py", "crop", preview, "--bbox", *bbox,
                  "--label", f"Fig. {number}.1", "--out", crop)
        return preview, crop, bbox

    def test_search_exact_number_and_caption_candidates(self):
        output = self.folder / "index"
        self.call("pdf_tools.py", "index", self.pdf, "--out", output, "--ocr", "off")
        found = self.call("pdf_tools.py", "find", output / "index.json", "--label", "图 3．1")
        self.assertEqual(len(found["hits"]), 2)
        self.assertEqual({hit["kind"] for hit in found["hits"]}, {"mention", "caption_candidate"})
        self.assertTrue(all(hit["pdf_page"] == 1 for hit in found["hits"]))
        self.assertIn(2, found["unresolved_pages"])

    def test_scan_missing_ocr_is_explicit(self):
        args = argparse.Namespace(pdf=str(self.pdf), out=str(self.folder / "ocr"), pages="2",
                                  ocr="auto", ocr_lang="chi_sim+eng")
        with mock.patch.object(pdf_tools, "ocr_page", side_effect=ValueError("Tesseract not installed")):
            report = pdf_tools.index_pdf(args)
        self.assertEqual(report["attention_pages"], [2])
        index = pdf_tools.read_json(self.folder / "ocr" / "index.json")
        self.assertEqual(index["pages"][0]["status"], "needs_ocr")

    def test_rotation_cropbox_and_pixel_preservation(self):
        for number in (1, 3, 4):
            with self.subTest(page=number):
                preview, crop, bbox = self.create_crop(number)
                with Image.open(preview) as original, Image.open(crop) as cut:
                    self.assertEqual(cut.size, (bbox[2]-bbox[0], bbox[3]-bbox[1]))
                    self.assertEqual(cut.tobytes(), original.crop(bbox).tobytes())
                    # The source has colored vector panels: they must survive render/crop.
                    pixels = cut.get_flattened_data() if hasattr(cut, "get_flattened_data") else cut.getdata()
                    colored = sum(max(p)-min(p) > 80 for p in pixels)
                    self.assertGreater(colored, 1000)
                meta = pdf_tools.read_json(preview.with_suffix(".json"))
                if number == 3:
                    self.assertEqual(meta["rotation"], 90)
                    self.assertEqual(meta["pixel_size"], [600, 840])
                if number == 4:
                    self.assertEqual(meta["pixel_size"], [680, 480])

    def test_invalid_pages_and_bbox_are_rejected(self):
        preview, _, _ = self.create_crop()
        self.call("pdf_tools.py", "render", self.pdf, "--page", 0,
                  "--out", self.folder / "bad.png", ok=False)
        self.call("pdf_tools.py", "crop", preview, "--bbox", -1, 0, 100, 100,
                  "--label", "图3.1", "--out", self.folder / "bad.png", ok=False)
        self.call("pdf_tools.py", "crop", preview, "--bbox", 1, 1, "nan", 100,
                  "--label", "图3.1", "--out", self.folder / "bad.png", ok=False)

    def test_changed_preview_is_rejected(self):
        preview, _, _ = self.create_crop()
        with Image.open(preview) as image:
            image.resize((100, 100)).save(preview)
        self.call("pdf_tools.py", "crop", preview, "--bbox", 1, 1, 80, 80,
                  "--label", "图3.1", "--out", self.folder / "bad.png", ok=False)

    def test_word_review_gate_embedded_image_and_provenance(self):
        _, crop, _ = self.create_crop()
        plan = {"title": "第三章 初学者笔记", "sources": [
            {"id": "book", "title": "原创测试教材", "file": "source.pdf"}],
            "chapters": [{"title": "电阻基础", "blocks": [
                {"type": "paragraph", "text": "学习电压、电流与电阻。", "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "figure", "path": crop.relative_to(self.folder).as_posix(), "caption": "双子图"},
                {"type": "equation", "omml": '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>I=U/R</m:t></m:r></m:oMath>', "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "paragraph", "origin": "exercise", "text": "1. 6 V 除以 3 Ω 等于 2 A。"}]}]}
        path = self.folder / "notes.json"
        pdf_tools.write_json(path, plan)
        out = self.folder / "notes.docx"
        self.assertIn("尚未复核", self.call("build_docx.py", path, "--out", out, ok=False))
        self.call("pdf_tools.py", "review", crop, "--note", "Workflow test receipt, not a visual-quality claim")
        report = self.call("build_docx.py", path, "--out", out)
        self.assertEqual(report["layout_review"], "not_performed")
        self.assertTrue(report["embedded_figures"][0]["verified"])
        document = Document(out)
        self.assertEqual(len(document.inline_shapes), 1)
        self.assertIn("PDF 第 1 页", "\n".join(p.text for p in document.paragraphs))
        with ZipFile(out) as archive:
            media = [name for name in archive.namelist() if name.startswith("word/media/")]
            self.assertEqual(hashlib.sha256(archive.read(media[0])).hexdigest(), pdf_tools.digest(crop))
            self.assertIn(b"m:oMath", archive.read("word/document.xml"))
        with Image.open(crop) as image:
            image.resize((80, 80)).save(crop)
        self.assertIn("指纹不一致", self.call("build_docx.py", path, "--out", out, ok=False))

    def test_label_number_boundaries(self):
        pattern = pdf_tools.figure_pattern("图3.1")
        for ok_text in [
            "Fig. 3.1 is a circuit",
            "图 3 - 1 电路",
            "图3.1 电路结构",
            "图3.1MOS管结构",
            "图3—1 电路结构",
            "圖3.1 電路結構",
        ]:
            self.assertTrue(pattern.search(ok_text), ok_text)
        for bad_text in ["图3.10", "Fig. 3.11", "图13.1", "图3.1.2", "图 3 . 1 0 电路结构"]:
            self.assertFalse(pattern.search(bad_text), bad_text)

    def test_ocr_preserves_native_text_layer(self):
        args = argparse.Namespace(pdf=str(self.pdf), out=str(self.folder / "ocr_dual"), pages="1",
                                  ocr="always", ocr_lang="chi_sim+eng")
        # Simulate buggy OCR that mangles Fig. 3.1 into gibberish
        with mock.patch.object(pdf_tools, "ocr_page", return_value="Garbled OCR text without caption"):
            pdf_tools.index_pdf(args)
        found = self.call("pdf_tools.py", "find", self.folder / "ocr_dual" / "index.json", "--label", "图3.1")
        self.assertGreaterEqual(len(found["hits"]), 2)
        self.assertTrue(any(h["text_layer"] == "native" for h in found["hits"]))

    def test_locate_candidate_bbox_and_rotated_cropbox(self):
        for page_num, label in [(1, "Fig. 3.1"), (3, "Figure 5.1"), (4, "Figure 6.1")]:
            with self.subTest(page=page_num):
                out_prefix = self.folder / f"loc-{page_num}"
                res = self.call(
                    "pdf_tools.py", "locate", self.pdf,
                    "--page", page_num, "--dpi", 144, "--label", label,
                    "--ocr", "off", "--out", out_prefix,
                )
                self.assertTrue(res["caption_found"], res)
                self.assertIsNotNone(res["candidate_bbox"])
                self.assertTrue(Path(res["candidate_overlay"]).is_file())
                x0, y0, x1, y1 = res["candidate_bbox"]
                w, h = res["pixel_size"]
                self.assertTrue(0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h)
                # Candidate box should capture the colored vector graphic above the caption
                with Image.open(res["preview"]) as im:
                    sub = im.crop((x0, y0, x1, y1))
                    pixels = sub.get_flattened_data() if hasattr(sub, "get_flattened_data") else sub.getdata()
                    colored = sum(max(p) - min(p) > 80 for p in pixels)
                    self.assertGreater(colored, 500)

    def test_strict_math_validation_and_escape_corruption(self):
        import math_omml  # noqa: E402

        for broken in [r"\frac{U}", r"\frac{U}{}", r"\sqrt", r"\sqrt{}", r"x^", r"V_", r"V_{}"]:
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    math_omml.latex_to_omml(broken)
        # Simulated JSON single-backslash escape corruption (\frac -> \x0crac, \theta -> \theta)
        with self.assertRaises(ValueError):
            math_omml.latex_to_omml("\x0crac{U}{R}")
        with self.assertRaises(ValueError):
            math_omml.latex_to_omml("\theta + 1")
        # Plain prose pseudo-math catches x^2 and V_{GS}
        issues = math_omml.find_unformatted_math("当 x^2 增大且 V_{GS} 超过阈值时，M_1 饱和")
        self.assertIn("x^2", issues)
        self.assertIn("V_{GS}", issues)
        self.assertIn("M_1", issues)

    def test_review_metadata_tampering_is_blocked(self):
        _, crop, _ = self.create_crop(1)
        self.call("pdf_tools.py", "review", crop, "--note", "Verified Fig. 3.1 on page 1")
        # Tamper with figure_label and pdf_page while keeping image bytes untouched
        meta_path = crop.with_suffix(".json")
        meta = pdf_tools.read_json(meta_path)
        meta["figure_label"] = "Fig. 3.10"
        meta["pdf_page"] = 2
        pdf_tools.write_json(meta_path, meta)

        plan = {
            "title": "元数据篡改测试",
            "sources": [{"id": "book", "title": "测试教材", "file": "source.pdf"}],
            "chapters": [{"title": "第一章", "blocks": [
                {"type": "figure", "path": crop.relative_to(self.folder).as_posix(), "caption": "被篡改图号"},
            ]}],
        }
        p = self.folder / "tamper.json"
        pdf_tools.write_json(p, plan)
        err = self.call("build_docx.py", p, "--out", self.folder / "tamper.docx", ok=False)
        self.assertIn("元数据指纹", err)

    def test_multisource_auto_aggregation_fake_page_ref_and_completeness(self):
        # Create second independent PDF
        pdf2 = self.folder / "source2.pdf"
        c = canvas.Canvas(str(pdf2), pagesize=(420, 300))
        c.setFillColorRGB(0.1, 0.7, 0.4)
        c.rect(50, 80, 150, 110, fill=1)
        c.setFillColorRGB(0, 0, 0)
        c.drawString(60, 50, "Fig. 3.1 Second book figure")
        c.save()

        _, crop1, _ = self.create_crop(1)
        self.call("pdf_tools.py", "review", crop1, "--note", "Verified book A Fig 3.1")
        preview2 = self.folder / "b2-p1.png"
        self.call("pdf_tools.py", "render", pdf2, "--page", 1, "--dpi", 144, "--out", preview2)
        crop2 = self.folder / "assets" / "fig-b2-1.png"
        self.call("pdf_tools.py", "crop", preview2, "--bbox", 40, 40, 460, 480,
                  "--label", "Fig. 3.1", "--out", crop2)
        self.call("pdf_tools.py", "review", crop2, "--note", "Verified book B Fig 3.1")

        # Fake page_ref like "P999" must be rejected
        bad_ref_plan = {
            "title": "伪页码拦截",
            "layout": "compact",
            "sources": [{"id": "a", "title": "教材甲", "file": "source.pdf"}],
            "chapters": [{"title": "第一章", "blocks": [
                {"type": "heading", "level": 2, "text": "小节", "page_ref": "P999"},
            ]}],
        }
        bad_ref_path = self.folder / "bad_ref.json"
        pdf_tools.write_json(bad_ref_path, bad_ref_plan)
        err = self.call("build_docx.py", bad_ref_path, "--out", self.folder / "bad_ref.docx", ok=False)
        self.assertIn("未校验页码", err)

        # Multi-source compact + learning_level + auto aggregation (headings omit source!)
        plan = {
            "title": "多教材紧凑笔记",
            "layout": "print",
            "learning_level": "beginner",
            "omitted_figures": [{"label": "Fig. 3.10", "reason": "非本节重点"}],
            "sources": [
                {"id": "a", "title": "教材甲", "file": "source.pdf"},
                {"id": "b", "title": "教材乙", "file": "source2.pdf"},
            ],
            "chapters": [{
                "title": "第 3 章 双源综合",
                "blocks": [
                    {"type": "heading", "level": 2, "text": "核心对比"},
                    {"type": "paragraph", "text": "来自教材甲的核心定义 $U = I R$。",
                     "source": {"id": "a", "pdf_pages": [1]}},
                    {"type": "paragraph", "origin": "explanation", "text": "这是补充直觉说明。",
                     "source": {"id": "b", "pdf_pages": [1]}},
                    {"type": "figure_row", "items": [
                        {"path": crop1.relative_to(self.folder).as_posix(), "caption": "教材甲原图"},
                        {"path": crop2.relative_to(self.folder).as_posix(), "caption": "教材乙原图"},
                    ]},
                    {"type": "heading", "level": 2, "text": "自测练习", "page_ref": "原创练习"},
                    {"type": "paragraph", "origin": "exercise", "text": "1. 计算 $I = U/R$。"},
                    {"type": "paragraph", "origin": "exercise", "text": "2. 解释线性前提。"},
                    {"type": "heading", "level": 2, "text": "答案与解析"},
                    {"type": "paragraph", "origin": "exercise", "text": "1. 直接相除即可。"},
                ],
            }],
        }
        plan_path = self.folder / "multi.json"
        out_path = self.folder / "multi.docx"
        pdf_tools.write_json(plan_path, plan)
        report = self.call("build_docx.py", plan_path, "--out", out_path)
        self.assertEqual(report["layout"], "print")
        self.assertEqual(report["learning_level"], "beginner")
        doc = Document(out_path)
        all_text = "\n".join(p.text for p in doc.paragraphs)
        # Auto-aggregated multi-source badges appear on heading even though heading had no source field
        self.assertIn("[A·P1; B·P1]", all_text)
        self.assertIn("【补充】", all_text)
        with ZipFile(out_path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
            self.assertIn("[A·P1]", xml)
            self.assertIn("[B·P1]", xml)

        # Completeness audit catches missing answer #2!
        self.call("pdf_tools.py", "index", self.pdf, "--out", self.folder / "idx_chk", "--ocr", "off")
        chk = self.call(
            "check_completeness.py", plan_path,
            "--index", self.folder / "idx_chk" / "index.json",
        )
        self.assertFalse(chk["passed"])
        self.assertEqual(chk["missing_answers"], [2])
        self.assertEqual(chk["summary"]["omitted_figures"], 1)
        self.assertEqual(chk["summary"]["unverified_figures"], 0)
        # Fix missing answer #2 and verify strict completeness check passes
        plan["chapters"][0]["blocks"].append(
            {"type": "paragraph", "origin": "exercise", "text": "2. 电阻在讨论区间保持常数。"}
        )
        pdf_tools.write_json(plan_path, plan)
        chk_ok = self.call(
            "check_completeness.py", plan_path,
            "--index", self.folder / "idx_chk" / "index.json",
            "--strict",
        )
        self.assertTrue(chk_ok["passed"])
        self.assertEqual(chk_ok["missing_answers"], [])

    def test_inline_and_display_latex_omml_bold_and_lint(self):
        import math_omml  # noqa: E402

        # Complex LaTeX converts cleanly to valid OMML XML
        omml = math_omml.latex_to_omml(
            r"\Delta V_{\mathrm{in}1} = \sqrt{\frac{2 I_{\mathrm{SS}}}{\mu_{\mathrm{n}} C_{\mathrm{ox}} (W/L)}} "
            r"= \sqrt{2}\left(V_{\mathrm{GS}} - V_{\mathrm{TH}}\right)_{1,2}"
        )
        self.assertIn("<m:rad>", omml)
        self.assertIn("<m:f>", omml)
        self.assertIn("<m:sSub>", omml)
        self.assertIn("<m:d>", omml)

        # Plain-text pseudo-math detector catches V_in1/I_SS/M_1 but exempts filenames & backticks
        self.assertEqual(
            math_omml.find_unformatted_math("在 M_1 管中，V_in1 升高使 I_SS 分配改变"),
            ["M_1", "V_in1", "I_SS"],
        )
        self.assertEqual(
            math_omml.find_unformatted_math("运行 `build_docx.py` 处理 $V_{\\mathrm{in}1}$ 与 $\\mathrm{M}_1$，花费 \\$5。"),
            [],
        )

        _, crop, _ = self.create_crop()
        self.call("pdf_tools.py", "review", crop, "--note", "Reviewed for math workflow test")

        # Unformatted plain math must be rejected by default
        bad_plan = {
            "title": "伪公式拦截测试",
            "sources": [{"id": "book", "title": "测试教材", "file": "source.pdf"}],
            "chapters": [{"title": "测试", "blocks": [
                {"type": "paragraph", "text": "当 V_in1 增大时，M_1 电流增加。",
                 "source": {"id": "book", "pdf_pages": [1]}},
            ]}],
        }
        bad_path = self.folder / "bad_notes.json"
        pdf_tools.write_json(bad_path, bad_plan)
        err = self.call("build_docx.py", bad_path, "--out", self.folder / "bad.docx", ok=False)
        self.assertIn("伪公式", err)

        # Proper inline $...$, **bold**, table math, caption math, and display latex + label build cleanly
        good_plan = {
            "title": "原生公式测试",
            "sources": [{"id": "book", "title": "测试教材", "file": "source.pdf"}],
            "chapters": [{"title": "差动对 $I_{\\mathrm{SS}}$ 分析", "blocks": [
                {"type": "paragraph",
                 "text": "**极负差动输入**（$V_{\\mathrm{in}1} \\ll V_{\\mathrm{in}2}$）：$\\mathrm{M}_1$ 截止，$V_{\\mathrm{out}2} = V_{\\mathrm{DD}} - R_{\\mathrm{D}} I_{\\mathrm{SS}}$，价格 \\$10。",
                 "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "bullets",
                 "items": ["**平衡态**：$I_{\\mathrm{D}1} = I_{\\mathrm{D}2} = I_{\\mathrm{SS}}/2$。"],
                 "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "table",
                 "headers": ["参数", "表达式"],
                 "rows": [["增益", "$\\left|A_v\\right| = g_{\\mathrm{m}} R_{\\mathrm{D}}$"]],
                 "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "equation",
                 "latex": "I_{\\mathrm{D}1} - I_{\\mathrm{D}2} = \\frac{1}{2}\\mu_{\\mathrm{n}} C_{\\mathrm{ox}} \\frac{W}{L} \\Delta V_{\\mathrm{in}}",
                 "label": "(4.9)",
                 "source": {"id": "book", "pdf_pages": [1]}},
                {"type": "figure",
                 "path": crop.relative_to(self.folder).as_posix(),
                 "caption": "$\\mathrm{M}_1$ 与 $\\mathrm{M}_2$ 特性示意"},
            ]}],
        }
        good_path = self.folder / "good_notes.json"
        pdf_tools.write_json(good_path, good_plan)
        good_out = self.folder / "good.docx"
        report = self.call("build_docx.py", good_path, "--out", good_out)
        self.assertGreaterEqual(report["math_stats"]["inline_math_count"], 7)
        self.assertEqual(report["math_stats"]["display_equation_count"], 1)
        with ZipFile(good_out) as archive:
            doc_xml = archive.read("word/document.xml").decode("utf-8")
            self.assertGreaterEqual(doc_xml.count("<m:oMath"), 8)
            self.assertIn("(4.9)", doc_xml)
            self.assertIn("$10", doc_xml)
            self.assertNotIn("V_in1", doc_xml)

    def test_compact_mode_callout_and_figure_row(self):
        _, crop1, _ = self.create_crop(1)
        _, crop3, _ = self.create_crop(3)
        # Only review crop1 first: figure_row must block when second image is unverified
        self.call("pdf_tools.py", "review", crop1, "--note", "Reviewed crop1 for figure_row gate")
        plan = {
            "title": "精简模式测试",
            "mode": "compact",
            "sources": [{"id": "book", "title": "测试教材", "file": "source.pdf"}],
            "chapters": [{
                "title": "第 4 章 精简测试",
                "source": {"id": "book", "pdf_pages": [1, 2, 3]},
                "blocks": [
                    {"type": "heading", "level": 2, "text": "核心小节",
                     "source": {"id": "book", "pdf_pages": [1, 3]}},
                    {"type": "paragraph", "text": "**核心结论**：$V_{\\mathrm{out}} = -g_{\\mathrm{m}} R_{\\mathrm{D}} V_{\\mathrm{in}}$。",
                     "source": {"id": "book", "pdf_pages": [1]}},
                    {"type": "callout", "title": "易错避坑", "tone": "warn", "origin": "explanation",
                     "text": "注意 $R_{\\mathrm{SS}}$ 与寄生电容 $C_1$ 的高频旁路。",
                     "source": {"id": "book", "pdf_pages": [1]}},
                    {"type": "figure_row", "items": [
                        {"path": crop1.relative_to(self.folder).as_posix(), "caption": "左图 $\\mathrm{M}_1$"},
                        {"path": crop3.relative_to(self.folder).as_posix(), "caption": "右图 $\\mathrm{M}_2$"},
                    ]},
                ],
            }],
        }
        plan_path = self.folder / "compact_notes.json"
        out_path = self.folder / "compact.docx"
        pdf_tools.write_json(plan_path, plan)

        # Unverified second figure in figure_row must be rejected
        err = self.call("build_docx.py", plan_path, "--out", out_path, ok=False)
        self.assertIn("尚未复核", err)

        # Verify second image and build compact mode
        self.call("pdf_tools.py", "review", crop3, "--note", "Reviewed crop3 for figure_row test")
        report = self.call("build_docx.py", plan_path, "--out", out_path)
        self.assertEqual(report["mode"], "compact")
        self.assertEqual(len(report["embedded_figures"]), 2)
        document = Document(out_path)
        self.assertEqual(len(document.inline_shapes), 2)
        all_p_text = "\n".join(p.text for p in document.paragraphs)
        # Compact mode puts page ranges on headings and omits per-block "来源：...，PDF 第 X 页" lines
        self.assertIn("资料来源：测试教材", all_p_text)
        self.assertIn("[PDF P1–3]", all_p_text)
        self.assertIn("[P1, 3]", all_p_text)
        self.assertNotIn("来源：测试教材，PDF 第", all_p_text)
        self.assertNotIn("补充解释", all_p_text)
        with ZipFile(out_path) as archive:
            doc_xml = archive.read("word/document.xml").decode("utf-8")
            self.assertIn("易错避坑", doc_xml)
            self.assertIn("[P1]", doc_xml)
            self.assertIn("[P3]", doc_xml)
            self.assertGreaterEqual(doc_xml.count("<m:oMath"), 5)


if __name__ == "__main__":
    unittest.main()
