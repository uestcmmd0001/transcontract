# Codex 计划书：中英互译对照 Word 翻译助手

## 1. 项目背景

项目目录：

```text
/Users/duananduo/Desktop/实习-文本比对需求/transcontract
```

当前资料包含三份文件：

- `测试文档_中文_前10页.docx`：中文输入样例。
- `LZL-主合同 中英.docx`：中英对照输出样例。
- `炼铁与储运专业词汇_整理版.xlsx`：专业术语表。

目标是开发一个通用中英互译助手：用户上传中文或英文 Word 文档，系统根据语言方向自动翻译，并生成中英两栏对照 Word。部分专业术语必须按给定词汇表翻译。样例文件只能用于抽象通用规则，严禁把任何样例内容硬编码进程序。

## 2. 样例观察

输入样例不是普通 Word 段落结构，而是一个 `1x1` 表格，正文都在单元格中。输出样例主体是一个 `1x2` 表格，左侧英文、右侧中文，后续还存在多语混排表格。

术语表 Excel 大约 4.2 万条，结构大致为：

```text
英文术语 | 中文术语 | 专业分类
```

因此系统不能只做简单的段落翻译，也不能只做“保留原格式替换原文”。核心能力应该是：解析 Word 结构、抽取可翻译文本、应用术语约束、生成中英对照版式。

## 3. 关键决策

| 决策点 | 选择 |
|--------|------|
| 首版形态 | 本地命令行 MVP，暂不实现 FastAPI、队列、Web 页面 |
| 输出列顺序 | 固定左英文、右中文；不采用“源文恒左、译文恒右” |
| 样式保留 | 首版保留段落级样式和标题层级，不追求 run 级粗体、斜体、局部格式逐字对齐 |
| 术语执行 | 相关术语注入 prompt + 译后精细校验 + 必要时补正 |
| 术语匹配性能 | 优先 Aho-Corasick 自动机，依赖不可用时使用纯 Python Trie 兜底 |
| LLM 接入 | `openai`、`claudecode`、`qwen` 三 provider，均通过 URL、API Key、Model 配置 |
| ClaudeCode 协议 | 不预设死，使用可配置 + 启动探测，支持 OpenAI-compatible 和 Anthropic-native |
| 俄文等第三语言 | 首版不主动翻译，保持原样或跳过 |

## 4. 推荐技术路线

推荐采用 Python-first、本地命令行优先的架构。首版围绕“本地翻 Word、生成对照 Word、可追溯、可回溯”交付，不铺设 Web 服务骨架。

选择 Python-first 的原因：

- Python 的 `python-docx`、`openpyxl`、OOXML 处理生态更适合 Word/Excel 解析。
- 翻译管线、术语匹配、批处理、校验逻辑用 Python 实现更直接。
- 后续如需 Web 页面，可以在核心引擎稳定后再接 FastAPI 或前端，不影响 P0 设计。

## 5. 技术方案

### 5.1 Word 解析层

使用 `python-docx` 读取 `.docx`，对 document body、tables、rows、cells、paragraphs 做递归遍历，统一抽象为结构化 block：

```python
Block {
    id: str
    type: "paragraph" | "table" | "cell" | "heading" | "list" | "empty"
    text: str
    style_hint: dict
    position_path: str
    children: list[Block]
}
```

这样无论输入正文是普通段落、表格单元格、嵌套表格，都可以进入统一翻译管线。

如果后续需要支持 `.doc` 文件，先用 LibreOffice 转 `.docx`，再进入同一流程。

### 5.2 语言方向识别

对全文抽样，统计中文字符、英文单词、俄文或其他字符比例。

推荐固定输出版式为：

```text
左栏：英文
右栏：中文
```

规则：

- 中文输入：左栏放英文译文，右栏放中文原文。
- 英文输入：左栏放英文原文，右栏放中文译文。

这样输出永远稳定，不随输入语言改变列顺序。

### 5.3 术语表模块

读取 Excel，建立双向术语库：

```python
Term {
    en: str
    zh: str
    category: str
    normalized_en: str
    normalized_zh: str
}
```

索引包括：

- 英文到中文。
- 中文到英文。
- normalized key。
- 可选：按专业分类过滤。

