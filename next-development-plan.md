# Transcontract 后续开发计划书

## 1. 当前基线

当前项目已具备 P0 可运行骨架和部分失败恢复能力：

- 本地 CLI 可用。
- mock translator 可完整跑通样例。
- 可生成固定左英文、右中文的双栏 `.docx`。
- 可生成 `runs/<run_id>/` 中间产物。
- 已实现 OpenAI-compatible HTTP 调用。
- 千问 `Qwen3.5-397B-A17B` 小段和文档级前 3 段真实 smoke 已通过。
- 自动化测试当前为 40 个，全绿。

当前主要未完成点：

- `--resume` / `--from-stage` 还没有真正跳过前置阶段。
- 术语表还未全量高性能索引，当前 Excel 加载限制前 5000 条。
- 前 10 段和完整文档级真实千问 smoke 尚未完成。
- DOCX 输出样式较基础。
- 复杂表格仍按 P0 降级。

## 2. 后续开发原则

继续使用 TDD：

1. 先写失败测试。
2. 确认失败原因正确。
3. 写最小实现。
4. 跑测试转绿。
5. 必要时重构，保持测试绿。

继续保持：

- API Key 不写入代码、README、manifest、run 产物。
- 自动化测试不依赖真实 LLM 网络。
- 真实 LLM smoke 只作为手动或可选验证。
- 输出列顺序固定左英文、右中文。
- P0 不引入 Web/API/队列。

## 3. 阶段 A：完善阶段回溯与断点续跑

### 目标

让 `--resume <run_id>` 和 `--from-stage <stage>` 不只是复用同一个 run 目录，而是真正能读取已有阶段产物，跳过前置阶段，从指定阶段继续。

### 任务

- 为 `artifacts.py` 增加阶段产物读取方法。
- 为 `pipeline.py` 增加阶段执行器。
- 定义阶段名：
  - `extract`
  - `detect`
  - `glossary`
  - `chunk`
  - `translate`
  - `validate`
  - `build_docx`
  - `render_qa`
- `--resume`：从第一个未完成或失败阶段继续。
- `--from-stage`：复用指定阶段之前的产物，从该阶段重跑。
- manifest 记录每阶段状态、开始时间、结束时间、产物路径。

### 测试

- 构造一个已有 `blocks.json` 和 `direction.json` 的 run，执行 `--from-stage translate`，断言不会重新写 `blocks.json`。
- 构造一个 `translate` 失败的 manifest，执行 `--resume`，断言从 `translate` 开始。
- 断言 manifest 阶段状态从 `running` 变为 `done` 或 `failed`。

### 验收标准

- `--resume <run_id>` 能从失败阶段继续。
- `--from-stage translate` 能复用解析、判向、术语和 chunk 产物。
- 阶段产物缺失时给出明确错误，不静默重跑错误阶段。

## 4. 阶段 B：全量术语索引与缓存

### 目标

支持 4.2 万条术语全量加载和高效匹配，移除当前 5000 条限制。

### 任务

- 将 `load_glossary(limit=5000)` 改为默认全量读取。
- 引入术语索引类：
  - 优先使用 Aho-Corasick。
  - 若依赖不可用，使用纯 Python Trie。
- 按词汇表文件 hash + 归一化规则版本生成缓存 key。
- 缓存 normalized terms 和索引元数据。
- 输出低质量术语报告：
  - 空值。
  - 重复映射。
  - 一对多冲突。
  - 疑似英文粘连。

### 测试

- 使用小型术语表测试最长匹配。
- 使用英文 hyphen/space/case 归一化测试。
- 使用重复术语测试低质量报告。
- 使用临时 xlsx 测试缓存 key 随文件内容变化。

### 验收标准

- 全量术语表可加载。
- 匹配不采用逐段遍历所有术语的朴素方式。
- `term_hits.json` 正确输出。
- `low_quality_terms.json` 正确输出。
- 缓存命中时能复用索引产物。

## 5. 阶段 C：翻译失败恢复、拆批和失败段记录

### 目标

完善 LLM 批量翻译的失败恢复能力，避免某一批或某一段失败导致整篇失败。

### 任务

