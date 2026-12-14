"""Allowlist-only raw extraction; no cleaning, embeddings, network or database writes."""
from dataclasses import dataclass, field
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any
import zipfile


class LoaderError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


@dataclass
class RawBlock:
    text: str
    locator: dict[str, Any]
    record: dict[str, Any] | None = None


@dataclass
class LoadedDocument:
    source_id: str
    source_path: str
    kind: str
    sha256: str
    metadata: dict[str, Any]
    blocks: list[RawBlock]
    warnings: list[str] = field(default_factory=list)


KINDS = {'markdown': '.md', 'csv': '.csv', 'json': '.json', 'pdf': '.pdf', 'docx': '.docx'}
MAX_BYTES = 20 * 1024 * 1024


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise LoaderError('invalid_json', 'Duplicate JSON key: ' + key)
            result[key] = value
        return result

    def constant(value):
        raise LoaderError('invalid_json', 'Non-finite JSON value: ' + value)

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def source_path(root: Path, value: str) -> Path:
    if not isinstance(value, str) or not value or '\\' in value or ':' in value:
        raise LoaderError('invalid_path', 'Use a relative POSIX source path.')
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {'.', '..'} for part in value.split('/')):
        raise LoaderError('invalid_path', 'Source path must stay inside dataset root.')
    if any(part.casefold() in {'evaluation', 'fixtures'} for part in path.parts):
        raise LoaderError('excluded_source', 'Evaluation labels and fixtures cannot be loaded.')
    target = (root / value).resolve()
    if not target.is_relative_to(root.resolve()):
        raise LoaderError('invalid_path', 'Resolved source escapes dataset root.')
    return target


def read_markdown(data, entry):
    text = data.decode('utf-8-sig')
    lines = text.splitlines(keepends=True)
    metadata = {}
    start = 0
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
        if end is None:
            raise LoaderError('invalid_front_matter', 'Missing closing front matter delimiter.')
        try:
            metadata = strict_json(''.join(lines[1:end]))
        except (ValueError, TypeError) as exc:
            raise LoaderError('invalid_front_matter', 'Expected JSON object front matter.') from exc
        if not isinstance(metadata, dict):
            raise LoaderError('invalid_front_matter', 'Front matter must be an object.')
        for key, expected in [('document_id', entry['source_id']), ('source', entry['path']),
                              ('version', entry.get('version')), ('approval_status', entry.get('approval_status'))]:
            if key in metadata and expected is not None and metadata[key] != expected:
                raise LoaderError('metadata_mismatch', 'Front matter disagrees with manifest: ' + key)
        start = end + 1
    body = ''.join(lines[start:])
    return metadata, [RawBlock(body, {'line_start': start + 1, 'line_end': len(lines)})], []


def read_csv(data):
    reader = csv.reader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
    header = next(reader, None)
    if not header or any(not key.strip() for key in header) or len(set(header)) != len(header):
        raise LoaderError('invalid_csv', 'CSV needs unique nonempty column names.')
    blocks = []
    for row_number, row in enumerate(reader, 1):
        if len(row) != len(header):
            raise LoaderError('invalid_csv', f'CSV record {row_number} has the wrong number of fields.')
        record = dict(zip(header, row))
        blocks.append(RawBlock(json.dumps(record, ensure_ascii=False),
                               {'record_number': row_number, 'physical_line_end': reader.line_num}, record))
    return {}, blocks, []


def read_json(data):
    value = strict_json(data.decode('utf-8-sig'))
    if not isinstance(value, (dict, list)):
        raise LoaderError('invalid_json', 'JSON root must be an object or an array of objects.')
    items = value if isinstance(value, list) else [value]
    if any(not isinstance(item, dict) for item in items):
        raise LoaderError('invalid_json', 'JSON array items must be objects.')
    return {}, [RawBlock(json.dumps(item, ensure_ascii=False),
                         {'json_pointer': '/' + str(i) if isinstance(value, list) else ''}, item)
                for i, item in enumerate(items)], []


def read_pdf(data):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise LoaderError('encrypted_pdf', 'Password-protected PDFs are not supported.')
    if len(reader.pages) > 500:
        raise LoaderError('resource_limit', 'PDF exceeds 500 pages.')
    blocks, warnings = [], []
    for number, page in enumerate(reader.pages, 1):
        content = page.get_contents()
        if content is not None and len(content.get_data()) > MAX_BYTES:
            raise LoaderError('resource_limit', f'PDF page {number} content stream exceeds limit.')
        text = page.extract_text() or ''
        if not text.strip():
            warnings.append(f'Page {number} has no extractable text; OCR may be needed.')
        blocks.append(RawBlock(text, {'page': number}))
    return {}, blocks, warnings