翻译每个 chunk 前，先从源文中检索命中术语，只把相关术语注入 prompt。不要把 4 万条术语全塞给模型。

术语匹配和性能方案：

- 优先使用 Aho-Corasick 自动机做多模式匹配，避免逐段遍历 4 万条术语的朴素扫描。
- 如果 `pyahocorasick` 等依赖不可用，使用纯 Python Trie 兜底。
- 同一位置多个术语命中时使用最长匹配，避免短词覆盖长词。
- 英文侧做大小写、连续空格、连字符、常见粘连问题的归一化。
- 中文侧以原词匹配为主，不做激进分词，避免误伤。
- 输出低质量术语报告，例如英文疑似粘连、空值、重复映射、一对多冲突。
- 术语索引可缓存，缓存 key 包含词汇表文件 hash 和归一化规则版本。

### 5.4 分段、批量翻译和 JSON 回退

按 Word block 进行分段。普通段落一段一个 block；长段落再按句子或 token 数切分，但必须保留原始 block id。

LLM 请求采用 JSON 输入输出，避免靠字符串顺序猜测：

```json
{
  "direction": "zh_to_en",
  "terms": [
    {
      "source": "气力输送",
      "target": "air conveyance"
    }
  ],
  "segments": [
    {
      "id": "p_001",
      "text": "..."
    }
  ]
}
```

模型输出：

```json
[
  {
    "id": "p_001",
    "translation": "..."
  }
]
```

合同文本里常见引号、换行、编号、特殊符号，模型输出 JSON 可能不稳定，所以必须配套回退策略：

- 首选批量 JSON 输出，按 `segment_id` 回填。
- JSON 解析失败时先做宽松解析和 JSON repair，例如剥离 markdown fence、截取首个 JSON 数组、修复尾逗号。
- repair 后仍失败，则将本批切成更小批次重试。
- 单段仍失败时，回退到纯文本翻译模式，只要求返回译文正文。
- 单段失败不拖垮整篇，失败信息写入 `manifest.json` 和阶段日志，可后续按 `segment_id` 重试。

### 5.5 Prompt 策略

核心要求：

- 忠实翻译，不增删法律含义。
- 合同、工程、设备类文本保持正式书面语。
- 数字、编号、单位、日期、金额、变量名、专有编号保持准确。
- 命中术语必须使用指定译法。
- 批量模式下输出合法 JSON，不输出解释；单段回退模式下只输出译文正文。

Prompt 不应包含任何样例合同内容，避免硬编码。

### 5.6 术语一致性校验

翻译完成后对每个 segment 做术语检查：

- 如果源文命中术语 A。
- 目标译文没有包含术语 A 的指定译法。
- 则进入二次修正。

二次修正 prompt 只处理失败 segment，并明确列出缺失术语。

校验不能只做简单字符串包含，需要降低假阳性和假阴性：

- 中文术语按源文命中位置、最长匹配结果和目标译法做对应校验。
- 英文术语按 normalized form 校验，处理大小写、空格、连字符差异。
- 英文目标译法尽量按词边界匹配，避免短词落在其他单词内部造成误判。
- 一段内多术语冲突时，记录冲突而不是盲目替换。
- 校验报告输出术语命中率、缺失术语、疑似误判、补正次数。

这一步比单纯 prompt 约束可靠，是专业术语落地的关键。

### 5.7 双栏 Word 生成

新建输出 Word，采用中英双栏表格结构。

推荐主体格式：

```text
┌──────────────────── English ────────────────────┬──────────────────── 中文 ────────────────────┐
│ translated English / source English              │ source Chinese / translated Chinese            │
└──────────────────────────────────────────────────┴───────────────────────────────────────────────┘
```

生成策略：

- 普通段落：每个源段落生成一行，两栏对应。
- 标题：保留标题层级，可加粗或使用 heading style。
- 空段落：保留必要间距，但避免输出大量空行。
- 原文简单表格：可以在双栏主表中放表格描述或拆成对应行。
- 原文复杂表格：优先保留表结构，在每个单元格内生成双语内容，或输出一份“英文表 + 中文表”的相邻结构。

首版建议先支持：

