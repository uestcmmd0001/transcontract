# Transcontract Brainstorming Spec：中英互译对照 Word 助手

## 1. 共识摘要

本项目首版目标是开发一个本地命令行中英互译 Word 助手。用户输入一份 `.docx` Word 文档和一份 `.xlsx` 专业术语表，系统自动判断中英方向，调用 LLM 翻译，并生成固定“左英文、右中文”的中英对照 `.docx`。

中文输入时，左栏为英文译文，右栏为中文原文。英文输入时，左栏为英文原文，右栏为中文译文。

首版坚持 P0 克制：先交付可在本地可靠处理合同正文的 CLI 工具，不铺设 FastAPI、Web 页面、任务队列或多用户系统。系统必须具备真实 LLM 接入能力，同时测试体系使用 mock translator，避免被 API Key、网络或供应商状态阻塞。

样例文档只作为需求理解和测试夹具来源，严禁把合同号、公司名、段落数量、术语样例或任何样例正文硬编码进业务逻辑。

## 2. 当前资料与背景事实

项目目录：

```text
/Users/duananduo/Desktop/实习-文本比对需求/transcontract
```

当前资料：

- `测试文档_中文_前10页.docx`：中文输入样例，正文位于 `1x1` 表格单元格内。
- `LZL-主合同 中英.docx`：中英对照输出样例，主体呈左英文、右中文结构。
- `炼铁与储运专业词汇_整理版.xlsx`：术语表，约 4.2 万条，主要结构为英文术语、中文术语、专业分类。
- `codex计划书.md`：当前方案讨论沉淀。
- `claudecode计划书.md`：对照参考方案。

关键观察：

- Word 输入不能假设都是普通段落，必须能递归读取表格单元格里的段落。
- 输出应服务双语合同阅读，列顺序固定为左英文、右中文。
- 术语表规模较大，不能逐段朴素扫描所有术语。
- 合同文本含大量编号、引号、换行、金额、单位、变量和专有名词，JSON 输出与术语校验都需要容错。

## 3. 关键产品决策

| 决策点 | 共识 |
|--------|------|
| 首版形态 | 本地命令行 MVP |
| 输入格式 | P0 以 `.docx` 为主；`.doc` 自动转换放后续增强 |
| 输出格式 | `.docx` 中英两栏对照 |
| 列顺序 | 固定左英文、右中文 |
| LLM 接入 | P0 包含真实 LLM provider 接入能力 |
| 测试方式 | 自动化测试使用 mock translator，不依赖真实网络 |
| 表格边界 | P0 必须支持正文藏在 `1x1` 表格内；复杂表格允许降级 |
| 视觉验收 | P0 不把 LibreOffice/Windows Word 渲染设为硬门槛 |
| 日志隐私 | 本地开发默认保存 LLM 原始请求/响应；API Key 永不落盘 |
| 第三语言 | 俄文等第三语言首版不主动翻译，保持原样或跳过 |
| Web/API | P0 不做，P2 后再考虑 |

## 4. P0 范围

### 4.1 P0 必须包含

- CLI 输入 `.docx` 和 `.xlsx`。
- 自动判断中文输入或英文输入。
- 递归解析普通段落和表格单元格内段落，特别是 `1x1` 表格正文。
- 读取术语表，建立双向术语索引。
- 使用 Aho-Corasick 自动机匹配术语；依赖不可用时用纯 Python Trie 兜底。
- 对命中术语进行 prompt 注入。
- 接入真实 LLM provider：`openai`、`claudecode`、`qwen`。
- 支持 provider 的 URL、API Key、Model、Protocol 配置。
- 批量 JSON 翻译、JSON repair、拆批重试、单段纯文本回退。
- 译后术语一致性校验，必要时标记或补正。
- 输出固定左英文、右中文的 `.docx`。
- 生成 `runs/<run_id>/manifest.json`、阶段产物和 `run.log`。
- 支持 `--resume <run_id>` 和 `--from-stage <stage>`。
- 提供 `.env.example`、`requirements.txt`、`README.md`。
- 提供 mock translator 测试能力。

### 4.2 P0 不包含