def read_docx(data):
    from docx import Document
    from docx.table import Table
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 2000 or sum(f.file_size for f in archive.infolist()) > 100 * 1024 * 1024:
            raise LoaderError('resource_limit', 'DOCX archive exceeds expanded size/member limits.')
    document = Document(io.BytesIO(data))
    blocks = []
    for number, item in enumerate(document.iter_inner_content(), 1):
        if isinstance(item, Table):
            for row_number, row in enumerate(item.rows, 1):
                cells = {str(i): cell.text for i, cell in enumerate(row.cells, 1)}
                blocks.append(RawBlock(json.dumps(cells, ensure_ascii=False),
                                       {'body_block': number, 'table_row': row_number}, cells))
        else:
            blocks.append(RawBlock(item.text, {'body_block': number, 'style': item.style.name}))
    return {}, blocks, ['DOCX body paragraphs/tables only; headers, footers, text boxes, images, '
                         'tracked revisions and nested tables require separate review.']


def load_source(root: Path, entry: dict) -> LoadedDocument:
    path = source_path(root, entry['path'])
    kind = entry.get('kind')
    if kind not in KINDS or path.suffix.casefold() != KINDS[kind]:
        raise LoaderError('unsupported_format', 'Source kind/extension is unsupported or mismatched.')
    if path.stat().st_size > MAX_BYTES:
        raise LoaderError('resource_limit', 'Source exceeds 20 MiB.')
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry.get('sha256'):
        raise LoaderError('checksum_mismatch', 'Source checksum differs from manifest.')
    try:
        if kind == 'markdown':
            metadata, blocks, warnings = read_markdown(data, entry)
        else:
            reader = {'csv': read_csv, 'json': read_json, 'pdf': read_pdf, 'docx': read_docx}[kind]
            metadata, blocks, warnings = reader(data)
    except LoaderError:
        raise
    except ImportError as exc:
        raise LoaderError('missing_dependency', 'Install backend/requirements-ingestion.txt.') from exc
    except Exception as exc:
        raise LoaderError('parse_error', f'Cannot parse {kind}: {type(exc).__name__}.') from exc
    if not blocks or not any(block.text.strip() for block in blocks):
        raise LoaderError('no_text', 'No extractable text; scanned PDFs need OCR, which is not implemented.')
    return LoadedDocument(entry['source_id'], entry['path'], kind, digest,
                          {**entry, 'front_matter': metadata}, blocks, warnings)


def load_manifest(root: Path, manifest_path: Path | None = None):
    root = root.resolve()
    manifest = strict_json((manifest_path or root / 'source_manifest.json').read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict) or manifest.get('schema_version') != 1 or not isinstance(manifest.get('sources'), list):
        raise LoaderError('invalid_manifest', 'Expected schema_version 1 with a sources array.')
    excluded = {source_path(root, item['path']) for item in manifest.get('artifacts', [])
                if not any(p.casefold() in {'evaluation', 'fixtures'} for p in PurePosixPath(item['path']).parts)}
    seen_ids, seen_paths = set(), set()
    # Validate the complete allowlist before reading any document.
    for entry in manifest['sources']:
        if not isinstance(entry, dict) or not isinstance(entry.get('source_id'), str) or not entry['source_id'].strip():
            raise LoaderError('invalid_manifest', 'Each source requires a nonempty source_id.')
        target = source_path(root, entry.get('path'))
        if target in excluded:
            raise LoaderError('excluded_source', 'Artifacts cannot also be ingestion sources.')
        if entry['source_id'] in seen_ids or target in seen_paths:
            raise LoaderError('duplicate_source', 'Duplicate source ID or resolved path.')
        if not isinstance(entry.get('sha256'), str) or not re.fullmatch('[0-9a-f]{64}', entry['sha256']):
            raise LoaderError('invalid_manifest', 'Each source needs a lowercase SHA-256 digest.')
        seen_ids.add(entry['source_id'])
        seen_paths.add(target)
    documents, errors = [], []
    for entry in manifest['sources']:
        try:
            documents.append(load_source(root, entry))
        except (LoaderError, OSError) as exc:
            errors.append({'source_id': entry['source_id'], 'path': entry['path'],
                           'code': getattr(exc, 'code', 'file_error'), 'message': str(exc)})
    return documents, errors
