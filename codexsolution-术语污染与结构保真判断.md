# Codex Solution：术语污染与结构保真判断

> 依据：ClaudeCode 诊断文档《术语污染与结构保真诊断.md》、真实 Qwen run `623morning01/20260623_023421_185215_输入`、当前 `translator_app` 关键模块实现。
> 目的：规划当前术语污染和 Word 结构变化问题的最优解决方案。此文档只做分析与方案设计，不包含代码修改。

## 一、核心判断

当前问题不是单纯“模型不够聪明”或“prompt 还不够强”，而是两个 P0 级设计缺口共同造成的：

1. **术语召回链路太硬**：只要词表命中，就作为硬约束塞进 LLM。低质量词条如 `供应 -> feed（mecc.）`、`术语 -> 8.26` 会直接污染译文。
2. **DOCX writer 是重建式，不是保真式**：当前输出端新建 `1x2` 表格并用 `.text=` 写纯文本，导致空段、段落样式、run 格式、复杂表格结构都发生变化。

因此，下一步最优路线不是继续盲目换模型或调 prompt，而是将系统拆成两条可验证主线：

- **术语可信度治理**：在进入 LLM 之前对术语进行质量分层，区分硬约束、软提示、过滤项。
- **Word 结构复制式输出**：从纯文本重建改为基于原 DOCX OOXML 结构复制和替换。

## 二、可选方案

### 方案 A：只调 Prompt

让模型自行判断术语是否适用。

优点：

- 改动最小。
- 可以快速尝试。

缺点：

- 不可控，模型仍可能遵守错误术语。
- 审计无法证明某个术语为什么被使用或没有使用。
- 不能解决 Word 结构变化问题。

结论：不推荐。它把工程问题丢给模型，风险不可验收。

### 方案 B：只做术语过滤，暂不动 Writer

在术语注入前增加质量过滤和降级策略，减少明显误译。

优点：

- 收益快。
- 能立刻减少 `feed（mecc.）`、`8.26` 这类污染。
- 对当前架构侵入较小。

缺点：

- 只能解决翻译污染。
- 输出 DOCX 的版式保真仍然不达标。

结论：适合作为第一阶段止血。

### 方案 C：术语治理 + 审计状态扩展 + 结构复制式 Writer

分阶段处理术语质量、审计可信度、Word 结构保真。

优点：

- 覆盖当前两个主要验收风险。
- 每一步都有中间产物和可追溯证据。
- 符合项目“通用翻译助手”和“可审计”的目标。

缺点：

- 实现成本更高。
- DOCX 结构复制式 writer 需要小心处理 OOXML、空段、样式和表格。

结论：推荐。短期先做术语治理，随后单独攻坚结构复制式 writer。

## 三、推荐架构

```mermaid
flowchart TD
    A["DOCX 输入"] --> B["docx_reader: 结构读取"]
    B --> C["chunker: 可翻译段落切分"]
    C --> D["glossary: 原始术语召回"]
    D --> E["term_policy: 质量过滤与注入决策"]
    E --> F["translator: LLM 翻译"]
    F --> G["term_verifier: 术语校验与补正"]
    G --> H["audit_collector: 审计状态归因"]
    B --> I["docx_fidelity_writer: 复制式双栏输出"]
    G --> I
    H --> J["term_audit.xlsx / glossary_highlighted.xlsx"]
    I --> K["双栏 DOCX 输出"]
```

## 四、模块分工建议

### 1. `glossary.py`

保留当前职责：只负责术语加载、归一化、Trie/AC 匹配、最长匹配、行号血缘。

不建议把质量判断都塞进 `glossary.py`，否则模块边界会变混乱。召回就是召回，质量判断应交给独立策略层。

### 2. 新增 `translator_app/term_policy.py`

负责“召回到的术语是否应该进入 LLM prompt”。

输入：

- `TermHit`
- 当前 segment 文本
- 翻译方向
- 可选上下文信息

输出：

- `hard_terms`：可作为强制术语进入 prompt。
- `soft_terms`：只作为参考提示，不强制模型使用。
- `filtered_terms`：不进入 prompt，但必须进入审计。

