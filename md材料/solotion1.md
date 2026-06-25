# 下一步改进方案：视觉保真与混合文档处理

> 目标：解决当前最严重的格式保真问题。  
> 原则：不硬编码任何样例内容，不依据某个测试文档的固定段落、固定标题、固定表格位置写逻辑；所有判断必须来自通用结构、语言检测、样式和配置。

---

## 一、当前判断

当前项目的主流水线是对的，问题主要集中在输出结构。

现在已经具备：

- Word 读取
- 分段
- 术语召回
- LLM 翻译
- 术语校验
- 审计产物
- 多版本 Word 输出

但当前输出最大的问题是：

1. `docx_writer.py` 承担太多职责，既管正式版、校对版，又管表格、字体、高亮、结构报告。
2. `docx_reader.py` 读出的结构偏薄，只保留了文本、样式名、路径，缺少分页、段落属性、OOXML 骨架等信息。
3. 当前模式以“整篇一个方向”为核心，不适合混合中英文文档。
4. 译文侧大量使用文本重写，导致标题、缩进、编号、行距等格式容易丢失。
5. 正式版和校对版没有清晰分层，导致正式输出看起来像被重组过的校对表。

所以接下来不应继续在 `pipeline.py` 里加补丁，而应重构：

```text
reader 负责保结构
plan 负责决定每个块怎么处理
writer strategy 负责不同输出模式
style normalizer 负责字体/字号/行距
reporter 负责结构保真报告
```

---

## 二、当前结构图

```mermaid
flowchart TD
    CLI["cli.py"] --> Pipeline["pipeline.py"]

    Pipeline --> Reader["docx_reader.py\n读取 paragraph/table/cell"]
    Pipeline --> Detect["lang_detect.py\n整篇方向检测"]
    Pipeline --> Chunker["chunker.py\nBlock -> Segment"]
    Pipeline --> Glossary["glossary.py + term_policy.py\n术语召回/过滤"]
    Pipeline --> Translator["translator/\nLLM provider"]
    Pipeline --> Verifier["term_verifier.py\n术语校验/补正"]
    Pipeline --> Audit["audit_collector.py + audit_export.py\n审计导出"]
    Pipeline --> Writer["docx_writer.py\n正式版/校对版/表格/样式/高亮混合"]

    Reader --> Models["models.py\nBlock / Segment / TermHit"]
    Chunker --> Models
    Writer --> Output["07_output/*.docx"]
```

### 当前结构的主要问题

```text
docx_writer.py 太重：
  - layout 判断
  - 模板写入
  - wrapper table 写入
  - aligned table 写入
  - true table 写入
  - 高亮
  - 字体
  - style loss report
  全部混在一起

docx_reader.py 太薄：
  - 只抽 text/style/path
  - 没有足够的段落格式信息
  - 没有分页/分节信息
  - writer 后面只能猜

lang_detect 只有整篇方向：
  - 混合文档会被误处理
```

---

## 三、下一步重构图

```mermaid
flowchart TD
    CLI["cli.py"] --> Pipeline["pipeline.py"]

    Pipeline --> Reader["docx_reader.py\n结构增强读取"]
    Reader --> DocModel["document_model.py\nDocumentStructure / BlockRef / StyleSnapshot"]

    Pipeline --> LangRouter["language_router.py\n段落级语言判断"]
    Pipeline --> Plan["plan.py\n合并 translation_planner + render_plan"]

    Plan --> Chunker["chunker.py\n只为需要翻译的块生成 Segment"]
    Chunker --> Glossary["glossary / term_policy"]
    Glossary --> Translator["translator provider"]
    Translator --> Verifier["term_verifier"]
    Verifier --> Plan

    Plan --> WriterFactory["writer_factory.py\n按 layout/lang_mode 选择 writer"]

    WriterFactory --> FormalWriter["writers/formal_visual.py\n正式视觉版"]
    WriterFactory --> ReviewWriter["writers/review_aligned.py\n校对对照版"]
    WriterFactory --> TableWriter["writers/table_renderer.py\n真表格/目录独立块"]

    FormalWriter --> StyleNorm["style_normalizer.py\n宋体/TNR/10pt/单倍行距"]
    ReviewWriter --> StyleNorm
    TableWriter --> StyleNorm

    FormalWriter --> Report["structure_reporter.py\n结构保真报告"]
    ReviewWriter --> Report
    TableWriter --> Report

    Report --> Output["07_output/*.docx + reports"]
```

