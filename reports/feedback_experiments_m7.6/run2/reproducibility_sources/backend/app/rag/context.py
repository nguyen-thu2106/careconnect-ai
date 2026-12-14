from dataclasses import dataclass
from datetime import date
import json
import re

from sqlalchemy import select,tuple_

from app.db.models import Document,KnowledgeIngestionState
from app.ingestion.embedding import canonical
from app.ingestion.metadata import TABLES,json_ready
from app.ingestion.indexing import OWNER
from app.ingestion.updates import active_record_filter
from app.rag.retrieval import RagError,integer_setting


@dataclass
class Context:
    sources: list[dict]
    rejected: list[dict]
    characters: int
    corpus_job_id: str
    branch_id: str|None=None


def record_text(table,row,records):
    branch=records.get(row.get('branch_id'),{}).get('name',row.get('branch_id',''))
    service=records.get(row.get('service_id'),{}).get('name',row.get('service_id',''))
    if table=='service_prices':
        title=f'Giá {service} — {branch}'
        money=f'{int(row["price"]):,}'.replace(',','.')
        return title,f'{title}: {money} VND. Từ {row["effective_from"]} đến {row["effective_to"] or "chưa có ngày kết thúc"}.'
    if table=='working_hours':
        weekday=['thứ Hai','thứ Ba','thứ Tư','thứ Năm','thứ Sáu','thứ Bảy','Chủ nhật'][row['day_of_week']]
        title=f'Giờ hoạt động {branch}, {weekday}'
        return title,title+(': nghỉ.' if row['closed'] else f': {row["open_time"].strftime("%H:%M")}–{row["close_time"].strftime("%H:%M")}.')
    if table=='promotions':
        return row['title'],f'{row["title"]}; chi nhánh {branch}. {row["conditions"]} Hiệu lực {row["start_date"]} đến {row["end_date"]}.'
    if table=='services': return row['name'],f'{row["name"]}: {row["description"]} Có trong danh mục: {"có" if row["active"] else "không"}.'
    return row.get('name','Chi nhánh'),f'{row.get("name","")}: {row.get("address","")}.'


class ContextBuilder:
    def __init__(self,engine): self.engine=engine

    def build(self,retrieval):
        registry={item['record_id']:item for item in retrieval.snapshot['bundle']['structured_records']}
        known_docs={item['postgres_row']['document_id']:item for item in retrieval.snapshot['bundle']['documents']}
        records={}
        with self.engine.begin() as connection:
            if connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner==OWNER))!=retrieval.corpus_job_id:
                raise RagError('knowledge_changed','Nguồn vừa thay đổi; vui lòng thử lại.')
            for table,model in TABLES.items():
                pk=list(model.__table__.primary_key.columns.keys())
                rows={tuple(str(row[key]) for key in pk):dict(row) for row in connection.execute(
                    select(model.__table__).where(active_record_filter(connection,model))).mappings()}
                for rid,item in registry.items():
                    if item['table']!=table: continue
                    key=tuple(str(item['row'][name]) for name in pk)
                    row=rows.get(key)
                    if row is None or canonical(row)!=canonical(item['row']):
                        raise RagError('knowledge_out_of_sync','Dữ liệu SQL khác nguồn đã duyệt; cần đồng bộ Knowledge Base.')
                    records[rid]=row
            keys=[(item['postgres_row']['document_id'],item['postgres_row']['version']) for item in known_docs.values()]
            doc_rows={(row['document_id'],row['version']):row for row in connection.execute(select(Document.__table__).where(
                tuple_(Document.document_id,Document.version).in_(keys))).mappings()}
        def eligible(rid):
            item=registry[rid];row=records[rid]
            if item['table']=='services' and not row['active']: return False
            first=row.get('effective_from') or row.get('start_date');last=row.get('effective_to') or row.get('end_date')
            return not ((first and first>retrieval.as_of) or (last and last<retrieval.as_of))
        def valid_refs(refs):
            pending=list(refs);visited=set()
            while pending:
                ref=pending.pop()
                if ref in visited: continue
                visited.add(ref)
                if ref in registry:
                    if not eligible(ref): return False
                elif ref in known_docs:
                    data=known_docs[ref];row=doc_rows.get((ref,data['postgres_row']['version']))
                    if row is None or row['approval_status']!='approved' or row['effective_from']>retrieval.as_of or (row['effective_to'] and row['effective_to']<retrieval.as_of): return False
                    pending.extend(data['metadata'].get('references',[]))
                else: return False
            return True
        limit=integer_setting('RAG_CONTEXT_MAX_CHARS',12000,2000,24000)
        sources=[];rejected=[];used=set();spent=0
        def add(source):
            nonlocal spent
            source=dict(source,id='S'+str(len(sources)+1))
            size=len(json.dumps(source,ensure_ascii=False))
            if spent+size>limit or len(sources)>=12: return False
            spent+=size;sources.append(source);return True
        for hit in retrieval.hits:
            refs=hit.metadata.get('references',[])
            if not valid_refs(refs):
                rejected.append(dict(chunk_id=hit.chunk_id,reason='inactive_reference'));continue
            facts=hit.metadata.get('facts',[])
            if any(fact['record_id'] not in records or str(records[fact['record_id']].get(fact['field'])).casefold()!=str(fact['value']).casefold() for fact in facts):
                rejected.append(dict(chunk_id=hit.chunk_id,reason='structured_fact_conflict'));continue
            referenced=retrieval.snapshot['points'][hit.chunk_id].get('referenced_record_ids',[])
            # Add authoritative records before their textual summaries so budget pressure
            # cannot leave a price claim without its structured evidence.
            for rid in referenced:
                if rid in used or rid not in records or not eligible(rid): continue
                row=records[rid]
                if retrieval.branch_id and row.get('branch_id') not in {None,retrieval.branch_id}: continue
                item=registry[rid]
                title,content=record_text(item['table'],row,records)
                if add(dict(kind='sql',record_id=rid,record_table=item['table'],record=json_ready(row),document_id='REC-'+rid,title=title,source=item['source_path'],
                            locator=item['locator'],content=content,
                            branch_id=row.get('branch_id'),as_of=retrieval.as_of.isoformat())): used.add(rid)
            add(dict(kind='document',document_id=hit.document_id,chunk_id=hit.chunk_id,version=hit.version,title=hit.title,
                     source=hit.source,locator=hit.locator,content=hit.content,score=hit.score,branch_id=hit.branch_id,
                     branch_scope='declared' if hit.branch_id else 'unspecified',as_of=retrieval.as_of.isoformat()))
        return Context(sources,rejected,spent,retrieval.corpus_job_id,retrieval.branch_id)
