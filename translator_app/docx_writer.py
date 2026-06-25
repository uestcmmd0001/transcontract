import json
from copy import deepcopy
from pathlib import Path
from typing import Iterable, List, Optional, Union

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Inches, Pt

from .chunker import _is_wrapper_table
from .column_roles import column_roles
from .models import Block, FilteredTermHit, Segment, TermHit, TranslationResult
from .term_policy import SoftTermHit


def write_bilingual_docx(
    output_path: Union[str, Path],
    blocks: Iterable[Block],
    segments: Iterable[Segment],
    translations: Iterable[TranslationResult],
    direction: str,
    structure_report_path: Union[str, Path, None] = None,
    template_docx_path: Union[str, Path, None] = None,
    mark_terms: Iterable[TermHit] = (),
    layout: str = "column",
) -> Path:
    block_list = list(blocks)
    segment_list = list(segments)
    translation_by_segment = {item.segment_id: item for item in translations}
    segment_by_path = {segment.position_path: segment for segment in segment_list if segment.position_path}
    mark_terms_by_segment = _terms_by_segment(mark_terms)

    if layout not in {"column", "aligned-table"}:
        raise ValueError(f"Unknown layout: {layout}")

    if template_docx_path is not None and _has_single_wrapper_table(block_list) and layout == "column":
        return _write_from_template(
            output_path,
            template_docx_path,
            block_list,
            segment_by_path,
            translation_by_segment,
            direction,
            structure_report_path,
            mark_terms_by_segment,
        )

    doc = Document()
    structure_report = {"wrapper_tables": [], "true_tables": []}
    body_items: List[tuple[Block, Optional[Segment]]] = []
    for block in block_list:
        if block.type == "table" and _should_write_as_wrapper(block, layout):
            _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment)
            body_items = []
            if layout == "aligned-table":
                _write_aligned_wrapper_table(
                    doc,
                    block,
                    segment_by_path,
                    translation_by_segment,
                    direction,
                    structure_report,
                    mark_terms_by_segment,
                )
            else:
                _write_wrapper_table(
                    doc,
                    block,
                    segment_by_path,
                    translation_by_segment,
                    direction,
                    structure_report,
                    mark_terms_by_segment,
                )
            continue
        if block.type == "table":
            _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment)
            body_items = []
            _write_true_table(doc, block, segment_by_path, translation_by_segment, direction, mark_terms_by_segment)
            continue
        segment = _segment_for_block(block, segment_by_path, segment_list)
        if segment is None:
            if block.text.strip():
                _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment)
                body_items = []
                doc.add_paragraph(block.text)
            continue
        body_items.append((block, segment))
    _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output))
    if structure_report_path is not None:
        report_path = Path(structure_report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(structure_report, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def _has_single_wrapper_table(blocks: List[Block]) -> bool:
    return len(blocks) == 1 and blocks[0].type == "table" and _is_wrapper_table(blocks[0])


def _should_write_as_wrapper(block: Block, layout: str) -> bool:
    if _is_wrapper_table(block):
        return True
    return layout == "aligned-table" and block.rows == 1 and block.cols == 1 and len(block.children) == 1


def _write_from_template(
    output_path: Union[str, Path],
    template_docx_path: Union[str, Path],
    blocks: List[Block],
    segment_by_path,
    translation_by_segment,
    direction: str,
    structure_report_path: Union[str, Path, None],
    mark_terms_by_segment,
) -> Path:
    doc = Document(str(template_docx_path))
    block = blocks[0]
    table = doc.tables[0]
    original_cell = table.rows[0].cells[0]
    original_tc = deepcopy(original_cell._tc)
    table.add_column(Inches(3.4))
    left_cell = table.rows[0].cells[0]
    right_cell = table.rows[0].cells[1]
    _replace_cell_content(right_cell, original_tc)
    items = _wrapper_paragraph_items(block, segment_by_path)
    _fill_template_cells(left_cell, right_cell, items, translation_by_segment, direction)
    _mark_template_source_cell(left_cell, right_cell, items, mark_terms_by_segment, direction)
    roles = column_roles(direction)
    source_cell = right_cell if roles.source_col == "right" else left_cell
    lost_styles = _lost_styles(items, source_cell.paragraphs)
    structure_report = {
        "wrapper_tables": [
            {
                "position_path": block.position_path,
                "input_paragraph_count": len(items),
                "input_non_empty_paragraph_count": sum(1 for para, _ in items if para.text.strip()),
                "input_empty_paragraph_count": sum(1 for para, _ in items if not para.text.strip()),
                "left_paragraph_count": len(left_cell.paragraphs),
                "right_paragraph_count": len(right_cell.paragraphs),
                "source_column": roles.source_col,
                "translation_column": roles.translation_col,
                "english_column": roles.english_col,
                "chinese_column": roles.chinese_col,
                "style_names": sorted({para.style for para, _ in items if para.style}),
                "lost_styles": lost_styles,
            }
        ],
        "true_tables": [],
    }
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output))
    if structure_report_path is not None:
        report_path = Path(structure_report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(structure_report, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def _replace_cell_content(cell, source_tc) -> None:
    tc_pr = cell._tc.tcPr
    cell._tc.clear_content()
    if tc_pr is not None and cell._tc.tcPr is None:
        cell._tc.insert(0, deepcopy(tc_pr))
    for child in source_tc.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "tcPr":
            continue
        cell._tc.append(deepcopy(child))


def _fill_template_cells(left_cell, right_cell, items, translation_by_segment, direction: str) -> None:
    for index, (para_block, segment) in enumerate(items):
        left_text, right_text = _row_texts(para_block, segment, translation_by_segment, direction)
        left_paragraph = _template_paragraph_at(left_cell, index, para_block)
        right_paragraph = _template_paragraph_at(right_cell, index, para_block)
        left_paragraph.text = left_text
        right_paragraph.text = right_text
        left_paragraph.paragraph_format.space_after = Pt(0)
        right_paragraph.paragraph_format.space_after = Pt(0)
        _apply_language_fonts(left_paragraph, right_paragraph, direction)


def _template_paragraph_at(cell, index: int, block: Block):
    if index >= len(cell.paragraphs):
        paragraph = cell.add_paragraph()
        _apply_paragraph_style(paragraph, block)
        return paragraph
    return cell.paragraphs[index]


def _mark_template_source_cell(left_cell, right_cell, items, mark_terms_by_segment, direction: str) -> None:
    if not mark_terms_by_segment:
        return
    roles = column_roles(direction)
    source_cell = right_cell if roles.source_col == "right" else left_cell
    for index, (para_block, segment) in enumerate(items):
        if segment is None or index >= len(source_cell.paragraphs):
            continue
        terms = mark_terms_by_segment.get(segment.id, [])
        if not terms:
            continue
        _rewrite_paragraph_with_highlights(source_cell.paragraphs[index], para_block.text, terms)


def _body_items_from_wrapper(block: Block, segment_by_path) -> List[tuple[Block, Optional[Segment]]]:
    items: List[tuple[Block, Optional[Segment]]] = []
    for cell in block.children:
        for para in cell.children:
            segment = segment_by_path.get(para.position_path)
            if para.text.strip():
                items.append((para, segment))
    return items


def _write_wrapper_table(
    doc,
    block: Block,
    segment_by_path,
    translation_by_segment,
    direction: str,
    report,
    mark_terms_by_segment,
) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.autofit = False
    _set_two_column_widths(table)
    left_cell = table.rows[0].cells[0]
    right_cell = table.rows[0].cells[1]
    _clear_cell(left_cell)
    _clear_cell(right_cell)
    items = _wrapper_paragraph_items(block, segment_by_path)
    roles = column_roles(direction)
    for index, (para, segment) in enumerate(items):
        left_text, right_text = _row_texts(para, segment, translation_by_segment, direction)
        left_paragraph = _append_cell_paragraph(left_cell, left_text, para, index)
        right_paragraph = _append_cell_paragraph(right_cell, right_text, para, index)
        _apply_language_fonts(left_paragraph, right_paragraph, direction)
        if segment is not None:
            source_paragraph = _source_paragraph(left_paragraph, right_paragraph, direction)
            source_text = para.text
            _highlight_terms_in_paragraph(source_paragraph, source_text, mark_terms_by_segment.get(segment.id, []))
            _apply_language_fonts(left_paragraph, right_paragraph, direction)
    lost_styles = _lost_styles(items, right_cell.paragraphs)
    report["wrapper_tables"].append(
        {
            "position_path": block.position_path,
            "input_paragraph_count": len(items),
            "input_non_empty_paragraph_count": sum(1 for para, _ in items if para.text.strip()),
            "input_empty_paragraph_count": sum(1 for para, _ in items if not para.text.strip()),
            "left_paragraph_count": len(left_cell.paragraphs),
            "right_paragraph_count": len(right_cell.paragraphs),
            "style_names": sorted({para.style for para, _ in items if para.style}),
            "lost_styles": lost_styles,
            "source_column": roles.source_col,
            "translation_column": roles.translation_col,
        }
    )


def _write_aligned_wrapper_table(
    doc,
    block: Block,
    segment_by_path,
    translation_by_segment,
    direction: str,
    report,
    mark_terms_by_segment,
) -> None:
    items = _wrapper_paragraph_items(block, segment_by_path)
    table = doc.add_table(rows=max(1, len(items)), cols=2)
    table.style = "Table Grid"
    table.autofit = False
    _set_two_column_widths(table)
    for index, (para, segment) in enumerate(items):
        row = table.rows[index]
        left_cell = row.cells[0]
        right_cell = row.cells[1]
        _clear_cell(left_cell)
        _clear_cell(right_cell)
        left_text, right_text = _row_texts(para, segment, translation_by_segment, direction)
        left_paragraph = _append_cell_paragraph(left_cell, left_text, para, 0)
        right_paragraph = _append_cell_paragraph(right_cell, right_text, para, 0)
        _apply_language_fonts(left_paragraph, right_paragraph, direction)
        if segment is not None:
            source_paragraph = _source_paragraph(left_paragraph, right_paragraph, direction)
            _highlight_terms_in_paragraph(source_paragraph, para.text, mark_terms_by_segment.get(segment.id, []))
            _apply_language_fonts(left_paragraph, right_paragraph, direction)
    report["wrapper_tables"].append(
        {
            "position_path": block.position_path,
            "layout": "aligned-table",
            "input_paragraph_count": len(items),
            "input_non_empty_paragraph_count": sum(1 for para, _ in items if para.text.strip()),
            "input_empty_paragraph_count": sum(1 for para, _ in items if not para.text.strip()),
            "row_count": len(table.rows),
            "column_count": len(table.columns),
            "style_names": sorted({para.style for para, _ in items if para.style}),
            "lost_styles": [],
        }
    )


def _wrapper_paragraph_items(block: Block, segment_by_path) -> List[tuple[Block, Optional[Segment]]]:
    items: List[tuple[Block, Optional[Segment]]] = []
    for cell in block.children:
        for para in cell.children:
            segment = segment_by_path.get(para.position_path)
            items.append((para, segment))
    return items


def _segment_for_block(block: Block, segment_by_path, segment_list: List[Segment]):
    if block.position_path:
        segment = segment_by_path.get(block.position_path)
        if segment is not None:
            return segment
    for segment in segment_list:
        if segment.block_id == block.id:
            return segment
    return None


def _row_texts(para: Block, segment: Optional[Segment], translation_by_segment, direction: str):
    if segment is None:
        return para.text, para.text
    translated = _render_translation(translation_by_segment.get(segment.id))
    roles = column_roles(direction)
    source_text = para.text
    translation_text = translated
    left_text = source_text if roles.source_col == "left" else translation_text
    right_text = source_text if roles.source_col == "right" else translation_text
    return left_text, right_text


def _flush_body_table(
    doc,
    items: List[tuple[Block, Optional[Segment]]],
    translation_by_segment,
    direction: str,
    mark_terms_by_segment=None,
) -> None:
    if not items:
        return
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.autofit = False
    _set_two_column_widths(table)
    english_cell = table.rows[0].cells[0]
    chinese_cell = table.rows[0].cells[1]
    _clear_cell(english_cell)
    _clear_cell(chinese_cell)
    for index, (block, segment) in enumerate(items):
        english_text, chinese_text = _row_texts(block, segment, translation_by_segment, direction)
        english_paragraph = _append_cell_paragraph(english_cell, english_text, block, index)
        chinese_paragraph = _append_cell_paragraph(chinese_cell, chinese_text, block, index)
        _apply_language_fonts(english_paragraph, chinese_paragraph, direction)
        if mark_terms_by_segment and segment is not None:
            source_paragraph = _source_paragraph(english_paragraph, chinese_paragraph, direction)
            source_text = segment.text
            _highlight_terms_in_paragraph(source_paragraph, source_text, mark_terms_by_segment.get(segment.id, []))
            _apply_language_fonts(english_paragraph, chinese_paragraph, direction)


def _write_true_table(doc, block: Block, segment_by_path, translation_by_segment, direction: str, mark_terms_by_segment=None) -> None:
    rows = max(1, block.rows)
    cols = max(1, block.cols)
    table = doc.add_table(rows=rows, cols=cols)
    table.style = "Table Grid"
    for index, cell_block in enumerate(block.children):
        row_index = index // cols
        col_index = index % cols
        if row_index >= rows:
            continue
        target_cell = table.rows[row_index].cells[col_index]
        _clear_cell(target_cell)
        for para_index, para in enumerate(cell_block.children):
            segment = segment_by_path.get(para.position_path)
            translated = _render_translation(translation_by_segment.get(segment.id)) if segment else ""
            stacked = [para.text, translated]
            text = "\n".join(item for item in stacked if item)
            paragraph = _append_cell_paragraph(target_cell, text, para, para_index)
            if translated:
                _set_paragraph_font(paragraph, "Times New Roman")
            if mark_terms_by_segment and segment is not None:
                _highlight_terms_in_paragraph(paragraph, text, mark_terms_by_segment.get(segment.id, []))
        if not cell_block.children and cell_block.text.strip():
            _append_cell_paragraph(target_cell, cell_block.text, cell_block, 0)


def _set_two_column_widths(table) -> None:
    table.columns[0].width = Inches(3.4)
    table.columns[1].width = Inches(3.4)
    for row in table.rows:
        row.cells[0].width = Inches(3.4)
        row.cells[1].width = Inches(3.4)


def _clear_cell(cell) -> None:
    cell.text = ""


def _append_cell_paragraph(cell, text: str, block: Block, index: int):
    paragraph = cell.paragraphs[0] if index == 0 and not cell.paragraphs[0].text else cell.add_paragraph()
    _apply_paragraph_style(paragraph, block)
    paragraph.text = text
    paragraph.paragraph_format.space_after = Pt(0)
    for run in paragraph.runs:
        run.font.size = Pt(10)
        if _is_heading(block):
            run.bold = True
            run.font.size = Pt(12)
    return paragraph


def _render_translation(result: TranslationResult) -> str:
    if result is None:
        return ""
    if result.raw_status == "failed" or not result.text.strip():
        return f"翻译失败: {result.error or 'unknown error'}"
    return result.text


def _is_heading(block: Block) -> bool:
    return block.type == "heading" or block.style.lower().startswith("heading")


def _apply_paragraph_style(paragraph, block: Block) -> None:
    if not block.style:
        return
    try:
        paragraph.style = block.style
    except Exception:
        return


def _lost_styles(items: List[tuple[Block, Optional[Segment]]], output_paragraphs) -> List[dict]:
    losses = []
    for index, ((block, _), paragraph) in enumerate(zip(items, output_paragraphs)):
        source_style = block.style or ""
        output_style = paragraph.style.name if paragraph.style is not None else ""
        if source_style and output_style != source_style:
            losses.append(
                {
                    "index": index,
                    "source_style": source_style,
                    "right_style": output_style,
                }
            )
    return losses


def _set_paragraph_font(paragraph, font_name: str) -> None:
    for run in paragraph.runs:
        run.font.name = font_name


def _apply_language_fonts(left_paragraph, right_paragraph, direction: str) -> None:
    roles = column_roles(direction)
    english_paragraph = left_paragraph if roles.english_col == "left" else right_paragraph
    _set_paragraph_font(english_paragraph, "Times New Roman")


def _source_paragraph(left_paragraph, right_paragraph, direction: str):
    roles = column_roles(direction)
    return left_paragraph if roles.source_col == "left" else right_paragraph


def _stack_contains_english_first(direction: str) -> bool:
    return column_roles(direction).source_col == "left"


def _terms_by_segment(mark_terms: Iterable[TermHit]):
    grouped = {}
    for hit in mark_terms or []:
        if isinstance(hit, FilteredTermHit):
            continue
        grouped.setdefault(hit.segment_id, []).append(hit)
    for hits in grouped.values():
        hits.sort(key=lambda item: (item.start, -(item.end - item.start)))
    return grouped


def _rewrite_paragraph_with_highlights(paragraph, text: str, hits: List[TermHit]) -> None:
    style = paragraph.style
    paragraph.clear()
    paragraph.style = style
    cursor = 0
    for hit in hits:
        start = max(0, min(len(text), hit.start))
        end = max(start, min(len(text), hit.end))
        if start < cursor:
            continue
        if start > cursor:
            paragraph.add_run(text[cursor:start])
        run = paragraph.add_run(text[start:end])
        _mark_term_run(run, hit)
        _add_term_comment(paragraph, run, hit)
        cursor = end
    if cursor < len(text):
        paragraph.add_run(text[cursor:])


def _highlight_terms_in_paragraph(paragraph, text: str, hits: List[TermHit]) -> None:
    if hits:
        _rewrite_paragraph_with_highlights(paragraph, text, hits)


def _mark_term_run(run, hit: TermHit) -> None:
    if isinstance(hit, SoftTermHit):
        run.font.underline = True
        return
    run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _add_term_comment(paragraph, run, hit: TermHit) -> None:
    document = paragraph.part.document
    if not hasattr(document, "add_comment"):
        return
    document.add_comment(run, text=_term_comment_text(hit), author="Transcontract", initials="TC")


def _term_comment_text(hit: TermHit) -> str:
    rows = ", ".join(str(item) for item in hit.glossary_rows) or "-"
    level = "soft" if isinstance(hit, SoftTermHit) else "hard"
    return f"术语: {hit.source} -> {hit.target}\n词表行: {rows}\n级别: {level}"
