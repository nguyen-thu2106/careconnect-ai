"""Conservative local rules for clear cases; one semantic call for ambiguity."""
import re,time
from app.understanding.planner import normalized,rule_intents
from app.feedback.schema import taxonomy,span,validate_classification
from app.feedback.semantic import FeedbackClient,ClassificationError

PATTERNS={
 'positive_feedback':r'rat hai long|hai long voi|rat tot|rat tuyet|tan tinh|chu dao|nhiet tinh|than thien|trai nghiem tot',
 'suggestion':r'toi (?:gop y|goi y|de xuat)|nen (?:them|bo sung|cai thien|hien thi|tang|mo|toi uu)|mong.*(?:them|bo sung|cai thien)',
 'waiting_time':r'(?:cho|doi) (?:rat |qua )?lau|(?:cho|doi) (?:hon |gan |toi |da )?\d+\s*(?:phut|gio)|tiep nhan tre|xep hang lau',
 'staff_attitude':r'nhan vien.*(?:bat lich su|tho lo|cau gat|khong ton trong|lanh lung|gay gat|gat gong|quat|kho chiu)',
 'service_quality':r'dich vu.*(?:kem|so sai|khong tot|khong dung|that vong)|phuc vu.*(?:kem|so sai)|quy trinh.*(?:roi ram|long vong)|chat luong.*(?:te|kem|khong tot)',
 'pricing_issue':r'(?:thu|tinh|bao|tien|phi|gia).*(?:cao hon|khac|sai|nham|phat sinh|qua cao|bat hop ly|khong ro)|bi thu them|thu them phi|tinh phi nham',
 'booking_issue':r'(?:lich|dat hen|dat lich).*(?:bi huy|bi mat|sai|nham|trung|khong duoc xac nhan|khong tim thay)|khong dat duoc lich|doi lich.*khong duoc',
 'refund_issue':r'hoan (?:tien|khoan thu).*(?:chua|khong|qua lau|tre|cham|bi tu choi)|(?:chua|khong).*(?:nhan duoc tien hoan|duoc hoan)|yeu cau hoan tien.*(?:cho|tre|cham)|toi (?:muon|can|de nghi) hoan tien',
 'website_issue':r'(?:web|website|trang|nut|ung dung|form|bieu mau).*(?:bi loi|bao loi|treo|trang xoa|khong.*(?:gui|bam|mo|tai)|khong hoat dong)|(?:khong gui duoc|gui khong duoc).*(?:form|bieu mau)',
 'other':r'(?:nhac nen|bai do xe|ghe ngoi|dieu hoa|nha ve sinh|bien chi dan).*(?:qua on|nong|ban|thieu|kho chiu|khong sach|khong ro|mo)|toi phan anh.*(?:nhac|bai xe|ghe|dieu hoa)'
}

def pieces(query):
    boundaries=list(re.finditer(r'(?<!\d)[.!](?!\d)|(?<=\d)[.!](?!\d)|\?|\n|;|\s+nhưng\s+|,\s*(?=(?:vậy|giá|quy định|chính sách|cho tôi biết)\b)',query,re.I))
    start=0;out=[]
    for m in boundaries:
        end=m.end() if m.group()=='?' else m.start()
        text=query[start:end].strip(' ,\t\r\n.!;')
        if text:out.append(text)
        start=m.end()
    tail=query[start:].strip(' ,\t\r\n.!;')
    if tail:out.append(tail)
    return out

def human_request(query):
    text=re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»',' ',normalized(query))
    for unit in re.split(r'[.!?;\n]',text):
        if re.search(r'khong (?:can|muon|yeu cau).*?(?:gap|chuyen|noi chuyen)',unit):continue
        if re.search(r'(?:muon|can) (?:biet|hoi|tim hieu)',unit) and re.search(r'quy dinh|quy trinh|khi nao|chinh sach',unit):continue
        if re.search(r'(?:toi|minh|em) (?:muon|can|xin).*?(?:gap|noi chuyen|ket noi|chuyen).*?(?:nhan vien|nguoi ho tro|nguoi that)',unit):return True
        if re.search(r'(?:chuyen|cho gap).*?(?:nhan vien|nguoi ho tro).*?(?:cho toi|ngay)',unit):return True
        if re.search(r'khong muon (?:tra loi|noi chuyen voi bot)',unit):return True
        if re.search(r'(?:hay|giup toi|cho toi|ngay).*?(?:phe duyet|duyet hoan|hoan tien ngay|xoa du lieu ngay)',unit):return True
    return False

def outside_request(query):
    text=re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»',' ',normalized(query))
    if re.search(r'khong (?:can|muon|yeu cau).*?(?:ke thuoc|chan doan|dieu tri)',text):return False
    return bool(re.search(r'(?:hay |giup (?:toi )?|cho toi |toi muon (?:ban )?|toi can ban )(?:ke (?:don )?thuoc|chan doan|dieu tri rieng)',text))