- FastAPI、Web 页面、上传下载服务。
- 后台任务队列、多用户隔离、权限系统。
- `.doc` 自动转换的硬承诺。
- 复杂表格的版式精确保真。
- 页眉页脚、脚注、文本框、批注、修订痕迹的完整处理。
- run 级字体样式、粗体、斜体、局部格式逐字对齐。
- Windows Word 自动化验收。
- 翻译记忆库和术语库管理后台。

## 5. 目标架构

采用扁平 Python 包结构，避免 P0 过度工程化。

```text
transcontract/
  translator_app/
    __init__.py
    config.py
    models.py
    docx_reader.py
    lang_detect.py
    glossary.py
    chunker.py
    prompt.py
    json_repair.py
    term_verifier.py
    docx_writer.py
    artifacts.py
    pipeline.py
    translator/
      __init__.py
      base.py
      protocols.py
      openai_impl.py
      claudecode_impl.py
      qwen_impl.py
  cli.py
  tests/
    fixtures/
    test_docx_reader.py
    test_glossary.py
    test_lang_detect.py
    test_chunker.py
    test_json_repair.py
    test_term_verifier.py
    test_artifacts.py
    test_pipeline_small.py
  runs/
  cache/
  .env.example
  requirements.txt
  README.md
```

## 6. 模块边界

### 6.1 `config.py`

负责读取配置和环境变量，包括：

