# PDF Study Notes

把教材或学习资料 PDF 整理成适合初学者的详细 **Word 学习笔记**：按章节梳理概念、解释知识点、补充适量习题与答案，并把对应原图裁切后嵌入正文。

这是一个可移植 AI 技能仓库，包含 `SKILL.md`、本地脚本和通用提示词。AI 负责阅读、解释和视觉判断，脚本负责 PDF 渲染、可追溯裁切、Word 构建及检查。它不是脱离 AI 即可自动理解任意教材的转换器。

## 主要能力

- 保留教材章节逻辑，解释术语、公式、前提和易错点，适合初学者阅读。
- 适量概念题、基础题和迁移题，章末附答案与分步解析。
- 区分教材知识、补充解释、原创练习；保留具体来源页码。
- 搜索图号兼容简繁体、多种连字符、紧跟字母（如 `图3.1MOS管`）并阻断 OCR 空格误匹配（`图 3 . 1 0`）；保留原生文字与 OCR 双层不互相覆盖。
- 新增 `locate` 自动定位图题像素坐标并估算候选裁切框（生成蓝/绿框预览图），辅助 AI 高精度微调与复核。
- 插图复核同时绑定图片指纹与完整元数据指纹（来源、页码、图号、坐标、DPI），修改任意字段即失效重审。
- 正式 Word 构建支持原生行内/行间 Word OMML 公式，严格阻断空分母/空根号/空上下标、JSON 反斜杠漏转义及正文裸伪公式（`V_in1`、`x^2`、`V_{GS}`），精确报错定位章节与块号。
- 将内容深度（`learning_level`）与排版布局（`layout`: `compact` / `comfortable` / `print`）解耦；紧凑模式下自动聚合章节与多教材来源角标（如 `[A·P125–128]`），支持 `callout` 提示框、`figure_row` 双图并排及 `check_completeness.py` 章节完整性审计。
- 可选 Tesseract OCR；缺少引擎或语言包时明确记录，不把漏识别当成不存在。

## 先了解准确性的边界

图号检索只找候选，无法仅凭文字自动确定完整图形边界。准确裁图依赖 AI 查看原页、裁图和红框对照图并修正。`review` 命令记录检查声明，不能证明操作者真的看过图，也不能保证任何教材上都零错误。

扫描质量、复杂排版、跨页图、错误 OCR 层和平台视觉能力都会影响结果。资料不清楚时应保留疑问，不能生成新图冒充原图。正式版的图片状态检查与最终 Word 排版检查是两道独立检查。

## 多平台使用

| 平台类型 | 使用方法 | 完整执行所需能力 |
| --- | --- | --- |
| 支持 SKILL.md 的 AI 代理 | 安装内层 `pdf-study-notes/` 技能目录 | Python、文件读写、查看图片、导出附件 |
| 支持上传技能 ZIP 的平台 | 上传技能 ZIP，按平台当前功能启用 | 同上；允许安装所需 Python 依赖 |
| 有代码执行的普通 AI 对话 | 上传技能文件，粘贴 [PROMPT.md](PROMPT.md) | 能解压、运行 Python、看图、导出 Word |
| 仅支持文字对话的平台 | 使用通用提示词规划和解释知识 | 无法完成真实裁图或生成 Word 附件 |

这里提供的是可移植能力适配，并非已在所有平台端到端实测。平台账号权限、执行环境、网络和文件大小限制仍然适用。不要只上传 `SKILL.md` 而丢掉它引用的脚本与参考文件。

Claude 的技能形态与 ZIP 支持可参见其[官方技能文档](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)。其他平台按当前技能安装入口操作；没有技能入口时使用通用提示词。

### 文件夹安装

将仓库中内层 `pdf-study-notes/` 整个目录复制到目标平台的技能目录，或放入当前项目并明确要求 AI 读取它的 `SKILL.md`。不要把整个 GitHub 仓库误当成技能目录：仓库根目录的 README、测试和示例不需要注入模型上下文。

安装后可以这样使用：

> 使用 pdf-study-notes 技能，把我上传教材的第三章整理成适合初学者的详细 Word 学习笔记。按章节讲解概念和知识点，解释关键公式与条件，配适量习题和答案。将相关原图准确裁切到对应位置，逐张复核，标注来源页码。完成后检查 Word 的所有页面，并说明未解决的问题。

支持 `$skill-name` 调用的平台也可以使用 `$pdf-study-notes`。

## 本地依赖

Python 3.10 或更新版本。在仓库根目录执行：

```bash
python -m pip install -r pdf-study-notes/requirements.txt
```

推荐在虚拟环境中安装。核心依赖是 pypdfium2、Pillow、python-docx，不需要模型 API Key，也不需要专用云解析服务。脚本不主动上传资料；使用的 AI 平台自身会按其文件处理方式接触上传资料。

可选依赖：

