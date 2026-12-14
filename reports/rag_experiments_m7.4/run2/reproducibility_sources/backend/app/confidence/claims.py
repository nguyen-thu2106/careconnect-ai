"""Extract complete draft spans. No evaluator may silently drop an inconvenient clause."""
import re
from app.understanding.planner import normalized

CITATION=re.compile(r'\[S\d+(?:\s*,\s*S\d+)*\]')
COURTESY={'xin chao','xin chao ban','chao ban','cam on ban','cam on'}

def clean(text):return re.sub(r'\s+',' ',CITATION.sub('',text)).strip(' \t\r\n.;:!?,')

def extract_claims(answer,max_claims=24):
    # Periods between digits are money/date punctuation, not sentence boundaries.
    spans=[];start=0
    for match in re.finditer(r'\n+|;|(?<!\d)[.!?](?!\d)|(?<=\d)[.!?](?!\d)',answer):
        spans.append((start,match.start()));start=match.end()
    spans.append((start,len(answer)));claims=[]
    for begin,end in spans:
        raw=answer[begin:end];left=len(raw)-len(raw.lstrip());right=len(raw.rstrip());raw=raw[left:right];begin+=left;end=begin+len(raw)
        text=clean(raw)
        if not text or text.isdigit() or not re.search(r'\w',text,re.UNICODE):continue
        if re.fullmatch(r'Nguồn\s*:\s*',CITATION.sub('',raw).replace(',','').strip(),re.I):continue
        if normalized(text) in COURTESY:continue
        category='administrative'
        n=normalized(text)
        if re.search(r'\d[\d.,]*\s*(?:VND|đồng)',text,re.I):category='money'
        elif re.search(r'\d{1,2}:\d{2}|ngay|thang|gio|phut|thu hai|chu nhat',n):category='time'
        elif re.search(r'uu dai|pro\d|cong don|dieu kien',n):category='promotion'
        elif re.search(r'hoan|phe duyet|xac nhan|da.*(?:xoa|dat|chuyen)',n):category='operation'
        elif re.search(r'quyen|truy cap|noi bo|api|du lieu|mat khau|otp',n):category='access'
        claims.append(dict(id='C'+str(len(claims)+1),text=raw,start=begin,end=end,category=category,critical=category!='administrative'))
    if not claims or len(claims)>max_claims:raise ValueError('Unbounded or empty factual draft')
    return claims