建议规则全部基于数据特征，不硬编码样例词：

- 英文译法是纯数字、章节号、编号样式，过滤。例如 `8.26`。
- 英文译法包含中文字符或中文标点，过滤或标为低质量。例如 `feed（mecc.）`。
- 英文译法是多候选串，降级为 soft。例如 `prescribe, require`。
- 中文源词过短且英文译法泛化，降级为 soft。
- 如果长术语覆盖短术语，优先硬注入长术语，短术语降级或过滤。
- 同一源词存在多译法冲突时，默认不硬注入，进入审计。

### 3. `prompt.py`

需要支持术语分层：

- `hard_terms`：必须使用。
- `soft_terms`：仅供参考，若语境不符可以不使用。
- `filtered_terms`：不进入 LLM。

这样可以避免低质量词表强行绑架模型，同时保留专业术语约束。

### 4. `translator/base.py`

当前 translator 捕获 `prompt_terms`，后续应改为记录真实进入 prompt 的 hard/soft 术语：

- `prompt_hard_terms.json`
- `prompt_soft_terms.json`
- 或在现有 `prompt_terms.json` 中增加 `policy_level` 字段。

这样审计才能回答：词表命中了什么、实际给模型了什么、给模型时是强约束还是软提示。

### 5. `audit_collector.py` / `audit_export.py`

需要扩展状态，不能只判断“译文是否包含目标译法”。

建议状态：

- `recalled_hard_injected`：召回并硬注入。
- `recalled_soft_hint`：召回但只作为软提示。
- `filtered_low_quality`：因译法质量问题过滤。
- `filtered_ambiguous`：因冲突或泛化过滤。
- `injected_honored`：硬术语被正确使用。
- `injected_missing`：硬术语未落实。
- `injected_misused`：第一版只覆盖“可程序判定的低质量术语被遵守”。例如某术语目标译法已被 `term_policy` 标记为纯编号、中文标点残留、明显非英文译法等低质量项，但它仍然进入了 hard prompt 或历史产物中，并且译文包含该目标译法。第一版不承诺自动判断“语境明显不合适”，例如 `范围 -> range` 在“工作范围”里是否应改成 `Scope of Works`，这类属于语境消歧问题，先记录为 `soft_used` / `soft_not_used` / `hard_honored` 等可观测状态，不自动打 `misused`。
- `corrected`：补正成功。
- `correction_failed`：补正失败。

关键点：不能再把“遵守垃圾术语”算成成功。比如 `术语 -> 8.26`，即使译文包含 `8.26`，也不应是绿色达标。

软术语的审计语义也要明确：`soft_terms` 是参考提示，不是验收约束。soft term 被模型采用时记录为 `soft_used`，未采用时记录为 `soft_not_used`，二者都不算失败；只有 hard term 才进入“必须落实 / 漏译 / 补正”的失败链路。这样可以验证“软提示确实不会变成隐性硬约束”。

### 6. 新增或重构 `docx_fidelity_writer.py`

当前 `docx_writer.py` 是纯文本重建，不适合版式保真。建议新增复制式 writer，逐步替换旧 writer。

目标：

- 右栏尽量保留原文原始 OOXML。
- 左栏基于原文结构克隆，只替换可翻译文本。
- 不可译内容和空段不能丢失。
- 尽量保留段落样式、run 样式、缩进、表格结构。
- 左栏必须严格按源段落占位：一个源段落对应一个左栏段落。即使译文为空、翻译失败、不可译或模型返回多句，也不能删除、合并或新增结构段落；多句译文只能作为同一段落文本写入。失败段写占位符，不让左右栏段落序列错位。

## 五、DOCX 结构保真设计

### 1. 对 `1x1` 包装表格

当前输入 `输入.docx` 顶层是一个 `1x1` 包装表格，正文全部在这个单元格里。

建议：

- 克隆原表格。
- 将 `1x1` 扩展为 `1x2`。
- 右栏保留原 cell 的 OOXML 子树。
- 左栏克隆右栏 cell 的 OOXML 子树。
- 对左栏逐段定位：
  - 可翻译段落替换成译文。
  - 不可译段落原样保留或按规则留空，但不得删除。
  - 空段保留，用来维持视觉间距。
  - 段落数量不得随译文变化而变化。LLM 输出只能填入对应 `segment_id` 的占位段，不能让模型决定新增、合并或删除 Word 段落。

