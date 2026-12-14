"""Separate citation/display NFC text from pre-segmented embedding text."""
from copy import deepcopy
from dataclasses import dataclass
import re
from typing import Any
import unicodedata

from app.ingestion.cleaning import CleanedDocument
from app.text_preprocessing import (PREPROCESSING_VERSION, TextPreprocessingError,
                                    normalize_display_text, prepare_embedding_text,
                                    segmentation_preserves_content, segmenter_version)


class NormalizationError(ValueError):
    pass


@dataclass
class NormalizedBlock:
    raw_text: str
    cleaned_text: str
    display_text: str
    embedding_text: str
    locator: dict[str, Any]
    raw_line_numbers: list[int]
    raw_record: dict[str, Any] | None
    record: dict[str, Any] | None
    is_empty: bool
    checks: dict[str, bool]
    warnings: list[str]


@dataclass
class NormalizedDocument:
    source_id: str
    source_path: str
    kind: str
    sha256: str
    cleaning_policy_version: str
    preprocessing_version: str
    segmenter_version: str
    embedding_text_state: str
    metadata: dict[str, Any]
    blocks: list[NormalizedBlock]
    warnings: list[str]


def normalize_document(document: CleanedDocument) -> NormalizedDocument:
    if not isinstance(document, CleanedDocument):
        raise NormalizationError('Expected a CleanedDocument; do not normalize pre-segmented output again.')
    try:
        runtime_version = segmenter_version()
        if runtime_version != '0.1.1':
            raise NormalizationError('Expected pyvi==0.1.1; runtime is ' + runtime_version)
        blocks = []
        for block in document.blocks:
            display = normalize_display_text(block.cleaned_text)
            empty = not display.strip()
            embedding = '' if empty else prepare_embedding_text(display)
            record = deepcopy(block.record)
            checks = {
                'display_is_nfc': unicodedata.is_normalized('NFC', display),
                'display_canonically_equivalent': unicodedata.normalize('NFD', display) == unicodedata.normalize('NFD', block.cleaned_text),
                'numeric_literals_preserved_in_display': re.findall(r'\d+(?:[.,:/-]\d+)*', display) == re.findall(r'\d+(?:[.,:/-]\d+)*', block.cleaned_text),
                'embedding_content_preserved': segmentation_preserves_content(display, embedding),
                'record_preserved': record == block.record,
                'cleaning_checks_passed': all(block.checks.values()),
            }
            if not all(checks.values()):
                raise NormalizationError('Normalization preservation failed for ' + document.source_id)
            blocks.append(NormalizedBlock(block.raw_text, block.cleaned_text, display, embedding,
                                          deepcopy(block.locator), list(block.raw_line_numbers),
                                          deepcopy(block.raw_record), record, empty, checks, list(block.warnings)))
        return NormalizedDocument(document.source_id, document.source_path, document.kind, document.sha256,
                                  document.policy_version, PREPROCESSING_VERSION, runtime_version, 'word_segmented',
                                  deepcopy(document.metadata), blocks, list(document.warnings))
    except TextPreprocessingError as exc:
        raise NormalizationError(str(exc)) from None
