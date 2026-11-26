# Word 笔记 JSON

`build_docx.py` 消费结构化内容，不负责替 AI 阅读教材或写知识点。JSON 使用 UTF-8。图片路径相对于 JSON 所在文件夹，图片及同名来源 `.json` 应位于该目录或其子目录内。来源 PDF 可用相对或绝对路径，但公开仓库示例不写个人路径。

## 最小示例

以下是结构示例，内容和页码需由真实资料确定。`assets/fig-3-1.png` 及同名 `.json` 须由裁切工具产生并完成复核。

```json
{
  "title": "第三章 电路基础学习笔记",
  "subtitle": "概念解释 例题与练习",
  "scope": "学习目标：理解电阻、电压和电流的关系，并能进行基本计算。",
  "sources": [
    {"id": "book", "title": "电路基础教材", "file": "../教材.pdf"}
  ],
  "chapters": [
    {
      "title": "第三章 电阻与欧姆定律",
      "blocks": [
        {"type": "heading", "level": 2, "text": "电阻的含义"},
        {
          "type": "paragraph",
          "text": "电阻描述导体对电流的阻碍作用，单位为欧姆。",
          "source": {"id": "book", "pdf_pages": [42]}
        },
        {
          "type": "paragraph", "origin": "explanation",
          "text": "可以先把电压理解为推动电流的条件，再比较同一电压下不同电阻的电流。这个直观解释不能代替完整的电路模型。",
          "source": {"id": "book", "pdf_pages": [42]}
        },
        {"type": "figure", "path": "assets/fig-3-1.png", "caption": "电压 电流与电阻的关系", "width_cm": 14},
        {
          "type": "paragraph", "text": "观察图中的连接关系，先确定电阻两端电压，再确定流过该电阻的电流方向。",
          "source": {"id": "book", "pdf_pages": [42]}
        },
        {"type": "heading", "level": 2, "text": "自测练习"},
        {"type": "paragraph", "origin": "exercise", "text": "1. 在线性电阻模型下，电压为 6 V，电阻为 3 Ω，求电流。"},
        {"type": "heading", "level": 2, "text": "答案与解析"},
        {"type": "paragraph", "origin": "exercise", "text": "1. 电流为 2 A。由 I = U/R，代入 6/3 = 2，并核对单位 A。"}
      ]
    }
  ]
}
```

## 内容块

| type | 内容字段 | 说明 |
| --- | --- | --- |
| heading | text, level | 小节层级 2–4，章标题自动用 Heading 1 |
| paragraph | text | 普通解释段落；简单行内符号可用 Unicode |
| bullets | items | 字符串列表，不用于长篇解释 |
| table | headers, rows | 一维列名与二维行数据，列数一致 |
| equation | omml | XML 字符串，根元素为 m:oMath |
| figure | path, caption, width_cm 可选 | 来自原 PDF 的裁图，同名来源 JSON 必需 |

除 heading、figure 外，教材内容默认 `origin: source` 并须带 `source: {id, pdf_pages}`。补充解释用 `origin: explanation`；原创题目、答案和解析用 `origin: exercise`。补充块可附实际参考页。figure 的出处从裁切记录自动读取，不接受凭空写入的页码。

图号从裁切记录自动写入题注，`caption` 只写说明，避免重复图号。图片会嵌入 DOCX，移动 Word 文件不依赖外部图片链接。图题应保留教材中关键条件；与图配套的读图解释另写 paragraph。

## 原生公式示例

```json
{
  "type": "equation",
  "omml": "<m:oMath xmlns:m=\"http://schemas.openxmlformats.org/officeDocument/2006/math\"><m:r><m:t>I = </m:t></m:r><m:f><m:num><m:r><m:t>U</m:t></m:r></m:num><m:den><m:r><m:t>R</m:t></m:r></m:den></m:f></m:oMath>",
  "source": {"id": "book", "pdf_pages": [42]}
}
```

复杂 OMML 必须渲染核对上下标、分式和根号。脚本仅校验根元素，不证明公式语义、完整 OMML 模式或版式正确。

## 构建与审计

```bash
python scripts/build_docx.py notes/notes.json --out output/学习笔记.docx
python scripts/render_docx.py render output/学习笔记.docx --out work/rendered
```

看完每页后：

```bash
python scripts/render_docx.py review output/学习笔记.docx --render-dir work/rendered --pages 1-8 --note "已逐页检查，中文字形、公式、全部图片、题注与分页清晰完整"
```

`1-8` 必须改成实际页数。输出 `.audit.json` 记录来源指纹、图片指纹、图片复核和版式状态。只生成 Word 时，`layout_review` 是 `not_performed`；渲染完成后是 `pending`，实际查看并记录才为 `visually_verified`。任何重建 Word 都须重新渲染。

使用其他平台渲染器时，在独立复核记录中记录最终 Word SHA256、页数、所用渲染器和检查结果，并向用户说明；不要仅凭结构检查修改状态。
