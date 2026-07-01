import json
from copy import deepcopy
from pathlib import Path
from typing import Iterable, List, Optional, Union

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Inches, Pt

from .chunker import _is_wrapper_table
from .column_roles import column_roles
from .lang_detect import detect_direction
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

    if layout not in {"column", "aligned-table", "mixed-bilingual"}:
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
    source_para_index = _build_source_para_index(template_docx_path)
    body_items: List[tuple[Block, Optional[Segment]]] = []
    for block in block_list:
        if block.type == "table" and _should_write_as_wrapper(block, layout):
            _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment, source_para_index)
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
            _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment, source_para_index)
            body_items = []
            _write_true_table(doc, block, segment_by_path, translation_by_segment, direction, mark_terms_by_segment)
            continue
        segment = _segment_for_block(block, segment_by_path, segment_list)
        if segment is None:
            if block.text.strip():
                _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment, source_para_index)
                body_items = []
                doc.add_paragraph(block.text)
            continue
        body_items.append((block, segment))
    _flush_body_table(doc, body_items, translation_by_segment, direction, mark_terms_by_segment, source_para_index)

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
    _set_two_column_widths(table, borders="none")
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
    _set_two_column_widths(table, borders="none")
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
    if direction == "mixed":
        segment_direction = detect_direction(segment.text).direction
        if segment_direction == "zh_to_en":
            # 中文段：左=译成的英文，右=中文原文（原文保留）
            return translated, para.text
        # 英文段：左=英文原文，右=英文原文（右栏永远是原文，不放中文译文）
        return para.text, para.text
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
    source_para_index=None,
) -> None:
    if not items:
        return
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    table.autofit = False
    for index, (block, segment) in enumerate(items):
        english_text, chinese_text = _row_texts(block, segment, translation_by_segment, direction)
        row = table.add_row()
        english_cell = row.cells[0]
        chinese_cell = row.cells[1]
        _clear_cell(english_cell)
        _clear_cell(chinese_cell)
        src_p = _source_para_node(source_para_index, block)
        original_text = (block.text or "").strip()
        # 原文侧（文本与原段落一致）→ deepcopy 原 OOXML，零损失保留 run 格式/编号/制表位
        english_paragraph = _fill_cell(english_cell, english_text, block, src_p, original_text)
        chinese_paragraph = _fill_cell(chinese_cell, chinese_text, block, src_p, original_text)
        _apply_language_fonts(english_paragraph, chinese_paragraph, direction)
        if mark_terms_by_segment and segment is not None:
            hits = mark_terms_by_segment.get(segment.id, [])
            if hits:
                # 标记两侧：源文侧标源术语(hit.source)，译文侧标对应译法(hit.target)。
                if direction == "mixed":
                    # 混合文档只译中文段：源文=右栏中文，译文=左栏英文
                    source_paragraph, target_paragraph = chinese_paragraph, english_paragraph
                else:
                    source_paragraph = _source_paragraph(english_paragraph, chinese_paragraph, direction)
                    target_paragraph = english_paragraph if source_paragraph is chinese_paragraph else chinese_paragraph
                _highlight_terms_in_paragraph(source_paragraph, segment.text, hits)
                _highlight_targets_in_paragraph(target_paragraph, target_paragraph.text or "", hits)
            _apply_language_fonts(english_paragraph, chinese_paragraph, direction)
    _set_two_column_widths(table, borders="none")


def _fill_cell(cell, text: str, block: Block, src_p, original_text: str):
    """原文侧 deepcopy 原段落 OOXML（零损失）；译文侧走文本写入。"""
    if src_p is not None and text.strip() == original_text and original_text:
        return _clone_source_into_cell(cell, src_p)
    return _append_cell_paragraph(cell, text, block, 0)


def _clone_source_into_cell(cell, src_p):
    from docx.text.paragraph import Paragraph

    # 清掉单元格默认空段，插入原段落 OOXML 的深拷贝
    for p in list(cell._tc.findall(_qn("w:p"))):
        cell._tc.remove(p)
    new_p = deepcopy(src_p)
    _strip_section_break(new_p)
    cell._tc.append(new_p)
    return Paragraph(new_p, cell)


def _strip_section_break(p) -> None:
    """移除段落里的 <w:sectPr> 及其 header/footer 引用。

    源段落可能携带分节符，其 headerReference/footerReference 指向输入文档的
    关系 ID（rId…）。这些关系不会被复制进输出包，留下悬空引用会让 Word 判定
    文件损坏拒绝打开；分节符放进表格单元格本身也是非法 OOXML。
    """
    pPr = p.find(_qn("w:pPr"))
    if pPr is None:
        return
    for sect_pr in pPr.findall(_qn("w:sectPr")):
        pPr.remove(sect_pr)


def _qn(tag: str):
    from docx.oxml.ns import qn

    return qn(tag)


def _build_source_para_index(template_docx_path):
    """{position_path: 原段落 <w:p> element}，path 规则与 docx_reader 完全一致。"""
    if template_docx_path is None:
        return {}
    try:
        from .docx_reader import _iter_block_items
        from docx import Document as _Doc
        from docx.text.paragraph import Paragraph
        from docx.table import Table
    except Exception:
        return {}
    try:
        doc = _Doc(str(template_docx_path))
    except Exception:
        return {}
    index = {}

    def walk(container, path):
        para_i = 0
        table_i = 0
        for item in _iter_block_items(container):
            if isinstance(item, Paragraph):
                index[f"{path}/p[{para_i}]"] = item._p
                para_i += 1
            elif isinstance(item, Table):
                tpath = f"{path}/table[{table_i}]"
                for ri, row in enumerate(item.rows):
                    for ci, cell in enumerate(row.cells):
                        walk(cell, f"{tpath}/row[{ri}]/cell[{ci}]")
                table_i += 1

    walk(doc, "body")
    return index


