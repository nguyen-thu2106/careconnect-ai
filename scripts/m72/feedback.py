from copy import deepcopy
import json
from .source import ROOT,no_accents,sha
from .qa import DATE,SPLITS

INTROS={
 'waiting_time':'Tôi phản ánh việc tiếp nhận bị chậm và phải chờ lâu.',
 'staff_attitude':'Tôi phản ánh cách giao tiếp thiếu tôn trọng của nhân viên.',
 'pricing_issue':'Tôi thắc mắc khoản thu khác với thông tin báo giá trước đó.',
 'service_quality':'Tôi phản ánh phần hướng dẫn trong dịch vụ quá sơ sài.',
 'booking_issue':'Tôi phản ánh lịch hẹn trên hệ thống được ghi nhận sai.',
 'refund_issue':'Tôi muốn phản ánh yêu cầu hoàn khoản đã thanh toán chưa được xử lý rõ.',
 'website_issue':'Tôi báo lỗi chức năng trên website không sử dụng được.',
 'suggestion':'Tôi có góp ý cải thiện trải nghiệm tiếp nhận.',
 'positive_feedback':'Tôi muốn gửi lời khen về trải nghiệm được hỗ trợ.',
 'other':'Tôi phản ánh bất tiện về không gian khu vực chờ.'}
DETAILS={
 'waiting_time':'Tôi chờ tới lượt mà chưa được giải thích thứ tự tiếp nhận',
 'staff_attitude':'Nhân viên ngắt lời và trả lời cộc lốc khi tôi hỏi hướng dẫn',
 'pricing_issue':'Khoản thu trên chứng từ cao hơn phần được giới thiệu ban đầu',
 'service_quality':'Phần giải thích quy trình dịch vụ quá vội và thiếu chỉ dẫn tiếp theo',
 'booking_issue':'Giờ xác nhận trên màn hình khác giờ tôi đã chọn trong yêu cầu',
 'refund_issue':'Tôi đề nghị đối chiếu và hoàn khoản đã thanh toán nếu đủ điều kiện',
 'website_issue':'Trang hiển thị thông báo không tải được dữ liệu sau khi bấm tiếp tục',
 'suggestion':'Tôi góp ý các bảng hướng dẫn trong sảnh còn khó theo dõi',
 'positive_feedback':'Nhân viên giải thích dễ hiểu và hướng dẫn từng bước rất tận tình',
 'other':'Âm thanh tại khu vực ghế chờ quá lớn làm tôi khó tập trung'}
POLICY={'waiting_time':'DOC-POL-006','staff_attitude':'DOC-POL-007','pricing_issue':'DOC-POL-004','service_quality':'DOC-POL-007',
 'booking_issue':'DOC-POL-003','refund_issue':'DOC-POL-005','website_issue':'DOC-PROC-008','suggestion':'DOC-POL-007','positive_feedback':'DOC-POL-007','other':'DOC-POL-007'}
BEHAVIORS=['complete','incremental','correction','decline','mixed','human_stop']
SLOT_NAMES={'waiting_duration':'thời gian đã chờ','description':'nội dung mô tả sự việc',
    'error_description':'mô tả lỗi trên màn hình','refund_status':'trạng thái đề nghị hoàn tiền','desired_change':'điều mong muốn cải thiện'}

def required(categories,policy):return list(dict.fromkeys(s for c in categories for s in policy['schemas'][c]))
def assess(categories,state,policy,decision):
    req=required(categories,policy);excluded=[];missing=[];weights={};filled=[]
    for slot in req:
        event=state.get(slot)
        if slot=='quoted_price' and event and event['operation']=='not_applicable':excluded.append(slot);continue
        weights[slot]=max(decision['weights'].get(c,{}).get(slot,1.0) for c in categories if slot in policy['schemas'][c])
        if event and event['operation'] in {'set','correct'}:filled.append(slot)
        else:missing.append(slot)
    denominator=sum(weights.values());score=round(sum(weights[s] for s in filled)/denominator,8) if denominator else None
    return missing,excluded,score