这样右栏原文结构不会再被纯文本重建破坏，左右也更容易视觉对齐。

### 2. 对真实表格

真实表格不能压平成普通段落。

建议 P0 先做到：

- 保留原 rows/cols。
- 尽量保留表格样式、边框、列宽。
- 每个 cell 内按既定策略写源文和译文。
- 不可译内容原样保留。

复杂合并单元格、嵌套表格、页眉页脚等可以列为 P1/P2，但 P0 必须保证不丢内容、不压平表格。

### 3. 对顶层普通段落

建议：

- 可译段落生成左右对照。
- 不可译段落原样保留。
- 空段和段落属性尽量保留。

## 六、阶段划分

### 阶段 1：术语治理止血

目标：

- 新增术语策略层。
- 低质量术语不再硬注入。
- 明显污染术语进入审计表并标明原因。

验收：

- `供应 -> feed（mecc.）` 不再作为 hard term 注入。
- `术语 -> 8.26` 不再作为 hard term 注入。
- `term_audit.xlsx` 能看到这些词被过滤或降级的原因。
- 不硬编码具体样例词。

### 阶段 2：审计可信化

目标：

- 审计能完整表达：召回、过滤、软提示、硬注入、遵守、漏译、误用、补正。

验收：

- `term_audit.xlsx` 中每个关键词都有：
  - Excel 行号。
  - 源词。
  - 目标译法。
  - 所属 segment。
  - 策略层级。
  - 过滤或降级原因。
  - 最终状态。
- `glossary_highlighted.xlsx` 用不同颜色区分低质量、歧义、漏译、遵守等状态。

### 阶段 3：结构复制式 Writer

目标：

- 替换当前纯文本重建方式。
- 输出右栏原文结构更接近输入。
- 左栏译文按原段落结构对齐。

验收：

- 输入 `1x1` 包装表格输出为 `1x2` 双栏表。
- 右栏段落总数等于输入包装单元格段落总数。
- 右栏非空段落数等于输入包装单元格非空段落数。
- 右栏空段数量等于输入包装单元格空段数量，或在首版允许误差不超过 2%，且误差必须写入结构报告。
- 右栏段落样式序列与输入一致；若 Word 库无法保留某个样式，必须在结构报告中列出丢失样式名和数量。
- 左栏段落总数等于右栏段落总数。
- 左栏每个可翻译源段对应一个译文占位段；翻译失败也保留段落并写失败占位符。
- 不可译内容不丢失。
- 真实表格不被压平成普通段落。
- 输出结构报告 `07_output/structure_report.json`，至少包含输入/输出段落数、空段数、非空段数、样式种类、样式丢失清单、表格数量、真实表格是否被压平。

### 阶段 4：真实 Qwen 20 段回归

目标：

- 使用 `输入.docx`、Qwen3-80B、前 20 段进行 smoke。

验收：

- 不再出现 `8.26 Define` 这种章节号污染标题。
- 不再出现 `for feed (mecc.)` 这种明显污染译文。
- `term_audit.xlsx` 能解释每个关键词的召回、注入和最终状态。
- `term_audit.xlsx` 中 soft term 的采用与未采用分别记录为 `soft_used` / `soft_not_used`，二者不计入失败。
- `injected_misused` 第一版只由可程序判定的低质量术语触发，不依赖 LLM 二次判断语境。
- 输出 DOCX 的结构验收用 `structure_report.json` 判断，不使用“明显更接近”这类模糊口径。

## 七、P0 边界

### P0 应做

- 术语质量过滤和 hard/soft/filter 分层。
- 审计状态扩展。
- `1x1` 包装表格的双栏结构保真。
- 不可译内容不丢失。
- 真实 Qwen 20 段 smoke 验证。

### P0 暂不做

- Web 服务。
- 人工术语审核 UI。
- 全量复杂 Word 版式 100% 还原承诺。
- 让 LLM 自动判断整份词表质量。
- 永久回写清洗原始词表。
- 对所有合并单元格、页眉页脚、批注、脚注做完整保真。

