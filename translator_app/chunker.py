from typing import Iterable, List

from .lang_detect import is_translatable_text
from .models import Block, Segment


WRAPPER_TABLE_THRESHOLD = 20


def blocks_to_segments(blocks: Iterable[Block]) -> List[Segment]:
    segments: List[Segment] = []
    for block in blocks:
        if block.type == "table" and _is_wrapper_table(block):
            _append_child_segments(segments, block, block.children)
            continue
        if block.type == "table":
            _append_child_segments(segments, block, block.children)
            continue
        text = block.text.strip()
        if not text or not is_translatable_text(text):
            continue
        segments.append(
            Segment(id=f"s{len(segments) + 1:05d}", block_id=block.id, text=text, position_path=block.position_path)
        )
    return segments


def _is_wrapper_table(block: Block) -> bool:
    return block.rows == 1 and block.cols == 1 and len(block.children) == 1 and len(block.children[0].children) >= WRAPPER_TABLE_THRESHOLD


def _append_child_segments(segments: List[Segment], table_block: Block, children: Iterable[Block]) -> None:
    for child in children:
        if child.type == "cell":
            _append_child_segments(segments, table_block, child.children)
            continue
        text = child.text.strip()
        if not text or not is_translatable_text(text):
            continue
        segments.append(
            Segment(
                id=f"s{len(segments) + 1:05d}",
                block_id=table_block.id,
                text=text,
                position_path=child.position_path,
            )
        )