- 普通段落。
- `1x1` 表格内正文。
- 基础表格文本。
- 段落级样式和标题层级。

复杂表格作为第二阶段增强。

### 5.8 QA 与日志

输出 `.docx` 后用 LibreOffice 渲染为 PDF/PNG 做 QA，检查：

- 是否空白。
- 是否严重溢出。
- 表格是否超页宽。
- 是否存在未翻译段落。
- 术语命中和替换情况。

同时生成机器可读日志：

```json
{
  "input_file": "...",
  "direction": "zh_to_en",
  "segment_count": 123,
  "term_hit_count": 45,
  "term_violation_count": 0,
  "failed_segments": []
}
```

用户最终拿到 `.docx`，日志用于开发调试和质量追踪。

### 5.9 中间结果追溯与阶段性回溯

建议把“可追溯”和“可回溯重跑”作为核心能力设计进去。每次翻译任务生成一个独立 `run_id`，每个阶段都落盘中间产物和状态清单。

推荐目录结构：

```text
runs/
  20260622_093000_xxx/
    manifest.json
    input/
      source.docx
      glossary.xlsx
    01_extracted/
      blocks.json
      document_structure.json
      language_detect.json
    02_glossary/
      normalized_terms.json
      term_hits.json
    03_chunks/
      chunks.json
    04_translation/
      requests.jsonl
      responses.jsonl
      translations.json
    05_validation/
      term_validation_report.json
      retry_segments.json
    06_output/
      bilingual.docx
      render_check.json
    run.log
```

这样可以追溯：

- 原文被拆成了哪些 block。
- 每个 block 对应哪个 chunk。
- 每个 chunk 命中了哪些术语。
- 发给 LLM 的请求是什么。
- LLM 返回了什么。
- 哪些段落触发了术语校验失败。
- 哪些段落做了二次修正。
- 最终 Word 的每一行来自哪个原始 block。

阶段性回溯建议按以下流水线执行：

```text
extract -> glossary_match -> chunk -> translate -> validate -> build_docx -> render_qa
```

如果某一步失败，可以从最近成功阶段继续。例如：

- 术语表更新了：从 `glossary_match` 重新跑。
- Prompt 改了：从 `translate` 重新跑。
- 只是输出样式不满意：只从 `build_docx` 重新跑。
- 某些段落翻译不好：只重跑指定 `segment_id`。
- LLM 中途失败：跳过已有成功 `segment_id`，断点续跑。

关键机制：

- `manifest.json`：记录每个阶段输入输出、文件 hash、模型名、prompt 版本、术语表版本、时间戳、状态。
- `segment_id` 全链路绑定：从 Word 解析开始生成稳定 ID，后面术语命中、翻译、校验、输出都带这个 ID。
- 缓存与重跑策略：对 `source_text + direction + matched_terms + prompt_version + model` 做 hash，相同内容不重复调用模型。
- CLI 支持 `--resume <run_id>` 从上次中断处续跑。
- CLI 支持 `--from-stage <stage>` 从指定阶段重跑，前置阶段复用已落盘产物。
- 全局 `cache/` 跨 run 复用未变化段落，降低 token 成本。

隐私和安全注意事项：

- `requests.jsonl` 和 `responses.jsonl` 会包含合同原文，默认只保存在本地任务目录中。
- Web 版本可增加配置控制是否保留原始 LLM 请求和响应。
- 可按保留天数清理历史任务。

建议配置项：

```env
SAVE_LLM_RAW_LOGS=true
MASK_SENSITIVE_LOGS=false
RUN_RETENTION_DAYS=30
```

## 6. 推荐架构