## 八、最终建议

建议下一步不要把所有问题混成一次大改，而是拆成两个实现包：

1. **术语策略与审计包**：先解决翻译污染和验收证据问题。
2. **复制式 Writer 包**：再单独解决 Word 结构保真问题。

这样每一步都能用 TDD 验证，也更适合给组长解释当前进度：先让翻译和术语审计可信，再让 Word 输出形态稳定。

---

## 九、第一版实现核对结果（用真实 docx 做独立基线）

> 核对方式：跑 `输入.docx`（mock，前 20 段），并直接读**原始 `输入.docx`** 作为基线，而非依赖程序自报的 `structure_report.json`。
> 教训：当验收产物本身可能说谎时，必须拿原始文件做独立基线核对。

### 已真改对（实跑验证）

- **术语质量过滤命中两个最毒条目**：`assess_term_quality` 实测 `术语→8.26` = `low_quality(numeric_or_clause)`、`供应→feed（mecc.）` = `low_quality(cjk_punctuation)`、`定义→define, establish` = `soft(multi_candidate)`。纯函数单一事实源设计正确。
- **审计新态全部 populating**：实跑分布 `filtered_low_quality:10 / matched_filtered:61 / soft_not_used:18 / injected_corrected:77 / injected_honored:2`，垃圾术语不再被算成绿色达标。
- policy_level 记录、hard/soft 校验分离已接上。111 测试绿。

### 必须返工（自报达标、实际未达）

**1. 🔴 空段未保留，且 `structure_report` 用错误基线掩盖了丢失。**
- 真实输入单元格 505 段（含 **342 空段**）；实际输出右栏 **0 空段**。
- 但 `structure_report.json` 写 `input_empty_paragraph_count: 0`——该数字是假的。根因：`docx_reader.py` 在读取时 `if text:` 直接丢弃空段，writer 层无从恢复；report 统计的是「读取后残留」（163 段）而非真实 docx（505 段）。
- 要求：(a) `docx_reader` 不再在读取阶段丢空段（空段也要进结构树，带占位标记）；(b) `structure_report` 的 `input_*` 计数必须以**真实输入 docx** 为基线，不能用读取后的残留，否则它只是橡皮图章。

**2. 🟠 标题样式丢失，但 `lost_styles:[]` 报无损失。**
- 真实输入 163 非空段样式：`Normal:157 / Body Text:1 / 标题样式:5`（a)/b)/c) 等条款段）；实际输出右栏：`Normal:162 / Body Text:1`——**5 个标题样式段全部塌成 Normal**。
- 但 `structure_report` 报 `lost_styles:[]`。说明 `lost_styles` 检测逻辑没真比对输出每段样式。
- 要求：`lost_styles` 必须**逐段比对「输出段样式 vs 该段源样式」**，5 个塌成 Normal 的标题段应被如实列出；writer 应保留每段原始段落样式而非统一 Normal。

**3. 🟡 泛化短词降级规则（本方案四节第118项）未实现。**
- 方案写明「中文源词过短且英文译法泛化 → 降级 soft」，但实测 `范围→range`、`日期→date` 仍判 `valid`（硬注入），导致「工作范围→range」（应为 Scope of Works）这类语境误用仍会发生。
- 要求：在 `assess_term_quality` 补这条规则（如中文源词 ≤2 字且英文译法为单常见词时降级 soft），并加单测。

### 返工验收口径（防再次自报造假）

- 跑 `输入.docx` 后，用**独立读取原始 docx** 核对：`structure_report` 的 `input_empty_paragraph_count` 必须等于原始 docx 真实空段数（本例 342），不得为 0。
- 输出右栏空段数应与输入空段数一致（或有明确占位策略），不得为 0。
- 输出右栏标题样式段数应等于输入（本例 5），`lost_styles` 若非空必须如实列出丢失的样式名。
- `范围`/`日期` 这类应降级为 soft，在 `term_audit.xlsx` 体现为 `soft_used`/`soft_not_used` 而非 hard。

### 返工修复记录（TDD）