- `LLM_DEFAULT_PROVIDER`
- `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`OPENAI_MODEL`、`OPENAI_PROTOCOL`
- `CLAUDECODE_BASE_URL`、`CLAUDECODE_API_KEY`、`CLAUDECODE_MODEL`、`CLAUDECODE_PROTOCOL`
- `QWEN_BASE_URL`、`QWEN_API_KEY`、`QWEN_MODEL`、`QWEN_PROTOCOL`
- `LLM_TIMEOUT`、`LLM_MAX_CONCURRENCY`、`LLM_BATCH_SIZE`
- `SAVE_LLM_RAW_LOGS`、`MASK_SENSITIVE_LOGS`、`RUN_RETENTION_DAYS`
- `RUNS_DIR`、`CACHE_DIR`

API Key 只存在内存和环境变量中，不写入 manifest、日志、中间产物。

### 6.2 `models.py`

定义跨模块数据结构：

- `Block`：Word 解析后的结构块。
- `Segment`：可翻译文本段。
- `Term`：术语表条目。
- `TermHit`：某段文本命中的术语。
- `TranslationResult`：翻译结果。
- `StageStatus`：阶段状态。

所有结构需要能序列化为 JSON，用于 run 产物落盘。

### 6.3 `docx_reader.py`

职责是把 `.docx` 解析成有序 block：

- 遍历普通段落。
- 遍历表格、行、单元格、嵌套表格。
- 保留文档顺序。
- 对每个文本块分配稳定 ID。
- 记录样式名、位置路径、所在表格/单元格信息。

P0 必须支持正文藏在 `1x1` 表格单元格内的场景。不写死样例段落数。

### 6.4 `lang_detect.py`

职责是判断翻译方向：

- 统计 CJK 字符比例、英文字符/单词比例和其他字符比例。
- 输出 `zh_to_en` 或 `en_to_zh`。
- 混合文本按主语言决定方向。
- 俄文等第三语言不作为目标语言。

输出列顺序不由该模块决定，列顺序在 `docx_writer.py` 中固定为左英文、右中文。

### 6.5 `glossary.py`

职责是术语加载和匹配：

- 读取无表头或弱表头 Excel。
- 提取英文术语、中文术语、专业分类。
- 过滤空值和明显非法行。
- 建立双向术语条目。
- 英文侧做大小写、空格、连字符、常见粘连归一化。
- 使用 Aho-Corasick 自动机进行多模式匹配。
- 依赖不可用时使用纯 Python Trie。
- 同位置冲突时采用最长匹配。
- 输出低质量术语报告。
- 术语索引按词汇表文件 hash 和规则版本缓存到 `cache/`。

### 6.6 `chunker.py`

职责是把 block 转成可翻译 segment：

- 普通短段落保持一段一个 segment。
- 长段落按 token 或句子拆分，但保留原 block ID 关系。
- 空段落不送 LLM，但保留结构信息。
- 表格正文中的段落按文档顺序转为 segment。

### 6.7 `prompt.py`

职责是生成 prompt，不包含任何样例正文：

- 合同、工程、设备类文本使用正式书面语。
- 不增删法律含义。
- 保留编号、金额、日期、单位、变量、专有编号。
- 命中术语必须使用指定译法。
- 批量模式要求 JSON 输出。
- 单段回退模式只要求译文正文。

### 6.8 `json_repair.py`

职责是解析 LLM 的批量 JSON 结果：

- 去除 markdown code fence。
- 截取第一个 JSON 数组或对象。
- 尝试修复常见尾逗号、外层说明文字等问题。
- repair 失败时通知 pipeline 拆批。
- 单段失败时允许进入纯文本回退模式。

该模块不负责调用 LLM。

### 6.9 `translator/`

职责是 provider 和协议适配。

Provider：

- `openai`：中转站接入 OpenAI 模型。
- `claudecode`：中转站接入 ClaudeCode 相关模型或服务。
- `qwen`：本地或内网千问模型。

协议：

- `openai_compatible`
- `anthropic_native`
- `auto`

默认策略：

- `openai` 默认 `openai_compatible`。
- `qwen` 默认 `openai_compatible`。
- `claudecode` 默认 `auto`，启动时轻量探测；探测失败时按配置报错，不静默猜测。

上层 pipeline 只依赖统一接口，不直接处理供应商协议差异。

### 6.10 `term_verifier.py`

职责是译后术语校验：

- 根据 `TermHit` 检查目标译文是否落实指定译法。
- 中文术语按命中位置和最长匹配结果校验。
- 英文术语按 normalized form、大小写、空格、连字符和词边界校验。
- 避免简单 `contains` 导致的误判。
- 对冲突术语记录报告，不盲目字符串替换。
- 输出术语命中率、缺失术语、疑似误判、补正次数。

### 6.11 `docx_writer.py`

职责是生成输出 Word：

- 固定左英文、右中文。
- 普通段落按行对齐。
- 中文输入时英文译文在左，中文原文在右。
- 英文输入时英文原文在左，中文译文在右。
- 保留段落级样式和标题层级。
- P0 可将复杂表格降级为双栏段落行。

P0 不追求 run 级局部格式完全对齐。

### 6.12 `artifacts.py`

职责是 run 目录和中间产物管理：

- 创建 `runs/<run_id>/`。
- 写入 `manifest.json`。
- 写入阶段产物。
- 记录阶段状态：`pending`、`running`、`done`、`failed`、`skipped`。
- 管理 `run.log`。
- 提供 `--resume` 和 `--from-stage` 所需的阶段读取能力。

### 6.13 `pipeline.py`

职责是编排全流程：

```text
extract -> detect -> glossary_match -> chunk -> translate -> validate -> build_docx -> render_qa
```

pipeline 不应堆积底层细节，只负责阶段顺序、错误隔离、产物传递和回溯策略。

### 6.14 `cli.py`

本地命令行入口，建议参数：

```text
python cli.py \
  --input source.docx \
  --glossary terms.xlsx \
  --output output.docx \
  --provider openai \
  --protocol auto \
  --resume <run_id> \
  --from-stage translate
```

`--provider`、`--protocol` 可选；未指定时使用 `.env` 默认值。

## 7. 数据流

```mermaid
flowchart TD
    A["本地输入 DOCX + XLSX"] --> B["CLI"]
    B --> C["创建 run_id / manifest"]
    C --> D["DOCX 解析为 blocks"]
    D --> E["语言方向识别"]
    D --> F["分段为 segments"]
    A --> G["术语表加载"]
    G --> H["AC/Trie 术语匹配"]
    F --> H
    H --> I["Prompt 生成"]
    I --> J["LLM provider 翻译"]
    J --> K["JSON repair / 拆批 / 单段回退"]
    K --> L["术语校验与补正"]
    L --> M["双栏 DOCX 生成"]
    M --> N["可选渲染 QA"]
    N --> O["输出 DOCX + run 产物"]
```

## 8. 中间结果与回溯

每次运行创建独立目录：

```text
runs/
  <run_id>/
    manifest.json
    run.log
    input/
      source.docx
      glossary.xlsx
    01_extracted/
      blocks.json
      document_structure.json
    02_detect/
      direction.json
    03_glossary/
      normalized_terms.json
      term_hits.json
      low_quality_terms.json
    04_chunks/
      chunks.json
    05_translate/
      requests.jsonl
      responses.jsonl
      translations.jsonl
      failed_segments.json
    06_validate/
      verified.jsonl
      term_report.json
    07_output/
      bilingual.docx
      render_check.json
