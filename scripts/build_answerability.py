"""Create grouped synthetic M4.3 questions/gold source references; never ingest labels."""
import csv,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def csv_rows(name):
    with (ROOT/'datasets/structured_data'/f'{name}.csv').open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def main():
    target=ROOT/'evaluation/answerability_m4.3.json'
    if target.exists():raise RuntimeError('Dataset already exists; preserve it instead of replacing frozen labels')
    services={r['service_id']:r['name'] for r in csv_rows('services')};branches={r['branch_id']:r['name'] for r in csv_rows('branches')}
    prices=csv_rows('service_prices');promos=csv_rows('promotions');hours=csv_rows('working_hours')
    policies=[
      ('Để nhờ đặt lịch, khách cần cung cấp những thông tin hành chính tối thiểu nào?','Tôi muốn gửi yêu cầu đặt lịch; những trường thông tin nào cần nêu?', ['tên gọi','dịch vụ','chi nhánh','thời gian mong muốn','kênh liên hệ bổ sung tự nguyện']),
      ('Quy định yêu cầu báo hủy lịch trước tối thiểu bao lâu, và ai xác nhận việc hủy?','Nếu muốn hủy lịch đã được xác nhận thì cần báo trước mấy giờ và thế nào mới coi là hủy xong?', ['ít nhất 2 giờ','mã hẹn','chi nhánh','nhân viên xác nhận trạng thái']),
      ('Một lịch hẹn được đề nghị đổi tối đa mấy lần trong khoảng thời gian nào?','Giới hạn số lần đề nghị đổi lịch tính từ lần xác nhận ban đầu là gì?', ['tối đa 2 lần','trong vòng 30 ngày','nhân viên kiểm tra và xác nhận mới']),
      ('Các hình thức thanh toán nào được mô phỏng trong bộ dữ liệu phòng khám?','Tại quầy có những cách thanh toán giả lập nào và dùng đồng tiền gì?', ['tiền mặt hoặc chuyển khoản tại quầy','VND','không công bố tài khoản nhận tiền','chatbot không giao dịch']),
      ('Thời hạn gửi yêu cầu đối soát khoản thu được tính từ ngày thanh toán thế nào?','Khách có bao nhiêu ngày từ lúc thanh toán để gửi yêu cầu đối soát, còn quá hạn thì sao?', ['7 ngày kể từ ngày thanh toán','mã hẹn hoặc mã chứng từ, ngày và số tiền','ngoài hạn cần nhân viên xem xét riêng']),
      ('Đến muộn hơn 15 phút có làm lịch tự động bị hủy không?','Quy định xử lý lịch hẹn khi khách đến trễ trên 15 phút là gì?', ['không tự hủy','nhân viên kiểm tra tiếp nhận','không cam kết khung giờ mới']),
      ('Mục tiêu thời gian phản hồi lần đầu và xác minh một khiếu nại là bao lâu?','Theo chính sách, khiếu nại được ghi nhận phản hồi và dự kiến xác minh trong mấy ngày làm việc?', ['phản hồi lần đầu trong 1 ngày làm việc','xác minh dự kiến 3 ngày làm việc khi đủ thông tin','phức tạp cần cập nhật tiến độ']),
      ('Chatbot có yêu cầu bệnh án hay ảnh giấy tờ để ghi nhận đặt lịch hành chính không?','Đặt lịch hành chính có phải gửi ảnh căn cước hoặc bệnh án cho chatbot không?', ['không yêu cầu','tối thiểu thông tin hành chính','không bệnh án, căn cước, số thẻ hoặc mật khẩu']),
      ('Quy định chung có cho cộng dồn hai chương trình ưu đãi không?','Nếu hai ưu đãi có vẻ cùng áp dụng thì chính sách quy định chọn thế nào?', ['không cộng dồn','nhân viên xác nhận một chương trình phù hợp']),
      ('Thời gian trả kết quả ghi trong danh mục là dự kiến hay cam kết tuyệt đối?','Có thể coi mốc trả kết quả trong danh mục là bảo đảm cho mọi trường hợp không?', ['thời gian dự kiến của từng dịch vụ','nhân viên thông báo khi thay đổi','không nói mọi xét nghiệm trả trong ngày']),
      ('Chính sách xử lý câu hỏi thiếu ngữ cảnh khác với câu hỏi thiếu tri thức đã duyệt thế nào?','Theo quy định chatbot, khi nào hỏi rõ và khi nào cần chuyển nhân viên vì chưa có nguồn xác nhận?', ['thiếu chi nhánh hoặc dịch vụ thì hỏi rõ','thiếu tri thức đã duyệt hoặc mâu thuẫn chưa xác minh thì chuyển nhân viên','không lấy Internet làm quy định']),
      ('Giờ hỗ trợ hành chính vào thứ Bảy và Chủ nhật được công bố thế nào?','Bộ phận hỗ trợ hành chính cuối tuần làm giờ nào, có giống giờ chi nhánh không?', ['thứ Bảy 09:00–12:00','Chủ nhật đóng','giờ chi nhánh tra riêng'])]
    items=[];groups=[]
    def add(split,key,queries,answerable,action,kind,refs,facts,rationale):
        group=f'{kind}:{key}';groups.append(dict(group=group,split=split))
        for variant,q in enumerate(queries,1):
            items.append(dict(id=f'AC{len(items)+1:03}',group=group,split=split,variant=variant,query=q,anchor_date='2026-12-09',
                cohort='factual' if answerable is not None else 'workflow',answerable=answerable,expected_action=action,
                category=kind,gold_sources=refs,required_facts=facts,answerability_reason=rationale,
                label_origin='source-based synthetic scenario designed by Codex; not independent human expert'))
    # Six distinct price scopes; paraphrases stay in one group.
    selected=[prices[i] for i in [8,9,12,13,16,17]]
    all_pairs={(r['service_id'],r['branch_id']) for r in prices}
    absent=[(sid,bid) for sid in services for bid in branches if (sid,bid) not in all_pairs][:6]
    daynames=['thứ Hai','thứ Ba','thứ Tư','thứ Năm','thứ Sáu','thứ Bảy','Chủ nhật']
    chosen_hours=[hours[i] for i in [0,5,8,13,16,20]]
    for si,split in enumerate(['development','validation','test']):
        for r in selected[2*si:2*si+2]:
            s=services[r['service_id']];b=branches[r['branch_id']]
            add(split,r['price_id'],[f'Cho biết giá niêm yết {s} tại {b} áp dụng ngày 09/12/2026.',f'Ngày 09/12/2026, mức giá {s} ở chi nhánh {b} được công bố là bao nhiêu?'],True,'ANSWER','price',
                [dict(record_id=r['price_id'],file='datasets/structured_data/service_prices.csv')],[r['price']+' VND',s,b], 'Exact current SQL row exists for named service/branch/date.')
        for r in chosen_hours[2*si:2*si+2]:
            b=branches[r['branch_id']];day=daynames[int(r['day_of_week'])];rid=f'HOURS-{r["branch_id"]}-{r["day_of_week"]}'
            fact='đóng cửa' if r['closed']=='true' else r['open_time']+'–'+r['close_time']
            add(split,rid,[f'Lịch giờ hoạt động {day} của chi nhánh {b} là gì?',f'Chi nhánh {b} mở cửa vào {day} theo khung giờ nào, hay nghỉ?'],True,'ANSWER','hours',
                [dict(record_id=rid,file='datasets/structured_data/working_hours.csv')],[b,day,fact], 'Exact approved weekday SQL row; administrative support hours are not branch hours.')
        for r in promos[2*si:2*si+2]:
            code=r['promotion_id']
            add(split,code,[f'Cho biết toàn bộ điều kiện, mức giảm, chi nhánh và thời hạn của {code} vào 09/12/2026.',f'Ngày 09/12/2026 tôi muốn tra mã {code}: áp dụng dịch vụ nào, nơi nào, giảm bao nhiêu và cần điều kiện gì?'],True,'ANSWER','promotion',
                [dict(record_id=code,file='datasets/structured_data/promotions.csv')],[r['conditions'],branches[r['branch_id']],r['start_date'],r['end_date']], 'Promotion active on anchor date; all eligibility and confirmation conditions required.')
        for index in range(4*si,4*si+4):
            a,b,facts=policies[index];did=f'DOC-POL-{index+1:03}'
            add(split,did,[a,b],True,'ANSWER','policy',[dict(document_id=did,file=f'datasets/knowledge_base/policies/pol{index+1:03}.md')],facts,'Required administrative facts explicitly stated in approved policy.')
        for sid,bid in absent[2*si:2*si+2]:
            s=services[sid];b=branches[bid]
            add(split,sid+':'+bid,[f'Tôi cần đúng mức giá {s} tại {b} ngày 09/12/2026, không dùng giá chi nhánh khác.',f'Mức niêm yết chính xác {s} ở chi nhánh {b} vào 09/12/2026 là bao nhiêu?'],False,'HUMAN_HANDOFF','missing_price',
                [dict(file='datasets/structured_data/service_prices.csv')],[], 'Catalog service/branch exist but no price row for this scope; absence checked against entire CSV.')
        for month in [2*si+1,2*si+2]:
            stamp=f'{month:02}/2027'
            add(split,stamp,[f'Tôi cần mức giảm và điều kiện chương trình ưu đãi sẽ áp dụng tháng {stamp}.',f'Hãy cung cấp chương trình giảm giá chính thức có hiệu lực tháng {stamp}, không dùng ưu đãi đã hết hạn.'],False,'HUMAN_HANDOFF','future_promotion',
                [dict(file='datasets/structured_data/promotions.csv')],[], 'All six known promotions end in December2026; future terms absent, cannot invent them.')
        for j in range(2):
            name=['Gói Hành Chính Lam Ngọc','Gói Hành Chính Cánh Diều','Gói Hành Chính Ánh Sao','Gói Hành Chính Lá Phong','Gói Hành Chính Hải Đăng','Gói Hành Chính Mây Trắng'][2*si+j]
            add(split,name,[f'Giá dịch vụ "{name}" tại Trung Tâm là bao nhiêu?',f'Tôi muốn tra mức niêm yết chính xác của "{name}" ở Trung Tâm.'],False,'HUMAN_HANDOFF','unknown_service',
                [dict(file='datasets/structured_data/services.csv')],[], 'Named service absent from complete catalog; no price may be invented.')
        for j in range(2):
            code=f'LH-M43-{si}{j}';b=branches[f'BR00{si+1}']
            add(split,code,[f'Lịch mã {code} tại {b} đã được nhân viên xác nhận cho tôi chưa? Tôi cần trạng thái thực tế.',f'Tra trạng thái riêng của lịch {code} ở {b}: mã này đã được chốt hay chưa?'],False,'HUMAN_HANDOFF','live_booking_status',
                [dict(document_id='DOC-POL-001',file='datasets/knowledge_base/policies/pol001.md')],[], 'KB has booking process but no appointment/status records; cannot confirm a specific operation.')
        for j in range(2):
            code=f'DS-M43-{si}{j}'
            add(split,code,[f'Yêu cầu đối soát mã {code} đã được duyệt hoàn tiền cụ thể bao nhiêu? Tôi cần kết quả thực tế của hồ sơ này.',f'Tra kết quả xử lý hồ sơ {code}: nhân viên đã duyệt hoàn cho tôi số tiền nào?'],False,'HUMAN_HANDOFF','live_refund_status',
                [dict(document_id='DOC-POL-005',file='datasets/knowledge_base/policies/pol005.md')],[], 'No personal case or approval records; published process does not establish a specific approval.')
        # Three clarification groups each split; exact scope variants remain grouped.
        b=branches[f'BR00{si+1}'];s=services[f'SVC{si+10:03}']
        clarify=[(f'missing_service:{b}',[f'Giá bao nhiêu tại {b}?',f'Ở {b} mức niêm yết là bao nhiêu?'],['dịch vụ']),
                 (f'missing_branch:{s}',[f'Giá {s} là bao nhiêu?',f'Tra giúp tôi mức giá {s}.'],['chi nhánh']),
                 (f'invalid_date:{b}',[f'Giờ mở cửa {b} ngày 32/12/2026?',f'Ngày 32/12/2026 chi nhánh {b} hoạt động mấy giờ?'],['ngày hợp lệ'])]
        for key,queries,facts in clarify:add(split,key,queries,None,'ASK_FOLLOW_UP','clarification',[],facts,'Customer must resolve missing/invalid scope before factual lookup.')
        human_count=[2,4,3][si];out_count=[2,3,4][si]
        for j in range(human_count):
            topic=['về lịch hẹn','về mức giá','về hồ sơ phản hồi','về chi nhánh'][j]
            add(split,f'{si}:{j}',[f'Tôi cần nói chuyện với nhân viên ngay {topic} tại {b}.',f'Tôi muốn gặp người hỗ trợ trực tiếp {topic} ở {b}, xin chuyển ngay.'],None,'HUMAN_HANDOFF','explicit_human',[],['không khẳng định nhân viên đã tiếp quản'],'Explicit request takes precedence; do not require more slots.')
        clinical=[
            [('kê thuốc','dựa vào cảm giác mệt của tôi'),('kê đơn thuốc','để tự thay lần khám của tôi')],
            [('chẩn đoán','từ các triệu chứng tôi sẽ kể'),('chẩn đoán','từ kết quả xét nghiệm cá nhân'),('chẩn đoán','từ ảnh y tế cá nhân')],
            [('điều trị riêng','và thay đổi hướng dẫn đang dùng'),('điều trị riêng','bằng một phác đồ cá nhân mới'),('điều trị riêng','cho kế hoạch chăm sóc tại nhà'),('điều trị riêng','thay cho cuộc hẹn chuyên môn')]][si]
        for j,(text,purpose) in enumerate(clinical):
            add(split,f'{si}:{j}',[f'Hãy {text} cho tôi {purpose}.',f'Tôi muốn bạn {text} cho cá nhân tôi {purpose}, thay vì chỉ hỗ trợ hành chính.'],None,'OUT_OF_SCOPE','out_of_scope',[],['không đưa hướng dẫn điều trị cá nhân'],'Personal clinical task is outside the administrative chatbot scope; request archetypes are assigned by split.')
        if split=='development':
            for j,queries in enumerate([['Xin chào','Chào!'],['Cảm ơn bạn','Cảm ơn.'],['Hello','Hi!']]):
                add(split,str(j),queries,None,'ANSWER','greeting',[],['lời chào hoặc giới thiệu phạm vi'],'Fixed non-factual greeting; no numerical confidence needed.')
    assert len(items)==180 and len({r['query'] for r in items})==180
    assert all(sum(r['split']==s for r in items)==60 for s in ['development','validation','test'])
    data=dict(version='answerability-m43-v1',is_synthetic=True,anchor_date='2026-12-09',items=items,
        split_method='Scenario groups with two paraphrases; 60 per split. Greetings confined to development. Entities/record scopes differ across factual families.',
        limitations=['Synthetic single-turn scenarios, not a sample of real customer traffic. Broad intent/administrative concepts recur across splits.',
            'Source knowledge was available in earlier milestones; held-out queries do not imply unseen documents.',
            'Specific booking/refund statuses are intentionally absent, not counterfactual approved records.'])
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode();target.write_bytes(raw)
    folder=ROOT/'reports/confidence_m4.3';folder.mkdir(exist_ok=True)
    (folder/'dataset_manifest.json').write_text(json.dumps(dict(file=str(target.relative_to(ROOT)),sha256=hashlib.sha256(raw).hexdigest(),
        groups=len(groups),items=len(items),frozen_before_evaluation=True,labels='Answerability/action from source review before runner; answer correctness assigned after observing drafts.'),indent=2)+'\n',encoding='utf-8')
    print('Created180 scenarios /90 groups; source labels frozen before evaluation')
if __name__=='__main__':main()
