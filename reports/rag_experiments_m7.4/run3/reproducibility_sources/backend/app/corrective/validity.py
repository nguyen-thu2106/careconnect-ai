"""Recheck every aggregated source against approved current corpus, not its own claims."""
from datetime import date
from app.ingestion.embedding import canonical
from app.multisource.evidence import parent_text

def validate_sources(view,context,subqueries,anchor_date):
    accepted=[];rejected=[]
    if context.corpus_job_id!=view.job:raise ValueError('mixed_corpus_job')
    for source in context.sources:
        valid_parts=[]
        for part in source.get('subquestion_ids',[]):
            if not isinstance(part,int) or not 1<=part<=len(subqueries):continue
            sub=subqueries[part-1];effective=date.fromisoformat(sub.requested_date or anchor_date)
            if source.get('as_of')!=effective.isoformat():continue
            did=source.get('document_id');doc=view.documents.get(did)
            if not doc or source.get('version')!=doc['postgres_row']['version']:continue
            if source.get('kind')=='sql':
                rid=source.get('record_id')
                if not view.valid_record(rid,effective,sub.branch_id):continue
                expected=view.record_source(rid,effective)
                if any(canonical(source.get(k))!=canonical(expected[k]) for k in ['document_id','record','record_table','content','source','locator']):continue
            elif source.get('kind')=='document':
                if not view.valid_document(did,effective,sub.branch_id):continue
                if source.get('content')!=parent_text(view,did):continue
                if source.get('chunk_id') not in {c for c,_ in view.by_document.get(did,[])}:continue
                if source.get('source')!=view.points[source['chunk_id']]['source']:continue
            else:continue
            valid_parts.append(part)
        if valid_parts:accepted.append(dict(source,subquestion_ids=valid_parts))
        else:rejected.append(dict(id=source.get('id'),document_id=source.get('document_id'),reason='invalid_source_or_scope'))
    # Preserve IDs within this aggregate; never renumber after a review has referenced them.
    from app.rag.context import Context
    return Context(accepted,context.rejected+rejected,sum(len(s['content']) for s in accepted),view.job),rejected

def structured_conflicts(sources):
    bank={};conflicts=[]
    for s in sources:
        if s['kind']!='sql':continue
        r=s['record'];table=s['record_table']
        if table=='service_prices':key=(table,r['service_id'],r['branch_id'],s['as_of']);value=(r['price'],r['currency'])
        elif table=='working_hours':key=(table,r['branch_id'],r['day_of_week'],s['as_of']);value=(r.get('open_time'),r.get('close_time'),r.get('closed'))
        else:continue
        if key in bank and bank[key][0]!=value:
            conflicts.append(dict(type='structured_value_conflict',source_ids=[bank[key][1],s['id']],key=list(key)))
        else:bank[key]=(value,s['id'])
    return conflicts
