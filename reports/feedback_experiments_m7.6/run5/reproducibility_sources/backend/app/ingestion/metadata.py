"""Read-only metadata and typed write plans. Never creates an engine or DB client."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
import re
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Time, Uuid

from app.db.models import Branch, Document, DocumentChunk, Promotion, Service, ServicePrice, WorkingHours
from app.config import ENV_FILE
from app.ingestion.chunking import Chunk
from app.ingestion.cleaning import clean_document
from app.ingestion.loader import LoadedDocument
from app.text_preprocessing import normalize_display_text, segmentation_preserves_content

POLICY_VERSION = 'metadata-v1'
LOCAL_TZ = timezone(timedelta(hours=7), 'Asia/Ho_Chi_Minh')
TABLES = {'branches': Branch, 'services': Service, 'service_prices': ServicePrice,
          'working_hours': WorkingHours, 'promotions': Promotion}
CATEGORIES = {'branches': 'branch', 'services': 'service', 'service_prices': 'service',
              'working_hours': 'branch', 'promotions': 'promotion'}
PRIMARY_KEYS = {'branches': ('branch_id',), 'services': ('service_id',), 'service_prices': ('price_id',),
                'working_hours': ('branch_id', 'day_of_week'), 'promotions': ('promotion_id',)}
ALLOWED_CATEGORIES = {'clinic', 'branch', 'service', 'policy', 'procedure', 'promotion', 'faq'}
APPROVALS = {'draft', 'approved', 'rejected', 'archived'}


class MetadataError(ValueError):
    pass


def day(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise MetadataError('Expected ISO date for ' + field)
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise MetadataError('Invalid date for ' + field) from exc


def interval(first, last):
    start = day(first, 'effective_from')
    end = day(last, 'effective_to') if last is not None else None
    if end is not None and end < start:
        raise MetadataError('Effective date range is reversed.')
    return start, end


def json_ready(value):
    if isinstance(value, dict):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    return value


def validate_sql_row(model, row):
    """Validate supplied values against local mapped column types, without a DB."""
    columns = model.__table__.columns
    if set(row) != set(columns.keys()):
        raise MetadataError('Wrong columns for ' + model.__tablename__)
    for name, value in row.items():
        column = columns[name]
        if value is None:
            if not column.nullable:
                raise MetadataError('Null required column: ' + name)
            continue
        kind = column.type
        valid = True
        if isinstance(kind, Boolean):
            valid = type(value) is bool
        elif isinstance(kind, DateTime):
            valid = isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None
        elif isinstance(kind, Date):
            valid = type(value) is date
        elif isinstance(kind, Time):
            valid = isinstance(value, time)
        elif isinstance(kind, Integer):
            valid = type(value) is int
        elif isinstance(kind, Numeric):
            valid = isinstance(value, Decimal) and value.is_finite() and value == value.to_integral_value() and 0 <= value < 10 ** kind.precision
        elif isinstance(kind, Uuid):
            valid = isinstance(value, UUID)
        elif isinstance(kind, String):
            valid = isinstance(value, str) and (kind.length is None or len(value) <= kind.length)
        if not valid:
            raise MetadataError('Invalid SQL type/length/value: ' + model.__tablename__ + '.' + name)


def typed_record(table, record):
    row = deepcopy(record)
    if table not in TABLES or set(row) != set(TABLES[table].__table__.columns.keys()):
        raise MetadataError('Unsupported structured table/columns: ' + str(table))
    for name, column in TABLES[table].__table__.columns.items():
        value = row[name]
        if not isinstance(value, str):
            raise MetadataError('CSV values must be strings before conversion.')
        if value == '' and column.nullable:
            row[name] = None
        elif isinstance(column.type, Boolean):
            if value not in {'true', 'false'}:
                raise MetadataError('Boolean must be true/false: ' + name)
            row[name] = value == 'true'
        elif isinstance(column.type, Date):
            row[name] = day(value, name)
        elif isinstance(column.type, Time):
            if not re.fullmatch(r'\d{2}:\d{2}', value):
                raise MetadataError('Expected HH:MM: ' + name)
            try:
                row[name] = time.fromisoformat(value)
            except ValueError as exc:
                raise MetadataError('Invalid time: ' + name) from exc
        elif isinstance(column.type, (Integer, Numeric)):
            if not re.fullmatch(r'\d+', value):
                raise MetadataError('Expected nonnegative integer: ' + name)
            row[name] = Decimal(value) if isinstance(column.type, Numeric) else int(value)
    validate_sql_row(TABLES[table], row)
    if table == 'working_hours':
        if not 0 <= row['day_of_week'] <= 6:
            raise MetadataError('Invalid day_of_week.')
        closed, start, end = row['closed'], row['open_time'], row['close_time']
        if (closed and (start is not None or end is not None)) or (not closed and (start is None or end is None or start >= end)):
            raise MetadataError('Invalid working hours.')
    if table == 'service_prices':
        if row['currency'] != 'VND' or (row['effective_to'] and row['effective_to'] < row['effective_from']):
            raise MetadataError('Invalid currency/price validity.')
    if table == 'promotions' and row['end_date'] < row['start_date']:
        raise MetadataError('Invalid promotion validity.')
    return row


@dataclass
class MetadataBundle:
    documents: list[dict[str, Any]]
    chunks: list[dict[str, Any]]
    structured_records: list[dict[str, Any]]
    as_of: str
    policy_version: str = POLICY_VERSION


class MetadataExtractor:
    def __init__(self, manifest: dict, sources: list[LoadedDocument], as_of: date | None = None):
        self.manifest = manifest
        self.snapshot = day(manifest.get('snapshot_date'), 'snapshot_date')
        if manifest.get('timezone') != 'Asia/Ho_Chi_Minh':
            raise MetadataError('Unsupported dataset timezone; expected Asia/Ho_Chi_Minh.')
        if type(manifest.get('is_synthetic')) is not bool:
            raise MetadataError('Dataset synthetic provenance must be explicit.')
        self.as_of = as_of if as_of is not None else self.snapshot
        if type(self.as_of) is not date:
            raise MetadataError('as_of must be a date.')
        self.sources = {source.source_id: source for source in sources}
        self.display_blocks = {(source.source_id, index): normalize_display_text(block.cleaned_text)
                               for source in sources for index, block in enumerate(clean_document(source).blocks)}
        self.model_spec = json.loads((ENV_FILE.parent / 'config/embedding_model.json').read_text(encoding='utf-8'))
        entries = {entry['source_id']: entry for entry in manifest['sources']}
        if len(self.sources) != len(sources) or set(entries) != set(self.sources):
            raise MetadataError('Loaded sources do not match the manifest.')
        for source in sources:
            entry = entries[source.source_id]
            if source.source_path != entry['path'] or source.sha256 != entry['sha256']:
                raise MetadataError('Source identity/checksum differs from manifest.')
            if source.kind != entry['kind']:
                raise MetadataError('Loaded source kind differs from manifest.')
            if any(source.metadata.get(key) != entry.get(key) for key in ('kind', 'version', 'category', 'approval_status')):
                raise MetadataError('Loaded source metadata differs from manifest.')
        self.records, self.by_block = {}, {}
        registry = manifest.get('records', {})
        if not isinstance(registry, dict):
            raise MetadataError('Manifest records must be an object keyed by record ID.')
        for source in sources:
            if source.kind != 'csv':
                continue
            table = source.metadata.get('category')
            if table not in TABLES:
                raise MetadataError('CSV category must name a supported structured table.')
            for block_index, block in enumerate(source.blocks):
                record = block.record
                if record is None:
                    raise MetadataError('CSV block has no record.')
                key = {name: record[name] for name in PRIMARY_KEYS[table]}
                matches = [rid for rid, address in registry.items()
                           if address == dict(path=source.source_path, table=table, key=key)]
                if len(matches) != 1 or matches[0] in self.records:
                    raise MetadataError('CSV row must map to exactly one unique manifest record ID.')
                rid = matches[0]
                row = typed_record(table, record)
                self.records[rid] = dict(record_id=rid, table=table, key=key, row=row,
                                         source_id=source.source_id, source_path=source.source_path,
                                         block_index=block_index, locator=deepcopy(block.locator), source_record=deepcopy(record))
                self.by_block[(source.source_id, block_index)] = rid
        if set(registry) != set(self.records):
            raise MetadataError('Missing or extra manifest record addresses.')
        branch_ids = {item['row']['branch_id'] for item in self.records.values() if item['table'] == 'branches'}
        service_ids = {item['row']['service_id'] for item in self.records.values() if item['table'] == 'services'}
        for item in self.records.values():
            row = item['row']
            if row.get('branch_id') is not None and row['branch_id'] not in branch_ids:
                raise MetadataError('Unknown structured branch foreign key.')
            if item['table'] == 'service_prices' and row['service_id'] not in service_ids:
                raise MetadataError('Unknown structured service foreign key.')
        price_intervals = defaultdict(list)
        for item in self.records.values():
            if item['table'] == 'service_prices':
                row = item['row']
                price_intervals[(row['service_id'], row['branch_id'])].append((row['effective_from'], row['effective_to']))
        for ranges in price_intervals.values():
            ranges.sort(key=lambda pair: pair[0])
            for previous, current in zip(ranges, ranges[1:]):
                if previous[1] is None or previous[1] >= current[0]:
                    raise MetadataError('Structured price validity intervals overlap.')
        self.branch_ids = branch_ids
        self.metadata = {}
        for source in sources:
            if source.kind == 'csv':
                continue
            if source.kind == 'markdown':
                data = deepcopy(source.metadata.get('front_matter', {}))
            elif source.kind in {'pdf', 'docx', 'json'}:
                data = deepcopy(source.metadata.get('document_metadata', {}))
                if not data:
                    raise MetadataError('PDF/DOCX/JSON requires explicit document_metadata in its manifest entry.')
            else:
                raise MetadataError('Unsupported source metadata format.')
            if not isinstance(data, dict):
                raise MetadataError('Document metadata must be an object.')
            required = {'document_id', 'version', 'title', 'category', 'source', 'approval_status', 'branch_id',
                        'is_synthetic', 'effective_from', 'effective_to', 'last_verified_at', 'references'}
            if not required <= data.keys():
                raise MetadataError('Missing required front matter: ' + source.source_id)
            if data['document_id'] != source.source_id or data['source'] != source.source_path:
                raise MetadataError('Front matter identity mismatch.')
            for name in ('version', 'category', 'approval_status'):
                if data[name] != source.metadata.get(name):
                    raise MetadataError('Front matter/manifest mismatch: ' + name)
            self._validate_metadata(data)
            self.metadata[source.source_id] = data
        known = set(self.sources) | set(self.records)
        for data in self.metadata.values():
            if any(ref not in known for ref in data['references']):
                raise MetadataError('Unknown or excluded source reference.')
            for service_id in data.get('related_service_ids', []):
                if service_id not in service_ids:
                    raise MetadataError('Unknown related service ID.')
            if data['category'] == 'promotion':
                primary = [self.records[ref]['row'] for ref in data['references']
                           if ref in self.records and self.records[ref]['table'] == 'promotions']
                if len(primary) != 1:
                    raise MetadataError('Promotion document must reference one canonical promotion record.')
                promotion = primary[0]
                if (data['branch_id'] != promotion['branch_id'] or
                    day(data['effective_from'], 'effective_from') != promotion['start_date'] or
                    day(data['effective_to'], 'effective_to') != promotion['end_date']):
                    raise MetadataError('Promotion metadata differs from canonical structured dates/branch.')

    def _validate_metadata(self, data):
        if type(data['version']) is not int or data['version'] < 1:
            raise MetadataError('Document version must be a positive integer.')
        if data['category'] not in ALLOWED_CATEGORIES or data['approval_status'] not in APPROVALS:
            raise MetadataError('Unknown category or approval status.')
        if type(data['is_synthetic']) is not bool or data['is_synthetic'] != self.manifest['is_synthetic']:
            raise MetadataError('Synthetic provenance differs from dataset.')
        if data['is_synthetic'] and data.get('approval_kind') != 'synthetic_fixture':
            raise MetadataError('Synthetic approval must be marked as a fixture, not clinical approval.')
        if data['branch_id'] is not None and data['branch_id'] not in self.branch_ids:
            raise MetadataError('Unknown document branch.')
        if not isinstance(data['references'], list) or any(not isinstance(ref, str) for ref in data['references']):
            raise MetadataError('references must be a list of source/record IDs.')
        interval(data['effective_from'], data['effective_to'])
        if data['last_verified_at'] is not None and day(data['last_verified_at'], 'last_verified_at') > self.snapshot:
            raise MetadataError('Verification date is after the dataset snapshot.')

    def _record_metadata(self, rid):
        item = self.records[rid]
        source = self.sources[item['source_id']]
        row, table = item['row'], item['table']
        first, last, basis = self.snapshot.isoformat(), None, 'dataset_snapshot_only'
        if table == 'service_prices':
            first, last, basis = row['effective_from'].isoformat(), row['effective_to'].isoformat() if row['effective_to'] else None, 'structured_record'
        elif table == 'promotions':
            first, last, basis = row['start_date'].isoformat(), row['end_date'].isoformat(), 'structured_record'
        return dict(document_id='REC-' + rid, version=source.metadata.get('version'),
                    title=row.get('name') or row.get('title') or rid, category=CATEGORIES[table],
                    source=source.source_path, branch_id=row.get('branch_id'),
                    approval_status=source.metadata.get('approval_status'), is_synthetic=self.manifest['is_synthetic'],
                    approval_kind='synthetic_fixture' if self.manifest['is_synthetic'] else 'dataset_manifest',
                    effective_from=first, effective_to=last, last_verified_at=self.snapshot.isoformat(),
                    last_verified_basis='dataset_snapshot', validity_basis=basis, references=[rid])

    def _referenced_records(self, refs):
        found, visited, pending = set(), set(), list(refs)
        while pending:
            ref = pending.pop()
            if ref in visited:
                continue
            visited.add(ref)
            if ref in self.records:
                found.add(ref)
            elif ref in self.metadata:
                pending.extend(self.metadata[ref]['references'])
        return sorted(found)

    def extract(self, chunks: list[Chunk]) -> MetadataBundle:
        documents, enriched, counters, seen_ids = {}, [], defaultdict(int), set()
        block_counts = defaultdict(int)
        coverage = defaultdict(int)
        for chunk in chunks:
            if chunk.chunk_id in seen_ids:
                raise MetadataError('Duplicate chunk ID.')
            seen_ids.add(chunk.chunk_id)
            if (chunk.policy.get('model_id') != self.model_spec['model_id'] or
                chunk.policy.get('revision') != self.model_spec['revision'] or
                chunk.policy.get('preprocessing_version') != 'nfc-pyvi-v1' or
                chunk.policy.get('segmenter_version') != '0.1.1' or
                chunk.embedding_text_state != 'word_segmented'):
                raise MetadataError('Chunk embedding/preprocessing provenance mismatch.')
            source = self.sources.get(chunk.source_id)
            if source is None or chunk.source_path != source.source_path or chunk.source_sha256 != source.sha256:
                raise MetadataError('Stale/unknown chunk source provenance.')
            if not 0 <= chunk.block_index < len(source.blocks):
                raise MetadataError('Unknown source block.')
            original = source.blocks[chunk.block_index]
            if chunk.record != original.record or type(chunk.token_count) is not int or not 0 < chunk.token_count <= 256:
                raise MetadataError('Chunk record or token budget mismatch.')
            block_key = (source.source_id, chunk.block_index)
            display = self.display_blocks[block_key]
            start, end = chunk.locator.get('display_char_start'), chunk.locator.get('display_char_end')
            if (type(start) is not int or type(end) is not int or
                not 0 <= start <= chunk.core_char_start < end <= len(display) or
                display[start:end] != chunk.display_text or
                not segmentation_preserves_content(chunk.display_text, chunk.embedding_text)):
                raise MetadataError('Chunk display/embedding span differs from source.')
            if chunk.core_char_start < coverage[block_key] or display[coverage[block_key]:chunk.core_char_start].strip():
                raise MetadataError('Chunk core coverage is missing or out of order.')
            coverage[block_key] = end
            rid = self.by_block.get((source.source_id, chunk.block_index))
            data = self._record_metadata(rid) if rid else deepcopy(self.metadata[source.source_id])
            self._validate_metadata(data)
            first, last = interval(data['effective_from'], data['effective_to'])
            verified = day(data['last_verified_at'], 'last_verified_at') if data['last_verified_at'] else None
            doc_id = data['document_id']
            row = dict(document_id=doc_id, version=data['version'], title=data['title'], category=data['category'],
                       source=data['source'], approval_status=data['approval_status'], branch_id=data['branch_id'],
                       effective_from=first, effective_to=last,
                       last_verified_at=datetime.combine(verified, time.min, LOCAL_TZ) if verified else None)
            validate_sql_row(Document, row)
            document_key = (doc_id, data['version'])
            document_plan = dict(postgres_row=row, source_id=source.source_id, record_id=rid,
                                 source_sha256=source.sha256, metadata=deepcopy(data))
            if document_key in documents and documents[document_key] != document_plan:
                raise MetadataError('Conflicting logical document metadata.')
            documents[document_key] = document_plan
            reasons = []
            if data['approval_status'] != 'approved':
                reasons.append('not_approved')
            if self.as_of < first:
                reasons.append('not_yet_effective')
            if last and self.as_of > last:
                reasons.append('expired')
            if rid:
                reasons.append('structured_sql_record')
                if self.records[rid]['table'] == 'services' and not self.records[rid]['row']['active']:
                    reasons.append('inactive_service')
            refs = self._referenced_records(data['references'])
            referenced_branches = sorted({self.records[ref]['row']['branch_id'] for ref in refs
                                          if self.records[ref]['row'].get('branch_id') is not None})
            needs_lookup = any(self.records[ref]['table'] in {'services', 'service_prices', 'working_hours', 'promotions'} for ref in refs)
            chunk_index = counters[document_key]
            counters[document_key] += 1
            block_counts[(source.source_id, chunk.block_index)] += 1
            payload = dict(document_id=doc_id, version=data['version'], chunk_id=chunk.chunk_id,
                           chunk_index=chunk_index, category=data['category'], branch_id=data['branch_id'],
                           branch_scope='declared' if data['branch_id'] else 'unspecified',
                           referenced_branch_ids=referenced_branches, approval_status=data['approval_status'],
                           approval_kind=data.get('approval_kind'), is_synthetic=data['is_synthetic'],
                           effective_from=datetime.combine(first, time.min, LOCAL_TZ).isoformat(),
                           effective_to=datetime.combine(last, time.max, LOCAL_TZ).isoformat() if last else None,
                           valid_to_unbounded=last is None, effective_from_date=first.isoformat(),
                           effective_to_date=last.isoformat() if last else None,
                           validity_basis=data.get('validity_basis', 'document_metadata'),
                           last_verified_at=row['last_verified_at'].isoformat() if verified else None,
                           last_verified_precision='date' if verified else None,
                           last_verified_basis=data.get('last_verified_basis', 'document_metadata'),
                           source_id=source.source_id, source=source.source_path, source_sha256=source.sha256,
                           metadata_origin='structured_record_and_manifest' if rid else ('front_matter' if source.kind == 'markdown' else 'manifest_document_metadata'),
                           approval_basis='source_manifest' if rid else 'document_metadata_and_manifest',
                           record_id=rid, record_table=self.records[rid]['table'] if rid else None,
                           references=list(data['references']), referenced_record_ids=refs,
                           requires_structured_lookup=needs_lookup, retrieval_route='sql' if rid else 'vector',
                           eligibility_as_of=self.as_of.isoformat(), index_eligible=not reasons, eligibility_reasons=reasons,
                           locator=deepcopy(chunk.locator), heading_path=list(chunk.heading_path),
                           content=chunk.display_text, token_count=chunk.token_count,
                           embedding_model=chunk.policy['model_id'], embedding_revision=chunk.policy['revision'],
                           preprocessing_version=chunk.policy['preprocessing_version'],
                           segmenter_version=chunk.policy['segmenter_version'],
                           chunking_policy=deepcopy(chunk.policy), metadata_policy=POLICY_VERSION)
            self.validate_payload(payload)
            chunk_row = dict(chunk_id=chunk.chunk_id, document_id=doc_id, document_version=data['version'],
                             vector_id=None, chunk_index=chunk_index, content=chunk.display_text,
                             embedding_model_version=chunk.policy['model_id'] + '@' + chunk.policy['revision'])
            validate_sql_row(DocumentChunk, chunk_row)
            UUID(chunk.chunk_id)
            enriched.append(dict(chunk=deepcopy(chunk), postgres_row=chunk_row, payload=payload))
        # All nonempty loader blocks must be represented; no partial corpus export.
        expected = {(source.source_id, i) for source in self.sources.values()
                    for i, block in enumerate(source.blocks) if block.text.strip()}
        if set(block_counts) != expected:
            raise MetadataError('Chunk coverage does not match loaded blocks.')
        if any(self.display_blocks[key][cursor:].strip() for key, cursor in coverage.items()):
            raise MetadataError('Chunk coverage lost the end of a block.')
        for key, rid in self.by_block.items():
            if block_counts[key] != 1:
                raise MetadataError('Structured records must map to exactly one atomic chunk.')
        return MetadataBundle(list(documents.values()), enriched, list(deepcopy(self.records).values()), self.as_of.isoformat())

    @staticmethod
    def validate_payload(payload):
        for key in ('document_id', 'category', 'approval_status'):
            if not isinstance(payload[key], str) or not payload[key]:
                raise MetadataError('Invalid keyword payload: ' + key)
        if type(payload['version']) is not int or payload['version'] < 1:
            raise MetadataError('Payload version must be a positive integer.')
        if payload['branch_id'] is not None and not isinstance(payload['branch_id'], str):
            raise MetadataError('Invalid branch payload.')
        for key in ('effective_from', 'effective_to'):
            if payload[key] is not None:
                parsed = datetime.fromisoformat(payload[key])
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    raise MetadataError('Qdrant datetime needs an explicit timezone.')
        json.dumps(payload, ensure_ascii=False, allow_nan=False)
