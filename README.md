# Transcontract — 中英对照 Word 翻译助手（POC）

中文 / 中英混合 Word 文档 → 左英右中对照 Word。LLM 翻译 + 术语表召回 + 术语审计，输出可交付的双语 docx 与可追溯的中间产物。

> 本分支（poccom版）是 POC 版本：翻译链路、术语召回/审计、双栏黑框输出已跑通；结构级保真（分页/章节/复杂表格）仍在迭代。供组长接入其他系统参考。

---

## 一、能力概览

- **输入**：中文 / 英文 / 中英混合的 `.docx`。
- **输出**：左英右中双栏对照 `.docx`（黑框、逐行对齐、中文宋体 / 英文 Times New Roman），另产出术语高亮版、术语审计 `.xlsx`。
- **术语表**：xlsx（英文 / 中文 / 分类），按表召回、注入翻译、译后审计。
- **混合文档**：逐段判向——中文段译成英文、英文段原样保留（`--layout mixed-bilingual`）。
- **可追溯**：每次运行在 `runs/<run_id>/` 落盘各阶段产物（blocks / direction / term_hits / translations / term_report / 输出 docx）。

---

## 二、架构（8 阶段流水线）

```
CLI → pipeline → 各阶段产物落盘 runs/<run_id>/
  extract   docx_reader   读 docx → Block 树（段落/表格/单元格）
  detect    lang_detect   判向（整篇 / mixed 逐段）
  chunk     chunker       Block → 可翻译 Segment
  glossary  glossary+term_policy  术语召回 + 质量过滤(hard/soft/filtered)
  translate translator    LLM 翻译（OpenAI 兼容；批处理/并发/缓存/重试）
  validate  term_verifier 术语落实校验 + 补正
  audit     audit_*       术语审计（命中/落实/高亮，xlsx）
  output    docx_writer   双栏黑框对照 docx + structure_report
```

核心模块在 `translator_app/`，入口 `cli.py`，编排 `translator_app/pipeline.py`。

---

## 三、配置（全部走环境变量，不写死密钥）

复制 `.env.example` 按需设置。三个可插拔 provider（均 OpenAI 兼容协议接入）：

```bash
export LLM_DEFAULT_PROVIDER=qwen          # qwen / openai / claudecode / mock
export QWEN_PROTOCOL=openai_compatible
export QWEN_BASE_URL="http://<your-host>/v1/chat/completions"
export QWEN_MODEL="<model-name>"
export QWEN_API_KEY="<your-key>"          # 仅从 env 读，绝不写入代码/产物
export LLM_BATCH_SIZE=4
export LLM_MAX_CONCURRENCY=2
export LLM_TIMEOUT=180
export CACHE_DIR="/tmp/tc_cache"          # 翻译缓存（换文档/换模型建议用新目录）
```

> `mock` provider 不调真实 LLM，用于本地验证流程与产物结构。

---

## 四、运行

```bash
python3 cli.py \
  --input 输入3.docx \
  --glossary 炼铁与储运专业词汇_整理版.xlsx \
  --output out/poc.docx \
  --provider qwen \
  --protocol openai_compatible \
  --layout mixed-bilingual \
  --runs-dir out
```

CLI 参数：`--input --glossary --output --provider --protocol --layout(column/aligned-table/mixed-bilingual) --runs-dir --resume --from-stage --max-segments`。

产物：`out/<run_id>/07_output/delivery/bilingual.docx`（交付版）、`bilingual_marked.docx`（术语高亮）、`07_audit/term_audit.xlsx`（审计）。

---

## 五、接入其他系统

主入口是函数（不只 CLI）：

```python
from translator_app.pipeline import run_pipeline

run = run_pipeline(
    input_docx="输入3.docx",
    glossary_xlsx="炼铁与储运专业词汇_整理版.xlsx",
    output_docx="out/poc.docx",
    provider="qwen",
    protocol="openai_compatible",
    layout="mixed-bilingual",
    runs_dir="out",
)
# run.run_id / run.path → runs/<run_id>/ 各阶段产物可读取
```

- 翻译后端抽象在 `translator_app/translator/`（`create_translator(provider)` 工厂 + `BaseTranslator`）；接新模型只需配置/实现 provider，不动流水线。
- 术语注入格式见 `translator_app/translator/protocols.py`（JSON `terms` 结构化数组——POC 验证此格式翻译稳定，改成自由文本指令会导致长段漏译）。
- 各阶段产物为 JSON/JSONL，便于上游系统消费。

---

## 六、仓库内样例

- 输入：`输入3.docx`（中英混合工程文件）、`炼铁与储运专业词汇_整理版.xlsx`（术语表）。
- 结果：`res01/`（当前版本输出，中文段全部译成英文，0 残留）。
- 标准参考：`样例结果.docx`。

---

## 七、当前状态与已知限制

**已达成**：翻译链路稳定（中文段 0 残留译成英文）、术语召回/注入/审计闭环、双栏黑框逐行对齐、中英字体规范、混合文档逐段判向、运行产物可追溯。

**仍迭代中（结构级保真）**：
- 原文自动编号（numPr）显示、章节/分页继承尚不完整。
- 复杂表格：维度保留 + 单元格内中英堆叠已实现；合并单元格、目录独立中文版未完成。
- 页眉页脚保留未实现。
- 术语表自身有脏数据（重复/冲突/粘连英文），已有质量过滤但未根治。

---

## 八、测试

```bash
python3 -m unittest discover -s tests
```
LLM 调用在测试中用 mock，不依赖真实网络/密钥。
