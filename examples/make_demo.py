#!/usr/bin/env python3
"""Generate an original teaching PDF, pending crop, and Word content plan."""
import argparse
import json
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SCRIPTS = Path(__file__).resolve().parents[1] / "pdf-study-notes" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from pdf_tools import crop_figure, render, write_json, utf8_console


def make(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pdf = out / "demo-source.pdf"
    c = canvas.Canvas(str(pdf), pagesize=A4)
    c.setTitle("Original introduction to linear resistors")
    c.setFont("Helvetica-Bold", 19)
    c.drawString(42, 790, "Chapter 3 Linear resistors")
    c.setFont("Helvetica", 11)
    for y, text in [(755, "Voltage U is measured across a resistor; current I flows through it."),
                    (735, "Resistance R is measured in ohms. For a linear resistor, U = I R."),
                    (715, "This model assumes a constant R under the conditions considered."),
                    (695, "Fig. 3.1 illustrates the circuit and the current-voltage relation.")]:
        c.drawString(42, y, text)
    # Original vector figure with two panels, labels, arrows and graph axes.
    c.setLineWidth(1.5)
    c.line(70, 560, 125, 560)
    c.rect(125, 549, 75, 22)
    c.line(200, 560, 255, 560)
    c.line(70, 560, 70, 470)
    c.line(255, 560, 255, 470)
    c.line(70, 470, 150, 470)
    c.line(175, 470, 255, 470)
    c.line(150, 454, 150, 486)
    c.line(175, 460, 175, 480)
    c.drawString(157, 585, "R")
    c.drawString(160, 445, "U")
    c.drawString(95, 605, "I")
    c.line(75, 595, 120, 595)
    c.line(120, 595, 113, 599)
    c.line(120, 595, 113, 591)
    c.drawString(100, 425, "(a) Circuit")
    c.line(350, 465, 535, 465)
    c.line(350, 465, 350, 630)
    c.setStrokeColorRGB(0.1, 0.3, 0.7)
    c.line(350, 465, 510, 610)
    c.setStrokeColorRGB(0, 0, 0)
    c.drawString(335, 635, "I")
    c.drawString(540, 460, "U")
    c.drawString(335, 450, "0")
    c.drawString(395, 615, "slope = 1/R")
    c.drawString(360, 425, "(b) Linear relation")
    c.drawString(85, 400, "Fig. 3.1 Linear resistor circuit and current-voltage relation")
    c.drawString(42, 360, "Example: U = 6 V and R = 3 ohms gives I = U/R = 2 A.")
    c.drawString(42, 340, "At constant R, doubling U doubles I. The line passes through the origin.")
    c.drawString(42, 320, "Do not apply a constant-R model to arbitrary nonlinear components.")
    c.drawString(290, 35, "1")
    c.save()
    preview = out / "page-0001.png"
    render(pdf, 1, preview, 216)
    crop_figure(argparse.Namespace(preview=str(preview), out=str(out / "assets" / "fig-3-1.png"),
                                  bbox=[90, 540, 1700, 1350], label="Fig. 3.1", printed_page="1"))
    source = {"id": "demo", "pdf_pages": [1]}
    def paragraph(text, origin="source"):
        result = {"type": "paragraph", "text": text, "origin": origin}
        if origin != "exercise":
            result["source"] = source
        return result
    blocks = [
        {"type": "heading", "text": "学习目标与前置知识"},
        paragraph("本章学习电压、电流、电阻之间的关系。学完后，你应能辨认电路中的电阻，使用欧姆定律完成基本计算，并从伏安关系图判断电流随电压的变化。", "explanation"),
        paragraph("前置知识是除法、比例关系和坐标轴。若暂时不熟悉斜率，可以先把它理解为电压增加相同数值时，电流增加的快慢。", "explanation"),
        {"type": "heading", "text": "三个基本物理量"},
        {"type": "table", "headers": ["物理量", "符号", "单位", "理解要点"],
         "rows": [["电压", "U", "伏特 V", "与电阻两端对应"], ["电流", "I", "安培 A", "与流过电阻的电流对应"],
                  ["电阻", "R", "欧姆 Ω", "本章采用保持不变的线性电阻模型"]], "source": source},
        paragraph("电压说的是元件两端的电压，电流说的是流过元件的电流。做题时应先确认这些物理量属于同一个电阻，再把它们代入关系式。", "explanation"),
        {"type": "heading", "text": "欧姆定律与适用条件"},
        paragraph("对本章采用的线性电阻，在所讨论条件下把 R 视为常数，电压、电流满足 U = IR。将它变形，可以求电流。"),
        {"type": "equation", "source": source,
         "omml": '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>I = </m:t></m:r><m:f><m:num><m:r><m:t>U</m:t></m:r></m:num><m:den><m:r><m:t>R</m:t></m:r></m:den></m:f></m:oMath>'},
        paragraph("其中 I 的单位是 A，U 的单位是 V，R 的单位是 Ω。这个模型的前提是电阻保持不变，不能把它直接推广到任意非线性元件。"),
        {"type": "heading", "text": "结合原图理解"},
        {"type": "figure", "path": "assets/fig-3-1.png", "caption": "线性电阻电路与电流电压关系", "width_cm": 15.5},
        paragraph("先看子图 a：R 标在电阻上，I 箭头表示电流方向，U 表示图中的电压。再看子图 b：横轴是 U，纵轴是 I，直线经过原点，表示 R 不变时 I 与 U 成正比。"),
        paragraph("本图纵轴为 I、横轴为 U，因此直线斜率是 1/R。若坐标轴交换，斜率的含义也会改变。读图时先看坐标轴，不能只记住直线的外形。", "explanation"),
        {"type": "heading", "text": "例题与易错点"},
        paragraph("例题：电阻两端电压为 6 V，电阻为 3 Ω，求电流。已知 U 和 R，因此使用 I = U/R，得到 I = 6/3 = 2 A。"),
        paragraph("常见错误是把电阻和电流的单位写反，或在电阻发生变化时仍按正比例计算。先写出关系式和条件，再代入数值，最后检查单位。", "explanation"),
        {"type": "heading", "text": "自测练习"},
        paragraph("1. 在线性电阻且 R 不变的条件下，电压增大为原来的 2 倍，电流如何变化？", "exercise"),
        paragraph("2. 电阻为 4 Ω，两端电压为 12 V，求流过电阻的电流。", "exercise"),
        paragraph("3. 以 U 为横轴、I 为纵轴的两条直线中，甲的斜率更大。甲乙谁的电阻更小？说明理由。", "exercise"),
        {"type": "heading", "text": "答案与解析"},
        paragraph("1. 电流变为原来的 2 倍。因为 I = U/R，R 不变时电流与电压成正比。", "exercise"),
        paragraph("2. I = U/R = 12/4 = 3 A。电压用 V、电阻用 Ω 时，计算所得电流单位为 A。", "exercise"),
        paragraph("3. 甲的电阻更小。斜率为 1/R，所以在 R 为正且模型适用的条件下，斜率越大，电阻越小。", "exercise"),
    ]
    plan = {"title": "电阻与欧姆定律学习笔记", "subtitle": "第三章 初学者示例",
            "scope": "通过概念解释、原图解读和三道练习，学习线性电阻的基本关系。",
            "sources": [{"id": "demo", "title": "原创线性电阻入门资料", "file": "demo-source.pdf"}],
            "chapters": [{"title": "第三章 线性电阻", "blocks": blocks}]}
    write_json(out / "notes.json", plan)
    return {"folder": str(out.resolve()), "status": "pending_visual_review",
            "next": "查看 page-0001.png、assets/fig-3-1.png 及红框图，实际核对后使用 pdf_tools.py review，再 build_docx.py。"}


if __name__ == "__main__":
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    print(json.dumps(make(parser.parse_args().out), ensure_ascii=False, indent=2))
