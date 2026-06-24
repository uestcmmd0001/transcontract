# Transcontract 开发进度记录

## 当前状态

当前已完成 P0 的可运行骨架、核心失败恢复能力、全量术语索引缓存、阶段级 resume/from-stage 复用：本地 CLI、mock 端到端流程、真实 qwen 小范围 smoke、核心模块基础能力、run 中间产物落盘和测试体系。

本轮开发显式采用 TDD 流程：每个核心能力先写失败测试，确认失败原因正确后，再写最小实现让测试通过。

## 已实现能力

### 项目骨架

- `translator_app/` 核心包。
- `translator_app/translator/` LLM provider 包。
- `cli.py` 本地命令行入口。
- `.env.example` 三 provider 配置模板。
- `requirements.txt`。
- `README.md`。
- `tests/` 自动化测试。

### 核心模块

- `config.py`：读取 provider、协议、并发、日志、run/cache 配置；safe dict 不包含 API Key。
- `models.py`：定义 `Block`、`Segment`、`Term`、`TermHit`、`TranslationResult`。
- `docx_reader.py`：递归读取普通段落和表格单元格段落，支持当前样例的 `1x1` 表格正文。
- `lang_detect.py`：基于 CJK/Latin 字符比例判断 `zh_to_en` 或 `en_to_zh`。
- `glossary.py`：术语归一化、默认全量 Excel 读取、纯 Python Trie 索引、最长匹配、英文词边界匹配、按文件 hash 和规则版本生成 JSON 缓存。
- `chunker.py`：将非空 block 转为可追溯 segment。
- `json_repair.py`：解析 markdown fence、外层说明文字、常见尾逗号。
- `term_verifier.py`：术语缺失报告，英文目标译法按词边界校验。
- `docx_writer.py`：生成固定左英文、右中文的双栏 Word。
- `artifacts.py`：创建 `runs/<run_id>/`、写 manifest、记录阶段状态和 provider safe 信息，支持 JSON/JSONL 阶段产物读写。
- `pipeline.py`：串联解析、判向、分段、术语匹配、mock 翻译、术语校验、双栏输出和产物落盘；支持 `resume` 根据失败阶段自动续跑，支持 `from_stage` 复用前序阶段产物。

### LLM Provider 当前状态

- 已有 `MockTranslator`，用于自动化测试和本地端到端验证。
- 已有 provider factory，支持 provider 名称：`mock`、`qwen`、`openai`、`claudecode`。
- 已有 OpenAI-compatible 请求构造函数，能使用配置中的完整 endpoint，不会重复拼接 `/v1/chat/completions`。
- 已实现 OpenAI-compatible HTTP 调用，支持注入式 HTTP client 测试。
- 已实现单段非 JSON 响应的纯文本回退。
- 已实现多段 JSON 解析失败后的逐段拆分重试。
- 已实现单段 HTTP 异常失败隔离，失败结果写入 `failed_segments.json`。
- 已完成千问 `Qwen3.5-397B-A17B` 小段真实 smoke，输入 `合同价格` 返回 `Contract Price`。
- 已完成千问文档级前 3 段 smoke，输出 Word 左英右中且无失败段。

## 当前 CLI 用法

mock 端到端：

```bash
python3 cli.py \
  --input 测试文档_中文_前10页.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output output.docx \
  --provider mock
```

真实千问 smoke 的目标命令：

```bash
python3 cli.py \
  --input 测试文档_中文_前10页.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output output.docx \
  --provider qwen \
  --protocol openai_compatible
```

注意：真实 provider 调用需要在本机环境变量或 `.env` 中提供 API Key，禁止把 Key 写入源码、README、manifest 或 run 产物。

## 当前测试

运行全部测试：

```bash
python3 -m unittest discover -s tests
```

当前结果：

```text
Ran 57 tests
OK
```

已覆盖测试：