```text
transcontract/
  translator_app/
    __init__.py
    config.py                # provider、协议、并发、缓存、run 根目录
    models.py                # Block、Term、Segment、TranslationResult
    docx_reader.py           # 递归解析 Word，支持正文藏在 1x1 表格内
    lang_detect.py           # 中文/英文方向识别
    glossary.py              # Excel 术语加载、归一化、AC/Trie 匹配、缓存
    chunker.py               # 分段合批
    prompt.py                # Prompt 模板，不包含样例内容
    json_repair.py           # 宽松解析、JSON repair、纯文本回退辅助
    term_verifier.py         # 词边界/归一化术语校验和补正
    docx_writer.py           # 固定左英右中双栏 Word 输出
    artifacts.py             # run 目录、manifest、阶段产物读写
    pipeline.py              # 阶段编排、断点续跑、单段失败隔离
    translator/
      __init__.py            # provider factory
      base.py                # BaseTranslator、重试、限流、缓存公共能力
      protocols.py           # OpenAI-compatible / Anthropic-native 协议适配
      openai_impl.py         # OpenAI 中转站
      claudecode_impl.py     # ClaudeCode 中转站，可配置/探测协议
      qwen_impl.py           # 千问本地模型
  cli.py                     # 本地命令行入口
  tests/
    fixtures/
    test_glossary.py
    test_docx_reader.py
    test_lang_detect.py
    test_chunker.py
    test_json_repair.py
    test_term_verifier.py
    test_artifacts.py
    test_pipeline_small.py
  runs/                      # 每次运行的中间结果与产物
  cache/                     # 跨 run 翻译缓存
  .env.example               # 三 provider 的 URL/API Key/Model/Protocol 模板
  requirements.txt
  README.md
```

首版不创建 `app/api/routes.py`、任务队列或 Web 服务骨架；Web/API 只作为 P2 后续方向。

## 7. 数据流

```mermaid
flowchart TD
    A["本地输入 Word + 术语表"] --> B["CLI 入口"]
    B --> C["文件预处理 docx"]
    C --> D["DOCX 结构解析"]
    D --> E["语言方向识别"]
    E --> F["Block 分段与 ID 绑定"]
    A --> G["术语表读取与索引"]
    G --> H["AC/Trie 相关术语检索"]
    F --> H
    H --> I["LLM 批量翻译"]
    I --> R["JSON repair / 单段回退"]
    R --> J["术语一致性校验"]
    J -->|不通过| I
    J --> K["双栏 DOCX 生成"]
    K --> L["渲染 QA 与日志"]
    L --> M["下载中英对照 Word"]
    B --> N["run_id / manifest 阶段状态"]
    D --> N
    H --> N
    I --> N
    K --> N
```

## 8. LLM 调用设计

LLM 参与部分保留三个接口，分别是 `openai`、`claudecode` 和 `qwen`。三者都通过 `url + api key + model` 接入，但在系统内部统一成同一个翻译接口，避免业务流程绑定某个具体模型或供应商。

三类 provider：

- `openai`：通过中转站 URL 和 API Key 接入 OpenAI 模型。
- `claudecode`：通过中转站 URL 和 API Key 接入 Claude Code 相关模型或服务。
- `qwen`：千问本地模型，同样通过本地或内网 URL 和 API Key 接入。

协议层设计：

- `openai` 默认 `openai_compatible`。
- `qwen` 默认 `openai_compatible`，可配置覆盖。
- `claudecode` 默认 `auto`，启动时轻量探测；探测失败时按配置明确报错，不静默猜测。
- 支持协议值：`auto`、`openai_compatible`、`anthropic_native`。
- provider 负责把不同协议响应转换成内部 `TranslationResult`，上层管线不感知协议差异。

统一接口：

```python
class LLMClient:
    def translate_segments(
        self,
        segments: list[Segment],
        direction: Literal["zh_to_en", "en_to_zh"],
        terms: list[Term],
        provider: Literal["openai", "claudecode", "qwen"] | None = None,
        protocol: Literal["auto", "openai_compatible", "anthropic_native"] | None = None
    ) -> list[TranslationResult]:
        ...
```

配置建议：

```env
LLM_DEFAULT_PROVIDER=openai

OPENAI_BASE_URL=
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_PROTOCOL=openai_compatible

CLAUDECODE_BASE_URL=
CLAUDECODE_API_KEY=
CLAUDECODE_MODEL=
CLAUDECODE_PROTOCOL=auto

QWEN_BASE_URL=
QWEN_API_KEY=
QWEN_MODEL=
QWEN_PROTOCOL=openai_compatible

LLM_TIMEOUT=
LLM_MAX_CONCURRENCY=
LLM_BATCH_SIZE=
```

运行时选择策略：

