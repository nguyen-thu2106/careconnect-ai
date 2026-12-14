"""Recursive display-text spans, exact post-PyVi token budgets, stable UUIDs."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any
import unicodedata
import uuid

from app.config import ENV_FILE, environment_value
from app.ingestion.normalization import NormalizedDocument
from app.text_preprocessing import PREPROCESSING_VERSION, prepare_embedding_text, segmentation_preserves_content

POLICY_VERSION = 'recursive-bkai-v1'
_NAMESPACE = uuid.UUID('b3a3958a-154b-443e-a4d2-f47d36623737')


class ChunkingError(ValueError):
    pass


@dataclass(frozen=True)
class ChunkingSettings:
    max_tokens: int = 256
    overlap_tokens: int = 32

    def __post_init__(self):
        if type(self.max_tokens) is not int or not 4 <= self.max_tokens <= 256:
            raise ChunkingError('max_tokens must be an integer from 4 to 256.')
        if type(self.overlap_tokens) is not int or not 0 <= self.overlap_tokens < self.max_tokens - 2:
            raise ChunkingError('overlap_tokens must be below the usable token budget.')


@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    source_path: str
    source_sha256: str
    block_index: int
    display_text: str
    embedding_text: str
    embedding_text_state: str
    token_count: int
    overlap_tokens: int
    core_char_start: int
    locator: dict[str, Any]
    heading_path: list[str]
    record: dict[str, Any] | None
    policy: dict[str, Any]


class TokenBudget:
    """Tokenizer facade. Does not instantiate SentenceTransformer or load weights."""
    def __init__(self, tokenizer, model_id, revision):
        self.tokenizer = tokenizer
        self.model_id, self.revision = model_id, revision
        if tokenizer.num_special_tokens_to_add(pair=False) != 2:
            raise ChunkingError('BKAI tokenizer must use two special tokens.')

    @classmethod
    def local_bkai(cls):
        spec = json.loads((ENV_FILE.parent / 'config/embedding_model.json').read_text(encoding='utf-8'))
        for key, value in [('EMBEDDING_MODEL', spec['model_id']), ('EMBEDDING_REVISION', spec['revision'])]:
            if environment_value(key, value) != value:
                raise ChunkingError('Chunking expects the selected pinned BKAI model/revision.')
        path = Path(environment_value('EMBEDDING_MODEL_PATH', str(ENV_FILE.parent / '.local/models/bkai-vietnamese-bi-encoder' / spec['revision'])))
        try:
            provenance = json.loads((path / 'careconnect_model.json').read_text(encoding='utf-8'))
            if any(provenance.get(key) != spec[key] for key in ('model_id', 'revision')):
                raise ChunkingError('Local tokenizer provenance differs from the selected model.')
            from transformers import AutoTokenizer
            tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True,
                                                      trust_remote_code=False, use_fast=False)
        except (OSError, ImportError, ValueError) as exc:
            raise ChunkingError('Cannot load local BKAI tokenizer. Run setup_embedding.py and install '
                                'backend/requirements-chunking.txt. ' + type(exc).__name__) from exc
        return cls(tokenizer, spec['model_id'], spec['revision'])

    def count(self, segmented: str, special=True):
        return len(self.tokenizer.encode(segmented, add_special_tokens=special, truncation=False, verbose=False))


def _trim(text, start, end):
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _sections(text, markdown):
    if not markdown:
        return [(0, len(text), [])]
    sections, headings = [], []
    start, offset, fence_char, fence_size = 0, 0, None, 0
    for line in text.splitlines(keepends=True):
        fence = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)', line.rstrip('\r\n'))
        protected = fence_char is not None or line.startswith(('    ', '\t'))
        if fence:
            marker, rest = fence.groups()
            if fence_char is None and (marker[0] != '`' or '`' not in rest):
                fence_char, fence_size = marker[0], len(marker)
                protected = True
            elif fence_char == marker[0] and len(marker) >= fence_size and not rest.strip():
                fence_char = None
                protected = True
        match = re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$', line.rstrip('\r\n')) if not protected else None
        if match:
            if offset > start:
                sections.append((start, offset, [title for _, title in headings]))
            level, title = len(match[1]), match[2]
            headings = [(depth, value) for depth, value in headings if depth < level] + [(level, title)]
            start = offset
        offset += len(line)
    if start < len(text):
        sections.append((start, len(text), [title for _, title in headings]))
    return sections


def _cluster_boundaries(text, start, end):
    # Never split a combining sequence, variation selector or ZWJ sequence.
    return [i for i in range(start + 1, end)
            if not unicodedata.combining(text[i]) and text[i] not in '\ufe0e\ufe0f\u200d'
            and text[i - 1] != '\u200d']


class RecursiveChunker:
    def __init__(self, budget: TokenBudget, settings=ChunkingSettings()):
        self.budget, self.settings = budget, settings

    def chunk_document(self, document: NormalizedDocument) -> list[Chunk]:
        if not isinstance(document, NormalizedDocument) or document.preprocessing_version != PREPROCESSING_VERSION:
            raise ChunkingError('Expected the approved normalized document format.')
        if document.segmenter_version != '0.1.1' or document.embedding_text_state != 'word_segmented':
            raise ChunkingError('Unsupported preprocessing/segmenter state.')
        settings = self.settings
        core_limit = settings.max_tokens - settings.overlap_tokens
        policy = dict(version=POLICY_VERSION, max_tokens=settings.max_tokens, overlap_target=settings.overlap_tokens,
                      model_id=self.budget.model_id, revision=self.budget.revision,
                      preprocessing_version=document.preprocessing_version, segmenter_version=document.segmenter_version)
        cache = {}

        def prepare(text):
            if text not in cache:
                segmented = prepare_embedding_text(text)
                if not segmentation_preserves_content(text, segmented):
                    raise ChunkingError('Segmentation changed content: ' + document.source_id)
                cache[text] = (segmented, self.budget.count(segmented))
            return cache[text]

        def atoms(text, start, end, level=0):
            start, end = _trim(text, start, end)
            if start == end:
                return []
            if prepare(text[start:end])[1] <= core_limit:
                return [(start, end)]
            patterns = [r'\n[ \t]*\n+', r'\n', r'(?<=[.!?])\s+(?=\S)', r'\s+']
            if level < len(patterns):
                cuts = [start + match.end() for match in re.finditer(patterns[level], text[start:end])]
            else:
                cuts = _cluster_boundaries(text, start, end)
            cuts = sorted(set([start] + [cut for cut in cuts if start < cut < end] + [end]))
            if len(cuts) == 2:
                if level <= len(patterns):
                    return atoms(text, start, end, level + 1)
                # An indivisible glyph may use the overlap reserve, never exceed max.
                if prepare(text[start:end])[1] <= settings.max_tokens:
                    return [(start, end)]
                raise ChunkingError('One indivisible text unit exceeds the token limit.')
            result = []
            for left, right in zip(cuts, cuts[1:]):
                result.extend(atoms(text, left, right, level + 1))
            return result

        result = []
        for block_index, block in enumerate(document.blocks):
            if not all(block.checks.values()):
                raise ChunkingError('Normalized block has failed preservation checks.')
            if block.is_empty:
                continue
            text = block.display_text
            sections = [(0, len(text), [])] if block.record is not None else _sections(text, document.kind == 'markdown')
            block_chunks = []
            for section_start, section_end, headings in sections:
                if block.record is not None:
                    start, end = _trim(text, section_start, section_end)
                    if prepare(text[start:end])[1] > settings.max_tokens:
                        raise ChunkingError('Structured record exceeds token limit; field-aware splitting is required: ' + document.source_id)
                    cores = [(start, end)]
                else:
                    pieces = atoms(text, section_start, section_end)
                    cores = []
                    for start, end in pieces:
                        if cores and prepare(text[cores[-1][0]:end])[1] <= core_limit:
                            cores[-1] = (cores[-1][0], end)
                        else:
                            cores.append((start, end))
                previous = None
                for core_start, end in cores:
                    start, overlap = core_start, 0
                    if previous and settings.overlap_tokens:
                        prev_start, prev_end = previous
                        prefix = text[prev_start:prev_end]
                        # For table-containing cores, overlap whole lines only.
                        pattern = r'(?m)^\S' if any(line.lstrip().startswith('|') for line in prefix.splitlines()) else r'\S+'
                        for match in re.finditer(pattern, prefix):
                            candidate = prev_start + match.start()
                            suffix = text[candidate:prev_end]
                            suffix_tokens = self.budget.count(prepare(suffix)[0], special=False)
                            if suffix_tokens <= settings.overlap_tokens and prepare(text[candidate:end])[1] <= settings.max_tokens:
                                start, overlap = candidate, suffix_tokens
                                break
                    display = text[start:end]
                    segmented, count = prepare(display)
                    if count > settings.max_tokens:
                        raise ChunkingError('Final chunk exceeds the exact tokenizer budget.')
                    raw_start = text.count('\n', 0, start)
                    raw_end = text.count('\n', 0, end - 1)
                    if raw_end >= len(block.raw_line_numbers):
                        raise ChunkingError('Missing raw line provenance for chunk.')
                    locator = dict(deepcopy(block.locator), display_char_start=start, display_char_end=end,
                                   raw_block_line_start=block.raw_line_numbers[raw_start],
                                   raw_block_line_end=block.raw_line_numbers[raw_end])
                    if document.kind == 'markdown' and 'line_start' in block.locator:
                        locator.update(source_line_start=block.locator['line_start'] + block.raw_line_numbers[raw_start] - 1,
                                       source_line_end=block.locator['line_start'] + block.raw_line_numbers[raw_end] - 1)
                    identity = dict(source_id=document.source_id, block=block_index, start=start, end=end,
                                    text_sha256=hashlib.sha256(segmented.encode()).hexdigest(), policy=policy)
                    # Preserve v1 IDs/artifacts; newer revisions must not collide with
                    # immutable historical chunk rows of the same logical document.
                    document_version = document.metadata.get('version', 1)
                    if document_version > 1:
                        identity['document_version'] = document_version
                    chunk_id = str(uuid.uuid5(_NAMESPACE, json.dumps(identity, sort_keys=True, ensure_ascii=False)))
                    chunk = Chunk(chunk_id, document.source_id, document.source_path, document.sha256, block_index,
                                  display, segmented, 'word_segmented', count, overlap, core_start, locator,
                                  list(headings), deepcopy(block.record), dict(policy))
                    block_chunks.append(chunk)
                    previous = (core_start, end)
            # Core spans must cover every non-whitespace source character exactly once.
            cursor = 0
            for chunk in block_chunks:
                if chunk.core_char_start < cursor:
                    raise ChunkingError('Chunk core spans overlap unexpectedly.')
                if text[cursor:chunk.core_char_start].strip():
                    raise ChunkingError('Chunk coverage gap detected.')
                cursor = chunk.locator['display_char_end']
            if text[cursor:].strip():
                raise ChunkingError('Chunk coverage lost the end of the block.')
            result.extend(block_chunks)
        if len({chunk.chunk_id for chunk in result}) != len(result):
            raise ChunkingError('Duplicate chunk IDs.')
        return result