def _source_para_node(source_para_index, block: Block):
    if not source_para_index or not block.position_path:
        return None
    return source_para_index.get(block.position_path)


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
            chinese_text, english_text = _stacked_table_texts(para.text, translated, direction)
            paragraph_index = para_index * 2
            paragraph = _append_cell_paragraph(target_cell, chinese_text, para, paragraph_index)
            _set_paragraph_font(paragraph, "Times New Roman", east_asia="宋体")
            english_paragraph = None
            if english_text:
                english_paragraph = _append_cell_paragraph(target_cell, english_text, para, paragraph_index + 1)
                _set_paragraph_font(english_paragraph, "Times New Roman")
            if mark_terms_by_segment and segment is not None:
                hits = mark_terms_by_segment.get(segment.id, [])
                source_paragraph = paragraph if direction == "zh_to_en" else english_paragraph
                target_paragraph = english_paragraph if direction == "zh_to_en" else paragraph
                if source_paragraph is not None:
                    _highlight_terms_in_paragraph(source_paragraph, para.text, hits)
                if target_paragraph is not None:
                    _highlight_targets_in_paragraph(target_paragraph, target_paragraph.text or "", hits)
        if not cell_block.children and cell_block.text.strip():
            _append_cell_paragraph(target_cell, cell_block.text, cell_block, 0)


def _stacked_table_texts(source_text: str, translated_text: str, direction: str):
    if direction == "zh_to_en":
        return source_text, translated_text
    return translated_text, source_text


def _set_two_column_widths(table, borders: str = "black") -> None:
    # 列宽贴近 LZL 样例（左英 3.0in / 右中 3.5in）
    left_w, right_w = Inches(3.0), Inches(3.5)
    table.columns[0].width = left_w
    table.columns[1].width = right_w
    for row in table.rows:
        row.cells[0].width = left_w
        row.cells[1].width = right_w
    if borders == "none":
        _apply_transparent_borders(table)
    else:
        _apply_black_borders(table)


def _apply_transparent_borders(table) -> None:
    """隐藏表格边框：外框+内线全部设为 none（透明），用于对照表布局。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn("w:tblBorders"))
    if existing is not None:
        tblPr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        borders.append(el)
    tblPr.append(borders)


def _apply_black_borders(table) -> None:
    """给表格套单线黑框（外框+内线），对齐 LZL-主合同 的 single/sz=4。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn("w:tblBorders"))
    if existing is not None:
        tblPr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tblPr.append(borders)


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


def _set_paragraph_font(paragraph, font_name: str, east_asia: str = None) -> None:
    from docx.oxml.ns import qn

    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_after = Pt(0)
    for run in paragraph.runs:
        run.font.name = font_name
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rfonts)
        rfonts.set(qn("w:ascii"), font_name)
        rfonts.set(qn("w:hAnsi"), font_name)
        if east_asia:
            rfonts.set(qn("w:eastAsia"), east_asia)


def _apply_language_fonts(left_paragraph, right_paragraph, direction: str) -> None:
    # 英文列 Times New Roman；中文列宋体（必须设 eastAsia，否则中文字体不生效）。
    if direction == "mixed":
        # mixed 下左栏恒英文、右栏恒中文（右栏可能是英文原文或中文原文，宋体兜底中文）
        _set_paragraph_font(left_paragraph, "Times New Roman")
        _set_paragraph_font(right_paragraph, "Times New Roman", east_asia="宋体")
        return
    roles = column_roles(direction)
    english_paragraph = left_paragraph if roles.english_col == "left" else right_paragraph
    chinese_paragraph = right_paragraph if roles.english_col == "left" else left_paragraph
    _set_paragraph_font(english_paragraph, "Times New Roman")
    _set_paragraph_font(chinese_paragraph, "Times New Roman", east_asia="宋体")


def _source_paragraph(left_paragraph, right_paragraph, direction: str):
    if direction == "mixed":
        return left_paragraph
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


def _highlight_targets_in_paragraph(paragraph, text: str, hits: List[TermHit]) -> None:
    """译文侧：按 hit.target 在译文中按字符串查找定位并高亮，体现术语映射已落实。"""
    if not hits or not text:
        return
    spans = []
    lowered = text.lower()
    for hit in hits:
        target = (getattr(hit, "target", "") or "").strip()
        if not target:
            continue
        pos = lowered.find(target.lower())
        if pos < 0:
            continue
        spans.append((pos, pos + len(target), hit))
    if not spans:
        return
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    style = paragraph.style
    paragraph.clear()
    paragraph.style = style
    cursor = 0
    for start, end, hit in spans:
        if start < cursor:
            continue
        if start > cursor:
            paragraph.add_run(text[cursor:start])
        run = paragraph.add_run(text[start:end])
        _mark_term_run(run, hit)
        cursor = end
    if cursor < len(text):
        paragraph.add_run(text[cursor:])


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