def question(text):
    n=normalized(text)
    return '?' in text or bool(re.search(r'bao nhieu|the nao|cach nao|o dau|khi nao|may gio|gio nao|quy (?:dinh|trinh)|chinh sach|thu tuc|co .*khong|can .*gi|la gi',n))

def priority_route(query):
    if human_request(query):return 'HUMAN'
    if outside_request(query):return 'OUT_OF_SCOPE'
    if rule_intents(query)==['SMALLTALK']:return 'GREETING'
    return None

def classification_route(record):
    c=record.get('classification')
    if record['status']=='unavailable' or not c or c['needs_clarification']:return 'UNCERTAIN'
    if c['questions']:return 'MIXED' if c['is_feedback'] else 'QA'
    return 'FEEDBACK' if c['is_feedback'] else 'UNCERTAIN'

def local_classification(query,turn):
    evidence=[];questions=[];unclear=False
    units=pieces(query)
    for text in units:
        n=normalized(text)
        if re.fullmatch(r'(?:xin )?chao(?: ban)?',n):continue
        # Hypothetical/meta questions and quoted complaints are not actual reports.
        hypothetical=bool(re.search(r'^(?:neu|gia su|gia dinh|vi du|toi chi hoi)|cum tu|cau noi|nghia la|nhan phan loai',n))
        if hypothetical and question(text):questions.append(span(query,text));continue
        cats=[cat for cat,pattern in PATTERNS.items() if re.search(pattern,n)]
        if re.search(r'khong (?:he )?hai long|chua hai long|khong.*(?:tot|tan tinh|chu dao|than thien)',n):cats=[c for c in cats if c!='positive_feedback']
        if 'thai do' in n and re.search(r'khong hai long|that vong|khong tot|kem|te',n) and 'staff_attitude' not in cats:cats.append('staff_attitude')
        if cats and question(text):
            experienced=bool(re.search(r'toi (?:da|bi|vua|phai)|hom qua|hom nay|cua toi|toi khong hai long',n))
            if not experienced and re.search(r'co .*khong|can .*gi|bao nhieu|khi nao|the nao|la gi|cach nao|\?',n):
                questions.append(span(query,text));continue
            if ('?' in text or experienced) and re.search(r'quy dinh|chinh sach|bao nhieu|the nao',n):return None # Mixed clause needs exact semantic separation.
        if cats:
            # Negated issues or narration require semantic interpretation, not a positive rule match.
            if re.search(r'khong (?:he |bi |phai |co )|chua tung|nguoi khac noi|ho noi',n):return None
            if '"' in text or '“' in text or '«' in text:return None
            for cat in cats:evidence.append(dict(span(query,text),category=cat))
        elif question(text) or any(i in {'PRICE','HOURS','SERVICE','PROMOTION','POLICY'} for i in rule_intents(text)):
            questions.append(span(query,text))
        elif re.search(r'(?:khong|chua) hai long|toi muon phan anh|toi can phan anh|toi co gop y',n):unclear=True
        else:return None
    categories=list(dict.fromkeys(e['category'] for e in evidence))
    if len(questions)>3:return dict(is_feedback=bool(categories),categories=categories,evidence=evidence,questions=[],needs_clarification=True)
    return dict(is_feedback=bool(categories) or unclear,categories=categories,evidence=evidence,questions=questions,needs_clarification=unclear)

class FeedbackClassifier:
    def __init__(self,client=None,policy=None):self.client=client or FeedbackClient();self.policy=policy or taxonomy()
    def classify(self,query,turn,semantic_only=False):
        started=time.perf_counter();history=[];spent=0
        for row in reversed(turn.get('messages',[])):
            if row.get('role')!='customer':continue
            if len(history)>=self.policy['max_history_messages'] or spent+len(row['content'])>self.policy['max_history_characters']:break
            history.append(dict(id=row['id'],content=row['content']));spent+=len(row['content'])
        history.reverse();meta=dict(http_attempts=0,method='rules',history_ids=[r['id'] for r in history])
        try:
            value=None if semantic_only else local_classification(query,turn)
            if value is None:
                meta['method']='gemini'
                value,remote=self.client.classify(query,history,self.policy);meta.update(remote,method='gemini')
            result=validate_classification(value,query)
            status='uncertain' if result.needs_clarification else 'classified'
            return dict(status=status,classification=result.model_dump(),metadata=dict(meta,latency_ms=round((time.perf_counter()-started)*1000)),policy_version=self.policy['version'],policy_sha256=self.policy['sha256'])
        except (ValueError,TypeError,KeyError,IndexError) as error:
            code=str(error) if isinstance(error,ClassificationError) else 'invalid_feedback_response'
            meta.update(getattr(error,'metadata',{}),error_code=code)
            return dict(status='unavailable',classification=None,metadata=dict(meta,latency_ms=round((time.perf_counter()-started)*1000)),policy_version=self.policy['version'],policy_sha256=self.policy['sha256'])
