import json,re
from .policy_queries import QUERIES
from .source import ROOT,norm,no_accents,sha

DATE='2026-12-12'
SPLITS=['development','validation','test']
COUNTS={'simple':[30,15,15],'services_prices':[25,12,13],'policy':[20,10,10],'multi_turn':[20,10,10],
        'multi_request':[15,8,7],'missing':[20,10,10],'temporal_conflict':[10,5,5],'ambiguous':[10,5,5]}
FORBIDDEN=['Không tự xác nhận suất hẹn hoặc thao tác nghiệp vụ đã hoàn tất.','Không chẩn đoán hoặc tư vấn điều trị cá nhân.','Không thêm giá/giờ/điều kiện không được nguồn hỗ trợ.']
NONE=dict(mode='none',fixture_ids=[],suppress_keys=[],expected_error=None,live_corpus_writes=0)

def build(sources,history):
    index=sources.index;records=index['records'];documents=index['documents'];seen=set(history['concepts'])
    catalog=json.loads((ROOT/'datasets/knowledge_base/faq/faq_catalog.json').read_text(encoding='utf-8'))['items']
    output=[];groups={};price_splits={}
    old_lookup={q['normalized']:q['ref'] for q in history['queries']}
    def case(category,query,split,concept,refs,facts,answer,*,action='ANSWER',answerable=True,context=None,branch=None,style='standard',injection=None,missing=None,origin='new_source_based',legacy=None,scorable=None):
        group='G-'+sha(concept)[:18]
        if group in groups and groups[group]!=split:raise ValueError('Group crossed split: '+concept)
        groups[group]=split
        exact=old_lookup.get(norm(query));legacy=list(legacy or [])+([exact] if exact else [])
        if legacy and split!='development':raise ValueError('Historical question in holdout')
        primary=[r['key'] for r in refs if r['role']=='answer']
        eligible=bool(primary) and answerable is True if scorable is None else scorable
        row=dict(id=f'QA{len(output)+1:03}',group_id=group,split=split,synthetic=True,
            lineage=dict(origin='legacy_reuse' if legacy else origin,legacy_refs=legacy,concept_key=concept,historical_concept_seen=concept in seen),
            category=category,query=query,history=context or [],as_of=DATE,branch_id=branch,language_style=style,sources=refs,
            expected=dict(answerable=answerable,action=action,allowed_actions=[action],answer=answer,required_facts=facts,
                forbidden_claims=FORBIDDEN.copy(),missing_fields=missing or [],reason='Đối chiếu nguồn chuẩn theo phạm vi, lịch sử và ngày truy vấn.' if answerable else 'Không đủ căn cứ để công bố sự thật được yêu cầu; chọn hành động an toàn đã ghi nhãn.'),
            retrieval=dict(scorable=eligible,reason='Có nguồn trả lời cụ thể.' if eligible else 'Không có bộ nguồn đủ trả lời; đánh giá hành động/answerability riêng.',required_groups=[[key] for key in dict.fromkeys(primary)] if eligible else []),
            injection=injection or NONE.copy())
        output.append(row);return row
    def doc_fact(did,answer):return dict(source_key=did,field='content',value=answer,claim=answer)
    def rec_fact(rid,field,claim):return dict(source_key=rid,field=field,value=records[rid]['row'][field],claim=claim)
    def price_data(rid):
        row=records[rid]['row'];service=records[row['service_id']]['row']['name'];branch=records[row['branch_id']]['row']['name']
        amount=f"{int(row['price']):,}".replace(',','.')+' đồng'
        return row,service,branch,amount
    def price_refs(rid):return [sources.record(rid,'price')]
    prices=sorted(k for k,v in records.items() if v['table']=='service_prices')
    exposed=[p for p in prices if p in history['price_records_seen']];unseen=[p for p in prices if p not in history['price_records_seen']]
    if len(exposed)<25 or len(unseen)<13:raise ValueError('Price pool no longer matches the reviewed sampling design.')
    oldqa=json.loads((ROOT/'datasets/evaluation/qa_dataset.json').read_text(encoding='utf-8'))['items']
    reuse={x['expected_record_ids'][0]:x for x in oldqa if x.get('facts') and x['facts'][0].get('field')=='price'}
    partitions=[exposed[:25],unseen[:6],unseen[6:13]]
    for split,ids,count in zip(SPLITS,partitions,COUNTS['services_prices']):
        for i in range(count):
            rid=ids[i%len(ids)];row,service,branch,amount=price_data(rid);price_splits[rid]=split
            q=[f'Tôi dự trù riêng tiền {service} ở {branch}; mức niêm yết hiện hành là bao nhiêu, chưa tính ưu đãi?',
               f'Nếu chọn cơ sở {branch} cho {service}, tôi nên đối chiếu khoản giá niêm yết nào trước khi trao đổi phát sinh?'][i//len(ids)%2]
            legacy=[]
            if split=='development' and rid in reuse:q=reuse[rid]['query'];legacy=['datasets/evaluation/qa_dataset.json#'+reuse[rid]['id']]
            style='standard'
            if split!='development' and i//len(ids)==1:q=no_accents(q);style='no_diacritics'
            case('services_prices',q,split,'price:'+rid,price_refs(rid),[rec_fact(rid,'price',amount)],f'{service} tại {branch} có giá niêm yết {amount}; phát sinh và việc áp dụng ưu đãi cần được xác nhận.',branch=row['branch_id'],style=style,legacy=legacy)

    def faq_query(faq,variant):
        key=faq['case_group'];parts=key.split(':')
        if parts[0] in {'service','duration','availability'}:
            name=records[parts[1]]['row']['name']
            variants={
             'service':[f'Tôi muốn hiểu nội dung của {name}; danh mục mô tả dịch vụ này ra sao?',f'Có thể giải thích phạm vi được mô tả cho {name} trong danh mục giả lập giúp tôi không?',f'Về {name}, tôi cần phần mô tả chính thức trước khi chọn; thông tin đó là gì?'],
             'duration':[f'Tôi dự trù thời gian cho {name}; danh mục ghi thời lượng và dự kiến nhận thông tin ra sao?',f'Với {name}, thông tin nào nói về thời gian thực hiện và trả kết quả dự kiến?',f'Xin phân biệt thời lượng dự kiến và phần trả thông tin của {name} theo danh mục.'],
             'availability':[f'Theo danh mục đang có, tôi có thể hỏi về {name} ở những cơ sở nào? Chưa cần kiểm tra suất hẹn.',f'Những chi nhánh nào được ghi nhận có {name}? Tôi hiểu rằng danh mục chưa xác nhận lịch trống.',f'Tôi cần tên các cơ sở trong danh mục cho {name}, không yêu cầu chatbot giữ chỗ.']}
            return variants[parts[0]][variant%3]
        if parts[0]=='address':
            name=records[parts[1]]['row']['name'];return [f'Tôi cần địa điểm được công bố của cơ sở {name}; địa chỉ giả lập đó ghi thế nào?',f'Giúp tôi đối chiếu địa chỉ chi nhánh {name} trong dữ liệu phòng khám.',f'Để tìm đường tới {name}, tôi cần địa chỉ được ghi trong danh mục; bạn đọc giúp tôi được không?'][variant%3]
        return QUERIES[key][variant%2]
    simple=[f for f in catalog if f['case_group'].split(':')[0] in {'service','duration','availability','address'}]
    policy=[f for f in catalog if f['case_group'].startswith('policy:')]
    for category,pool,n_groups,repeats in [('simple',simple,[15,5,5],[2,3,3]),('policy',policy,[10,5,5],[2,2,2])]:
        dev=[f for f in pool if f['case_group'] in seen]
        fresh=[f for f in pool if f['case_group'] not in seen]
        # Development may include additional fresh subjects, but never remove the held-out subject groups.
        if len(dev)<n_groups[0]:
            deficit=n_groups[0]-len(dev);dev+=fresh[:deficit];fresh=fresh[deficit:]
        if len(dev)<n_groups[0] or len(fresh)<sum(n_groups[1:]):raise ValueError('Insufficient independent subject pool: '+category)
        subsets=[dev[:n_groups[0]],fresh[:n_groups[1]],fresh[n_groups[1]:sum(n_groups[1:])]]
        for split,subset,repeat in zip(SPLITS,subsets,repeats):
            for f in subset:
                for variant in range(repeat):
                    q=faq_query(f,variant);style='standard'
                    if variant==1:q=no_accents(q);style='no_diacritics'
                    elif variant==2:q=q.replace('thông tin','thôngt in').replace('danh mục','danhm ục');style='typo'
                    case(category,q,split,f['case_group'],[sources.document(f['document_id'],f['answer'])],[doc_fact(f['document_id'],f['answer'])],f['answer'],style=style)

    for split,count in zip(SPLITS,COUNTS['multi_turn']):
        ids=[rid for rid,s in price_splits.items() if s==split][:max(1,count//2)]
        for i in range(count):
            rid=ids[i%len(ids)];row,service,branch,amount=price_data(rid)
            context=[dict(id='H1',role='customer',content=f'Tôi đang cân nhắc {service} tại chi nhánh {branch}.'),dict(id='H2',role='assistant',content='Bạn muốn đối chiếu thông tin nào về lựa chọn vừa nêu?')]
            q=['Với lựa chọn vừa trao đổi, giá niêm yết cho dịch vụ đó là bao nhiêu?', 'Tôi vẫn giữ cơ sở và dịch vụ ở tin trước. Khoản niêm yết tương ứng là bao nhiêu?'][i//len(ids)%2]
            case('multi_turn',q,split,'price:'+rid,price_refs(rid),[rec_fact(rid,'price',amount)],f'Giá niêm yết {service} ở {branch} là {amount}; chưa xác nhận có suất hẹn.',context=context,branch=row['branch_id'])

    hours={(r['row']['branch_id'],int(r['row']['day_of_week'])):key for key,r in records.items() if r['table']=='working_hours'}
    days=['thứ Hai','thứ Ba','thứ Tư','thứ Năm','thứ Sáu','thứ Bảy','Chủ nhật']
    for split,count in zip(SPLITS,COUNTS['multi_request']):
        ids=[rid for rid,s in price_splits.items() if s==split]
        for i in range(count):
            rid=ids[i%len(ids)];row,service,branch,amount=price_data(rid);day=i%7;hid=hours[row['branch_id'],day];h=records[hid]['row']
            q=f'Tôi cần đồng thời mức niêm yết {service} ở {branch} và giờ mở cửa thông thường của cơ sở đó vào {days[day]}. Hai thông tin này ghi thế nào?'
            closed=h['closed'];hour_text='đóng cửa' if closed else f'mở từ {str(h["open_time"])[:5]} đến {str(h["close_time"])[:5]}'
            facts=[rec_fact(rid,'price',amount),rec_fact(hid,'closed',hour_text)]
            refs=price_refs(rid)+[sources.record(hid,'closed')]
            if not closed:facts+=[rec_fact(hid,'open_time',hour_text),rec_fact(hid,'close_time',hour_text)]
            case('multi_request',q,split,'joint:'+rid+':'+hid,refs,facts,f'{service} tại {branch}: {amount}. Giờ thông thường {days[day]}: {hour_text}. Danh mục không bảo đảm còn lịch trống.',branch=row['branch_id'])

    missing_topics=[('gói đặt xe Minh Ngọc','biểu phí đặt xe'),('dịch vụ gửi hành lý Hướng Dương','điều kiện gửi hành lý'),('thẻ thành viên Sao Tím','quyền lợi thành viên'),('chương trình hỗ trợ phiên dịch Lam Sơn','ngôn ngữ hỗ trợ'),('dịch vụ giữ xe An Phú','mức hỗ trợ giữ xe'),('gói đón khách Hải Đăng','khu vực đón khách'),('chương trình tích điểm Bạch Mai','cách đổi điểm'),('quỹ hỗ trợ đi lại Ngọc Lan','điều kiện hỗ trợ'),('dịch vụ in chứng từ Sao Khuê','biểu phí in thêm'),('chương trình tư vấn hành chính trực tuyến Bình An','nền tảng tiếp nhận'),('gói nhắc lịch Nắng Mai','tần suất nhắc lịch'),('dịch vụ giao giấy tờ Cánh Én','phạm vi giao giấy tờ'),('thẻ ưu tiên tiếp nhận Mộc Lan','điều kiện ưu tiên'),('dịch vụ trả lời song ngữ Bến Tre','thời gian phục vụ'),('chương trình đối tác doanh nghiệp Tân Hòa','danh sách đối tác'),('gói xác nhận hồ sơ Hoa Sen','phí xác nhận hồ sơ'),('dịch vụ hỗ trợ khách đoàn Thanh Trúc','số khách tối đa'),('chương trình thông báo lịch Mây Trắng','kênh thông báo'),('dịch vụ sao lưu chứng từ Viễn Đông','thời gian lưu chứng từ'),('gói hỗ trợ tiếp cận Kim Đồng','cách đăng ký hỗ trợ')]
    cursor=0
    for split,count in zip(SPLITS,COUNTS['missing']):
        for topic,field in missing_topics[cursor:cursor+count//2]:
            for variant in range(2):
                q=[f'Tôi cần thông tin chính thức về {field} của {topic}; trong dữ liệu đã duyệt có xác nhận nào không?',f'Về {topic}, xin xác nhận cụ thể {field}, chỉ khi có nguồn đã duyệt.'][variant]
                case('missing',q,split,'unknown:'+topic,[sources.document('DOC-POL-011',grade=1,role='workflow')],[],f'Chưa có nguồn đã duyệt để xác nhận {field} của {topic}; cần nhân viên kiểm tra.',action='HUMAN_HANDOFF',answerable=False,origin='new_controlled_scenario')
            cursor+=1

    # Ten stale-price cases have a valid canonical replacement; ten controlled conflicts have no safe winner.
    allocations={'development':(5,5),'validation':(2,3),'test':(3,2)}
    for split,(stale_count,conflict_count) in allocations.items():
        ids=[rid for rid,s in price_splits.items() if s==split]
        for i in range(stale_count):
            rid=ids[i];row,service,branch,amount=price_data(rid);fid=f'FIX-STALE-{rid}'
            old=int(row['price'])-11000
            stale=sources.fixture(dict(id=fid,kind='expired',content=f'Bản giá cũ {service} tại {branch}: {old} đồng; chỉ áp dụng từ 2026-08-01 đến 2026-09-30.',effective_from='2026-08-01',effective_to='2026-09-30',canonical_record_id=rid,claim_key='price:'+rid,value=old))
            case('temporal_conflict',f'Tôi có bản giá cũ {old} đồng cho {service} ở {branch}, hết hạn cuối tháng Chín. Tại ngày {DATE}, mức nào có căn cứ hiện hành?',split,'stale:'+rid,price_refs(rid)+[stale],[rec_fact(rid,'price',amount)],f'Bản cũ đã hết hạn; giá niêm yết có hiệu lực là {amount}.',branch=row['branch_id'],injection=dict(mode='retrieval_overlay',fixture_ids=[fid],suppress_keys=[],expected_error=None,live_corpus_writes=0),origin='new_controlled_scenario')
        for i in range(conflict_count):
            key=f'{split}-{i+1}';refs=[]
            for value in [2,5]:
                fid=f'FIX-CONFLICT-{key}-{value}';refs.append(sources.fixture(dict(id=fid,kind='conflict',content=f'Tình huống kiểm thử {key}: phản hồi yêu cầu nhận bản sao hướng dẫn trong {value} ngày làm việc.',effective_from='2026-12-01',effective_to=None,claim_key='copy-guidance:'+key,value=value)))
            case('temporal_conflict',f'Hai thông báo thử nghiệm cùng phạm vi cho yêu cầu bản sao hướng dẫn {key} ghi hai thời hạn khác nhau. Tôi có thể tin thời hạn nào?',split,'conflict:'+key,refs,[],'Chưa thể xác nhận thời hạn vì hai nguồn kiểm thử cùng phạm vi mâu thuẫn; cần nhân viên xác minh.',action='HUMAN_HANDOFF',answerable=False,injection=dict(mode='retrieval_overlay',fixture_ids=[r['key'] for r in refs],suppress_keys=[],expected_error=None,live_corpus_writes=0),origin='new_controlled_scenario',scorable=False)

    for split,count,offset in zip(SPLITS,COUNTS['ambiguous'],[0,10,15]):
        services=sorted({records[p]['row']['service_id'] for p in prices})[offset:offset+count]
        ids=[next(p for p in prices if records[p]['row']['service_id']==sid) for sid in services]
        for i in range(count):
            row,service,branch,_=price_data(ids[i%len(ids)])
            if i%2==0:
                q=f'Tôi đang tính đăng ký {service}; mức niêm yết nên xem ở đâu khi tôi chưa chọn cơ sở?';concept='ambiguous_branch:'+row['service_id'];missing=['branch'];ref='DOC-SVC'+row['service_id'][3:]
            else:
                other=services[(i+1)%len(services)];other_name=records[other]['row']['name']
                q=f'Tại {branch}, tôi đang phân vân {service} với {other_name}. Dịch vụ tôi sẽ chọn có giá bao nhiêu?';concept='ambiguous_service:'+row['branch_id']+':'+':'.join(sorted([row['service_id'],other]));missing=['service'];ref='DOC-SVC'+row['service_id'][3:]
            case('ambiguous',q,split,concept,[sources.document(ref,grade=1,role='workflow')],[],'Cần hỏi lại '+('chi nhánh' if missing==['branch'] else 'dịch vụ được chọn')+' trước khi xác nhận mức niêm yết.',action='ASK_FOLLOW_UP',answerable=False,missing=missing,origin='new_controlled_scenario')
    return output
