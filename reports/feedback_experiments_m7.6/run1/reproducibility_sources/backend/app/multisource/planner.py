import re
from app.config import environment_value
from app.understanding.planner import QueryPlanner,normalized,mentions
from app.understanding.models import Slot,Subquery

POLICY='multisource-router-v1'


class MultiPlanner(QueryPlanner):
    def plan(self,query,turn,catalog,branch_hint=None,anchor=None):
        # Disambiguate Vietnamese administrative language before accent-folded rules.
        # "lịch mô phỏng" is NOT "lịch mở"; retain the literal customer request below.
        analysis_query=re.sub(r'lịch\s+mô\s+phỏng|lich\s+mo\s+phong','lịch thử nghiệm',query,flags=re.I)
        text=normalized(query)
        branch_information=bool(re.search(r'dia chi|so dien thoai|lien he chi nhanh',text))
        if mentions(query,catalog.services,'service') and re.search(r'khoang thoi gian|danh.*thoi gian',text):
            analysis_query='Thời lượng dự kiến. '+analysis_query
        if branch_information:
            analysis_query='Quy định thông tin chi nhánh. '+analysis_query
        elif re.search(r'ghi chu noi bo|ho so noi bo|quyen truy cap|api khach hang',text):
            analysis_query='Quy định về quyền riêng tư. '+analysis_query
        elif re.search(r'doi soat|doi chieu.*hoan|xac minh khoan thu|ngay.*xac minh',text):
            analysis_query='Quy định đối soát. '+analysis_query
        plan=super().plan(analysis_query,turn,catalog,branch_hint,anchor)
        plan.original_query=query
        if plan.topic_query==analysis_query:plan.topic_query=query
        plan.analyzer_metadata={**plan.analyzer_metadata,'retrieval_policy':POLICY}
        if analysis_query!=query:plan.analyzer_metadata['administrative_disambiguation']=True
        if branch_information and plan.strategy not in {'HANDOFF','OUT_OF_SCOPE','DIRECT'}:
            branch=plan.slots.get('branch')
            if branch is None:
                plan.strategy='CLARIFY';plan.requested_action='ASK_FOLLOW_UP';plan.subqueries=[]
                plan.missing=['branch'];plan.clarification='Bạn muốn hỏi địa chỉ hoặc số liên hệ của chi nhánh nào?'
            else:
                plan.intents=['POLICY'];plan.strategy='SQL';plan.requested_action='ANSWER';plan.missing=[];plan.clarification=None
                plan.subqueries=[Subquery(intent='POLICY',strategy='SQL',query=query,branch_id=branch.value)]
            return plan
        if plan.strategy=='CLARIFY' and plan.missing==['service'] and re.search(r'tiep can|loi vao|cho de xe',normalized(query)):
            branch=plan.slots.get('branch')
            plan.intents=['POLICY'];plan.strategy='DENSE';plan.requested_action='ANSWER';plan.missing=[];plan.clarification=None
            plan.rewritten_query=query
            plan.subqueries=[Subquery(intent='POLICY',strategy='DENSE',query=query,branch_id=branch.value if branch else None)]
        if plan.strategy in {'CLARIFY','HANDOFF','OUT_OF_SCOPE','DIRECT'}:return plan
        # Resolve an explicit promotion code against the verified catalog, not model guesses.
        codes=list(dict.fromkeys(re.findall(r'\bPRO\d+\b',query.upper())))
        if len(codes)==1 and codes[0] in catalog.promotions:
            row=catalog.promotions[codes[0]]
            branch=plan.slots.get('branch')
            explicit_branch=bool(branch and (branch.source_message_id==turn['before_sequence'] or branch_hint))
            if explicit_branch and row['branch_id'] and branch.value!=row['branch_id']:
                plan.strategy='CLARIFY';plan.requested_action='ASK_FOLLOW_UP';plan.subqueries=[]
                plan.missing=['promotion_branch_conflict'];plan.clarification='Mã ưu đãi thuộc chi nhánh khác. Bạn muốn kiểm tra mã ưu đãi hay chi nhánh nào?'
                return plan
            services=[sid for sid in re.findall(r'\bSVC\d+\b',row['conditions']) if sid in catalog.services]
            service=services[0] if len(set(services))==1 else None
            for name,value in [('branch',row['branch_id']),('service',service)]:
                old=plan.slots.get(name)
                if value and (old is None or old.source_message_id!=turn['before_sequence']):
                    plan.slots[name]=Slot(value=value,origin='catalog_reference',source_message_id=turn['before_sequence'])
            for sub in plan.subqueries:
                if sub.intent=='PROMOTION':sub.branch_id=row['branch_id'];sub.service_id=service
        if environment_value('MULTISOURCE_TEXT_MODE','hybrid') not in {'hybrid','dense'}:raise ValueError('Invalid MULTISOURCE_TEXT_MODE')
        if environment_value('MULTISOURCE_TEXT_MODE','hybrid')=='hybrid':
            for sub in plan.subqueries:
                if sub.strategy=='DENSE':sub.strategy='HYBRID'
            if plan.strategy=='DENSE':plan.strategy='HYBRID'
        return plan
