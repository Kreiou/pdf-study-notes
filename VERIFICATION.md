# 验证记录

## 2026-12-19（v1.3.0 全面加固与智能定位升级验证）

Windows，Python 3.11（插件虚拟环境）；核心依赖 `pypdfium2`、`Pillow`、`python-docx`，测试依赖 `reportlab`、`PyYAML`。

- `python -m unittest discover -s tests -v`：全部自动化测试通过，覆盖：
  - 图号正则全边界矩阵（`图3.1`、`圖3.1`、`图3—1`、`图3.1MOS管结构` 正确匹配；`图3.10`、`图 3 . 1 0`、`图3.1.2`、`图13.1` 正确阻断）；
  - OCR 双层保留（模拟 OCR 返回乱码/漏图题时，`find` 仍可从 `native` 层找回原图题并标明 `text_layer`）；
  - `pdf_tools.py locate` 自动提取图题坐标并估算候选裁切框（覆盖常规页、旋转 90° 页与非零 CropBox 页）；
  - `math_omml.py` 严格阻断 `\frac{U}`、`\sqrt`、`x^`、`V_`、`V_{}`、JSON 单反斜杠漏转义（`\f`+`rac`、`\t`+`heta`）及正文裸 `x^2`、`V_{GS}` 伪公式；
  - 复核元数据指纹防篡改（图片不变但篡改 `figure_label` 或 `pdf_page` 时，`build_docx.py` 拒绝正式构建）；
  - 多教材 `compact` / `print` 模式自动来源聚合、`[A·P1]` / `[B·P1]` 区分、伪页码 `page_ref: P999` 拦截与 `learning_level` / `layout` 解耦；
  - `check_completeness.py` 章节完整性审计（统计公式、复核状态、主动省略与疑似漏图对比、习题与答案题号缺漏检测）；
  - CI 工作流模板 `tools/ci-workflow.yml`（本地同步生成 `.github/workflows/test.yml`，须在具备 `workflow` 权限时推送启用）及 `tools/package.py` 双 ZIP 发布包检验。

---

## 2026-12-19（v1.2.0 精简高密度模式升级验证）

Windows，Python 3.11（插件虚拟环境）；核心依赖 `pypdfium2`、`Pillow`、`python-docx`，测试依赖 `reportlab`、`PyYAML`。

- `python -m unittest discover -s tests -v`：12 项自动化测试全部通过（含新增的 `test_compact_mode_callout_and_figure_row`，覆盖 `compact` 模式去逐段来源行、页码范围折叠 `[P1–3]`、`callout` 三色调提示框、`figure_row` 双图并排未复核阻断与内嵌图计数校验）。
- `python -m compileall -q pdf-study-notes/scripts` 与 `python tools/package.py --out dist` 双发布包校验通过。
- 真实教材对比实测：使用《模拟 CMOS 集成电路设计（第2版）》第 4 章 4.3–4.4 节对比 `detailed` 与 `compact` 两版成品，段落数由 211 段缩减至 58 段（另含 4 个紧凑提示框、2 组双图并排与 1 张速查表），完整保留全部核心公式、原书例题提炼、勘误与自测题。

---

## 2026-12-18（v1.1.0 升级验证）

Windows，Python 3.11（插件虚拟环境）；核心依赖 `pypdfium2`、`Pillow`、`python-docx`，测试依赖 `reportlab`、`PyYAML`。

- `python -m unittest discover -s tests -v`：11 项自动化测试全部通过（含新增的 `test_inline_and_display_latex_omml_bold_and_lint`，覆盖 LaTeX → OMML 编译、行内 `$...$`、独立 `latex` + 右对齐 `label` 编号、`**加粗**`、裸伪公式 `V_in1`/`I_SS`/`M_1` 报错拦截与反引号/文件名豁免）。
- `python -m compileall -q pdf-study-notes/scripts` 与 `python tools/package.py --out dist` 打包完整性检查通过。
- 真实教材实测：使用理工科扫描 PDF（《模拟 CMOS 集成电路设计（第2版）》第 4 章 4.2 节）执行端到端索引、240 DPI 渲染、25 张原图裁切与逐图/红框对照视觉复核、正式构建 `.docx`，成功生成含 917 个行内原生 Word OMML 公式与 21 个独立带编号 OMML 公式的正式版笔记，纯文本裸伪公式拦截零漏报、零误报。
- 边界说明：本机未安装 LibreOffice，且后台无交互 Word COM 导出受阻，因此 `layout_review` 保持 `not_performed`，需在桌面 Word 中人工核对最终逐页版式。

---

## 2026-11-25（v1.0.0 初始验证）

### 本机实际执行

Windows，Python 3.12；pypdfium2 5.13.0、Pillow 13.0.0、python-docx 1.2.0、reportlab 4.4.9、PyYAML 6.0.4。

`python -m unittest discover -s tests -v`：10 项测试全部通过。脚本编译检查通过。

- 使用 skill-creator 官方 `quick_validate.py` 校验，结果为 `Skill is valid!`。
- 使用原创 PDF 运行自动化测试：图号边界、正文与图题候选、扫描页缺少 OCR 的显式反馈、旋转页与非零 CropBox、裁切像素保真、无效坐标与被修改预览的拒绝、未复核图阻断、Word 嵌入图片指纹与 OMML 结构。
- 检查技能元数据、UI 调用提示词和本地 Markdown 引用路径。
- 运行原创示例生成器，实际查看双子图裁图与完整原页红框，确认两张子图、I/U/R、图中斜率、图号与图题完整，未混入相邻正文。
- 对上述示例记录图片复核后成功生成中文 Word；重新读取 DOCX 检查嵌入结构。文档仅用于工作目录内的构建验证。

## 尚未实测的部分

- 用户未提供实际教材，因此尚未验证真实教材、复杂跨页图、专业公式、不同学科的教学质量。
- 本机未配置 Tesseract 和中文语言包。缺失路径已测试；真实 OCR 识别率及语言包集成未验证。
- 本机没有可用 LibreOffice 渲染器，示例 Word 的最终逐页版式检查未完成。未将 Word 示例作为已完成视觉检查的成品附带在发布包中。
- Linux、macOS、Python 3.10 及各 AI 平台均未在本机执行。GitHub Actions 矩阵已准备，实际结果须在上传后查看。

复核状态是使用者或 AI 查看后的声明记录；SHA256 能检查文件一致性，不能证明知识理解或图号语义一定正确。测试使用原创可复现 PDF，不应解释成对所有教材的准确率承诺。
