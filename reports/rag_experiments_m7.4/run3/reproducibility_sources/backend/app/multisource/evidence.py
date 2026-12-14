"""Evidence with complete parent text and pinned structured records; no retrieval retry loop."""
import json
from app.rag.context import Context
from app.rag.retrieval import integer_setting


def parent_text(view,did):
    parts=[]
    for _,p in view.by_document.get(did,[]):
        text='\n'.join(line for line in p['content'].splitlines() if not line.startswith('> Dữ liệu hoàn toàn giả lập'))
        if text.strip() and text.strip() not in parts:parts.append(text.strip())
    return '\n\n'.join(parts)


def document_source(view,candidate,as_of,branch):
    hit=candidate.hit;chunks=view.by_document[hit.document_id]
    lines=[p['locator'].get('source_line_start') for _,p in chunks if p['locator'].get('source_line_start')]
    ends=[p['locator'].get('source_line_end') for _,p in chunks if p['locator'].get('source_line_end')]
    scopes,basis,_=view.scope(hit.document_id)
    locator=dict(hit.locator)
    if lines and ends:locator.update(source_line_start=min(lines),source_line_end=max(ends))
    return dict(kind='document',document_id=hit.document_id,version=hit.version,chunk_id=hit.chunk_id,
        chunk_ids=[cid for cid,_ in chunks],title=hit.title,content=parent_text(view,hit.document_id),
        source=hit.source,locator=locator,as_of=as_of.isoformat(),branch_id=hit.branch_id,
        branch_scope=basis,inferred_branch_ids=sorted(scopes),requested_branch=branch,
        retrievers=list(candidate.ranks),channel_ranks=candidate.ranks,channel_scores=candidate.channel_scores,
        rrf_score=candidate.rrf_score,rerank_score=candidate.rerank_score)


def aggregate(view,groups,max_documents=5):
    """Round-robin required records first, then text; surface omissions instead of hiding them."""
    sources=[];used=set();spent=0;omitted=[];coverage=[]
    limit=integer_setting('RAG_CONTEXT_MAX_CHARS',12000,2000,24000)
    def add(source,part,required):
        nonlocal spent
        key=(source['kind'],source.get('record_id') or (source['document_id'],source['version']))
        if key in used:
            for existing in sources:
                other=(existing['kind'],existing.get('record_id') or (existing['document_id'],existing['version']))
                if other==key and part not in existing['subquestion_ids']:existing['subquestion_ids'].append(part)
            return True
        item=dict(source,id='S'+str(len(sources)+1),subquestion_ids=[part])
        size=len(json.dumps(item,ensure_ascii=False))
        if spent+size>limit or len(sources)>=12:
            omitted.append(dict(document_id=source['document_id'],part=part,required=required,reason='context_budget'));return False
        spent+=size;sources.append(item);used.add(key);return True
    pending=[group['sql_sources'] for group in groups]
    all_required=True
    for position in range(max((len(x) for x in pending),default=0)):
        for index,items in enumerate(pending):
            if position<len(items) and not add(items[position],index+1,True):all_required=False
    documents=0
    for position in range(max((len(x['candidates']) for x in groups),default=0)):
        for index,group in enumerate(groups):
            if position>=len(group['candidates']) or documents>=max_documents:continue
            candidate=group['candidates'][position]
            if not view.valid_document(candidate.hit.document_id,group['as_of'],group['sub'].branch_id):continue
            source=document_source(view,candidate,group['as_of'],group['sub'].branch_id)
            before=len(sources)
            if add(source,index+1,False):documents+=int(len(sources)>before)
    for index,group in enumerate(groups):
        available_ids={s.get('record_id') for s in sources}
        coverage.append(dict(part=index+1,intent=group['sub'].intent,sql_records_found=len(group['sql_sources']),
            sql_records_in_context=sum(x['record_id'] in available_ids for x in group['sql_sources']),
            text_candidates=len(group['candidates'])))
    missing=[i+1 for i,g in enumerate(groups) if g['sub'].strategy=='SQL' and not g['sql_sources']]
    return Context(sources,omitted,spent,view.job),dict(all_required_records_fit=all_required,missing_required_lookup=missing,parts=coverage,omitted=omitted)