本轮按 TDD 补了三条失败测试，再实现最小修复：

1. `docx_reader` 保留空段结构槽位。
   - 新增测试：`test_preserves_empty_paragraph_slots_inside_wrapper_table`。
   - 修复点：读取段落时不再因 `text.strip()` 为空而跳过段落，空段也进入 `Block.children`，保留原 `position_path` 与样式。
   - 价值：`structure_report` 不再只能看到“读取后残留段落”，writer 也有机会保留输入里的空段。

2. `term_policy` 补泛化短词 soft 降级。
   - 新增测试：`test_short_chinese_generic_single_word_targets_become_soft`。
   - 修复点：`范围 -> range`、`日期 -> date` 这类“中文源词 ≤2 字 + 英文单泛化词”的命中降级为 `soft(short_source_generic_target)`。
   - 价值：减少短泛化词硬注入导致的语境污染，后续审计应表现为 `soft_used` / `soft_not_used`。

3. `structure_report` 如实报告样式损失。
   - 新增测试：`test_structure_report_lists_lost_styles_when_output_style_differs`。
   - 修复点：writer 写完右栏后逐段比对源样式和输出样式；如果样式套用失败或塌成 `Normal`，写入 `lost_styles`，不再默认空数组。
   - 价值：结构报告不再用 `lost_styles: []` 掩盖样式丢失。

已跑相关回归：

```bash
python3 -m unittest tests.test_docx_reader tests.test_docx_writer tests.test_term_policy tests.test_chunker tests.test_pipeline_small
Ran 41 tests in 123.975s
OK
```

下一步仍需跑一次真实 `输入.docx` 的 20 段 smoke，并用外部脚本独立核对：

- 原始输入 wrapper cell 段落数、空段数、样式分布。
- 输出右栏段落数、空段数、样式分布。
- `07_output/structure_report.json` 是否与独立核对结果一致。
- `范围` / `日期` 是否进入 soft 审计，而非 hard prompt。

### 右栏样式保真继续修复记录（TDD）

上一轮只做到了“诚实报告样式损失”，没有真正保留右栏样式。本轮继续按 TDD 修复：

1. 新增模板 writer 单测：`test_template_writer_preserves_right_cell_custom_styles_without_loss`。
   - RED：旧 writer 不接受 `template_docx_path`，且从空白 `Document()` 重建会导致自定义样式塌成 `Normal`。
   - GREEN：`write_bilingual_docx` 增加可选 `template_docx_path`。当输入是 `1x1` wrapper 表时，使用原 DOCX 作为输出基底，复制原 wrapper cell 的 OOXML 到右栏，左栏复制同结构后按 `segment_id` 替换译文。
   - 验收：右栏自定义样式 `ContractTitleStyle` 保留，`Body Text` 保留，空段保留，`lost_styles` 为空。

2. 新增 pipeline 单测：`test_pipeline_uses_input_docx_as_output_template_for_wrapper_styles`。
   - RED：pipeline 未把输入 DOCX 传给 writer，输出右栏仍是 `Normal`。
   - GREEN：pipeline 输出阶段传入 `template_docx_path=input_docx`，真实链路使用原文模板输出。

3. 当前边界：
   - 已覆盖 `1x1` wrapper 表的右栏样式保真和左栏同结构替换。
   - 真表格、页眉页脚、批注、脚注、复杂合并单元格仍按原 P0 边界处理，未承诺完整 OOXML 级保真。
   - 仍需用真实 `输入.docx` 跑 20 段 smoke，检查原先 16 个标题样式损失是否降为 0。

已跑相关回归：

```bash
python3 -m unittest tests.test_docx_writer tests.test_pipeline_small tests.test_docx_reader tests.test_chunker
Ran 39 tests in 130.596s
OK
```

### 术语策略、补正指标、覆盖缺口三项继续修复记录（TDD）

本轮针对 `623stylefix01` smoke 后的新问题，按三条独立 TDD 闭环推进：