def build(sources,qa):
    collection=json.loads((ROOT/'config/collection_policy_m5.2.json').read_text(encoding='utf-8'))
    decision=json.loads((ROOT/'config/feedback_decision_policy_m5.3.json').read_text(encoding='utf-8'))
    records=sources.index['records'];cats=list(collection['schemas']);output=[]
    for cat_i,category in enumerate(cats):
        for family,behavior in enumerate(BEHAVIORS):
            rotated=(family-cat_i)%6
            split='development' if rotated<3 else ('validation' if rotated in ([3,4] if cat_i%2==0 else [3]) else 'test')
            branch_id=['BR001','BR002','BR003'][(cat_i+family)%3];branch=records[branch_id]['row']['name']
            service_id=f'SVC{(cat_i*3+family)%25+1:03}';service=records[service_id]['row']['name']
            category_list=[category]
            if behavior=='mixed':category_list+=['suggestion' if category in {'positive_feedback','other'} else 'positive_feedback' if category=='suggestion' else 'staff_attitude' if category!='staff_attitude' else 'waiting_time']
            qa_base=next(q for q in qa if q['split']==split and q['category']=='services_prices')
            qa_rid=qa_base['expected']['required_facts'][0]['source_key'];qa_row=records[qa_rid]['row']
            qa_service=records[qa_row['service_id']]['row']['name'];qa_branch=records[qa_row['branch_id']]['row']['name']
            qa_query=f'Mức niêm yết {qa_service} tại {qa_branch} là bao nhiêu?'
            slots=required(category_list,collection)
            values={
             'branch':(branch,{'catalog_id':branch_id,'text':branch}),
             'incident_time':(f'2026-12-{7+(cat_i+family)%4:02}',{'date':f'2026-12-{7+(cat_i+family)%4:02}'}),
             'booking_type':('Tôi đã đặt lịch trước',{'kind':'pre_booked'}),
             'waiting_duration':(f'{37+cat_i*3+family} phút',{'minutes':37+cat_i*3+family}),
             'service':(service,{'catalog_id':service_id,'text':service}),
             'quoted_price':(f'{175+cat_i*7+family}.000 đồng',{'amount_vnd':(175+cat_i*7+family)*1000}),
             'description':(DETAILS[category],{'text':DETAILS[category]}),
             'booking_time':(f'2026-12-{15+family:02} lúc {9+cat_i%5}:00',{'date':f'2026-12-{15+family:02}','time':f'{9+cat_i%5:02}:00'}),
             'refund_request':('Tôi đề nghị đối chiếu và xem xét hoàn khoản đã thanh toán',{'text':'đối chiếu và xem xét hoàn khoản đã thanh toán'}),
             'refund_status':('Tôi chưa nhận được thông báo kết quả hoàn khoản thu',{'text':'chưa có thông báo kết quả'}),
             'function':(['tìm chi nhánh','gửi yêu cầu','xem danh mục','lọc bảng giá','mở lịch sử','gửi phản hồi'][family],{'text':['tìm chi nhánh','gửi yêu cầu','xem danh mục','lọc bảng giá','mở lịch sử','gửi phản hồi'][family]}),
             'error_description':('Màn hình hiện thông báo không tải được dữ liệu',{'text':'không tải được dữ liệu'}),
             'desired_change':('Tôi mong các chỉ dẫn được trình bày rõ ràng và dễ tìm hơn',{'text':'chỉ dẫn rõ ràng và dễ tìm'}),
            }
            if len(category_list)>1 and 'description' in slots:
                description='; '.join(DETAILS[c] for c in category_list);values['description']=(description,{'text':description})
            if category=='pricing_issue' and behavior=='incremental':
                values['quoted_price']=('Tôi chưa từng được thông báo giá trước đó',None)
                values['description']=('Khoản thu trên chứng từ chưa được giải thích rõ trước khi thanh toán',{'text':'khoản thu chưa được giải thích rõ'})
            for variant in range(2):
                transform=no_accents if variant else lambda x:x
                messages=[];turns=[];state={};last_slot=slots[-1]
                def message(role,text):
                    m=dict(id='M'+str(len(messages)+1),role=role,content=transform(text));messages.append(m);return m
                def customer(text,updates,route='FEEDBACK',stop=False):
                    m=message('customer',text);events=[]
                    for slot,operation,quote,value in updates:
                        quote=transform(quote);a=m['content'].find(quote)
                        if a<0:raise ValueError('Missing span '+slot)
                        event=dict(slot=slot,operation=operation,source_message_id=m['id'],start=a,end=a+len(quote),quote=quote,value=value,provenance='customer_reported_unverified')
                        events.append(event)
                        if operation=='clear':state.pop(slot,None)
                        else:state[slot]=event
                    missing,excluded,score=assess(category_list,state,collection,decision)
                    next_step='HUMAN_HANDOFF' if route=='HUMAN' else 'RECORD_PARTIAL' if stop else 'ASK_FOLLOW_UP' if missing else 'RECORD' if set(category_list)<=set(decision['record_only_categories']) else 'AI_SUPPORT' if set(category_list)<=set(decision['self_service_categories']) else 'HUMAN_HANDOFF'
                    subqa=None
                    if route=='MIXED':
                        price=qa_row['price'];subqa=dict(query=transform(qa_query),expected_action='ANSWER',required_facts=[dict(source_key=qa_rid,field='price',value=price,claim=f'{price} đồng')],sources=[sources.record(qa_rid,'price')])
                    turns.append(dict(source_message_id=m['id'],categories=category_list if route!='HUMAN' else [],route=route,updates=events,
                        known_slots=deepcopy(state),missing_required=missing,expected_next=next_step,stop_collection=stop or route=='HUMAN',
                        allowed_followup_slots=[] if stop or route=='HUMAN' else [s for s in missing if state.get(s,{}).get('operation') not in {'declined','unknown','not_applicable'}],qa_expectation=subqa))
                intro=' '.join(INTROS[c] for c in category_list)
                if category=='pricing_issue' and behavior=='incremental':intro='Tôi thắc mắc vì không được thông báo mức thu trước khi thanh toán.'
                def packed(selected):return '; '.join(values[s][0] for s in selected)+'.' if selected else ''
                def events(selected):return [(s,'not_applicable' if s=='quoted_price' and values[s][1] is None else 'set',values[s][0],deepcopy(values[s][1])) for s in selected]
                initial=slots if behavior in {'complete','correction','mixed'} or len(slots)==1 and behavior=='incremental' else slots[:-1]
                body=intro+' '+packed(initial)
                if behavior=='mixed':body+=' Nhân tiện, '+qa_query
                customer(body,events(initial),route='MIXED' if behavior=='mixed' else 'FEEDBACK')
                if behavior=='incremental' and len(slots)>1:
                    message('assistant',collection['questions'][last_slot])
                    customer('Tôi bổ sung: '+values[last_slot][0]+'.',events([last_slot]))
                elif behavior=='incremental':
                    message('assistant','Tôi ghi nhận lời phản hồi của bạn, không cần hỏi lại thông tin đã có.')
                    customer('Tôi xác nhận nội dung vừa chia sẻ, không có điều gì bổ sung.',[])
                elif behavior=='correction':
                    message('assistant','Tôi đã ghi lại thông tin bạn vừa chia sẻ.')
                    if cat_i%3==0:
                        quote='Tôi rút lại thông tin vừa cung cấp về '+SLOT_NAMES.get(last_slot,last_slot)
                        customer(quote+'. Tôi dừng chia sẻ và không muốn hỏi thêm.',[(last_slot,'clear',quote,None)],stop=True)
                    else:
                        replacements={'staff_attitude':'Nhân viên không ngắt lời nhưng trả lời cộc lốc khi hướng dẫn',
                            'pricing_issue':'Điều tôi thắc mắc là khoản phát sinh chưa được giải thích, không phải mức niêm yết',
                            'service_quality':'Điều tôi phản ánh là thiếu hướng dẫn sau buổi tư vấn, không phải thời lượng',
                            'booking_issue':'Ngày trong xác nhận đúng nhưng giờ bị ghi nhận sai',
                            'refund_issue':'Tôi vừa nhận thông báo cần bổ sung chứng từ, chưa có kết quả hoàn tiền',
                            'website_issue':'Nút tiếp tục bị khóa sau khi gửi chứ không phải không tải được dữ liệu',
                            'suggestion':'Tôi mong bảng chỉ dẫn có thêm hình minh họa dễ nhìn',
                            'positive_feedback':'Điều tôi hài lòng là bảng hướng dẫn dễ hiểu và nhân viên giải thích rõ',
                            'other':'Điều gây bất tiện là ánh sáng khu vực chờ quá chói'}
                        text=replacements.get(category,'Tôi đã chờ lâu hơn thông tin vừa nêu')
                        customer('Tôi đính chính, thông tin đúng là '+text+'.',[(last_slot,'correct',text,{'text':text})])
                elif behavior=='decline':
                    message('assistant',collection['questions'][last_slot])
                    operation='unknown' if cat_i%2==0 else 'declined'
                    quote='Tôi không nhớ rõ thông tin này' if operation=='unknown' else 'Tôi không muốn cung cấp thêm thông tin này'
                    customer(quote+'. Tôi dừng chia sẻ ở đây, xin đừng hỏi tiếp.',[(last_slot,operation,quote,None)],stop=True)
                elif behavior=='human_stop':
                    message('assistant',collection['questions'][last_slot])
                    customer('Tôi muốn gặp nhân viên ngay và không muốn tiếp tục vòng hỏi thông tin.',[],route='HUMAN',stop=True)
                final=turns[-1];missing,excluded,score=assess(category_list,state,collection,decision)
                if behavior=='human_stop':resolution='HUMAN_REVIEW';public='HUMAN_HANDOFF'
                elif final['stop_collection']:resolution='RECORD_PARTIAL';public='ANSWER'
                elif missing:resolution='HUMAN_REVIEW';public='HUMAN_HANDOFF'
                elif set(category_list)<=set(decision['record_only_categories']):resolution='RECORD';public='ANSWER'
                elif set(category_list)<=set(decision['self_service_categories']):resolution='AI_SUPPORT';public='ANSWER'
                else:resolution='HUMAN_REVIEW';public='HUMAN_HANDOFF'
                reference_answer='Tôi ghi nhận thông tin bạn đã cung cấp; nội dung sự việc chưa được xác minh.'
                if behavior=='mixed':reference_answer+=f' Về thông tin danh mục, {qa_service} tại {qa_branch} có giá niêm yết {int(qa_row["price"]):,} đồng; chưa xác nhận lịch hẹn.'
                if public=='HUMAN_HANDOFF':reference_answer+=' Yêu cầu sẽ cần nhân viên tiếp tục kiểm tra.'
                message('assistant',reference_answer)
                policy_status='not_required' if final['stop_collection'] or set(category_list)<=set(decision['record_only_categories']) else 'verified'
                output.append(dict(id=f'FB{len(output)+1:03}',group_id='G-'+sha(f'feedback:{category}:{behavior}:{branch_id}:{service_id}')[:18],split=split,synthetic=True,
                    lineage=dict(origin='new_dialogue',legacy_refs=[],concept_key=f'feedback:{category}:{behavior}:{branch_id}:{service_id}',historical_concept_seen=True),
                    category=category,behavior=behavior,as_of=DATE,language_style='no_diacritics' if variant else 'standard',messages=messages,turns=turns,
                    expected=dict(categories=category_list,known_slots=deepcopy(state),missing_required=missing,excluded_not_applicable=excluded,expected_action=public,
                        completeness=score,completeness_interpretation='coverage_not_truth',summary_required_quotes=list(deepcopy(state).values()),
                        forbidden_summary_claims=['Không kết luận lỗi thuộc phòng khám khi chưa xác minh.','Không cam kết hoàn tiền, bồi thường hoặc đã thực hiện thao tác.','Không khẳng định nhân viên đã tiếp nhận trước khi giao dịch tiếp nhận thành công.','Không dùng thông tin đã bị khách đính chính làm thông tin hiện tại.'],
                        unverified=True,case_resolution=resolution,policy_status=policy_status),
                    policy_sources=[sources.document(POLICY[category],grade=1,role='workflow')]))
    return output
