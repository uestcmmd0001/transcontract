# ClaudeCode 计划书 —— 通用中英互译助手

> 版本：v1.0  ·  日期：2026/06/22
> 目标：开发一个**通用**的中英互译 Word 助手。用户上传一份中文或英文 Word，输出中英两栏对照 Word，专业词汇按给定词汇表翻译。
> 铁律：**严禁把任何样例内容（合同号、公司名、术语样例等）硬编码进程序**。三个样例文档仅作 `tests/fixtures/` 测试夹具，绝不进入业务逻辑。

---

## 一、需求本质与关键约束

- **输入**：一份 Word（中文**或**英文，需自动判向）。结构可能很脏——示例输入整篇正文被包在一个 `1×1` 表格的单元格里，含 505 个段落，混用 `Normal` / `Body Text` 等样式。
- **输出**：中英两栏对照 Word（段落对齐双栏表格）。
- **词汇表**：xlsx，3 列（英文 / 中文 / 专业分类），**无表头**，约 4.2 万条。英文侧存在数据质量问题（如 `beltconveyor` 粘连、`A-typeopen material yard A` 断词错误），需归一化处理。
- **通用宗旨**：面向任意中/英文档与任意词汇表，配置驱动，不绑定任何具体业务样例。

---

## 二、技术路线

- **语言**：Python 3.9（环境已具备 `python-docx`、`openpyxl`、`lxml`）。
- **翻译核心**：LLM，而非规则翻译。
- **术语一致性**：采用「**相关术语注入 prompt + 译后精确校验补正**」双保险，而非粗暴字符串替换（替换会破坏语序、误伤同形词）。
- **结构保真**：以「**块级结构遍历 + 段落级样式保留**」为策略。保留段落样式（标题/正文层级），不强求 run 级（粗体/斜体）对齐——翻译会让文本重排，run 级对齐不现实且不通用。
- **工程化**：词汇索引可缓存；翻译结果可缓存（按 `内容+方向+术语指纹` 哈希）；支持断点重跑、并发限流、指数退避重试；全过程中间结果落盘可追溯、可阶段性回溯。

---

## 三、已确认决策

| 决策点 | 选择 |
|--------|------|
| 输出排版 | **段落对齐双栏表格**：每个源段落=表格一行，左源文右译文，逐段对齐 |
| 翻译方向 | **自动判向**：源文恒在左、译文恒在右。中文输入→左中右英；英文输入→左英右中 |
| 术语执行 | **提示注入 + 译后校验补正** |
| 俄文 | 不做。需求为「中英互译」，样例中的俄文不引入，保持通用 |

---

## 四、LLM 接入设计（三接口，可插拔）

统一抽象接口 `BaseTranslator`，由工厂按配置 `LLM_PROVIDER` 选择实现。三者**全部**通过 `url` + `api_key` + `model` 接入，参数走环境变量/配置文件，**不写死**。

| Provider | 接入方式 | 配置项 | 说明 |
|----------|----------|--------|------|
| `openai` | 中转站 | `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL` | OpenAI 兼容协议，经中转站 URL 接入 |
| `claudecode` | 中转站 | `CLAUDECODE_BASE_URL` / `CLAUDECODE_API_KEY` / `CLAUDECODE_MODEL` | 经中转站 URL + apikey 接入 |
| `qwen` | 本地模型 | `QWEN_BASE_URL` / `QWEN_API_KEY` / `QWEN_MODEL` | 本地部署的千问，仍需 url + apikey |

设计要点：
- 抽象接口统一暴露 `translate_batch(segments, direction, term_constraints) -> list[str]`，上层无感知具体后端。
- 三实现可复用同一套 OpenAI 兼容 HTTP 调用逻辑（若三者均兼容 OpenAI Chat 协议），仅 base_url/key/model 不同；ClaudeCode/Qwen 若协议有差异，则在各自实现内适配。
- 公共能力（批处理、并发限流、指数退避重试、超时、结果缓存）下沉到基类或通用 mixin，三实现共享。
- 切换后端只改配置，不改代码。

---

## 五、中间结果可追溯 + 阶段性回溯（核心新增）