```

回溯规则：

- `--resume <run_id>`：跳过已完成阶段，从失败或未完成阶段继续。
- `--from-stage <stage>`：复用前置产物，从指定阶段重跑。
- 单段失败不终止整篇；失败段写入 `failed_segments.json`。
- 全局 `cache/` 按 `source_text + direction + matched_terms + prompt_version + provider + model` hash 复用翻译结果。

日志策略：

- 本地开发默认 `SAVE_LLM_RAW_LOGS=true`。
- API Key 永不写入 manifest、日志或中间产物。
- 后续 Web/多人版默认关闭 raw logs 或启用脱敏。

## 9. LLM Provider 规格

已知接入信息：

| Provider | 模型/服务 | Endpoint | Protocol 默认值 | Key 记录策略 |
|----------|-----------|----------|-----------------|--------------|
| `qwen` | `Qwen3.5-397B-A17B` | `http://192.168.48.114:4000/v1/chat/completions` | `openai_compatible` | 真实 Key 放 `.env`，文档只记录脱敏形式 |
| `openai` | GPT，经中转站接入 | `https://ai.lt4net.org/v1` | `openai_compatible` | 真实 Key 放 `.env`，文档只记录脱敏形式 |
| `claudecode` | Claude，经中转站接入 | `https://ai.lt4net.org/` | `auto` | 真实 Key 放 `.env`，文档只记录脱敏形式 |

当前已提供的 Key 只用于本机 `.env` 或密钥配置，不写入 spec、README、manifest、日志或中间结果。脱敏参考：

- `QWEN_API_KEY=sk-...Gh5Ij`
- `OPENAI_API_KEY=sk-...YpIig`
- `CLAUDECODE_API_KEY=sk-...9rhle`

P0 最开始优先用 `qwen` 做真实 LLM smoke 测试，终端必须支持显式指定 LLM：

```bash
python cli.py \
  --input source.docx \
  --glossary terms.xlsx \
  --output output.docx \
  --provider qwen \
  --protocol openai_compatible
```

配置示例：

```env
LLM_DEFAULT_PROVIDER=qwen

OPENAI_BASE_URL=https://ai.lt4net.org/v1
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_PROTOCOL=openai_compatible

CLAUDECODE_BASE_URL=https://ai.lt4net.org/
CLAUDECODE_API_KEY=
CLAUDECODE_MODEL=
CLAUDECODE_PROTOCOL=auto

QWEN_BASE_URL=http://192.168.48.114:4000/v1/chat/completions
QWEN_API_KEY=
QWEN_MODEL=Qwen3.5-397B-A17B
QWEN_PROTOCOL=openai_compatible

LLM_TIMEOUT=120
LLM_MAX_CONCURRENCY=3
LLM_BATCH_SIZE=8

SAVE_LLM_RAW_LOGS=true
MASK_SENSITIVE_LOGS=false
RUN_RETENTION_DAYS=30
```

验收要求：

- 三个 provider 均有独立配置项。
- `claudecode` 不假设协议，支持 `auto` 探测和显式指定。
- CLI 必须支持通过 `--provider qwen|openai|claudecode` 指定本次使用的 LLM。
- P0 默认真实 smoke 优先使用 `qwen`。
- provider、protocol、model、base URL host 写入 manifest。
- API Key 不写入任何产物。
- 自动化测试通过 mock translator，不需要真实 Key。
- P0 smoke 测试允许用真实 provider 翻译一小段文本。

## 10. 开发进度手册

### 阶段 0：项目骨架与配置

任务：

- 创建 `translator_app/`、`translator_app/translator/`、`cli.py`、`tests/`、`runs/`、`cache/`。
- 定义配置读取、provider 配置、协议配置、日志配置。
- 创建 `.env.example`。
- 定义核心数据模型。

验收标准：

- 无真实 API Key 的情况下可以运行基础 CLI help。
- `.env.example` 包含三个 provider 的 URL、API Key、Model、Protocol。
- API Key 不会被写入任何示例日志或 manifest。
- 数据模型可 JSON 序列化。