- 项目骨架和 `.env.example`。
- 配置读取和 API Key 不落盘。
- 数据模型 JSON 序列化。
- 语言判向。
- DOCX 普通段落和 `1x1` 表格正文解析。
- 术语最长匹配、英文归一化、词边界。
- chunk 生成和 block 追溯。
- JSON repair。
- 术语校验。
- artifacts/manifest。
- DOCX 双栏输出。
- provider factory、mock translator 和真实 provider HTTP 调用解析。
- OpenAI-compatible 请求构造。
- 单段纯文本回退。
- 多段拆批重试。
- 单段失败隔离和 `failed_segments.json`。
- pipeline mock 端到端。
- `resume/from-stage` 阶段级复用：`extract`、`detect`、`chunk`、`glossary`、`translate`、`validate` 可按阶段读取旧产物，缺失前置产物会明确失败。
- `--max-segments` smoke 限制。
- CLI help 和 mock 端到端。
- 术语默认全量加载、缓存 key 内容变更、缓存文件复用、Windows 安全文件名。
- pipeline 使用全局 `CACHE_DIR` 写入术语缓存，测试中隔离缓存目录，避免污染项目根目录。

## 已验证的 mock 端到端结果

执行命令：

```bash
python3 cli.py \
  --input 测试文档_中文_前10页.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output /tmp/transcontract_mock_output.docx \
  --provider mock \
  --runs-dir /tmp/transcontract_runs
```

验证结果：

- 输出 Word 可打开。
- 输出 Word 有 1 个双列表格。
- 表头为 `English | 中文`。
- 当前样例输出约 164 行。
- 第一行内容为左侧 mock 英文译文、右侧中文原文。
- run 产物包含：
  - `manifest.json`
  - `run.log`
  - `01_extracted/blocks.json`
  - `02_detect/direction.json`
  - `03_glossary/term_hits.json`
  - `04_chunks/chunks.json`
  - `05_translate/translations.jsonl`
  - `06_validate/term_report.json`
  - `07_output/bilingual.docx`
- 扫描 run 产物未发现 API Key。

## 本轮新增进展

- 移除 `load_glossary()` 默认 5000 条限制，默认读取完整词汇表；仍保留 `limit` 参数用于 smoke 或小样本调试。
- 增加 `glossary_cache_key()`，按术语表文件内容 hash 和 `GLOSSARY_RULE_VERSION` 生成缓存 key，文件名使用 Windows 友好的下划线格式。
- 增加 `cache/glossary/<cache_key>.json` 缓存能力；pipeline 通过 `CACHE_DIR` 配置复用全局术语缓存。
- `Glossary` 初始化时构建纯 Python Trie matcher，当前 `matcher_name="trie"`；后续可在同一层替换或升级为 Aho-Corasick 依赖。
- `from_stage=translate` 会复用 `blocks.json`、`direction.json`、`chunks.json`、`term_hits.json`，不重写前置产物。
- `from_stage=validate` 会复用 `translations.jsonl`，不重新调用 LLM。
- `from_stage=output` 会复用 `term_report.json`，只重建输出 Word。
- `resume=<run_id>` 不带 `from_stage` 时，会读取 manifest 中第一个 `failed` 阶段，并从该阶段继续。
- 阶段产物缺失时通过 `FileNotFoundError: Missing required artifact` 明确报错，避免静默重跑错误阶段。

## 当前限制

- 术语匹配已具备 Trie 索引和缓存，但尚未接入第三方 Aho-Corasick 库；当前性能较朴素全表扫描更稳，后续仍可压测 4.2 万术语和长文档。
- `translations.jsonl` 已按 JSONL 写入；其他阶段产物为 JSON。
- qwen 文档级 smoke 已验证前 3 段；前 10 段和完整文档尚未验证。
- DOCX 输出为基础双列表格，尚未做正式合同级排版优化。
- 复杂表格目前按 P0 允许降级，尚未做保真输出。
- LibreOffice/Windows Word 渲染 QA 尚未自动化。

## 下一步建议

继续使用 TDD，每一项先写失败测试再实现。

推荐顺序：

1. 做更大范围千问文档级 smoke。
   - 从前 3 段扩展到前 10 段。
   - 确认输出 Word 可打开。
   - 确认 manifest 和 run 产物不含 API Key。