每次运行创建独立 **run 目录**：`runs/<run_id>/`（`run_id` = 时间戳 + 输入文件哈希短码）。流水线按**阶段**推进，每个阶段产物落盘为独立工件（artifact），并写入 `manifest.json` 记录阶段状态、输入指纹、产物路径、耗时、配置快照。

阶段划分与产物：

| 阶段 | 产物文件 | 内容 |
|------|----------|------|
| `01_parse` | `blocks.json` | docx 解析出的有序块树（段落/表格/单元格 + 样式 + 源节点定位） |
| `02_detect` | `direction.json` | 判向结果（源语言、目标语言、CJK 占比等依据） |
| `03_glossary` | `matched_terms.json` | 逐段匹配到的术语约束（段落 id → 命中术语列表） |
| `04_translate` | `translations.jsonl` | 逐段译文（段落 id、源文、译文、所用术语、provider、token、耗时） |
| `05_verify` | `verified.jsonl` + `term_report.json` | 校验补正后的译文 + 术语命中率报告 |
| `06_write` | `output.docx` | 最终中英双栏 Word |

**可追溯**：
- `manifest.json` 记录每阶段状态（`pending`/`done`/`failed`）、产物哈希、时间戳、配置快照（含 provider/model，不记录明文 apikey）。
- 翻译阶段以 `jsonl` 逐段记录，便于人工抽查任意一段的源文/术语/译文/耗时。
- 全程结构化日志写入 `runs/<run_id>/run.log`。

**阶段性回溯**：
- CLI 支持 `--resume <run_id>` 从上次中断处续跑：已完成阶段读产物跳过，未完成阶段重算。
- CLI 支持 `--from-stage <stage>` 指定从某阶段重跑（如改了词汇表只重跑 `03_glossary` 起、改了 prompt 只重跑 `04_translate` 起），其前置阶段直接复用已落盘产物。
- 翻译结果另有按 `内容+方向+术语指纹` 哈希的全局缓存 `cache/`，跨 run 复用未变化段落，省 token。
- 单段翻译失败被隔离记录（不中断整篇），失败段在 `manifest` 标记，可单独重试。

---

## 六、架构图

```
┌──────────────────────────────────────────────────────────────────┐
│                          CLI / 入口层 (cli.py)                      │
│   输入路径 · 词汇表路径 · 输出路径 · --resume/--from-stage · 配置     │
└───────────────┬──────────────────────────────────────────────────┘
                │
        ┌───────▼────────┐   读取配置(env: provider/url/key/model/并发)
        │  config 配置层  │
        └───────┬────────┘
                │
   ┌────────────▼──────────── Pipeline 编排 (含 run 目录/manifest/回溯) ──────────┐
   │                                                                              │
   │  01_parse          02_detect       03_glossary        04_translate           │
   │  ┌────────────┐   ┌───────────┐   ┌─────────────┐   ┌────────────────────┐   │
   │  │docx_reader │   │lang_detect│   │ glossary    │   │ translator (工厂)   │   │
   │  │docx→块树    │──▶│判向        │──▶│xlsx→双向索引 │──▶│ ┌────────────────┐ │   │
   │  │含嵌套单元格 │   │决定方向    │   │AC自动机逐段  │   │ │BaseTranslator  │ │   │
   │  └────────────┘   └───────────┘   │匹配+缓存     │   │ ├─ openai       │ │   │
   │        │                          └──────┬──────┘   │ ├─ claudecode   │ │   │
   │        │                          术语约束注入 ─────▶│ └─ qwen(本地)   │ │   │
   │        │                                 │          │ 批/限流/重试/缓存 │ │   │
   │        │                                 ▼          └─────────┬──────────┘ │
   │        │                          05_verify ◀── 译文+源文              │     │
   │        │                          term_verifier(校验补正)             │     │
   │        ▼                                 │                            ▼     │
   │  每阶段产物落盘 → runs/<run_id>/*.json/jsonl ── manifest.json(状态/回溯)    │
   └────────────────────────────────────────────────┬───────────────────────────┘
                                                     │
                                            ┌────────▼─────────┐
                                            │ 06_write          │
                                            │ docx_writer       │
                                            │ 段落对齐双栏表格   │
                                            │ 保留段落样式       │
                                            └──────────────────┘
```

---

## 七、模块设计

