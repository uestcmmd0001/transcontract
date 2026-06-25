from pathlib import Path
from typing import Iterable, List, Union

from docx import Document
from docx.document import Document as DocumentType
from docx.table import _Cell, Table
from docx.text.paragraph import Paragraph

from .models import Block


Container = Union[DocumentType, _Cell]


def read_docx_blocks(path: Union[str, Path]) -> List[Block]:
    doc = Document(str(path))
    blocks: List[Block] = []
    _walk_container(doc, "body", blocks)
    for index, block in enumerate(blocks, start=1):
        block.id = f"b{index:05d}"
    return blocks


def _walk_container(container: Container, path: str, blocks: List[Block]) -> None:
    para_index = 0
    table_index = 0
    for item in _iter_block_items(container):
        if isinstance(item, Paragraph):
            text = item.text.strip()
            blocks.append(
                Block(
                    id="",
                    type="paragraph",
                    text=text,
                    style=item.style.name if item.style is not None else "",
                    position_path=f"{path}/p[{para_index}]",
                )
            )
            para_index += 1
        elif isinstance(item, Table):
            blocks.append(_read_table(item, f"{path}/table[{table_index}]"))
            table_index += 1


def _read_table(table: Table, path: str) -> Block:
    children: List[Block] = []
    for row_index, row in enumerate(table.rows):
        for cell_index, cell in enumerate(row.cells):
            cell_path = f"{path}/row[{row_index}]/cell[{cell_index}]"
            cell_children: List[Block] = []
            _walk_container(cell, cell_path, cell_children)
            cell_text = "\n".join(child.text for child in cell_children if child.text.strip())
            children.append(
                Block(
                    id="",
                    type="cell",
                    text=cell_text,
                    position_path=cell_path,
                    children=cell_children,
                )
            )
    table_text = "\n".join(child.text for child in children if child.text.strip())
    return Block(
        id="",
        type="table",
        text=table_text,
        position_path=path,
        children=children,
        rows=len(table.rows),
        cols=len(table.columns),
    )


def _iter_block_items(parent: Container) -> Iterable[Union[Paragraph, Table]]:
    if isinstance(parent, DocumentType):
        parent_elm = parent.element.body
    else:
        parent_elm = parent._tc

    for child in parent_elm.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, parent)
        elif tag == "tbl":
            yield Table(child, parent)