- 批量 JSON 解析失败时自动拆成更小批次。
- 单段仍失败时进入纯文本回退。
- 纯文本回退仍失败时写入 `failed_segments.json`。
- 对成功段继续生成译文，不阻塞整篇输出。
- `TranslationResult` 支持 `raw_status=failed` 和 `error` 字段。
- pipeline 根据失败段生成占位译文或空译文，并在报告中提示。

### 测试

- fake translator 第一次返回坏 JSON，拆批后返回正常 JSON。
- fake translator 单段返回纯文本，断言进入纯文本回退。
- fake translator 单段抛错，断言写入 `failed_segments.json`。
- 断言失败段不阻断其他段输出。

### 验收标准

- 多段 JSON 失败后能拆批。
- 单段非 JSON 可回退为纯文本。
- 单段异常写入 `failed_segments.json`。
- 整篇任务不会因单段失败完全中断。

## 6. 阶段 D：真实千问文档级 Smoke

### 目标

使用千问 `Qwen3.5-397B-A17B` 对样例文档做受控真实翻译验证。

### 任务

- 增加 CLI 参数限制处理段数，例如 `--max-segments 10`。
- 使用真实 `qwen` provider 先翻译前 5 到 10 段。
- 生成真实输出 Word。
- 检查 manifest 不含 API Key。
- 检查 `requests.jsonl` 和 `responses.jsonl` 是否按配置保存。

### 测试

- 自动化测试只测 `--max-segments` 逻辑，不打真实网络。
- 真实 qwen smoke 作为手动命令记录。

### 验收标准

- `--provider qwen --max-segments 10` 能完成真实翻译。
- 输出 Word 可打开。
- manifest 不含 API Key。
- run 产物可追溯。

## 7. 阶段 E：DOCX 输出样式增强

### 目标

让输出 Word 从“可用”提升到“适合合同阅读”。

### 任务

- 设置页面边距。
- 设置双栏表格宽度。
- 表头加粗。
- 中文列和英文列使用合适字体。
- 段落间距更紧凑。
- 长文本自动换行。
- 保持每个源段落与译文同一行。

### 测试

- 生成 docx 后读取表格行列数。
- 断言表头存在且为 `English` / `中文`。
- 断言中文输入时左栏为英文译文、右栏为中文原文。
- 可选：如果本机 LibreOffice 存在，则渲染 smoke。

### 验收标准

- 输出 Word 可打开。
- 不空白。
- 左英右中顺序正确。
- 表格宽度不明显超页。
- 样式比当前基础表格更接近正式合同对照文档。

## 8. 阶段 F：开发文档与使用手册更新

### 目标

让后续开发者和使用者知道当前能力、限制、运行方式和测试方式。

### 任务

- 更新 `README.md`。
- 更新 `development-progress.md`。
- 增加真实 qwen smoke 命令示例，但不写 API Key。
- 增加常见错误说明：
  - API Key 缺失。
  - provider 协议错误。
  - Word 文件无法打开。
  - LLM 返回非 JSON。

### 测试

- 扫描文档和源码，确保没有完整 `sk-...` API Key。
- 运行全量测试。

### 验收标准

- README 能指导本地 mock 运行。
- README 能指导真实 provider 配置。
- 进度文档反映最新状态。
- 源码和文档不包含明文 API Key。

## 9. 推荐执行顺序

1. 阶段 D：真实千问前 10 段 smoke。
2. 阶段 A：完善阶段回溯与断点续跑。
3. 阶段 B：全量术语索引与缓存。
4. 阶段 E：DOCX 输出样式增强。
5. 阶段 F：开发文档与使用手册更新。

理由：

- 翻译失败恢复已完成基础能力，下一步应扩大 qwen 真实 smoke 范围。
- resume/from-stage 和术语索引属于稳定性与性能增强。
- DOCX 样式可以在核心流程稳定后打磨。

## 10. P0 完成定义

当以下条件同时满足，可以认为 P0 完成：

- mock 端到端稳定通过。
- qwen 真实前 10 段 smoke 通过。
- 输出 Word 固定左英右中，可打开。
- 全量术语表可加载和匹配。
- JSON 失败可拆批或单段回退。
- 单段失败不会中断整篇。
- `failed_segments.json`、`term_report.json`、`manifest.json` 正常生成。
- `--resume` 和 `--from-stage` 能复用阶段产物。
- 全量测试通过。
- 源码、文档、run 产物不包含 API Key。