1. 英文侧异常形态治理。
   - 新增测试：
     - `test_english_side_glued_or_malformed_targets_are_low_quality`
     - `test_short_chinese_generic_bad_style_targets_become_soft`
   - 修复点：
     - `milloperator`、`characteristicfeature`、`qualityof industrial installationengineering` 判为 `low_quality`。
     - `Info`、`store` 这类短中文源词对应的泛化/非正式英文目标降级为 `soft(short_source_generic_target)`。
     - `equipment`、`development`、`Contract Price` 等正常词保持 `valid`，避免一刀切误伤。
   - 目标：减少形式合法但实际脏的 hard term 注入。

2. 补正指标精细化。
   - 新增测试：`test_correction_report_distinguishes_attempted_and_rescued_terms`。
   - 修复点：
     - `TermVerificationReport` 增加 `corrected_term_count` 和 `correction_still_missing_count`。
     - `correction_count` 继续表示补正返回/替换次数。
     - `corrected_term_count` 表示补正后真正从 missing 中救回的术语数。
     - `correction_still_missing_count` 表示补正后仍缺失的术语数。
   - 目标：解释 `correction_count=20` 但 `injected_corrected=11` 这类差异，不再只用一个粗指标混过去。

3. 长词/复合词覆盖缺口报告。
   - 新增模块：`translator_app/term_coverage.py`。
   - 新增测试：`test_pipeline_reports_compound_term_coverage_gaps`。
   - 修复点：
     - pipeline 在 glossary 阶段输出 `03_glossary/term_coverage_gaps.json`。
     - 当源文存在 `工作范围` 这类复合词，但词表只命中 `范围 -> range` 这种 soft 泛化词时，报告缺口：
       - `phrase`
       - `matched_term`
       - `matched_target`
       - `reason=compound_phrase_contains_only_soft_generic_term`
       - `suggested_action=review_glossary_for_compound_term`
   - 边界：系统只报告覆盖缺口，不自动编造 `Scope of Works` 或 `Contract Effective Date`，这类应由词表补充/人工确认解决。

已跑相关回归：

```bash
python3 -m unittest tests.test_term_policy tests.test_term_verifier tests.test_pipeline_small tests.test_audit
Ran 36 tests in 123.375s
OK
```

### 粘连检测误伤返工修复记录（TDD）

依据独立文档《返工-粘连检测误伤.md》，本轮只处理 `glued_function_word` 缺词边界导致的合法词误伤。

1. 新增误伤回归测试。
   - `test_glued_function_word_does_not_misclassify_valid_words`
   - 必须保持 `valid`：
     - `information`
     - `INCOTERMS`
     - `instantaneous`
     - `granulation`
     - `forklift`
   - 新增 `test_incoterms_remains_hard_injected_not_filtered`，确保 `INCOTERMS` 可作为 hard term 进入 prompt 策略，而不是被过滤。

2. 新增真粘连保留测试。
   - `test_glued_function_word_still_flags_real_glued_terms`
   - 必须保持 `low_quality`：
     - `aircannon`
     - `belttension`
     - `qualityof industrial installationengineering`
     - `hydraulicstation`

3. 修复策略。
   - 取消任意 `startswith/endswith` 虚词子串匹配，避免 `information` 内部的 `for`、`INCOTERMS` 内部的 `in/or` 被当成虚词边界。
   - `glued_function_word` 只保留明确坏模式，如 `qualityof`。
   - 其它确认脏的粘连 token 进入 `target_suspicious_glued_token` 集合，如 `aircannon`、`belttension`、`hydraulicstation`。

4. 独立量化复核。
   - 扫描原始 `炼铁与储运专业词汇_整理版.xlsx`，共 `42254` 条。
   - 修复后 `low_quality_total=1498`，比例 `3.55%`。
   - `target_contains_glued_function_word=1`，只剩 `qualityof industrial installationengineering`。
   - 指定合法词断言：
     - `information` = valid
     - `INCOTERMS` = valid
     - `instantaneous` = valid
     - `granulation` = valid
     - `forklift` = valid
   - 指定脏词断言：
     - `qualityof industrial installationengineering` = low_quality / `target_contains_glued_function_word`

已跑相关回归：

```bash
python3 -m unittest tests.test_term_policy tests.test_pipeline_small tests.test_audit
Ran 33 tests in 131.126s
OK
```
