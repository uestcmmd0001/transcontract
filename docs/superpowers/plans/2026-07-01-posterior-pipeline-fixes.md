# Posterior Pipeline Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the prior/posterior terminology pipelines from `问题整理-01.md`, add Word table glossary support, and verify all behavior with TDD plus integration tests whose logs are stored under `runs/codex-test`.

**Architecture:** Introduce plan-aware stage helpers and a small pipeline context so prior and posterior flows are executed independently while sharing reusable stage implementations. Keep CLI unchanged. Make glossary loading source-agnostic for `.xlsx` and `.docx`, make posterior cache/actions/audit/progress reliable, and add focused regression tests for each repaired behavior.

**Tech Stack:** Python 3.9, unittest/pytest, python-docx, openpyxl, existing `translator_app` modules.

---

## Files

- Modify: `translator_app/glossary.py` for `.docx` glossary parsing and cache keys.
- Modify: `translator_app/translation_cache.py` for typed intermediate translation cache reads.
- Modify: `translator_app/translator/base.py` for Pass 1 cache term maps, Pass 2 action IDs, failure status, and Pass 2 concurrency.
- Modify: `translator_app/term_aligner.py` for stricter alignment semantics.
- Modify: `translator_app/post_editor.py` for system-owned action metadata and Pass 2 highlight inputs.
- Modify: `translator_app/audit_collector.py` and `translator_app/audit_export.py` for posterior audit statuses.
- Modify: `translator_app/pipeline.py` for plan-aware stages, posterior reuse, stable input paths, artifacts, and progress.
- Modify: `translator_app/api.py` for `/jobs` progress callback and API term-mode plumbing.
- Add/modify tests in `tests/test_glossary.py`, `tests/test_translation_cache.py`, `tests/test_translator.py`, `tests/test_term_aligner.py`, `tests/test_post_editor.py`, `tests/test_posterior_pipeline.py`, `tests/test_audit.py`, and `tests/test_api.py` if present.

## Tasks

### Task 1: Glossary Sources and Cache

- [ ] Write failing tests for loading terms from a Word table `.docx`, preserving table row lineage and matching both directions.
- [ ] Write failing test that `load_glossary()` rejects unsupported suffixes with a clear `ValueError`.
- [ ] Implement `.docx` parser using `python-docx` table rows, sharing row extraction with xlsx where possible.
- [ ] Run focused glossary tests and save output to `runs/codex-test/10-glossary.log`.

### Task 2: Translation Cache and Pass 1 Term Maps

- [ ] Write failing test that `TranslationCache` can read an `IntermediateTranslation` with `term_map`.
- [ ] Write failing test that `HttpTranslator.translate_free_segments()` preserves `term_map` when Pass 1 cache hits.
- [ ] Implement typed cache read and update Pass 1 cache path to use it.
- [ ] Run focused cache/translator tests and save output to `runs/codex-test/20-cache-pass1.log`.

### Task 3: Pass 2 Actions, Failure Status, Concurrency, and Highlight Metadata

- [ ] Write failing test that `_rewrite_batch()` attaches `segment_id` to LLM actions.
- [ ] Write failing test that exception fallback actions include `segment_id` and results use `raw_status="failed"`.
- [ ] Write failing test that `rewrite_terms()` uses `max_concurrency` for multiple pending batches.
- [ ] Write failing test that `build_pass2_term_hits()` receives revised actions and can build highlight terms.
- [ ] Implement minimal changes in `translator/base.py` and `post_editor.py`.
- [ ] Run focused tests and save output to `runs/codex-test/30-pass2.log`.

### Task 4: Align Semantics

- [ ] Write failing test that target substring inside a longer Chinese term such as `冷却水泵` does not count as already-correct use of `冷却水`.
- [ ] Implement stricter posterior alignment target matching separate from validation `_contains_target()`.
- [ ] Run focused align tests and save output to `runs/codex-test/40-align.log`.

### Task 5: Plan-Aware Pipeline, Posterior Reuse, Inputs, Progress, Artifacts

- [ ] Write failing tests for posterior resume from `align`, including reuse of `translate_free` and `glossary`.
- [ ] Write failing tests that posterior audit/output use explicit input paths rather than guessing files in `run.path/input`.
- [ ] Write failing tests that posterior progress reports `translate_free`, `align`, and `term_rewrite`.
- [ ] Write failing tests that posterior output/audit artifacts are recorded in manifest.
- [ ] Implement `PipelineContext`, plan-aware `_stage_index()`, `_should_reuse()`, `_infer_resume_stage()`, and posterior reuse branches.
- [ ] Keep `cli.py` unchanged.
- [ ] Run focused posterior pipeline tests and save output to `runs/codex-test/50-posterior-pipeline.log`.

### Task 6: Posterior Audit

- [ ] Write failing test that posterior audit statuses include `revised` and `revision_failed` from revision actions.
- [ ] Implement posterior audit collector/export status metadata without breaking prior audit.
- [ ] Run audit tests and save output to `runs/codex-test/60-posterior-audit.log`.

### Task 7: API Progress and Term Mode

- [ ] Write failing test that `/jobs` path passes a progress callback into `run_pipeline()`.
- [ ] Write failing test that API can pass `term_mode` to `run_pipeline()` without touching CLI.
- [ ] Implement minimal API parameter plumbing and job progress storage.
- [ ] Run API tests and save output to `runs/codex-test/70-api.log`.

### Task 8: Integration Verification

- [ ] Run all focused changed tests.
- [ ] Run `python3 -m pytest tests -q` and save output to `runs/codex-test/99-full-pytest.log`.
- [ ] Compare results with baseline `runs/codex-test/01-baseline-pytest.log`.
- [ ] Summarize delivered fixes, remaining baseline failures if any, and expected-vs-actual results.