- 默认使用 `LLM_DEFAULT_PROVIDER`。
- 命令行可显式指定 `--provider` 和 `--protocol`。
- 每次任务要把实际使用的 provider、protocol、base_url host、model、prompt version 写入 `manifest.json`，方便追溯。
- `api key` 只从环境变量或密钥配置读取，不写入日志、manifest 或中间结果。
- 三个 provider 的请求和响应在进入翻译管线前统一转换成内部格式，后续 chunk、术语注入、JSON 解析、术语校验和重试逻辑保持一致。

## 9. 阶段拆分

### P0：命令行 MVP

- 输入 docx + xlsx。
- 支持中文/英文方向识别。
- 支持术语表读取、归一化、AC/Trie 命中。
- 支持普通段落、`1x1` 表格正文。
- 输出固定左英右中 `.docx`。
- 有基础日志、`run_id`、`manifest.json` 和关键中间结果落盘。
- 支持 `.env.example`、`--resume`、`--from-stage`。
- 使用 mock translator 完成本地测试，不依赖真实 LLM 网络。

### P1：质量增强

- 术语一致性二次修正。
- 批量并发、失败重试、断点续跑。
- 支持从指定阶段重跑。
- 支持按 `segment_id` 重跑局部翻译。
- JSON repair、批次缩小、单段纯文本回退。
- provider 协议探测和差异适配。
- 更好的 Word 样式。
- 渲染 QA。
- 单元测试覆盖核心模块。

### P2：Web 服务

- FastAPI 上传接口。
- 任务队列。
- 下载结果。
- 前端上传页面。
- 多用户文件隔离。

### P3：复杂 Word 支持

- 复杂表格双语化。
- 页眉页脚、脚注、编号列表。
- 图片/文本框附近说明。
- `.doc` 自动转换。
- 翻译记忆和术语库管理。

## 10. 测试策略

- 测试中使用 mock translator，不依赖真实网络和真实 API Key。
- 样例文档只作为测试夹具来源，不硬编码，不直接移动原始资料；需要时复制或引用到 `tests/fixtures/`。
- 不对具体译文措辞做脆弱断言，只断言结构完整性、术语约束、可追溯产物和输出文件可生成。
- 单测覆盖 Word 结构展开、`1x1` 表格单元格正文读取、语言判向、术语 AC/Trie 匹配、英文词边界校验、JSON repair/回退、provider 协议选择、manifest 阶段状态。
- 集成测试覆盖样例输入生成左英右中的双栏 Word，行级对齐，术语命中率报告存在，失败段可隔离重试，`--resume` 和 `--from-stage` 能复用前置产物。

## 11. 关键风险

### 11.1 Word 结构复杂

尤其是表格、嵌套表格、页眉页脚、文本框。首版要明确支持边界。

### 11.2 术语约束不能只靠 Prompt

必须有“术语命中 -> 翻译 -> 校验 -> 二次修正”的闭环。

### 11.3 长文翻译成本和稳定性

需要 chunk、并发、缓存、重试、JSON 解析修复。

### 11.4 JSON 输出脆弱

合同文本中大量引号、换行、编号、特殊符号会让 JSON 输出不稳定，必须有 repair、拆批、单段回退和失败隔离。

### 11.5 术语校验误判

简单包含判断会误判，尤其是短英文术语、中文子串、多词边界。必须引入归一化、词边界和最长匹配语义。

### 11.6 双栏版式可能导致页面变长

这是对照文档的合理代价。首版应优先保证内容正确和可读。

### 11.7 样例中存在中英俄三语内容

当前需求是中英互译，俄文等第三语言建议首版保持原样或按配置跳过，不主动翻译。

## 12. 推荐结论

建议采用 Python 核心翻译引擎 + 三接口 LLM Provider + Excel 术语索引 + DOCX 双栏生成。

不要硬套开源项目，也不要使用“一次把全文扔给模型”的方式。应该把系统设计成可测试、可审计、可扩展的文档翻译流水线。

首版目标必须克制：先用本地命令行把中文/英文合同正文可靠生成左英右中的对照 Word，并让术语表强约束、追溯回溯、provider 接入和失败隔离可验证。复杂表格、高级格式、`.doc` 自动转换和 Web 服务作为后续迭代。
