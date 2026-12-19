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

## 内容深度与排版布局（`learning_level` 与 `layout`）

JSON 顶层支持将内容深度与排版布局独立配置（同时 100% 向后兼容旧版 `"mode": "compact" | "detailed"`）：

- **`layout`**（或 CLI `--layout`）：
  - `"compact"`（推荐）：紧凑页边距与行距；自动汇总每章、每小节内所有正文块与插图的已校验 `source` 生成标题右侧轻量角标（单教材 `[P17–19]`，多教材自动分配 `[A]`、`[B]` 并在角标与图题显示 `[A·P125–128]`、`[B·P38]`）；数据层强制校验所有 `source`，并严禁通过 `page_ref` 手填未校验伪页码；补充说明与原创练习在段首自动补充轻标签以与抬头说明一致。
  - `"comfortable"`（未指定时的默认兼容值）：宽松阅读版式，保留逐块完整 `来源：…` 行与独立 `Origin` 标签行。
  - `"print"`：黑白打印友好紧凑版式（纯黑/深灰标题与中性灰底提示框，节省彩色耗墨）。
- **`learning_level`**（可选）：`"beginner"` | `"standard"` | `"review"` | `"advanced"`，记录至顶部说明与 `.audit.json`。
- **`omitted_figures`**（可选）：记录主动省略的重复插图及理由（如 `[{"label": "图4.12", "reason": "与图4.7拓扑一致"}]`），供 `check_completeness.py` 区分“主动省略”与“疑似漏图”。

## 内容块

| type | 内容字段 | 说明 |
| --- | --- | --- |
| heading | text, level, source / page_ref 可选 | 小节层级 2–4，章标题自动用 Heading 1；支持行内 `$...$`；`compact` 下自动在右侧显示页码角标 |
| paragraph | text | 解释段落；支持行内 `$...$` 原生 OMML 公式与 `**加粗**` |
| bullets | items | 字符串列表，不用于长篇解释；支持行内 `$...$` 与 `**加粗**` |
| callout | title 可选, text, tone 可选 | 左竖线浅底色紧凑提示框（`tone`: `info` 蓝 / `warn` 橙 / `tip` 绿），适合例题提炼、易错避坑与勘误提示 |
| table | headers, rows | 一维列名与二维行数据，列数一致；单元格支持行内 `$...$` 与 `**加粗**` |
| equation | latex 或 omml，label 可选 | 独立居中原生 Word OMML 公式；可用 `label`（如 `"(4.1)"`）右对齐编号 |
| figure | path, caption, width_cm 可选 | 来自原 PDF 的单张裁图，同名来源 JSON 必需；题注支持行内 `$...$` |
| figure_row | items（恰好 2 项，每项含 path, caption, width_cm 可选） | 无边框双图左右并排，适合强关联小图对比；每张图均执行完整指纹与复核门禁 |

除 heading、figure、figure_row 外，教材内容默认 `origin: source` 并须带 `source: {id, pdf_pages}`。补充解释用 `origin: explanation`；原创题目、答案和解析用 `origin: exercise`。补充块可附实际参考页。figure 与 figure_row 的出处从裁切记录自动读取，不接受凭空写入的页码。

图号从裁切记录自动写入题注，`caption` 只写说明，避免重复图号。图片会嵌入 DOCX，移动 Word 文件不依赖外部图片链接。图题应保留教材中关键条件；与图配套的读图解释另写 paragraph。

## 行内公式与原生公式规范

`build_docx.py` 通过内置纯 Python 转换器 `math_omml.py` 将 `$ ... $`（行内）与 `equation.latex`（独立行间）编译为标准 Word 原生 `<m:oMath>`（同时继续兼容显式 `equation.omml`）：

- **严格公式与伪公式检查**：
  - 正文、列表、表格、题注中禁止出现 `V_in1`、`I_SS`、`M_1`、`x^2`、`V_{GS}` 等纯文本伪公式及裸 LaTeX 命令（正式构建自动拦截，仅特殊迁移时可用 `--allow-plain-math` 放行）；
  - 解析器严格阻断缺参空结构（如 `\frac{U}`、`\sqrt`、`x^`、`V_`）与 JSON 反斜杠漏转义控制字符（如 `\f`+`rac`、`\t`+`heta`、`\b`+`eta`），并报错定位到具体章节与块序号。
- **行内示例**：`"平衡状态下，$I_{\\mathrm{D}1} = I_{\\mathrm{D}2} = I_{\\mathrm{SS}}/2$，**输出共模电平**为 $V_{\\mathrm{out},\\mathrm{CM}} = V_{\\mathrm{DD}} - R_{\\mathrm{D}} I_{\\mathrm{SS}}/2$。"`（字面美元符号请写作 `\\$`）。
- **独立公式示例（推荐 `latex` + 可选 `label`）**：

```json
{
  "type": "equation",
  "latex": "I = \\frac{U}{R}",
  "label": "(3.1)",
  "source": {"id": "book", "pdf_pages": [42]}
}
```

- **显式 OMML 示例（向后兼容）**：

```json
{
  "type": "equation",
  "omml": "<m:oMath xmlns:m=\"http://schemas.openxmlformats.org/officeDocument/2006/math\"><m:r><m:t>I = </m:t></m:r><m:f><m:num><m:r><m:t>U</m:t></m:r></m:num><m:den><m:r><m:t>R</m:t></m:r></m:den></m:f></m:oMath>",
  "source": {"id": "book", "pdf_pages": [42]}
}
```

支持的 LaTeX 子集涵盖上下标 `_{}`/`^{}`、分式 `\frac`、根号 `\sqrt`（含可选次根 `\sqrt[n]{}`）、希腊字母、常用运算符与箭头、伸缩括号 `\left(...\right)`、正体 `\mathrm`/`\text`、粗体 `\mathbf`/`\boldsymbol`、上划线/向量修饰以及求和/积分 `\sum`/`\int`。复杂公式构建后仍须通过 Word 渲染逐页核对上下标、分式、根号与编号对齐。

## 完整性检查、构建与审计

```bash
python scripts/check_completeness.py notes/notes.json --index work/book-index/index.json --strict
python scripts/build_docx.py notes/notes.json --out output/学习笔记.docx
python scripts/render_docx.py render output/学习笔记.docx --out work/rendered
```

看完每页后：

```bash
python scripts/render_docx.py review output/学习笔记.docx --render-dir work/rendered --pages 1-8 --note "已逐页检查，中文字形、公式、全部图片、题注与分页清晰完整"
```

`1-8` 必须改成实际页数。输出 `.audit.json` 记录来源指纹、图片指纹、图片复核和版式状态。只生成 Word 时，`layout_review` 是 `not_performed`；渲染完成后是 `pending`，实际查看并记录才为 `visually_verified`。任何重建 Word 都须重新渲染。

使用其他平台渲染器时，在独立复核记录中记录最终 Word SHA256、页数、所用渲染器和检查结果，并向用户说明；不要仅凭结构检查修改状态。
