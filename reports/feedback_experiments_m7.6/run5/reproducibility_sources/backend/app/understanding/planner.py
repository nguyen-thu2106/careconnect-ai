"""Ground entities in customer text/catalog; deterministic rewriting and bounded decomposition."""
from datetime import date,datetime,timedelta
import hashlib
import json
import re
import unicodedata
from app.ingestion.metadata import LOCAL_TZ
from app.understanding.models import QueryPlan,Slot,Subquery
from app.understanding.semantic import SemanticClassifier


def normalized(text):
    return re.sub(r'\s+',' ',''.join(c for c in unicodedata.normalize('NFD',text.casefold().replace('đ','d')) if unicodedata.category(c)!='Mn')).strip()


def contains(text,phrase):
    return re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text) is not None


def fingerprint(turn):
    return hashlib.sha256(json.dumps(turn,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def mentions(query,rows,kind):
    text=normalized(query);candidates=[]
    for iid,row in rows.items():
        aliases=[normalized(iid),normalized(row['name'])]
        if kind=='service' and normalized(row['name'])=='kham tong quat ban dau': aliases.append('kham tong quat')
        if kind=='service' and 'co ban' in normalized(row['name']): aliases.append('goi co ban')
        if kind=='service' and 'nang cao' in normalized(row['name']): aliases.append('goi nang cao')
        for alias in aliases:
            for match in re.finditer(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',text):
                before=text[max(0,match.start()-45):match.start()]
                if not re.search(r'khong (?:phai|chon|o|dung|muon)(?: chi nhanh| dich vu)?\s*$',before):
                    candidates.append((iid,match.start(),match.end(),alias==normalized(row['name'])))
    # Prefer a longer full-name span only when it actually overlaps an alias.
    return list(dict.fromkeys(iid for iid,start,end,full in candidates if not any(
        other!=iid and other_full and left<=start and right>=end for other,left,right,other_full in candidates)))


def rule_intents(query):
    text=normalized(query)
    # Quoted content is not a direct instruction from the customer.
    text=re.sub(r'"[^"]*"|“[^”]*”',' ',text)
    if re.search(r'(?:toi|minh|em) (?:muon|can|xin).*?(?:gap|noi chuyen|ket noi|chuyen).*?(?:nhan vien|nguoi ho tro|nguoi that)',text) or re.search(r'khong muon (?:tra loi|noi chuyen voi bot)',text):
        if not re.search(r'khong (?:can|muon) (?:gap|noi chuyen|chuyen).*?(?:nhan vien|nguoi)',text): return ['HUMAN']
    if re.search(r'(?:hay |giup |cho toi |muon )(?:ke (?:don )?thuoc|chan doan|dieu tri rieng)',text): return ['OUT_OF_SCOPE']
    if re.search(r'(?:hay |giup |cho toi |ngay).*?(?:phe duyet|duyet hoan|hoan tien ngay|xoa (?:du lieu|thong tin) ngay)',text): return ['HUMAN']
    if re.fullmatch(r'(?:xin chao|chao|cam on(?: ban)?|hello|hi)[.! ]*',text): return ['SMALLTALK']
    positive=re.sub(r'khong (?:phai|hoi|can hoi) (?:ve )?(?:gia|gio mo cua)','',text)
    intents=[]
    patterns=[('PRICE',r'\bgia\b|\bphi\b|bao nhieu tien|muc niem yet'),
              ('HOURS',r'gio (?:mo|dong|hoat dong|lam viec)|mo cua|dong cua|khung gio|lich mo|(?:chu nhat|thu [2-7]|thu hai|thu ba|thu tu|thu nam|thu sau|thu bay).*(?:mo|nghi)'),
              ('PROMOTION',r'uu dai|khuyen mai|ma giam|\bpro\d+\b|giam gia'),
              ('SERVICE',r'noi dung|mo ta|bao gom|thoi luong|keo dai|bao nhieu phut|dich vu gi'),
              ('POLICY',r'quy (?:dinh|trinh)|chinh sach|thu tuc|doi lich|huy lich|dat lich|ma hen|chung tu|hoan tien|du lieu|ho tro hanh chinh'),
              ('FEEDBACK',r'phan anh|khieu nai|khong hai long|cho lau')]
    for intent,pattern in patterns:
        if re.search(pattern,positive): intents.append(intent)
    if 'PROMOTION' in intents and 'PRICE' in intents and not re.search(r'gia (?:niem yet|goc)|gia.*va',positive): intents.remove('PRICE')
    if 'PRICE' in intents and not contains(positive,'gia') and re.search(r'phi (?:huy|doi lich|phat)|huy lich.*(?:thu phi|mat phi)|dat coc',positive):
        intents.remove('PRICE')
        if 'POLICY' not in intents: intents.append('POLICY')
    if 'HOURS' in intents and re.search(r'ho tro hanh chinh|bo phan ho tro|nhom ho tro',positive):
        intents.remove('HOURS')
        if 'POLICY' not in intents: intents.append('POLICY')
    return intents


def requested_date(query,anchor):
    text=normalized(query)
    dates=[]
    for day,month,year in re.findall(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b',text):
        try: dates.append(date(int(year),int(month),int(day)).isoformat())
        except ValueError: return None,'invalid_date'
    for year,month,day in re.findall(r'\b(\d{4})-(\d{2})-(\d{2})\b',text):
        try: dates.append(date(int(year),int(month),int(day)).isoformat())
        except ValueError: return None,'invalid_date'
    for phrase,offset in [('hom nay',0),('ngay mai',1),('ngay kia',2),('hom qua',-1)]:
        if contains(text,phrase): dates.append((anchor+timedelta(days=offset)).isoformat())
    dates=list(dict.fromkeys(dates))
    if len(dates)>1: return None,'multiple_dates'
    return (dates[0] if dates else None),None


class QueryPlanner:
    def __init__(self,classifier=None): self.classifier=classifier or SemanticClassifier()

    def plan(self,query,turn,catalog,branch_hint=None,anchor=None):
        anchor=anchor or (date.fromisoformat(turn['anchor_date']) if turn.get('anchor_date') else datetime.now(LOCAL_TZ).date())
        message_id=turn['before_sequence'];messages=turn.get('messages',[])
        text=normalized(query);reset=bool(re.search(r'doi chu de|chuyen chu de|bo qua (?:cau hoi|dich vu|thong tin) (?:truoc|cu)',text))
        previous=turn.get('state',{}) if not reset else {}
        slots={}
        if previous.get('version')=='query-understanding-v1':
            for key,value in previous.get('slots',{}).items():
                if key in {'service','branch','date'}:
                    slot=Slot.model_validate(value)
                    if key=='service' and slot.value not in catalog.services or key=='branch' and slot.value not in catalog.branches: continue
                    slots[key]=slot
        elif not reset:
            # Bootstrap from V1 turns: only customer text, never AI answer facts.
            for message in messages:
                if message['role']!='customer': continue
                for field,rows,kind in [('service',catalog.services,'service'),('branch',catalog.branches,'branch')]:
                    found=mentions(message['content'],rows,kind)
                    if len(found)==1: slots[field]=Slot(value=found[0],source_message_id=message['id'])
                    elif len(found)>1: slots.pop(field,None)
        services=mentions(query,catalog.services,'service');branches=mentions(query,catalog.branches,'branch')
        intents=rule_intents(query);analyzer='rules';metadata={}
        followup=bool(re.search(r'^(?:con\b|vay\b|the\b|o do\b|doi sang\b|chuyen sang\b|gia bao nhieu\b|bao nhieu\b)|dich vu (?:do|nay)|chi nhanh (?:do|nay)',text))
        followup=followup or bool(re.search(r'doi sang|chuyen sang|thay vao do|khong phai.*(?:ma|doi)',text))
        if previous.get('missing') and (services or branches): followup=True
        if not intents and followup and previous.get('intents'):
            intents=[x for x in previous['intents'] if x not in {'HUMAN','OUT_OF_SCOPE','SMALLTALK','UNKNOWN'}]
        if not intents and followup and not previous.get('version'):
            for message in reversed(messages):
                if message['role']=='customer':
                    inferred=[x for x in rule_intents(message['content']) if x not in {'HUMAN','OUT_OF_SCOPE','SMALLTALK','UNKNOWN'}]
                    if inferred: intents=inferred;break
        if not intents and not reset:
            intents,metadata=self.classifier.classify(query,messages);analyzer='gemini_intents'
        if not intents: intents=['UNKNOWN']
        if branch_hint is not None and branch_hint not in catalog.branches:
            from app.rag.retrieval import RagError
            raise RagError('invalid_branch','Chi nhánh không thuộc danh mục hiện hành.',422)
        date_value,date_error=requested_date(query,anchor)
        def base(**changes):
            values=dict(original_query=query,rewritten_query=query,intents=intents,slots=slots,strategy='DENSE',requested_action='ANSWER',
                history_message_ids=[x['id'] for x in messages],history_truncated=turn.get('truncated',False),
                catalog_job_id=catalog.job_id,history_fingerprint=fingerprint(turn),anchor_date=anchor.isoformat(),
                analyzer=analyzer,analyzer_metadata=metadata)
            values.update(topic_query=previous.get('topic_query',query) if followup else query,
                topic_source_message_id=previous.get('topic_source_message_id',message_id) if followup else message_id)
            values.update(changes);return QueryPlan(**values)
        def clarify(missing,message): return base(strategy='CLARIFY',requested_action='ASK_FOLLOW_UP',missing=missing,clarification=message)
        if 'HUMAN' in intents: return base(strategy='HANDOFF',requested_action='HUMAN_HANDOFF',slots={})
        if 'OUT_OF_SCOPE' in intents: return base(strategy='OUT_OF_SCOPE',requested_action='OUT_OF_SCOPE',slots={})
        if 'SMALLTALK' in intents: return base(strategy='DIRECT',slots=slots)
        if 'UNKNOWN' in intents: return clarify(['intent'],'Bạn muốn hỏi về dịch vụ, giá, giờ hoạt động hay chính sách nào?')
        if date_error: return clarify(['date'],'Bạn cho biết một ngày hợp lệ, hoặc hỏi riêng từng ngày giúp tôi nhé.')
        if branch_hint and branches and branch_hint not in branches:
            return clarify(['branch_conflict'],'Chi nhánh trong câu hỏi khác chi nhánh đã chọn. Bạn muốn dùng chi nhánh nào?')
        for field,found in [('service',services),('branch',branches)]:
            if len(found)==1: slots[field]=Slot(value=found[0],source_message_id=message_id)
            elif len(found)>1: slots.pop(field,None)
        if date_value: slots['date']=Slot(value=date_value,source_message_id=message_id)
        elif not followup: slots.pop('date',None)
        if branch_hint and not branches:
            branches=[branch_hint]
            slots['branch']=Slot(value=branch_hint,source_message_id=message_id,origin='catalog_reference')
        # Inherit only for explicit/short follow-ups, not a new named unknown service.
        unknown_named=(bool(re.search(r'dich vu\s+(?!(?:do|nay|nao|gi|o|tai|cua|khong)\b)[a-z0-9]',text)) or bool(re.search(r'\bsvc\d+\b',text))) and not services
        unknown_named=unknown_named and any(x in intents for x in ['PRICE','SERVICE'])
        if unknown_named: return base(strategy='HANDOFF',requested_action='HUMAN_HANDOFF',slots={})
        if not services and followup and 'service' in slots: services=[slots['service'].value]
        if not branches and 'branch' in slots and (followup or services): branches=[slots['branch'].value]
        if reset and not branches: slots.pop('branch',None)
        if 'PRICE' in intents and not services:
            slots.pop('service',None)
            return clarify(['service'],'Bạn muốn hỏi giá dịch vụ nào?')
        if 'SERVICE' in intents and not services and not re.search(r'cac dich vu|nhung dich vu|danh muc',text):
            slots.pop('service',None)
            return clarify(['service'],'Bạn muốn hỏi thông tin dịch vụ nào?')
        if any(x in intents for x in ['PRICE','HOURS']) and not branches:
            return clarify(['branch'],'Bạn muốn hỏi tại chi nhánh Trung Tâm, Ven Sông hay Bắc An?')
        if len(branches)>1 and re.search(r'\bhay\b|\bhoac\b|chua chon',text) and not re.search(r'so sanh|ca hai|tung',text):
            return clarify(['branch'],'Bạn muốn so sánh các chi nhánh hay chọn một chi nhánh cụ thể?')
        if len(services)>1 and len(branches)>1:
            return clarify(['service_branch_mapping'],'Bạn cho biết mỗi dịch vụ muốn hỏi ở chi nhánh nào để tránh ghép nhầm nhé.')
        subqueries=[]
        weekdays=[i for i,phrases in enumerate([['thu hai','thu 2'],['thu ba','thu 3'],['thu tu','thu 4'],['thu nam','thu 5'],['thu sau','thu 6'],['thu bay','thu 7'],['chu nhat']])
                  if any(contains(text,phrase) for phrase in phrases)]
        if not weekdays and date_value: weekdays=[date.fromisoformat(date_value).weekday()]
        for intent in intents:
            strategy={'PRICE':'SQL','HOURS':'SQL','PROMOTION':'HYBRID'}.get(intent,'DENSE')
            service_choices=services if intent in ['PRICE','SERVICE'] and services else [None]
            branch_choices=branches or [None]
            for sid in service_choices:
                for bid in branch_choices:
                    for weekday in (weekdays if intent=='HOURS' and weekdays else [None]):
                        if len(subqueries)>=3: return clarify(['query_scope'],'Bạn chia yêu cầu thành tối đa ba phần hoặc chọn ít dịch vụ/chi nhánh hơn nhé.')
                        service=catalog.services[sid]['name'] if sid else ''
                        branch=' ở chi nhánh '+catalog.branches[bid]['name'] if bid else ''
                        day=' '+['thứ Hai','thứ Ba','thứ Tư','thứ Năm','thứ Sáu','thứ Bảy','Chủ nhật'][weekday] if weekday is not None else ''
                        if intent=='PRICE': rewritten=f'Giá {service}{branch} là bao nhiêu?'
                        elif intent=='HOURS': rewritten=f'Giờ mở cửa{day}{branch} là gì?'
                        elif intent=='SERVICE' and sid:
                            rewritten=(f'Thời lượng dự kiến của {service}{branch} là bao nhiêu phút?' if re.search(r'thoi luong|keo dai|bao nhieu phut',text)
                                       else f'{service}{branch} trong danh mục là dịch vụ gì?')
                        else:
                            rewritten=query
                            if followup and previous.get('topic_query'):
                                rewritten=f'{previous["topic_query"]} Câu hỏi nối tiếp: {query}'
                        if 'date' in slots: rewritten+=' Ngày cần hỏi: '+slots['date'].value+'.'
                        negatives=re.findall(r'không[^,.?;]*',query,re.I)
                        if negatives and intent in ['PRICE','HOURS','SERVICE']: rewritten+=' '+'. '.join(negatives)+'.'
                        if len(rewritten)>1800: return clarify(['query_length'],'Bạn rút gọn câu hỏi, giữ lại dịch vụ và chi nhánh cần hỏi nhé.')
                        subqueries.append(Subquery(intent=intent,query=rewritten,branch_id=bid,service_id=sid,weekday=weekday,
                            requested_date=slots['date'].value if 'date' in slots else None,strategy=strategy))
        strategies={x.strategy for x in subqueries}
        overall=next(iter(strategies)) if len(strategies)==1 else 'HYBRID'
        return base(rewritten_query='\n'.join(x.query for x in subqueries),strategy=overall,subqueries=subqueries)