2. 增强 DOCX 输出样式。
   - 设置列宽、字体、表格样式。
   - 保持左英右中和行级对齐不变。

3. 术语性能压测和低质量术语报告。
   - 用完整词汇表和样例文档记录加载时间、缓存命中时间、匹配时间。
   - 增加空值、重复映射、一对多冲突、疑似英文粘连报告。

4. 完善 manifest 阶段时间字段。
   - 当前记录阶段状态；后续可增加 start/end 时间和产物路径列表。

## 文件清单

核心代码：

```text
translator_app/__init__.py
translator_app/artifacts.py
translator_app/chunker.py
translator_app/config.py
translator_app/docx_reader.py
translator_app/docx_writer.py
translator_app/glossary.py
translator_app/json_repair.py
translator_app/lang_detect.py
translator_app/models.py
translator_app/pipeline.py
translator_app/term_verifier.py
translator_app/translator/__init__.py
translator_app/translator/base.py
translator_app/translator/protocols.py
cli.py
```

测试：

```text
tests/test_artifacts.py
tests/test_chunker.py
tests/test_cli.py
tests/test_config_and_models.py
tests/test_docx_reader.py
tests/test_docx_writer.py
tests/test_glossary.py
tests/test_json_repair.py
tests/test_lang_detect.py
tests/test_pipeline_small.py
tests/test_project_skeleton.py
tests/test_protocols.py
tests/test_term_verifier.py
tests/test_translator.py
```

文档：

```text
brainstorming-transcontract.md
codex计划书.md
claudecode计划书.md
README.md
requirements.txt
.env.example
```

## p0codex初步写版

### 登记时间

2026-06-22

### 本阶段定位

本阶段是 Codex 对 P0 的初步代码实现版本，目标是把前期讨论的“本地命令行 Word 中英互译助手”落成可运行、可测试、可追溯的基础版本。首版保持克制，不引入 Web/API/队列服务，优先打通 `.docx + .xlsx 术语表 -> 左英文右中文双栏 Word -> runs 中间产物` 的闭环。

### 已完成代码能力

- 建立 `translator_app/` 核心包和 `cli.py` 命令行入口。
- 实现 Word 读取：支持普通段落和表格单元格内正文递归提取，当前样例中的 `1x1` 表格正文可被解析。
- 实现语言判向：根据 CJK/Latin 比例判断 `zh_to_en` 或 `en_to_zh`。
- 实现分段模型：将可追溯 `Block` 转为 `Segment`，保留 block/segment 关系。
- 实现双栏 Word 输出：固定左英文、右中文；中文输入时左译文英文右原文中文，英文输入时左原文英文右译文中文。
- 实现术语表加载与匹配：默认全量读取 Excel 术语表，不再默认限制 5000 条。
- 实现术语索引：当前使用纯 Python Trie matcher，支持中文最长匹配、英文大小写/空格/连字符归一化和词边界判断。
- 实现术语缓存：按术语表文件内容 hash + 规则版本生成 Windows 友好的缓存 key，支持 `CACHE_DIR/glossary/*.json` 复用。
- 实现 LLM provider 基础层：支持 `mock`、`qwen`、`openai`、`claudecode` provider 名称；OpenAI-compatible HTTP 调用已可用。
- 实现 JSON repair 和失败恢复：支持 markdown fence、外层说明文字、常见尾逗号、多段 JSON 解析失败后拆分重试、单段纯文本回退。
- 实现失败段隔离：单段异常不会中断整篇，失败结果写入 `failed_segments.json`。
- 实现术语校验报告：输出 `term_report.json`，英文目标译法按归一化和词边界校验。
- 实现 run 追溯目录：生成 `manifest.json`、`run.log`、各阶段 JSON/JSONL 产物和最终 `bilingual.docx`。
- 实现阶段性回溯：`from_stage=translate` 可复用解析、判向、分段、术语命中产物；`from_stage=validate` 可复用翻译产物；`from_stage=output` 可复用校验报告。
- 实现断点续跑：`resume=<run_id>` 不指定 `from_stage` 时，会读取 manifest 中第一个 `failed` 阶段并从该阶段继续。
- 实现缺失产物保护：要求复用的前置阶段产物缺失时，明确抛出 `Missing required artifact`，不静默重跑。