- **OCR**：Tesseract 命令行及语言包；中文默认 `chi_sim+eng`，繁体可改 `chi_tra+eng`。安装方式见 [Tesseract 官方文档](https://tesseract-ocr.github.io/tessdoc/Installation.html)。也可使用 AI 平台已有的视觉识别能力。
- **Word 预览**：LibreOffice 的 `soffice`，或 AI 平台现有 Word 渲染器。可用 `--soffice` 指定实际可执行文件。
- **中文字体**：构建样式使用宋体和微软雅黑。非 Windows 环境可安装可用中文字体，或修改 `build_docx.py` 中的字体名称，并实际检查渲染结果。

## 完整工作流程

以下在仓库根目录执行。文件名和数字是示例，裁切坐标必须来自实际页面。

### 1. 提取与定位

```bash
python pdf-study-notes/scripts/pdf_tools.py index book.pdf --out work/book --pages 10-35 --ocr auto
python pdf-study-notes/scripts/pdf_tools.py find work/book/index.json --label "图3.1"
python pdf-study-notes/scripts/pdf_tools.py render book.pdf --page 23 --dpi 240 --out work/page-0023.png
```

全部 `--page`、`--pages` 均为 1 起始 PDF 物理页码。PDF 页标签不等于书中印刷页码，印刷页码需要另行观察确认。

### 2. 查看并裁切

AI 查看完整原页，根据 PNG 原始像素尺寸确定 bbox：

```bash
python pdf-study-notes/scripts/pdf_tools.py crop work/page-0023.png --bbox 100 260 1200 1100 --label "图3.1" --printed-page "18" --out work/notes/assets/fig-3-1.png
```

查看裁图和 `.overlay.png`，修正直到完整、清晰、对应正确，然后记录实际结果：

```bash
python pdf-study-notes/scripts/pdf_tools.py review work/notes/assets/fig-3-1.png --note "已对照原页确认图3.1；全部子图、图例和轴标完整；四边未切字"
```

### 3. 撰写并生成 Word

AI 按 [JSON 内容格式](pdf-study-notes/references/note-schema.md) 编写 `work/notes/notes.json`，引用真实资料，将图放在知识点附近：

```bash
python pdf-study-notes/scripts/build_docx.py work/notes/notes.json --out output/学习笔记.docx
```

构建同时输出 `.audit.json`。Word 本身已嵌入图片；审计 JSON 和裁图来源记录可作为配套溯源资料保留。

### 4. 检查 Word

```bash
python pdf-study-notes/scripts/render_docx.py render output/学习笔记.docx --out work/word-preview
```

逐页查看 PNG，检查中文、公式、图题与分页。全部查看后才运行：

```bash
python pdf-study-notes/scripts/render_docx.py review output/学习笔记.docx --render-dir work/word-preview --pages 1-8 --note "已查看全部8页；中文字形、公式、图片、题注与分页清晰完整"
```

页码与说明必须改成实际情况。没有渲染器时如实保留未验证状态。正文内容正确性和习题答案仍需阅读、核算，脚本不能自动证明。

## 可复现示例

仓库附原创线性电阻资料生成器，没有附带受版权保护的教材。安装开发依赖后：

```bash
python -m pip install -r requirements-dev.txt
python examples/make_demo.py --out work/demo
```

脚本生成原始 PDF、页面预览、双子图裁图、红框图和包含详细中文笔记与三道练习的 `notes.json`。示例 bbox 只适用于脚本自己绘制的 PDF，不是通用图形检测算法。

先查看生成的裁图及红框，然后记录复核并生成：

```bash
python pdf-study-notes/scripts/pdf_tools.py review work/demo/assets/fig-3-1.png --note "实际查看后填写子图、图题、边界与清晰度检查结果"
python pdf-study-notes/scripts/build_docx.py work/demo/notes.json --out output/demo-notes.docx
```

不要照抄复核说明而省略查看。此处生成器只准备待复核状态，不自动批准自己的图片。

## 测试与验证

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m compileall -q pdf-study-notes/scripts
```

测试覆盖图号误匹配、正文与图题候选、扫描页缺少 OCR 的明确反馈、旋转页和非零 CropBox、越界与修改过的预览、Word 未复核图片阻断、实际嵌入图片指纹和公式结构。实际验证结果与边界见 [VERIFICATION.md](VERIFICATION.md)。CI 配置会在推送后请求 Windows、Linux、macOS 的 Python 3.10/3.12 测试，是否通过以 GitHub 实际运行为准。

重新打包完整仓库和独立技能 ZIP：

```bash
python tools/package.py --out dist
```

## 上传 GitHub

解压完整仓库 ZIP，将仓库文件夹内的文件上传到你创建的 GitHub 仓库，确保根目录能看到本 README、LICENSE、`.github/` 和内层技能文件夹。

也可以在解压后的仓库根目录执行，最后一条远程地址需替换为你的仓库：

```bash
git init
git add .
git commit -m "Add PDF study notes skill"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/pdf-study-notes.git
git push -u origin main
```

上传前确认没有把个人教材、OCR 缓存、笔记、访问令牌等放进仓库。示例中间文件默认放在已忽略的 `work/`、`output/` 内。

## 仓库结构

```text
README.md
CHANGELOG.md
PROMPT.md
LICENSE
VERIFICATION.md
requirements-dev.txt
.github/workflows/test.yml
pdf-study-notes/
  SKILL.md
  requirements.txt
  agents/openai.yaml
  references/
    teaching.md
    figures.md
    note-schema.md
  scripts/
    pdf_tools.py
    math_omml.py
    build_docx.py
    check_completeness.py
    render_docx.py
examples/make_demo.py
tests/test_workflow.py
tests/test_package.py
tools/
  package.py
  ci-workflow.yml   # GitHub Actions 跨平台 CI 配置（复制到 .github/workflows/test.yml 启用）
```

版本变更历史见 [CHANGELOG.md](CHANGELOG.md)。

## 技术参考与许可

PDF 渲染使用 [pypdfium2 官方 Python API](https://pypdfium2.readthedocs.io/en/stable/python_api.html)，Word 嵌图使用 [python-docx 官方文档](https://python-docx.readthedocs.io/en/latest/user/quickstart.html)。

本仓库原创代码和文档采用 MIT 许可证。第三方依赖及其底层组件适用各自许可证；用户教材、教材插图和生成内容的权利不会因为本仓库许可证自动改变。
