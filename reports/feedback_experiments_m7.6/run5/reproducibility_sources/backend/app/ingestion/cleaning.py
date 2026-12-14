"""Conservative whitespace cleaning with lossless raw content and source mapping.

No Unicode normalization, word segmentation, semantic rewriting or chunking here.
Markdown syntax, lists, tables, code, URLs and synthetic notices remain content.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from app.ingestion.loader import LoadedDocument

POLICY_VERSION = 'whitespace-v1'
_SPACE = re.compile(r'[ \t\r\n]')
_NUMBER = re.compile(r'\d+(?:[.,:/-]\d+)*')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


class CleaningError(ValueError):
    pass


@dataclass
class CleanedBlock:
    raw_text: str
    cleaned_text: str
    locator: dict[str, Any]
    # One entry per cleaned line: 1-based line within the raw block, not a new source offset.
    raw_line_numbers: list[int]
    raw_record: dict[str, Any] | None
    record: dict[str, Any] | None
    is_empty: bool
    changes: dict[str, int]
    checks: dict[str, bool]
    warnings: list[str]


@dataclass
class CleanedDocument:
    source_id: str
    source_path: str
    kind: str
    sha256: str
    policy_version: str
    metadata: dict[str, Any]
    blocks: list[CleanedBlock]
    warnings: list[str]


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _clean_lines(text: str, markdown: bool):
    changes = dict(line_endings=0, trailing_whitespace_lines=0, blank_lines_removed=0)
    changes['line_endings'] = text.count('\r')
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    # The terminal separator is not an extra source line.
    if lines and lines[-1] == '':
        lines.pop()
    output = []
    fence_char, fence_size = None, 0
    for number, line in enumerate(lines, 1):
        match = _FENCE.match(line) if markdown else None
        protected = bool(markdown and (fence_char or line.startswith(('    ', '\t'))))
        if match:
            marker, rest = match.groups()
            if fence_char is None and (marker[0] != '`' or '`' not in rest):
                fence_char, fence_size = marker[0], len(marker)
                protected = True
            elif fence_char == marker[0] and len(marker) >= fence_size and not rest.strip():
                protected = True
                fence_char, fence_size = None, 0
        cleaned = line
        if not protected:
            cleaned = line.rstrip(' \t')
            # Two terminal spaces carry Markdown hard-break semantics.
            if markdown and cleaned and line.endswith('  '):
                cleaned += '  '
            if cleaned != line:
                changes['trailing_whitespace_lines'] += 1
        blank = not cleaned.strip(' \t')
        if blank and not protected:
            if not output or (not output[-1][0].strip(' \t') and not output[-1][2]):
                changes['blank_lines_removed'] += 1
                continue
            cleaned = ''
        output.append((cleaned, number, protected))
    while output and not output[-1][0].strip(' \t') and not output[-1][2]:
        output.pop()
        changes['blank_lines_removed'] += 1
    result = '\n'.join(line for line, _, _ in output)
    # A terminal separator inside an open/indented code block is content. Keep it
    # so repeated cleaning cannot gradually remove trailing code blank lines.
    if output and text.endswith(('\n', '\r')) and markdown and (fence_char or lines[-1].startswith(('    ', '\t'))):
        result += '\n'
    line_map = [number for _, number, _ in output]
    return result, line_map, changes


def clean_document(document: LoadedDocument) -> CleanedDocument:
    blocks = []
    for block in document.blocks:
        # CSV/JSON/table values stay byte-for-byte equal as Python strings/values.
        if block.record is not None:
            cleaned = block.text
            line_map = list(range(1, len(block.text.split('\n')) + 1)) if block.text else []
            changes = dict(line_endings=0, trailing_whitespace_lines=0, blank_lines_removed=0)
        else:
            cleaned, line_map, changes = _clean_lines(block.text, document.kind == 'markdown')
        raw_record, record = deepcopy(block.record), deepcopy(block.record)
        checks = {
            'non_whitespace_content_preserved': _SPACE.sub('', block.text) == _SPACE.sub('', cleaned),
            'numeric_literals_preserved': _NUMBER.findall(block.text) == _NUMBER.findall(cleaned),
            'record_preserved': record == block.record,
        }
        if not all(checks.values()):
            raise CleaningError('Content preservation failed for ' + document.source_id)
        warnings = []
        if any(ord(char) < 32 and char not in '\r\n\t' for char in block.text):
            warnings.append('Control characters retained; manual review needed.')
        if any(char in block.text for char in ('\u200b', '\ufeff')):
            warnings.append('Zero-width/BOM characters inside content retained; review before normalization.')
        blocks.append(CleanedBlock(block.text, cleaned, deepcopy(block.locator), line_map,
                                   raw_record, record, not cleaned.strip(' \t\r\n'),
                                   changes, checks, warnings))
    return CleanedDocument(document.source_id, document.source_path, document.kind, document.sha256,
                           POLICY_VERSION, deepcopy(document.metadata), blocks, list(document.warnings))