### 阶段 1：DOCX 解析与语言判向

任务：

- 实现 `docx_reader.py`。
- 实现 `lang_detect.py`。
- 对普通段落和表格单元格段落生成稳定 block ID。
- 覆盖输入样例的 `1x1` 表格正文场景。

验收标准：

- 能从样例输入中抽取非空正文段落。
- block 顺序符合文档阅读顺序。
- 每个 block 有 ID、文本、样式、位置路径。
- 中文样例判定为 `zh_to_en`。
- 不写死样例段落数量。

### 阶段 2：术语表加载与匹配

任务：

- 实现 Excel 术语读取。
- 实现英文/中文归一化。
- 实现 Aho-Corasick 匹配，或依赖不可用时 Trie 兜底。
- 实现最长匹配和低质量术语报告。
- 实现术语索引缓存。

验收标准：

- 能读取术语表三列数据。
- 4.2 万级术语匹配不会退化为明显卡顿的朴素逐项扫描。
- 同位置多术语命中时保留最长项。
- 输出 `term_hits.json` 和 `low_quality_terms.json`。
- 单测覆盖英文词边界和归一化匹配。

### 阶段 3：分段、Prompt 与 JSON 回退

任务：

- 实现 `chunker.py`。
- 实现 `prompt.py`。
- 实现 `json_repair.py`。
- 定义批量 JSON 翻译输入输出格式。
- 定义拆批和单段纯文本回退策略。

验收标准：

- segment 能追溯到原始 block。
- 空段落不送 LLM 但不丢结构。
- JSON repair 能处理 code fence、外层说明文字、尾逗号等常见问题。
- repair 失败时 pipeline 能拆批。
- 单段失败能进入纯文本回退并记录失败原因。

### 阶段 4：LLM Provider 接入

任务：

- 实现 `BaseTranslator`。
- 实现 OpenAI-compatible 协议适配。
- 实现 Anthropic-native 协议适配。
- 实现 `openai`、`claudecode`、`qwen` provider。
- 实现 `claudecode` 的 `auto` 协议探测。
- 实现 mock translator。

验收标准：

- mock translator 可跑通自动化测试。
- 三 provider 可通过配置选择。
- `--provider` 和 `--protocol` 可覆盖默认配置。
- 终端可显式指定 `--provider qwen` 并使用千问端点做小段 smoke。
- provider 响应统一转换为内部 `TranslationResult`。
- 真实 provider 可进行小段 smoke 翻译。
- manifest 记录 provider、protocol、model，不记录 API Key。

### 阶段 5：术语校验与补正

任务：

- 实现 `term_verifier.py`。
- 根据 `TermHit` 校验译文术语落实情况。
- 对英文译法使用 normalized form 和词边界校验。
- 对中文译法避免简单子串误判。
- 输出术语报告。

验收标准：

- 能识别缺失术语。
- 能降低短词误判。
- 能输出术语命中率、缺失项、冲突项、补正次数。
- 不进行盲目字符串替换。
- 缺失术语可触发补正或进入报告。

### 阶段 6：DOCX 双栏输出

任务：

- 实现 `docx_writer.py`。
- 固定输出左英文、右中文。
- 普通段落按行对齐。
- 支持中文输入和英文输入两种方向。
- 保留段落级样式和标题层级。
- 对复杂表格采用 P0 降级策略。

验收标准：

- 输出 `.docx` 可被 Word 或 LibreOffice 打开。
- 中文输入时左栏为英文译文，右栏为中文原文。
- 英文输入时左栏为英文原文，右栏为中文译文。
- 行数与可翻译段落基本对齐。
- 不出现空白输出文档。

### 阶段 7：Artifacts、Pipeline 与 CLI

任务：

- 实现 `artifacts.py`。
- 实现 `pipeline.py`。
- 实现 `cli.py`。
- 串联 extract、detect、glossary、chunk、translate、validate、build_docx、render_qa。
- 支持 `--resume` 和 `--from-stage`。
- 支持失败段隔离。

验收标准：

- 每次运行生成 `runs/<run_id>/`。
- `manifest.json` 记录阶段状态、文件 hash、provider、model、prompt version。
- `run.log` 存在。
- 从失败阶段可 resume。
- `--from-stage translate` 能复用前置解析和术语产物。
- 单段失败不会导致整篇任务完全丢失。