---

## 四、输出模式设计

新增一个明确的输出模式概念，避免 `layout=column/aligned-table` 承担太多语义。

建议：

```text
--output-mode formal_visual
--output-mode review_aligned
--output-mode mixed_visual
```

### 1. `formal_visual`

正式交付版。

- 左英文，右中文。
- 尽量保留原始 Word 结构。
- 正文可以使用 1x2 黑框双栏。
- 目录、真表格可作为独立块处理。
- 不追求逐段绝对钉死。

### 2. `review_aligned`

校对版。

- 每个可翻译段落一行。
- 左右严格对应。
- 用于检查术语、缺译、错译。
- 不作为正式交付主文件。

### 3. `mixed_visual`

混合文档优先模式。

当前测试重点应先开启这个模式：

```text
中文段落 -> 翻译成英文，并形成中英对照
英文段落 -> 原样保留，默认作为整行/全宽块保留，不复制到两侧
非中英段落 -> 原样保留，不丢失
```

默认建议：

```text
中文段落：
  左侧：英文译文
  右侧：中文原文

英文段落：
  不进入左右双栏对照
  默认按原版格式整行/全宽保留
  不生成“英文 | 英文”的重复并排

非中英段落：
  按原版格式整行/全宽保留
  不翻译、不删除
```

注意：这里不能写死任何“前几段是英文、后几段是中文”的样例规则，必须靠段落级语言检测决定。

### 4. 为什么不采用“英文复制到两侧”

英文段落如果复制到左右两侧，会出现：

```text
English paragraph | English paragraph
```

这既不是翻译，也不是正式合同常见版式，会让用户误以为右侧应该有中文但漏译了。

因此 `mixed_visual` 的默认行为改为：

```text
中文内容：进入双栏对照
英文内容：整行/全宽保留
其他内容：整行/全宽保留
```

如果未来产品确实要求英文也占据某一侧，可做成可选配置，例如：

```text
--preserve-en-mode full_width   # 默认
--preserve-en-mode left_only
```

但不建议提供 `both_sides` 作为默认策略。

---

## 五、模块具体设计

### 1. `document_model.py`

新增结构模型，解决当前 `Block` 太薄的问题。

建议字段：

```python
DocumentStructure
  blocks: list[BlockRef]
  source_docx_path: Path
  section_info: list[SectionInfo]

BlockRef
  id: str
  kind: paragraph | table | cell | toc | page_break | section_break
  text: str
  position_path: str
  style_name: str
  parent_path: str
  language_hint: zh | en | mixed | other | empty
  is_translatable: bool
  is_true_table: bool
  is_wrapper_table: bool
  page_break_before: bool
  page_break_after: bool
  paragraph_props: StyleSnapshot

StyleSnapshot
  style_name: str
  alignment: str
  left_indent: int | None
  first_line_indent: int | None
  space_before: int | None
  space_after: int | None
  line_spacing: float | None
  numbering_info: dict | None
```

OOXML 原节点不要直接写入 JSON。  
推荐做法：

- JSON 中保存 `position_path` 和结构元数据。
- writer 打开原始模板 docx 后，通过 `position_path` 找回原始 OOXML 节点。
- 这样 run 产物可追溯，writer 也能做 deep copy。

### 2. `language_router.py`

负责段落级语言判断。

输出：

```python
BlockLanguage
  block_id
  language: zh | en | mixed | other | empty
  cjk_ratio
  latin_ratio
  action_hint
```

规则：

- 中文占主导：`zh`
- 英文占主导：`en`
- 中英文都明显存在：`mixed`
- 数字、符号、俄文等：`other`
- 空段：`empty`

不能用样例位置判断语言。

### 3. `translation_planner.py`

负责决定每个块是否送翻译。

输入：

- `DocumentStructure`
- 段落级语言结果
- 用户指定模式
- 文档级默认方向

输出：

