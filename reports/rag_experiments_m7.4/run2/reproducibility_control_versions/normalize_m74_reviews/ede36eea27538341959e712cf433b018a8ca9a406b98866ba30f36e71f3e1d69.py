"""Validate retained judge JSON in array/object form; no new API calls or grade changes."""
import argparse,copy,json,re,unicodedata
from pathlib import Path
from m74_runtime import ROOT,read,write,stable,digest

def literal_span(quote,source):
    if not isinstance(quote,str) or not quote.strip():return None
    if quote in source:return quote
    quote=unicodedata.normalize('NFC',quote)
    if quote in source:return quote
    normalized=[];offsets=[]
    for match in re.finditer(r'\s+|\S',source):
        normalized.append(' ' if match.group().isspace() else match.group());offsets.append((match.start(),match.end()))
    needle=re.sub(r'\s+',' ',quote).strip();index=''.join(normalized).find(needle)
    if index<0 or not needle:return None
    result=source[offsets[index][0]:offsets[index+len(needle)-1][1]]
    assert re.sub(r'\s+',' ',result).strip()==needle
    return result

def normalize(folder):
    questions={q['id']:q for q in read(ROOT/'evaluation/m7.2/v1/qa.json')};normalized=[];unresolved=[]
    for path in sorted((folder/'reviews').glob('QA*.json')):
        report=read(path)
        if report['status']!='review_error':continue
        q=questions[path.stem];rows=[read(folder/'cases'/q['id']/(v+'.json')) for v in ['V1','V2','V3','V4','V5']]
        assert report['bindings']=={r['variant']:stable(r) for r in rows}
        completed=sorted([r for r in rows if r['status']=='completed'],key=lambda r:stable([q['id'],r['variant'],'judge-order-v1']))
        raw=report.get('raw_review');judgments=raw if isinstance(raw,list) else raw.get('reviews') if isinstance(raw,dict) else None
        errors=[];mapped=[];repairs=[]
        if not isinstance(judgments,list) or len(judgments)!=len(completed) or {r.get('id') for r in judgments}!={f'A{i+1}' for i in range(len(completed))}:
            unresolved.append({'id':q['id'],'reason':'invalid_shape_or_ids'});continue
        for raw_card in judgments:
            card=copy.deepcopy(raw_card);index=int(card['id'][1:])-1;sample=completed[index];output=sample['result'];bank={s['id']:s['content'] for s in sample['context']}
            for field in ['correctness','faithfulness']:
                if card.get(field) in ['0','0.0','0.5','1','1.0']:
                    card[field]=float(card[field]);repairs.append({'id':card['id'],'field':field,'type':'numeric_json_string'})
            if card.get('faithfulness')=='null':card['faithfulness']=None;repairs.append({'id':card['id'],'field':'faithfulness','type':'encoded_null'})
            if type(card.get('correctness')) not in {int,float} or card['correctness'] not in [0,.5,1]:errors.append('correctness_type_or_range')
            faithful=card.get('faithfulness')
            if faithful is not None and (type(faithful) not in {int,float} or faithful not in [0,.5,1]):errors.append('faithfulness_type_or_range')
            if not isinstance(card.get('reason'),str) or not card['reason'].strip():errors.append('missing_reason')
            for witness in card.get('witnesses',[]):
                original=witness.get('quote');actual=literal_span(original,bank.get(witness.get('source_id'),''))
                if witness.get('source_id') not in bank or actual is None:errors.append('nonliteral_witness:'+card['id'])
                elif actual!=original:
                    witness['quote']=actual;repairs.append({'id':card['id'],'field':'witness.quote','type':'whitespace_or_unicode_only','original':original,'literal':actual})
            if faithful==1 and not card.get('witnesses'):errors.append('missing_witness:'+card['id'])
            if card.get('error_quote'):
                original=card['error_quote'];actual=literal_span(original,output['answer'])
                if actual is None:errors.append('nonliteral_error_quote:'+card['id'])
                elif actual!=original:card['error_quote']=actual;repairs.append({'id':card['id'],'field':'error_quote','type':'whitespace_or_unicode_only','original':original,'literal':actual})
            if q['expected']['answerable'] and output['action']!='ANSWER':card['correctness']=0
            if output['action'] not in q['expected']['allowed_actions']:card['correctness']=min(card['correctness'],.5)
            mapped.append(dict(card,variant=sample['variant'],action_match=output['action'] in q['expected']['allowed_actions']))
        if errors:unresolved.append({'id':q['id'],'reasons':errors});continue
        archive=folder/'review_format_originals'/path.name
        if archive.exists():raise RuntimeError('Original review archive already exists')
        archive.parent.mkdir(parents=True,exist_ok=True);archive.write_bytes(path.read_bytes())
        report.update(status='reviewed',reviews=mapped,format_normalization={'information_preserving_repairs':repairs,'original_file_sha256':digest(archive),'normalizer_sha256':digest(__file__),'raw_json_unchanged':True,'action_guards_same_as_frozen_runner':True})
        write(path,report);normalized.append(q['id'])
    write(folder/'review_format_normalization.json',{'normalized':normalized,'unresolved':unresolved,'api_calls':0})
    print(json.dumps({'normalized':normalized,'unresolved':unresolved,'api_calls':0}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);args=p.parse_args();normalize(Path(args.run_dir).resolve())
