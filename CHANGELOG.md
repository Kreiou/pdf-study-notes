# 更新日志（Changelog）

本项目遵循语义化版本规范，记录 `pdf-study-notes` 技能脚本、规范文档与质量校验逻辑的重要变更。

## [1.1.0] - 2026-12-18

### 新增
- **纯 Python LaTeX → Word 原生 OMML 转换引擎（`pdf-study-notes/scripts/math_omml.py`）**：零新增第三方依赖，支持上下标 `_{}`/`^{}`、分式 `\frac`、根号 `\sqrt`（含可选次根 `\sqrt[n]{}`）、大小写希腊字母、数学运算符与箭头、伸缩定界符 `\left...\right`、正体 `\mathrm`/`\text`、粗体 `\mathbf`/`\boldsymbol`、上划线/向量修饰以及求和/积分 `\sum`/`\int`。
- **全文档行内原生 Word 公式与富文本混排**：`heading`、`paragraph`、`bullets`、`table` 单元格、`caption` 及 `scope` 全面支持 `$...$` 行内原生 OMML 公式（自动嵌入 `<m:oMath>`，Word 双击可原生编辑）与 `**加粗**` 重点强调，支持 `\$` 转义字面美元符号。
- **独立公式 `latex` 字段与右对齐公式编号**：`equation` 块新增 `latex` 字段（与原有 `omml` 字段完全兼容）及可选 `label` 字段（如 `"(4.1)"`），自动通过 Word 居中 + 右对齐制表位排成“公式居中、编号靠右”的教材级版式。
- **裸伪公式自动静态质检拦截**：`build_docx.py` 构建时自动扫描正文、列表、表格和题注中 `$...$` 之外的纯文本下划线伪公式（如 `V_in1`、`I_SS`、`M_1`、`R_D`）及裸 LaTeX 命令并报错拦截（保留反引号代码片段与文件名豁免，并支持 `--allow-plain-math` 兼容开关）。
- **公式统计审计字段**：构建输出的 `.audit.json` 新增 `math_stats`（`inline_math_count`、`display_equation_count`），便于核对文档公式覆盖情况。
- **自动化测试覆盖**：在 `tests/test_workflow.py` 中新增行内/独立 OMML 编译、公式编号、行内加粗、未闭合 `$` 报错、纯文本伪公式拦截与文件名豁免等单元测试。

### 改进
- **规范文档升级**：更新 `SKILL.md`、`references/note-schema.md`、`references/teaching.md`、`PROMPT.md` 与 `README.md`，明确禁止正文中出现 `V_in1`/`I_SS`/`M_1` 等纯文本伪公式，统一要求变量斜体、下标与器件编号正体的理工科原生公式规范。
- **题注居中排版与表头加粗**：`figure` 题注默认居中显示并支持行内公式；`table` 表头默认加粗显示。
- **打包清单同步**：`tools/package.py` 将 `CHANGELOG.md` 纳入完整仓库发布包。

## [1.0.0] - 2026-11-25

### 新增
- 首次发布 `pdf-study-notes` 可移植 AI 技能：包含 `SKILL.md`、教学/插图/结构化 JSON 参考文档，以及 `pdf_tools.py`、`build_docx.py`、`render_docx.py` 本地脚本。
- 支持 PDF 物理页码索引、可选 Tesseract OCR 显式反馈、精确图号检索（区分 `3.1` 与 `3.10`）、240 DPI 原始像素坐标裁图与红框对照图生成、SHA256 来源与裁图指纹校验、未复核裁图阻断，以及基础 Word 文档构建与 LibreOffice 预览辅助。
- 提供原创线性电阻可复现示例（`examples/make_demo.py`）、自动化单元测试（`tests/`）与仓库/技能打包工具（`tools/package.py`）。