```python
BlockAction
  block_id
  position_path
  action:
    translate_zh_to_en
    translate_en_to_zh
    preserve
    preserve_full_width
    preserve_left_only
    skip_but_render
  source_language
  target_language
  render_left_role
  render_right_role
```

混合文档当前默认：

```text
zh -> translate_zh_to_en
en -> preserve_full_width
other -> preserve_full_width
empty -> skip_but_render
```

解释：

- `preserve_full_width`：按原 Word 的单栏/全宽块渲染，不进入左右双栏。
- `preserve_left_only`：保留给后续配置项，当前不作为默认。
- 不再设计默认 `copy_to_both_sides`，避免出现“英文 | 英文”的误导性版式。

### 4. `render_plan.py`

把翻译结果合并回结构树。

输出：

```python
RenderItem
  block_ref
  left_text
  right_text
  left_language
  right_language
  source_side
  translation_side
  render_kind:
    paragraph_pair
    preserve_full_width
    independent_table
    toc_block
    page_break
    section_break
```

核心目标：

- writer 不再自己决定“该不该翻译”
- writer 只负责“怎么画出来”

### 4.1 双栏表边界算法

这是正式视觉版最关键的边界问题：原文往往是“段落 - 表格 - 段落 - 目录 - 段落”交错的，不能简单地用“一个大双栏表贯穿全文”，也不能退回“每段一个小表”。

推荐规则：

```text
按原文 RenderItem 顺序扫描：

1. 连续的 paragraph_pair 合并成一个 1x2 黑框双栏表。
2. 遇到 independent_table / toc_block / page_break / section_break / preserve_full_width：
   - 先 flush 当前双栏表；
   - 再按原文位置渲染这个独立块；
   - 独立块之后如继续出现 paragraph_pair，则开启新的双栏表。
3. 双栏表边界只由原文结构和 RenderItem 类型决定，不按样例段落数、标题文本、表格数量硬编码。
```

这样得到的是：

```text
[连续正文双栏表]
[原真表格/目录/分页/英文保留块]
[连续正文双栏表]
[原真表格/目录/分页/英文保留块]
...
```

这不是“一个表贯穿全文”，也不是“每段一个小表”，而是**原文块序列驱动的连续正文分组**。

验收口径：

- 表格数量可以多于 1，但每个双栏表必须对应一段连续正文区间。
- 不允许每个普通段落都生成一个独立 1x2 小表。
- 真表格、目录、分页、整行英文保留块必须打断当前双栏表。
- 双栏表的产生必须来自通用块类型，不允许根据样例内容判断。

### 5. `writers/formal_visual.py`

正式视觉版 writer。

职责：

- 保留章节和分页骨架。
- 连续可对照正文按 1x2 黑框双栏渲染。
- 左栏英文，右栏中文。
- 目录、真表格、英文整行保留块可独立渲染。
- 使用原 OOXML 段落骨架 deep copy。
- 替换文本时保留段落属性。
- 可加入少量空段/空白做视觉平衡，但不做复杂高度估算。

不做：

- 不硬编码样例标题。
- 不按固定段落数切块。
- 不做逐段像素级对齐。
- 不把英文段落默认复制到左右两侧。

渲染步骤：

```text
current_bilingual_group = []

for item in render_items:
  if item.render_kind == paragraph_pair:
    current_bilingual_group.append(item)
    continue

  flush current_bilingual_group as one 1x2 blackframe table
  render item as independent/full-width block

flush remaining current_bilingual_group
```

其中：

- `paragraph_pair` 只表示需要中英对照的正文段。
- `preserve_full_width` 表示英文、其他语言、不可译内容按原结构整行保留。
- `independent_table` 和 `toc_block` 不并入正文双栏表。

### 6. `writers/review_aligned.py`

校对版 writer。

职责：

- 每个 `RenderItem` 一行。
- 左英右中。
- 内部横线可隐藏或变浅。
- 便于检查翻译对应关系。

它可以牺牲正式观感，但不能替代正式交付版。

### 7. `writers/table_renderer.py`

表格和目录独立块 renderer。

表格、目录不做强制要求，可以独立列出来。

建议策略：

- 目录：优先原样保留；必要时作为独立块。
- 真表格：保留原始行列和边框。
- 表格单元格中的中文可追加英文译文。
- 表格单元格中的英文默认保留，不强制重翻。
- 非中英文内容原样保留。

