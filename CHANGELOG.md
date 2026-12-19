# 更新日志（Changelog）

本项目遵循语义化版本规范，记录 `pdf-study-notes` 技能脚本、规范文档与质量校验逻辑的重要变更。

## [1.3.0] - 2026-12-19

### 修复（P0 / P1 / P2）
- **P0 图号正则全面加固（`pdf_tools.py`）**：兼容繁体 `圖`、长破折号 `—`/`−`、图号后紧跟英文符号（如 `图3.1MOS管结构`），并精准阻断 OCR 在数字间插空格导致的误匹配（如 `图 3 . 1 0` 不再误匹配为 `图3.1`）。
- **P0 公式严格校验与防 JSON 漏转义（`math_omml.py` & `build_docx.py`）**：
  - 严格阻断缺参空节点：`\frac{U}`、`\sqrt`、`x^`、`V_`、`V_{}` 等直接报错拒绝构建，不再静默产出空分母/空根号/空上下标；
  - 检测 JSON 反斜杠漏转义导致的控制字符（如 `\f`+`rac`、`\b`+`eta`、`\t`+`heta`、孤立 `\r`）并提示改为双反斜杠；
  - 扩展正文裸伪公式拦截，新增捕获裸幂次（`x^2`、`10^-3`）与花括号上下标（`V_{GS}`、`x^{2}`）；
  - 构建报错时附带精确位置定位（`[第 X 章「章节名」/ 第 Y 块 (type)]`）。
- **P0 插图复核完整元数据绑定（`pdf_tools.py` & `build_docx.py`）**：`review` 将 `source_sha256`、`pdf_page`、`printed_page`、`figure_label`、`bbox_pixels`、`dpi` 与 `crop_sha256` 联合哈希为 `verified_record_sha256`，修改图号、页码或任意元数据即自动失效并阻断正式构建。
- **P1 Compact/Print 模式来源自动聚合与多资料标识（`build_docx.py`）**：
  - 自动聚合每章、每小节内所有正文块与插图的已校验 `source` 生成标题角标，即使标题未手填来源也不会丢失正文页码；
  - 多资料构建自动分配 `[A]`、`[B]` 代号并在标题与图题角标中清晰区分（如 `[A·P125–128; B·P38]`）；
  - 严禁通过 `page_ref` 手填未校验伪页码（如 `[P999]`）；
  - 补充解释与原创练习在紧凑模式下自动补齐轻量化行内标签，确保抬头说明与正文一致。
- **P1 OCR 双层保留不覆盖原始文字（`pdf_tools.py`）**：分别保存 `native` 与 `ocr` 双层文本，`find` 双层检索并标注 `text_layer`，避免 OCR 误差覆盖原有正确图题。
- **P2 补齐跨平台 GitHub Actions CI 模板（`tools/ci-workflow.yml`）**：提供 Ubuntu / Windows / macOS × Python 3.10 / 3.12 自动编译、18 项单元测试与发布包检验配置（推送到 `.github/workflows/test.yml` 需 GitHub 令牌具备 `workflow` 权限）。

### 新增
- **智能图题定位与候选裁切框估算（`pdf_tools.py locate`）**：提取 PDF 原生矢量文本行像素坐标（精确适配旋转与非零 CropBox）或 OCR TSV 坐标，结合灰度墨迹投影自动估算插图候选边界，生成蓝框（图题）+ 绿框（推荐裁切边界）可视化预览图 `.candidate.png` 与 `.candidate.json`（无文字层时自动降级为墨迹分块候选），大幅减少盲估坐标误差。
- **章节完整性检查脚本（`scripts/check_completeness.py`）**：一键核验覆盖小节、公式合法性与伪公式预检、已插/未复核/主动省略/疑似漏图统计（可对照 `index.json`）、习题与答案题号一一对应检查，支持 `--strict` 门禁。
- **内容深度与排版布局解耦（`learning_level` & `layout`）**：新增 `learning_level`（`beginner` / `standard` / `review` / `advanced`）与 `layout`（`compact` / `comfortable` / `print` 黑白打印友好）独立配置，同时完全向后兼容旧 `mode` 字段。
- **理工科专业读图与推导教学框架**：在 `references/teaching.md` 固化“理工科五步读图法”与“核心公式分步教学顺序”。

## [1.2.0] - 2026-12-19

### 新增
- **精简高密度排版模式（`mode: "compact"`）**：在 `build_docx.py` 中新增 `compact` 与 `detailed` 双排版模式（支持 JSON 顶层 `"mode"` 字段及 CLI `--mode` 参数覆盖，`.audit.json` 记录实际 `mode`）。`compact` 模式采用紧凑页边距（上下 1.8 cm / 左右 2.0 cm）、10.5 pt 正文与 1.18 倍行距、深蓝层级标题色，并将逐段来源行收束为章节/小节标题右侧轻量灰字角标 `[P17–19]` 与图题角标 `[P18]`（数据层仍强制校验全部 `source` 合法性），在零干货损失前提下通常减少 40%–60% 无效占行。
- **紧凑左竖线提示框块（`callout`）**：新增 `type: "callout"` 内容块，支持 `title`、`text`（含行内 OMML 与 `**加粗**`）及 `tone`（`info` 蓝 / `warn` 橙 / `tip` 绿）三种语义配色，适合例题提炼、易错避坑、设计权衡与原书勘误。
- **双图并排布局块（`figure_row`）**：新增 `type: "figure_row"` 内容块，使用无边框 2 列布局将两张关联小图左右并排，两张子图均复用与 `figure` 完全一致的本地路径安全检查、SHA256 指纹校验、来源校验与 `verified` 复核门禁，并纳入 `embedded_figures` 与内嵌形状数核验。
- **标题页码范围折叠与角标**：`chapter` 与 `heading` 支持可选 `source` 或 `page_ref`，`compact` 模式下自动将离散物理页码折叠为紧凑范围（如 `[P17–19]`）。
- **自动化测试扩展**：在 `tests/test_workflow.py` 新增 `test_compact_mode_callout_and_figure_row`，覆盖 `compact` 样式去冗余来源行、页码折叠角标、`callout` 三色调、`figure_row` 未复核阻断与双图嵌入计数核验。

### 改进
- **写作精选原则固化**：更新 `SKILL.md`、`references/note-schema.md`、`references/teaching.md`、`README.md` 与 `VERIFICATION.md`，明确精简高密度模式下的核心图精选、例题提炼与按章配题规范。
- **向后完全兼容**：未指定 `mode` 时默认保持 `detailed` 行为，现有 JSON 与历史自动化测试零回归。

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