### 已完成测试与验证

- 使用 `superpowers:test-driven-development` 思路推进：新增行为先写失败测试，确认 RED 后再写最小实现转 GREEN。
- 当前自动化测试覆盖 51 个用例，命令为：

```bash
python3 -m unittest discover -s tests
```

当前结果：

```text
Ran 51 tests
OK
```

- 已覆盖测试范围：
  - 配置读取和 API Key 不落盘。
  - 数据模型序列化。
  - DOCX 读取。
  - 语言判向。
  - 分段追溯。
  - 术语全量加载、缓存 key、缓存复用、Trie 匹配、英文词边界。
  - JSON repair。
  - provider factory 和 OpenAI-compatible 请求构造。
  - HTTP 翻译解析、拆批重试、单段回退、失败隔离。
  - pipeline mock 端到端。
  - `resume/from-stage` 阶段级复用。
  - CLI help 和 mock provider 运行。

### 已完成 smoke

- mock 端到端已验证：可从样例中文 Word 和术语表生成左英文、右中文的双栏 Word。
- qwen 小范围真实调用已验证：单段 `合同价格` 能返回英文译文。
- qwen 文档级前 3 段真实 smoke 已验证：可生成 Word，输出行保持左英文右中文。

### 当前仍未完成或待增强

- qwen 前 10 段和完整文档级真实 smoke 尚未完成。
- DOCX 输出样式仍较基础，尚未做正式合同级列宽、字体、边距、表头样式优化。
- 复杂表格目前按 P0 降级处理，尚未做结构保真输出。
- 术语低质量报告尚未完成，包括空值、重复映射、一对多冲突、疑似英文粘连。
- 术语索引当前为 Trie，尚未接入第三方 Aho-Corasick 库；后续需要基于完整 4.2 万术语表做性能压测。
- manifest 已记录阶段状态，但阶段开始/结束时间、产物路径清单仍可继续细化。
- LibreOffice/Windows Word 渲染 QA 尚未自动化。

### 安全与边界

- API Key 不写入源码、README、manifest、run 产物或测试。
- 自动化测试使用 mock translator，不依赖真实 LLM 网络。
- 真实 provider 调用通过环境变量或 `.env` 注入 key。
- P0 仍保持本地命令行优先，不引入 Web 服务骨架。

## p0codex第一批评审修复

### 登记时间

2026-06-22

### 本阶段定位

本阶段根据代码评审反馈，优先修复真实 LLM 长文档运行的阻塞问题。仍按 TDD 推进，每个行为先写失败测试，再实现最小修复。

### 已完成修复

- OpenAI-compatible 请求中的 user message 已从 Python `str(dict)` 改为合法 JSON 字符串，使用 `json.dumps(..., ensure_ascii=False)`，模型收到的 payload 不再是 Python repr。
- 响应结构异常已纳入失败隔离：服务返回 `{"error": ...}` 或缺少 `choices/message/content` 时，不再让整个 pipeline 直接崩溃；单段会记录 failed，多段会按现有逻辑拆到单段隔离。
- `HttpTranslator` 已支持 `batch_size`，初始请求会按批次串行发送，不再把整篇文档一次性塞进一个请求。
- `create_translator()` 已把 `LLM_BATCH_SIZE` 和 `LLM_TIMEOUT` 从配置传入真实 HTTP translator，CLI 真实 provider 运行时配置不再是死配置。
- 非 ASCII API Key 仍保持提前失败，避免 header 编码错误被吞成空译文。

### 新增测试

- `test_openai_compatible_user_message_is_valid_json`
- `test_http_translator_isolates_malformed_response_as_segment_failure`
- `test_http_translator_sends_initial_requests_in_configured_batches`
- `test_factory_passes_configured_batch_size_to_http_translator`

当前自动化测试：