### 8. `style_normalizer.py`

统一字体和段落规范。

正式版必须做到：

```text
中文：宋体
英文：Times New Roman
字号：10
行距：单倍行距
```

实现时需要设置 Word OOXML 的多字体属性：

```text
w:ascii      = Times New Roman
w:hAnsi      = Times New Roman
w:eastAsia   = 宋体
font size    = 10pt
line spacing = single
```

只设置 `run.font.name` 不够，因为中文字体往往不会生效。

### 9. `structure_reporter.py`

输出结构保真报告。

报告内容：

```json
{
  "output_mode": "mixed_visual",
  "font_policy": {
    "english": "Times New Roman",
    "chinese": "宋体",
    "size_pt": 10,
    "line_spacing": "single"
  },
  "blocks": {
    "input_total": 0,
    "rendered_total": 0,
    "translated_zh_to_en": 0,
    "preserved_en": 0,
    "preserved_other": 0
  },
  "tables": {
    "input_true_tables": 0,
    "rendered_independent_tables": 0
  },
  "style_preservation": {
    "source_styles": [],
    "lost_styles": []
  },
  "warnings": []
}
```

这个报告要服务验收，不是自我安慰。  
如果结构丢了，就要报告出来。

---

## 六、数据流设计

```mermaid
sequenceDiagram
    participant CLI
    participant Pipeline
    participant Reader
    participant Router
    participant Planner
    participant Translator
    participant RenderPlan
    participant Writer
    participant Report

    CLI->>Pipeline: input/docx + glossary + output_mode
    Pipeline->>Reader: read structure
    Reader-->>Pipeline: DocumentStructure
    Pipeline->>Router: classify each block
    Router-->>Pipeline: BlockLanguage[]
    Pipeline->>Planner: build BlockAction[]
    Planner-->>Pipeline: actions requiring translation
    Pipeline->>Translator: translate selected segments only
    Translator-->>Pipeline: TranslationResult[]
    Pipeline->>RenderPlan: merge actions + translations
    RenderPlan-->>Writer: RenderItem[]
    Writer->>Report: record preservation facts
    Writer-->>Pipeline: docx outputs
```

---

## 七、词典 DOCX 替换 Excel 术语源方案

### 背景

根目录新增：

```text
词典.docx
```

此前使用的 `炼铁与储运专业词汇_整理版.xlsx` 是从词典导出的中间产物，已经暴露出较多错误：

- 词条错位
- 重复列
- 泛词污染
- 导出导致的格式/内容损失
- Excel 行号不是用户真正关心的原始出处

因此下一步应把 **Word 词典 docx 作为术语唯一可信源**，Excel 只作为历史兼容输入。

### 词典实际结构

已核对 `词典.docx`：

- 主体是 Word 表格。
- 约 60 个表格。
- 表格中包含英文词条和中文译法。
- 前部有目录，目录中包含章节起始页。
- docx XML 中没有稳定的 `lastRenderedPageBreak`，也就是说不能直接用 python-docx 读出每个词条的物理页码。

这点必须在方案里讲清楚：**Word 页码是排版结果，不是普通 docx 数据字段**。

### 新增模块：`dictionary_loader.py`

职责：

```text
读取 Word 词典 docx
抽取术语表格
生成通用 Term 对象
记录词典出处
```

建议输出结构：

```python
DictionaryTerm
  en: str
  zh: str
  category: str
  source_type: "docx"
  dictionary_table_index: int
  dictionary_row_index: int
  dictionary_section: str | None
  dictionary_pages: list[int]        # P0 可为章节页码或估算页码
  dictionary_page_source: str        # toc | rendered_pdf | unknown
```

注意：

- 不把某个表格编号写死成某个专业。
- 不根据固定行数判断专业。
- 只根据 Word 结构、表格顺序、目录、标题样式等通用信息提取。

### `load_glossary()` 后缀分发

保留旧接口，但内部按文件后缀选择 loader：

```text
.xlsx -> load_excel_glossary()
.docx -> load_docx_dictionary()
```

CLI 参数可以暂时仍叫：

```text
--glossary
```

但含义调整为：

```text
术语源，可以是 xlsx，也可以是 docx 词典
```