1. **config** — 配置与凭据。`LLM_PROVIDER` 及各 provider 的 `url/api_key/model`、并发数、批大小、缓存开关、run 目录根路径，全部走环境变量/配置文件，不写死。apikey 不落盘明文。
2. **docx_reader** — 把 docx 递归遍历成「有序块树」（段落、表格、嵌套单元格按文档顺序），每个文本单元携带源节点引用与样式名、稳定段落 id。解决「正文藏在单元格里」这类脏结构。
3. **lang_detect** — 按字符分布（CJK 占比）判定源语言，决定 `zh→en` / `en→zh`，无第三方依赖。
4. **glossary** — 加载 xlsx 建双向索引；Aho-Corasick 自动机（有 `pyahocorasick` 则用，否则纯 Python trie 兜底）做逐段最长匹配，只把「本段出现的术语」注入对应翻译。索引可 pickle 缓存。归一化英文侧脏数据（去空格/小写匹配），低质量条目作为已知限制暴露。
5. **translator** — `BaseTranslator` 抽象接口 + 工厂；三实现 `OpenAITranslator` / `ClaudeCodeTranslator` / `QwenTranslator`。prompt 携带术语约束清单 + 占位符保护（编号、`INCOTERMS 2010`、金额等不翻译）。批处理、并发限流、指数退避重试、结果缓存。
6. **term_verifier** — 译后扫描，检查约束术语是否按表落实，未命中则定点补正，产出术语命中率报告。术语一致性第二道保险。
7. **docx_writer** — 组装中英双栏 Word（段落对齐双栏表格），保留段落级样式（标题层级等）。
8. **pipeline** — 串起上述模块；管理 run 目录、manifest、阶段产物落盘、`--resume` / `--from-stage` 回溯、错误隔离（单段失败不拖垮整篇）、结构化日志。

---

## 八、项目结构

```
transcontract/
├── translator_app/
│   ├── __init__.py
│   ├── config.py            # 配置/凭据，全部走 env，不写死
│   ├── docx_reader.py       # docx → 有序块树（含嵌套单元格）
│   ├── lang_detect.py       # CJK 占比判向
│   ├── glossary.py          # xlsx → 双向索引 + AC自动机逐段匹配 + 缓存
│   ├── translator/
│   │   ├── __init__.py       # 工厂 + BaseTranslator
│   │   ├── base.py           # 抽象接口 + 公共能力(批/限流/重试/缓存)
│   │   ├── openai_impl.py    # OpenAI 中转
│   │   ├── claudecode_impl.py# ClaudeCode 中转
│   │   └── qwen_impl.py      # 千问本地
│   ├── term_verifier.py     # 译后术语校验补正
│   ├── docx_writer.py       # 段落对齐双栏表格输出
│   ├── artifacts.py         # run 目录/manifest/阶段产物读写（追溯+回溯）
│   └── pipeline.py          # 编排
├── cli.py                   # 命令行入口（--resume / --from-stage）
├── runs/                    # 每次运行的中间结果与产物（可追溯/回溯）
├── cache/                   # 跨 run 翻译缓存
├── tests/
│   ├── fixtures/            # 三个样例文档（仅测试夹具，不进逻辑）
│   └── test_*.py
├── requirements.txt
├── .env.example             # 三个 provider 的 url/key/model 模板
├── claudecode计划书.md
└── README.md
```

---

## 九、测试策略

- 三个样例文档放入 `tests/fixtures/`，仅作夹具。
- 断言「**结构完整性 + 术语命中率**」，不对具体译文措辞做脆弱断言。
- 关键单测：docx_reader 能正确展开嵌套单元格段落数；glossary 逐段匹配正确；判向正确；docx_writer 行数=源段落数且左右对齐；回溯（`--from-stage`）能复用前置产物。
- LLM 调用在测试中以 mock translator 替身，不依赖真实网络。

---

## 十、交付里程碑

1. 骨架 + config + artifacts（run 目录/manifest/回溯框架）。
2. docx_reader + lang_detect + 单测。
3. glossary（索引/匹配/缓存）+ 单测。
4. translator 三接口 + 工厂 + mock 测试。
5. term_verifier + docx_writer + 单测。
6. pipeline 串联 + CLI（`--resume`/`--from-stage`）+ 端到端跑通样例。
7. README + .env.example + 收尾。

> 待本计划书确认后开始编码。
