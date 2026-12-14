"""Read-only parameterized SQL retrieval with active corpus/validity checks."""
import re
from sqlalchemy import select
from app.ingestion.metadata import TABLES
from app.ingestion.updates import active_record_filter
from app.multisource.corpus import assert_current
from app.ingestion.embedding import canonical
from app.understanding.planner import normalized
from app.rag.retrieval import RagError


class SQLRetriever:
    def retrieve(self,view,sub,as_of):
        intent=sub.intent;table={'PRICE':'service_prices','HOURS':'working_hours','PROMOTION':'promotions','SERVICE':'services'}.get(intent)
        if intent=='POLICY' and sub.branch_id and re.search(r'dia chi|so dien thoai|lien he chi nhanh',normalized(sub.query)):table='branches'
        if not table:return [],dict(executed=False,reason='intent_has_no_structured_lookup')
        model=TABLES[table]
        if intent=='PRICE' and (not sub.service_id or not sub.branch_id):return [],dict(executed=False,reason='missing_service_or_branch')
        if intent=='HOURS' and not sub.branch_id:return [],dict(executed=False,reason='missing_branch')
        with view.engine.begin() as connection:
            query=select(model.__table__).where(active_record_filter(connection,model))
            if sub.branch_id and hasattr(model,'branch_id'):query=query.where(model.branch_id==sub.branch_id)
            if sub.service_id and hasattr(model,'service_id'):query=query.where(model.service_id==sub.service_id)
            if intent=='HOURS' and sub.weekday is not None:query=query.where(model.day_of_week==sub.weekday)
            if intent=='HOURS' and sub.weekday is not None and sub.requested_date and as_of.weekday()!=sub.weekday:
                raise RagError('date_weekday_conflict','Ngày và thứ trong câu hỏi không khớp; bạn kiểm tra lại giúp tôi nhé.',422)
            if intent=='SERVICE' and sub.service_id:query=query.where(model.service_id==sub.service_id)
            if intent=='PRICE':query=query.where(model.effective_from<=as_of,(model.effective_to.is_(None))|(model.effective_to>=as_of))
            if intent=='PROMOTION':
                query=query.where(model.start_date<=as_of,model.end_date>=as_of)
                codes=re.findall(r'\bPRO\d+\b',sub.query,re.I)
                if codes:query=query.where(model.promotion_id.in_([x.upper() for x in codes]))
                else:
                    titles=[rid for rid,(name,row,_) in view.records.items() if name=='promotions' and normalized(row['title']) in normalized(sub.query)]
                    if titles:query=query.where(model.promotion_id.in_(titles))
                if sub.service_id:query=query.where(model.conditions.op('~')(r'\m'+re.escape(sub.service_id)+r'\M'))
            rows=connection.execute(query).mappings().all()
        keys=list(model.__table__.primary_key.columns.keys())
        expected={tuple(str(row[k]) for k in keys):row for rid,(name,row,_) in view.records.items() if name==table}
        if any(canonical(dict(row))!=canonical(expected.get(tuple(str(row[k]) for k in keys))) for row in rows):
            raise RagError('knowledge_out_of_sync','Bản ghi SQL vừa thay đổi ngoài bản đã duyệt.')
        wanted={tuple(str(row[k]) for k in keys) for row in rows}
        ids=[rid for rid,(name,row,item) in view.records.items() if name==table and tuple(str(row[k]) for k in keys) in wanted and view.valid_record(rid,as_of,sub.branch_id)]
        if intent=='PRICE' and len(ids)>1:raise RagError('ambiguous_sql_price','Có nhiều giá cùng hiệu lực; cần nhân viên kiểm tra nguồn.')
        assert_current(view.engine,view.job)
        return [view.record_source(rid,as_of) for rid in sorted(ids)],dict(executed=True,table=table,matched=len(ids),parameterized=True)