后续可新增更准确的别名：

```text
--dictionary 词典.docx
```

### 页码策略

#### P0：章节页码 / 页码范围

由于 docx 不直接保存词条物理页码，P0 不伪造精确页码。

P0 建议：

1. 解析词典目录中的章节起始页。
2. 根据词条所在表格前后的标题/章节归属，给出章节页码或页码范围。
3. 若无法判断页码，显示 `unknown`，但仍保留表格号和行号作为定位。

示例批注：

```text
术语: scale pit -> 旋流池
词典页: 24-49
词典位置: 表格 2, 行 37
页码来源: toc
```

这样比继续显示 Excel 行号更接近验收需求，也不会假装得到了不存在的精确物理页。

#### P1：渲染后精确物理页

如果组长要求“必须精确到 Word 打开后的第几页”，需要新增渲染索引：

```text
词典.docx -> PDF/页面文本 -> term -> page index
```

可选路径：

- 使用 Word 或 LibreOffice 渲染为 PDF。
- 用 PDF 文本抽取建立页文本索引。
- 将词条文本匹配到 PDF 页。
- 输出真实物理页码。

限制：

- 依赖本机 Word/LibreOffice 排版环境。
- 换机器、换字体、换 Word 版本时页码可能变化。
- 需要缓存渲染结果，否则速度较慢。

因此 P1 才做精确物理页，P0 不应硬装。

### `Term` / `TermHit` 模型扩展

当前模型只有：

```python
row_indices: list[int]
glossary_rows: list[int]
```

需要扩展为通用出处：

```python
TermSource
  source_type: xlsx | docx
  rows: list[int]
  dictionary_pages: list[int]
  dictionary_page_source: toc | rendered_pdf | unknown
  dictionary_locations: list[DictionaryLocation]

DictionaryLocation
  table_index: int
  row_index: int
  section: str | None
```

兼容策略：

- Excel loader 继续填 `rows`。
- Word 词典 loader 填 `dictionary_pages` 和 `dictionary_locations`。
- 旧字段暂时保留，避免一次性破坏所有测试。

### 高亮批注改造

当前 Word 高亮批注显示：

```text
词表行: 123
```

改为按来源显示：

```text
source_type = xlsx:
  词表行: 123

source_type = docx:
  词典页: 24-49
  词典位置: 表格 2, 行 37
  页码来源: toc
```

正式验收重点：

```text
高亮标记版显示词典页数，而不是 Excel 行号
```

如果 P0 无法确定页码：

```text
词典页: unknown
词典位置: 表格 2, 行 37
```

不能为了好看写假页码。

### 审计产物改造

当前审计与高亮 Excel 绑定较深：

```text
term_audit.xlsx
glossary_highlighted.xlsx
```

改造后：

```text
term_audit.xlsx
dictionary_term_audit.xlsx
```

字段增加：

```text
source_type
dictionary_pages
dictionary_page_source
dictionary_table_index
dictionary_row_index
dictionary_section
```

`glossary_highlighted.xlsx` 只适用于 Excel 输入。  
当术语源是 `词典.docx` 时，不应强行生成“高亮 Excel”，而应生成词典来源审计表。

### 缓存策略

词典 docx 通常较大，应缓存解析结果：

```text
cache/dictionary/<rule_version>_<sha256>.json
```

缓存内容：

- 术语列表
- 词典位置
- 页码来源
- 目录解析结果
- 词典文件 hash
- 解析规则版本

当词典文件变化或解析规则升级时自动失效。

### 测试计划

单元测试：

- 读取 docx 表格词条。
- 支持 2 列/3 列表格。
- 空行、重复项、脏词不崩。
- `load_glossary()` 能根据 `.docx` 分发到词典 loader。
- `TermHit` 能携带词典页码和位置。
- 高亮批注对 docx 来源显示“词典页”。

集成测试：

- 使用小型测试词典 docx。
- 输入文档命中词典术语。
- marked docx 批注里能看到词典页码/位置。
- audit xlsx 包含 `dictionary_pages` 和 `dictionary_table_index`。

验收：

- 默认术语源可切换为 `词典.docx`。
- 不再依赖导出 Excel 的行号做验收。
- 高亮标记版展示词典页数或页码范围。
- 页码无法确定时诚实显示 `unknown`，同时给出表格/行定位。

