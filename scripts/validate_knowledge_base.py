"""Offline M1.3 quality gate. Reads data only; never executes text in documents."""
import argparse
import csv
from datetime import date, time
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = dict(branches=3,services=25,service_prices=45,working_hours=21,promotions=6,
                policies=12,procedures=10,faq=180,retrieval=40,qa=60,feedback=20,fixtures=5)
FIELDS = {
 'branches':['branch_id','name','address','phone'],
 'services':['service_id','name','description','category','active'],
 'service_prices':['price_id','service_id','branch_id','price','currency','effective_from','effective_to'],
 'working_hours':['branch_id','day_of_week','closed','open_time','close_time'],
 'promotions':['promotion_id','title','conditions','branch_id','start_date','end_date'],
}
KEYS = dict(branches='branch_id',services='service_id',service_prices='price_id',promotions='promotion_id')
ACTIONS = {'ANSWER','ASK_FOLLOW_UP','HUMAN_HANDOFF','OUT_OF_SCOPE','RECORD_FEEDBACK','RETRIEVE_AGAIN'}


def normalized(value):
    return re.sub(r'[^\w]+',' ',unicodedata.normalize('NFC',value).casefold()).strip()


def money(value):
    return f'{int(value):,}'.replace(',','.')+' đồng'


class Checker:
    def __init__(self, root):
        self.root=root.resolve()
        self.errors=[]
        self.counts={}
        self.tables={}
        self.records={}
        self.docs={}
        self.groups={}
        self.split_counts={}

    def error(self, code, message, location=''):
        self.errors.append(dict(code=code,message=message,location=location))

    def check(self, condition, code, message, location=''):
        if not condition: self.error(code,message,location)
        return condition

    def path(self, relative):
        path=(self.root/relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('Path escapes dataset root')
        return path

    def read(self, relative):
        try:
            data=self.path(relative).read_bytes()
            text=data.decode('utf-8')
            self.check(not data.startswith(b'\xef\xbb\xbf'),'encoding','UTF-8 BOM is not permitted.',relative)
            self.check(text==unicodedata.normalize('NFC',text),'unicode','Text must be Unicode NFC.',relative)
            return text
        except (OSError,UnicodeError,ValueError):
            self.error('file','Cannot safely read UTF-8 file.',relative)
            return ''

    def json(self, relative):
        try:
            value=json.loads(self.read(relative))
            if not isinstance(value,dict): raise ValueError
            return value
        except ValueError:
            self.error('json','Expected a JSON object.',relative)
            return {}

    def markdown(self, relative):
        text=self.read(relative)
        try:
            # Accept normal Windows edits while checksums still cover original bytes.
            normalized_text=text.replace('\r\n','\n').replace('\r','\n')
            match=re.match(r'^---\n(.*?)\n---(?:\n|$)(.*)\Z',normalized_text,re.S)
            if not match: raise ValueError
            metadata=json.loads(match.group(1)); body=match.group(2)
            if not isinstance(metadata,dict): raise ValueError
            return metadata,body
        except ValueError:
            self.error('metadata','Invalid JSON front matter.',relative)
            return {},text

    def day(self, value, location):
        try:
            return date.fromisoformat(value)
        except (ValueError,TypeError):
            self.error('date','Invalid ISO date.',location)
            return None

    def interval(self, start, end, location, require_active=True):
        first=self.day(start,location)
        last=self.day(end,location) if end else date.max
        if first and last:
            self.check(first<=last,'date_range','Date interval is reversed.',location)
            if require_active:
                self.check(first<=self.snapshot<=last,'inactive_source','Source is not effective at snapshot.',location)
        return first,last

    def load_tables(self):
        for name,fields in FIELDS.items():
            path=f'structured_data/{name}.csv'
            import io
            reader=csv.DictReader(io.StringIO(self.read(path)))
            rows=list(reader)
            if not self.check(reader.fieldnames==fields and all(set(r)==set(fields) and all(isinstance(v,str) for v in r.values()) for r in rows),
                              'csv_schema','CSV columns do not match the documented schema.',path):
                rows=[]
            self.tables[name]=rows
            self.counts[name]=len(rows)
            for row in rows:
                key=({'branch_id':row['branch_id'],'day_of_week':row['day_of_week']} if name=='working_hours' else {KEYS[name]:row[KEYS[name]]})
                rid=f"HOURS-{row['branch_id']}-{row['day_of_week']}" if name=='working_hours' else row[KEYS[name]]
                self.check(rid not in self.records,'duplicate_id','Duplicate CSV record ID.',rid)
                self.records[rid]=dict(row=row,table=name,path=path,key=key)
        branches={r['branch_id']:r for r in self.tables['branches']}
        services={r['service_id']:r for r in self.tables['services']}
        self.check(len({r['name'] for r in branches.values()})==len(branches),'duplicate_name','Branch names must be unique.')
        for row in branches.values():
            self.check(bool(re.fullmatch(r'BR\d{3}',row['branch_id'])) and bool(row['name']) and 'giả lập' in row['address'],
                       'branch','Branch ID/name or fictional address is invalid.',row['branch_id'])
            self.check(row['phone']=='','pii','Do not invent potentially real phone numbers.',row['branch_id'])
        pairs={}
        for row in self.tables['service_prices']:
            rid=row['price_id']
            self.check(bool(re.fullmatch(r'PRI\d{3}',rid)),'record_id','Invalid price ID.',rid)
            self.check(row['service_id'] in services and row['branch_id'] in branches,'foreign_key','Unknown service/branch in price.',rid)
            self.check(bool(re.fullmatch(r'\d+',row['price'])) and row['price'].isascii() and int(row['price'] or 0)<=999999999999,
                       'price','Price must be a nonnegative integer VND amount.',rid)
            self.check(row['currency']=='VND','currency','Only VND is supported.',rid)
            first,last=self.interval(row['effective_from'],row['effective_to'],rid)
            pair=(row['service_id'],row['branch_id'])
            pairs.setdefault(pair,[]).append((first,last,rid))
        for pair,intervals in pairs.items():
            valid=sorted((a,b,rid) for a,b,rid in intervals if a and b)
            for i,(first,last,rid) in enumerate(valid):
                for previous_first,previous_last,previous_id in valid[:i]:
                    self.check(first>previous_last or last<previous_first,'price_overlap',
                               'Price intervals overlap for the same service and branch.',f'{previous_id},{rid}')
        for row in services.values():
            sid=row['service_id']
            self.check(bool(re.fullmatch(r'SVC\d{3}',sid)) and bool(row['name']) and bool(row['description']), 'service','Incomplete service.',sid)
            self.check(row['active'] in {'true','false'},'boolean','Invalid active boolean.',sid)
            self.check(any(pair[0]==sid for pair in pairs),'availability','Service has no branch/price.',sid)
            if row['category']=='package':
                components=re.findall(r'SVC\d{3}',row['description'])
                for bid in [b for s,b in pairs if s==sid]:
                    for component in components:
                        self.check(component!=sid and (component,bid) in pairs,'package_availability',
                                   'Package component is unavailable at the package branch.',f'{sid}:{component}:{bid}')
        hour_keys=set()
        for row in self.tables['working_hours']:
            rid=f"HOURS-{row['branch_id']}-{row['day_of_week']}"
            self.check(row['branch_id'] in branches,'foreign_key','Unknown branch in working hours.',rid)
            self.check(row['day_of_week'] in set('0123456'),'weekday','Weekday must be 0..6.',rid)
            self.check((row['branch_id'],row['day_of_week']) not in hour_keys,'duplicate_hours','Duplicate branch/day.',rid)
            hour_keys.add((row['branch_id'],row['day_of_week']))
            if row['closed']=='true':
                self.check(not row['open_time'] and not row['close_time'],'hours','Closed day must not have times.',rid)
            else:
                self.check(row['closed']=='false','boolean','Invalid closed boolean.',rid)
                try:
                    self.check(all(re.fullmatch(r'\d{2}:\d{2}',row[k]) for k in ['open_time','close_time']) and
                               time.fromisoformat(row['open_time'])<time.fromisoformat(row['close_time']),
                               'hours','Open/close times must define a valid same-day interval.',rid)
                except ValueError:
                    self.error('hours','Invalid HH:MM value.',rid)
        self.check(hour_keys=={(bid,str(day)) for bid in branches for day in range(7)},'hours_coverage','Every branch needs all seven weekdays.')
        for row in self.tables['promotions']:
            rid=row['promotion_id']
            self.check(bool(re.fullmatch(r'PRO\d{3}',rid)),'record_id','Invalid promotion ID.',rid)
            self.check(row['branch_id'] in branches,'foreign_key','Unknown promotion branch.',rid)
            self.interval(row['start_date'],row['end_date'],rid)
            match=re.search(r'Dịch vụ (SVC\d{3}); giảm ([\d.]+) đồng',row['conditions'])
            if not self.check(bool(match),'promotion','Promotion needs a service ID and an explicit discount.',rid): continue
            sid,amount=match.groups(); discount=int(amount.replace('.',''))
            candidates=[p for p in self.tables['service_prices'] if p['service_id']==sid and p['branch_id']==row['branch_id']]
            self.check(bool(candidates),'promotion_availability','Promotion service unavailable at branch.',rid)
            self.check(discount>0 and all(discount<=int(p['price']) for p in candidates),'promotion_discount','Discount must not exceed price.',rid)

    def load_manifest(self):
        manifest=self.json('source_manifest.json')
        self.manifest=manifest
        self.snapshot=self.day(manifest.get('snapshot_date'),'source_manifest.json') or date(2026,12,8)
        self.check(manifest.get('is_synthetic') is True,'synthetic','Manifest must be labeled synthetic.')
        self.check(manifest.get('expected_counts')==EXPECTED,'count_contract','Manifest counts differ from approved M1.3 scope.')
        entries=manifest.get('sources',[])
        self.sources={}
        paths=set()
        for entry in entries:
            sid,path=entry.get('source_id',''),entry.get('path','')
            self.check(sid and sid not in self.sources,'duplicate_source','Duplicate or empty source ID.',sid)
            self.check(path and path not in paths and path.startswith(('knowledge_base/','structured_data/')) and '..' not in Path(path).parts,
                       'ingestion_scope','Ingestion source must be a unique KB/CSV path, never evaluation.',path)
            self.sources[sid]=entry; paths.add(path)
            self.check(entry.get('approval_status')=='approved','unapproved_source','Ingestion source is not approved.',sid)
        expected_paths={p.relative_to(self.root).as_posix() for p in (self.root/'knowledge_base').rglob('*.md')}
        expected_paths|={f'structured_data/{name}.csv' for name in FIELDS}
        self.check(paths==expected_paths,'manifest_coverage','Manifest must cover exactly active Markdown and CSV files.')
        for entry in [*entries,*manifest.get('artifacts',[])]:
            path=entry.get('path','')
            try:
                actual=hashlib.sha256(self.path(path).read_bytes()).hexdigest()
                self.check(actual==entry.get('sha256'),'checksum','File checksum differs from manifest.',path)
            except (OSError,ValueError):
                self.error('file','Manifest file missing or unsafe.',path)

    def references(self, refs, location, primary_only=False):
        self.check(isinstance(refs,list) and bool(refs),'references','Source references must be a nonempty list.',location)
        for ref in refs:
            self.check(ref in self.sources or ref in self.records,'unknown_reference','Unknown or excluded source reference.',f'{location}:{ref}')
            if primary_only and ref in self.sources:
                self.check(self.sources[ref].get('category')!='faq','evaluation_evidence','Use primary evidence, not FAQ answers as golden citations.',location)

    def facts(self, facts, rendered_text, location):
        for item in facts:
            rid,field=item.get('record_id'),item.get('field')
            row=self.records.get(rid,{}).get('row',{})
            if not self.check(field in row,'fact_reference','Fact points to an unknown record/field.',location): continue
            self.check(str(item.get('value'))==row[field],'fact_value','Fact does not match the authoritative CSV value.',location)
            expected=money(row[field]) if field=='price' and row[field].isdigit() else row[field]
            self.check(item.get('rendered')==expected and expected in rendered_text,'fact_render','Rendered fact is missing or incorrect.',location)

    def documents(self):
        registry=self.manifest.get('records',{})
        self.check(set(registry)==set(self.records),'record_registry','Manifest must identify every CSV row exactly once.')
        for rid,record in self.records.items():
            expected={k:record[k] for k in ['path','table','key']}
            self.check(registry.get(rid)==expected,'record_registry','CSV record address does not match manifest.',rid)
        categories={}
        for sid,entry in self.sources.items():
            if entry.get('kind')!='markdown': continue
            metadata,body=self.markdown(entry['path'])
            self.docs[sid]=(metadata,body)
            self.check(len(body.strip())>=100,'empty_document','Document body is empty or too short.',sid)
            required={'document_id','version','title','category','source','branch_id','approval_status','is_synthetic',
                      'effective_from','effective_to','last_verified_at','references'}
            self.check(required<=set(metadata),'metadata_required','Required document metadata is missing.',sid)
            self.check(metadata.get('document_id')==sid and metadata.get('source')==entry['path'], 'metadata_identity','Metadata ID/path mismatch.',sid)
            self.check(metadata.get('version')==1 and metadata.get('is_synthetic') is True and metadata.get('approval_kind')=='synthetic_fixture',
                       'metadata_provenance','Version and synthetic provenance required.',sid)
            self.check(metadata.get('approval_status')=='approved' and entry.get('approval_status')=='approved',
                       'unapproved_source','Active corpus must be approved synthetic fixtures.',sid)
            self.interval(metadata.get('effective_from'),metadata.get('effective_to'),sid)
            verified=self.day(metadata.get('last_verified_at'),sid)
            self.check(verified and verified<=self.snapshot,'verification_date','Verification date must not be after snapshot.',sid)
            self.check(bool(metadata.get('title')) and metadata.get('category')==entry.get('category'), 'metadata_category','Title/category mismatch.',sid)
            bid=metadata.get('branch_id')
            self.check(bid is None or self.records.get(bid,{}).get('table')=='branches','foreign_key','Document branch is unknown.',sid)
            refs=metadata.get('references',[])
            if refs: self.references(refs,sid)
            self.facts(metadata.get('facts',[]),body,sid)
            category=metadata.get('category'); categories[category]=categories.get(category,0)+1
            for domain in re.findall(r'[\w.+-]+@([\w.-]+)',body):
                self.check(domain.rstrip('.').endswith('.example'),'pii','Only fictional .example email domains are permitted.',sid)
            if category=='service':
                service_ids=metadata.get('related_service_ids',[])
                if not self.check(len(service_ids)==1 and service_ids[0] in self.records,'service_doc','Service doc must identify one service.',sid): continue
                service=service_ids[0]
                self.check(self.records[service]['row']['description'] in body,'service_description','Service description differs from CSV.',sid)
                price_rows=[line.split('|')[1:-1] for line in body.splitlines() if re.match(r'\| PRI\d{3} \|',line)]
                actual={}
                for parts in price_rows:
                    if len(parts)==3: actual[parts[0].strip()]=[part.strip() for part in parts[1:]]
                expected={p['price_id']:[self.records[p['branch_id']]['row']['name'],money(p['price'])]
                          for p in self.tables['service_prices'] if p['service_id']==service}
                self.check(actual==expected,'price_document','Markdown service price table differs from CSV.',sid)
            elif category=='branch':
                rows=[[part.strip() for part in line.split('|')[1:-1]] for line in body.splitlines() if re.match(r'\| [0-6] \|',line)]
                expected=[[r['day_of_week'],r['open_time'] or '—',r['close_time'] or '—',r['closed']]
                          for r in self.tables['working_hours'] if r['branch_id']==bid]
                self.check(rows==expected,'hours_document','Markdown branch hours differ from CSV.',sid)
            elif category=='promotion':
                refs=metadata.get('references',[])
                promo=next((self.records[r]['row'] for r in refs if r in self.records and self.records[r]['table']=='promotions'),None)
                self.check(promo is not None and promo['conditions'] in body and metadata.get('effective_from')==promo['start_date'] and
                           metadata.get('effective_to')==promo['end_date'],'promotion_document','Promotion doc differs from CSV.',sid)
                if promo:
                    conditions=re.search(r'Dịch vụ (SVC\d{3}); giảm ([\d.]+) đồng',promo['conditions'])
                    if conditions:
                        service,discount=conditions.groups()
                        price=next((p for p in self.tables['service_prices'] if p['service_id']==service and p['branch_id']==promo['branch_id']),None)
                        displayed=re.search(r'số tiền tính theo dữ liệu là (\d[\d.]* đồng)',body)
                        self.check(price and displayed and displayed.group(1)==money(int(price['price'])-int(discount.replace('.',''))),
                                   'promotion_arithmetic','Illustrated discounted amount is incorrect.',sid)
        self.counts.update(policies=categories.get('policy',0),procedures=categories.get('procedure',0),faq=categories.get('faq',0))
        self.check(categories.get('service')==25 and categories.get('branch')==3 and categories.get('clinic')==1 and categories.get('promotion')==6,
                   'document_coverage','Primary document coverage is incomplete.')

    def canonical_answer(self, item, answer):
        group=item.get('case_group','')
        if group.startswith('duration:'):
            sid=group.split(':')[1]
            description=self.records.get(sid,{}).get('row',{}).get('description','')
            match=re.search(r'Thời lượng dự kiến: (\d+) phút',description)
            self.check(match and f'{match.group(1)} phút' in answer,'duration_fact','Duration answer differs from service CSV.',item.get('id',item.get('faq_id')))
        if group.startswith('hours:'):
            _,bid,day=group.split(':')
            row=self.records.get(f'HOURS-{bid}-{day}',{}).get('row',{})
            correct=('đóng cửa' in answer if row.get('closed')=='true' else bool(row) and row['open_time'] in answer and row['close_time'] in answer)
            self.check(correct,'hours_fact','Hours answer differs from branch/day CSV.',item.get('id',item.get('faq_id')))
        if group.startswith('cutoff:'):
            bid=group.split(':')[1]
            close=self.records.get(f'HOURS-{bid}-0',{}).get('row',{}).get('close_time','')
            hour,minute=map(int,close.split(':')); end=hour*60+minute-20
            self.check(f'{end//60:02}:{end%60:02}' in answer,'cutoff_fact','Arrival cutoff differs from weekday close minus 20 minutes.',item.get('faq_id'))
        if group.startswith(('promo:','promo_discount:')):
            row=self.records.get(group.split(':')[1],{}).get('row',{})
            match=re.search(r'giảm ([\d.]+) đồng',row.get('conditions',''))
            if group.startswith('promo:'):
                branch=self.records.get(row.get('branch_id'),{}).get('row',{}).get('name','')
                self.check(row.get('start_date','INVALID') in answer and row.get('end_date','INVALID') in answer and branch in answer,
                           'promotion_scope','Promotion answer has wrong date/branch.',item.get('id',item.get('faq_id')))
            if group.startswith('promo_discount:') or 'id' in item:
                self.check(match and money(int(match.group(1).replace('.',''))) in answer,'promotion_fact','Discount answer differs from CSV.',item.get('id',item.get('faq_id')))

    def faq_and_evaluation(self):
        faqs=self.json('knowledge_base/faq/faq_catalog.json').get('items',[])
        self.check(len(faqs)==180,'faq_count','FAQ catalog must contain 180 entries.')
        questions=set()
        for item in faqs:
            fid=item.get('faq_id'); doc=self.docs.get(item.get('document_id'))
            question,answer=item.get('question',''),item.get('answer','')
            norm=normalized(question)
            self.check(norm and norm not in questions,'duplicate_question','Duplicate or empty FAQ question.',fid)
            questions.add(norm)
            self.check(doc is not None and question in doc[1] and answer in doc[1],'faq_document','FAQ Markdown and catalog differ.',fid)
            self.references(item.get('references',[]),fid,True)
            self.facts(item.get('facts',[]),answer,fid)
            self.canonical_answer(item,answer)
        eval_queries=set()
        fixtures=self.json('evaluation/fixtures/index.json').get('items',[])
        fixture_ids={f['fixture_id'] for f in fixtures}
        self.counts['fixtures']=len(fixtures)
        for fixture in fixtures:
            metadata,_=self.markdown(fixture['path'])
            self.check(fixture['path'].startswith('evaluation/fixtures/') and metadata.get('corpus_role')=='evaluation_fixture' and
                       fixture['fixture_id'] not in self.sources,'fixture_leak','Evaluation fixture leaked into ingestion sources.',fixture['fixture_id'])
        for name in ['retrieval','qa','feedback']:
            dataset=self.json(f'evaluation/{name}_dataset.json')
            items=dataset.get('items',[])
            self.counts[name]=len(items)
            self.check(dataset.get('is_synthetic') is True and dataset.get('snapshot_date')==self.snapshot.isoformat(),
                       'evaluation_metadata','Evaluation snapshot/provenance mismatch.',name)
            ids=set(); splits=set()
            self.split_counts[name]={'dev':0,'test':0}
            for item in items:
                iid=item.get('id'); group=item.get('case_group',''); split=item.get('split')
                self.check(iid and iid not in ids,'evaluation_id','Duplicate or missing evaluation ID.',str(iid)); ids.add(iid)
                expected_split='test' if group and int(hashlib.sha256(('careconnect-m13-v1:'+group).encode()).hexdigest()[:8],16)%5==0 else 'dev'
                self.check(group and split==expected_split,'split','Split does not follow deterministic group policy.',iid)
                self.check(group not in self.groups or self.groups[group]==split,'split_leak','Same scenario group crosses dev/test.',iid)
                self.groups[group]=split; splits.add(split)
                if split in {'dev','test'}: self.split_counts[name][split]+=1
                self.check(item.get('expected_action') in ACTIONS,'action','Invalid expected action.',iid)
                if name=='feedback':
                    self.feedback(item)
                    continue
                query=item.get('query',''); norm=normalized(query)
                self.check(norm and norm not in questions and norm not in eval_queries,'evaluation_leak','Evaluation question duplicates FAQ/another query.',iid)
                eval_queries.add(norm)
                refs=item.get('expected_document_ids',[])+item.get('expected_record_ids',[])
                self.references(refs,iid,True)
                self.check(item.get('route') in {'sql','vector','hybrid','decision'},'route','Unknown retrieval route.',iid)
                self.check(item.get('answerable')==(item.get('expected_action')=='ANSWER'),'answerable','Answerability/action mismatch.',iid)
                self.check(set(item.get('fixture_ids',[]))<=fixture_ids,'fixture_reference','Unknown fixture ID.',iid)
                if name=='qa':
                    answer=item.get('expected_answer','')
                    self.check(bool(answer),'golden_answer','Missing golden answer/behavior.',iid)
                    self.facts(item.get('facts',[]),answer,iid)
                    self.canonical_answer(item,answer)
            self.check(splits=={'dev','test'},'split_coverage','Each evaluation dataset needs dev and test scenarios.',name)

    def feedback(self,item):
        iid=item['id']; messages=item.get('messages',[])
        ids={message['id']:message for message in messages}
        self.check(len(ids)==len(messages) and len(messages)>=2,'dialogue','Invalid or empty dialogue.',iid)
        self.check([m['role'] for m in messages]==['customer' if i%2==0 else 'assistant' for i in range(len(messages))],
                   'dialogue_roles','Dialogue must alternate customer and assistant.',iid)
        self.references(item.get('expected_document_ids',[]),iid,True)
        self.check(item.get('verification_status')=='customer_reported','verification','Feedback facts must be labeled customer-reported.',iid)
        for message in messages:
            for domain in re.findall(r'[\w.+-]+@([\w.-]+)',message['content']):
                self.check(domain.rstrip('.').endswith('.example'),'pii','Feedback email must use a fictional .example domain.',iid)
        slots=item.get('expected_slots',{})
        for name,slot in slots.items():
            source=ids.get(slot.get('source_message_id'),{})
            self.check(source.get('role')=='customer' and str(slot.get('value')).casefold() in source.get('content','').casefold(),
                       'slot_provenance','Slot is not grounded in the cited customer message.',f'{iid}:{name}')
        for correction in item.get('corrections',[]):
            slot=slots.get(correction['slot'],{})
            source=ids.get(correction.get('source_message_id'),{})
            self.check(slot.get('value')==correction.get('new_value') and slot.get('source_message_id')==correction.get('source_message_id') and
                       str(correction.get('new_value')).casefold() in source.get('content','').casefold(),
                       'correction','Corrected value/provenance was not retained.',iid)
        if item.get('stop_collection'):
            self.check(item['expected_action']=='HUMAN_HANDOFF' and messages[-1]['role']=='assistant' and '?' not in messages[-1]['content'],
                       'stop_collection','Refusal/human request must stop slot collection.',iid)
        self.facts(item.get('answer_facts',[]),' '.join(m['content'] for m in messages if m['role']=='assistant'),iid)

    def run(self):
        self.load_manifest()
        for label,operation in [('tables',self.load_tables),('documents',self.documents),('evaluation',self.faq_and_evaluation)]:
            try:
                operation()
            except (ValueError,KeyError,TypeError,AttributeError,IndexError) as error:
                self.error('validation_exception',f'Invalid structure in {label}: {type(error).__name__}.')
        for key,value in EXPECTED.items():
            self.check(self.counts.get(key)==value,'count',f'Expected {value} {key}, found {self.counts.get(key)}.',key)
        return dict(status='passed' if not self.errors else 'failed',dataset_version=self.manifest.get('dataset_version'),
                    snapshot_date=self.snapshot.isoformat(),counts=self.counts,split_counts=self.split_counts,error_count=len(self.errors),errors=self.errors,
                    scope='Structure, references, eligibility, canonical facts and label provenance. Not chatbot benchmark results.')


def validate_dataset(root):
    return Checker(Path(root)).run()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT/'datasets')
    parser.add_argument('--no-report',action='store_true')
    options=parser.parse_args()
    report=validate_dataset(options.root)
    if not options.no_report:
        (options.root/'quality_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['status']=='passed' else 1


if __name__=='__main__':
    sys.exit(main())