```text
Ran 57 tests
OK
```

### 仍未进入本批的评审项

- `LLM_MAX_CONCURRENCY` 并发执行、速率限制、指数退避重试已实现；后续仍可补充更细的速率窗口限制。
- 翻译缓存 `cache/translations/` 已实现；后续可补充命中统计和失效策略。
- `prompt.py`、`prompt_version` 和完整合同翻译约束已实现；后续可继续细化术语补正专用 prompt。
- 术语 verify→correct 二次补正闭环已接入真实 pipeline；后续可补全更强的 correction prompt。
- Anthropic-native 协议尚未真正实现；`claudecode` 的 `auto` 已改为 fail-closed，必须显式指定协议。
- manifest 阶段起止时间、完整生命周期字段仍可继续细化；当前已记录 updated_at 和 artifact hash。

## p0codex第二批评审修复

### 登记时间

2026-06-22

### 本阶段定位

本阶段继续处理 code review 剩余项，重点补齐真实 LLM 长文档运行、跨 run 复用、术语闭环和追溯能力。仍使用 TDD，小步 RED/GREEN 推进。

### 已完成修复

- 新增 `translator_app/prompt.py`，包含 `PROMPT_VERSION` 和通用合同翻译 system prompt。prompt 强调术语必须遵守、编号/数字/日期/金额/单位保真、正式合同语体、只返回 JSON。
- OpenAI-compatible 请求 payload 已包含 `prompt_version`，后续可参与翻译缓存键和追溯记录。
- 新增 `translator_app/translation_cache.py`，按 segment 内容、方向、术语指纹、prompt_version、model 生成 SHA256 缓存键。
- `HttpTranslator` 已接入 `cache/translations/`：命中缓存时跳过 HTTP；成功翻译写入缓存；失败结果不缓存。
- `create_translator()` 已把 `CACHE_DIR` 传给真实 HTTP translator，支持跨 run 翻译缓存复用。
- `HttpTranslator` 已支持 `max_retries` 和指数退避参数；临时 HTTP 异常可重试后成功。
- `HttpTranslator` 已支持 `max_concurrency`，批次级并发执行；`create_translator()` 已接入 `LLM_MAX_CONCURRENCY`。
- 新增术语补正函数 `correct_missing_terms()`：校验发现缺失术语后，如果 translator 提供 `correct_terms()`，会调用补正并重新校验。
- pipeline 已接入 verify→correct：补正成功后回写 `translations.jsonl`，`term_report.json` 记录 `correction_count`。
- manifest 追溯增强：`update_stage()` 记录 `updated_at`；`write_json/write_jsonl/record_artifact()` 记录阶段产物路径和 SHA256。
- pipeline 已将主要阶段产物登记到 manifest，包括 extracted/detect/chunk/glossary/translate/validate/output。
- DOCX 输出样式增强：表头加粗、列宽固定、正文基础字号和段后距设置。
- 新增协议分派入口 `build_request()`：`openai_compatible/auto` 走 OpenAI-compatible；`anthropic_native` 当前明确抛 `NotImplementedError`，避免误用 OpenAI 请求格式静默失败。

### 新增测试覆盖

- versioned prompt 和合法 JSON payload。
- 翻译缓存 key、缓存读写、HTTP cache hit 跳过请求。
- batch retry、`LLM_MAX_CONCURRENCY` 并发限制、factory 配置传递。
- 术语补正函数和 pipeline verify→correct 闭环。
- manifest artifact path/hash 记录。
- DOCX 表头样式和列宽。
- protocol dispatch 对 anthropic_native 的明确拒绝。

当前自动化测试：

```text
Ran 70 tests
OK
```

### 仍未完成或后续增强

- Anthropic-native 协议尚未真正实现；当前只做保护性拒绝，防止误发请求。
- 术语补正的真实 HTTP correction prompt 还可继续增强，以支持更强的逐项回填。
- manifest 仍可继续补充完整 started_at/ended_at 生命周期字段。
- DOCX 仍未做复杂表格保真和标题层级视觉映射，只完成基础合同阅读样式。