---

## 八、当前优先级

### P0-1：拆输出策略

先把 `docx_writer.py` 拆出策略层：

```text
writer_factory.py
writers/formal_visual.py
writers/review_aligned.py
writers/table_renderer.py
style_normalizer.py
```

验收：

- CLI 可以选择输出模式。
- 正式版和校对版走不同 writer。
- 原有测试不应大面积失效。

### P0-2：字体规范落地

实现 `style_normalizer.py`。

验收：

- 中文 run 设置宋体。
- 英文 run 设置 Times New Roman。
- 字号统一 10。
- 单倍行距。
- 不能只靠 `run.font.name`。

### P0-3：段落级语言路由

实现 `language_router.py` 和 `translation_planner.py`。

验收：

- 混合文档中英文段落不再送去重翻。
- 中文段落进入 `zh_to_en`。
- 英文段落按原版格式整行/全宽保留，不复制到两侧。
- 非中英文内容不丢失。

### P0-4：正式视觉版 writer

实现 `formal_visual`。

验收：

- 正文是正式双栏形态。
- 章节和分页尽量继承。
- 表格和目录可以独立块处理。
- 不再把整篇打碎成大量小双语表块。

### P0-5：结构报告

增强 structure report。

验收：

- 报告输入/输出块数量。
- 报告真表格数量。
- 报告字体策略。
- 报告样式损失。
- 报告混合文档动作统计。

---

### P0-6：Word 词典替换 Excel 术语源

实现 `dictionary_loader.py`，让 `.docx` 词典成为术语可信源。

验收：

- `--glossary 词典.docx` 可运行。
- 术语命中来自 Word 词典。
- 高亮批注显示词典页码/页码范围和词典位置。
- 审计表包含 `dictionary_pages`、`dictionary_table_index`、`dictionary_row_index`。
- Excel 兼容保留，但不再作为默认可信源。

---

## 九、测试计划

### 单元测试

- `language_router`：中文、英文、混合、数字符号、其他语言。
- `translation_planner`：不同 output mode 下的动作选择。
- `style_normalizer`：检查 OOXML 字体属性。
- `render_plan`：翻译结果正确合并。
- `formal_visual_writer`：不丢空段、不丢非中英文段。
- `dictionary_loader`：从 Word 表格抽取术语，并保留词典页码/位置。
- `term_comment`：docx 词典来源显示词典页，xlsx 来源显示词表行。

### 集成测试

- 中文文档：左英文译文，右中文原文。
- 英文文档：左英文原文，右中文译文。
- 混合文档：中文被翻译并进入双栏对照，英文按原版格式整行/全宽保留，不被重写、不复制到两侧。
- 含表格文档：真表格数量和维度尽量保留。
- 含目录文档：目录作为独立块保留或原样保留。

### 验收检查

- 输出不是全 `Normal`。
- 中文宋体、英文 Times New Roman、10 号、单倍行距。
- 非中英文内容不丢。
- 结构报告能说明哪些保住、哪些没保住。
- 高亮标记版能说明术语来自词典第几页或页码范围。

---

## 十、不能做的事

明确禁止：

- 不根据某个样例的固定段落号写逻辑。
- 不根据某个样例的固定标题文本写逻辑。
- 不根据某个样例的固定表格数量写逻辑。
- 不把目录、表格、章节名写死到程序里。
- 不为了跑通一个样例破坏通用文档处理能力。
- 不把 `词典.docx` 的某个固定表格编号、固定行号、固定词条写死为逻辑。
- 不伪造 Word 词典的物理页码。

所有规则必须来自：

- Word 结构
- 样式属性
- 段落语言检测
- 用户配置
- 通用表格/目录识别

---

## 十一、一句话结论

当前项目的问题不是流水线错了，而是输出层还没有形成“正式视觉版”的清晰架构，术语源也应从导出 Excel 切回原始 Word 词典。下一步应先拆 writer 策略、补 reader 结构、加段落级语言路由、统一字体行距，并新增 Word 词典 loader 与词典页码审计。这样既能解决当前格式不保真的问题，也不会把某个样例硬编码进程序。