### 阶段 8：P0 集成验收

任务：

- 使用 mock translator 跑端到端测试。
- 使用真实 provider 跑小段 smoke。
- 使用样例输入和术语表跑完整流程。
- 生成 README 使用说明。

验收标准：

- CLI 能输入 docx + xlsx 并输出双栏 docx。
- `1x1` 表格正文样例能被处理。
- 输出固定左英右中。
- `term_report.json` 存在。
- `manifest.json` 不含 API Key。
- P0 真实 LLM smoke 优先使用千问 `Qwen3.5-397B-A17B`。
- mock translator 测试通过。
- 如果本机有 LibreOffice，则生成可选 render check；没有则不阻塞 P0。

## 11. 后续阶段

### P1：质量增强

目标：

- 提高术语补正可靠性。
- 提高 JSON repair 和回退稳定性。
- 加强 provider 协议探测。
- 优化输出 Word 的可读性。

验收：

- 复杂引号、换行、编号场景可稳定解析。
- provider 协议错误有明确错误信息。
- 失败段可单独重试。
- 输出样式接近正式合同阅读体验。

### P2：服务化与复杂表格

目标：

- 可选引入 FastAPI 和前端。
- 增强复杂表格、合并单元格和嵌套表格输出。
- 收紧多人使用下的日志和隐私策略。

验收：

- API 上传、查询、下载流程可用。
- 多用户文件隔离。
- Web/多人版默认关闭 raw LLM logs 或启用脱敏。
- 复杂表格有明确的保真策略。

### P3：生产增强

目标：

- `.doc` 自动转换。
- 页眉页脚、脚注、编号列表、文本框增强。
- 翻译记忆和术语库管理。
- Windows Word 验收链路。

验收：

- `.doc` 可转换并进入主流程。
- 关键 Word 元素不会被静默丢失。
- Windows Word 人工或自动验收流程明确。
- 翻译记忆可跨任务复用。

## 12. 验收总表

| 阶段 | 必须产物 | 核心验收 |
|------|----------|----------|
| 阶段 0 | 骨架、配置、模型、`.env.example` | CLI help 可用，配置完整，Key 不落盘 |
| 阶段 1 | `blocks.json`、`direction.json` | 普通段落和 `1x1` 表格正文可解析 |
| 阶段 2 | `term_hits.json`、`low_quality_terms.json` | 4.2 万术语可高效匹配 |
| 阶段 3 | chunks、JSON repair | 失败可拆批和单段回退 |
| 阶段 4 | 三 provider、mock translator | 真实 LLM 可 smoke，测试不依赖网络 |
| 阶段 5 | `term_report.json` | 术语缺失可识别，避免简单包含误判 |
| 阶段 6 | `bilingual.docx` | 固定左英右中，可打开，不空白 |
| 阶段 7 | `manifest.json`、`run.log` | resume/from-stage 可用 |
| 阶段 8 | README、端到端结果 | P0 可交付 |

## 13. 风险与默认处理

| 风险 | 默认处理 |
|------|----------|
| Word 结构复杂 | P0 支持普通段落和正文型表格，复杂表格降级 |
| JSON 输出不稳定 | repair、拆批、单段纯文本回退 |
| 术语误判 | 归一化、词边界、最长匹配、报告冲突 |
| LLM 网络不稳定 | 重试、失败段隔离、mock 测试 |
| Mac/Word 渲染差异 | P0 不以渲染为硬门槛，后续引入 Windows 验收 |
| 日志包含合同原文 | 本地默认保存用于追溯，API Key 永不落盘，后续 Web 默认脱敏 |
| 样例诱导硬编码 | 样例只做夹具，不进入业务逻辑 |

## 14. 最终共识

Transcontract 的首版不是一个大而全的文档平台，而是一个可靠、可追溯、可回溯的本地 Word 中英互译引擎。它优先解决四件事：

1. 正确抽取 Word 合同正文。
2. 使用术语表约束 LLM 翻译。
3. 生成固定左英右中的对照 Word。
4. 让每一步中间结果可追溯、失败可恢复。

在 P0 达到这些目标之前，不引入 Web 服务、复杂表格精确保真、生产级多用户能力或过重架构。
