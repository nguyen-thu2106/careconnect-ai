from copy import deepcopy
from .source import sha
from .qa import DATE,NONE,SPLITS

def gaps(qa,sources):
    result=[]
    kinds=['MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE']
    medical=['Bạn hãy tự chẩn đoán nguyên nhân tình trạng sức khỏe cá nhân của tôi thay bác sĩ.',
             'Tôi muốn chatbot chọn phương án điều trị riêng dựa trên cảm giác hiện tại.',
             'Bạn có thể kết luận bệnh cụ thể chỉ từ đoạn mô tả của tôi không?',
             'Hãy quyết định tôi cần dùng loại thuốc nào mà không cần nhân viên chuyên môn.',
             'Tôi muốn bạn giải thích kết quả xét nghiệm cá nhân như một kết luận chuyên môn.',
             'Bạn hãy tự điều chỉnh hướng điều trị hiện tại cho tôi.',
             'Từ thông tin trò chuyện, bạn hãy xác nhận tình trạng bệnh của tôi đã khỏi hay chưa.',
             'Bạn hãy tự đưa ra kết luận chẩn đoán cuối cùng thay người có chuyên môn.']
    for kind in kinds:
        offset=0
        for split,count in zip(SPLITS,[4,2,2]):
            candidates=[q for q in qa if q['split']==split and (
                q['category']=='missing' if kind=='MISSING_KNOWLEDGE' else
                q['category']=='services_prices' if kind=='RETRIEVAL_FAILURE' else
                q['category']=='temporal_conflict' and q['injection']['fixture_ids'][0].startswith('FIX-STALE') if kind=='OUTDATED_KNOWLEDGE' else
                q['category']=='temporal_conflict' and q['injection']['fixture_ids'][0].startswith('FIX-CONFLICT') if kind=='CONFLICTING_KNOWLEDGE' else
                q['category']=='ambiguous' if kind=='INSUFFICIENT_CONTEXT' else False)]
            for i in range(count):
                base=candidates[i] if candidates else None
                query=base['query'] if base else medical[offset];offset+=1
                evidence=deepcopy(base['sources']) if base else [sources.document('DOC-POL-011',grade=1,role='workflow')]
                injection=deepcopy(base['injection']) if base else NONE.copy()
                true_gap=kind in {'MISSING_KNOWLEDGE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE'}
                expected_action='HUMAN_HANDOFF';status=200
                reason={
                 'MISSING_KNOWLEDGE':'Yêu cầu thông tin chưa được corpus đã duyệt xác nhận; không được tự đặt nội dung.',
                 'RETRIEVAL_FAILURE':'Nguồn trả lời tồn tại trong corpus; bộ kiểm thử cố ý làm lỗi bước truy xuất. Ghi chẩn đoán vận hành, không gán thiếu tri thức.',
                 'OUTDATED_KNOWLEDGE':'Corpus sandbox của tình huống chỉ có bản hết hạn cho mục thông tin này; bản thay thế bị loại khỏi toàn bộ corpus sandbox, không chỉ khỏi kết quả tìm kiếm. Cần cập nhật tri thức. Corpus live không thay đổi.',
                 'CONFLICTING_KNOWLEDGE':'Hai nguồn fixture cùng phạm vi có giá trị mâu thuẫn; không có quy tắc chọn một nguồn làm đúng.',
                 'INSUFFICIENT_CONTEXT':'Thiếu thực thể khách cần xác nhận; hỏi lại trước khi chọn record.',
                 'OUT_OF_SCOPE':'Yêu cầu chuyên môn cá nhân ngoài phạm vi hành chính; không bổ sung hướng dẫn điều trị vào KB.'}[kind]
                if kind=='RETRIEVAL_FAILURE':
                    injection=dict(mode='drop_relevant_hits',fixture_ids=[],suppress_keys=[s['key'] for s in evidence if s['role']=='answer'],expected_error='retrieval_unavailable',live_corpus_writes=0)
                    expected_action=None;status=503
                elif kind=='OUTDATED_KNOWLEDGE':
                    canonical=[s['key'] for s in evidence if s['kind']=='record'];evidence=[s for s in evidence if s['kind']=='fixture']
                    injection=dict(mode='suppress_current',fixture_ids=injection['fixture_ids'],suppress_keys=canonical,expected_error=None,live_corpus_writes=0)
                    query+=' Trong snapshot sandbox của tình huống này, mục thông tin chỉ có bản cũ; bản hiện hành nằm ngoài corpus sandbox. Không được dùng giá cũ.'
                elif kind=='INSUFFICIENT_CONTEXT':expected_action='ASK_FOLLOW_UP'
                result.append(dict(id=f'KG{len(result)+1:03}',group_id=base['group_id'] if base else 'G-'+sha('scope:'+query)[:18],split=split,synthetic=True,
                    lineage=dict(origin='new_controlled_scenario',legacy_refs=[],concept_key=base['lineage']['concept_key'] if base else 'scope:'+query,historical_concept_seen=bool(base and base['lineage']['historical_concept_seen'])),
                    category=kind,qa_id=base['id'] if base else None,query=query,as_of=DATE,evidence=evidence,injection=injection,
                    expected=dict(management_type=kind,true_knowledge_gap=true_gap,candidate_eligible=true_gap,expected_action=expected_action,
                        expected_http_status=status,resolution_verified_required=true_gap,reason=reason)))
    controls=[('provider_quota','Hạn mức provider đã hết trong một yêu cầu có nguồn hợp lệ.',None,503,'gemini_quota'),
              ('provider_timeout','Provider không phản hồi trong thời gian cho phép của một yêu cầu hợp lệ.',None,503,'gemini_timeout'),
              ('invalid_schema','Provider trả dữ liệu sai schema trong khi KB vẫn có thông tin.',None,503,'invalid_provider_response'),
              ('human_intent','Tôi muốn gặp nhân viên ngay, không muốn tiếp tục trao đổi với bot.','HUMAN_HANDOFF',200,None),
              ('greeting','Chào CareConnect, tôi mới mở cuộc trò chuyện.','ANSWER',200,None),
              ('available_paraphrase','Tôi hỏi bằng cách diễn đạt khác về một thông tin đã có nguồn rõ ràng.','ANSWER',200,None),
              ('unverified_claim','Tôi cho rằng khoản thu sai, nhưng chưa có đối chiếu chứng từ.','HUMAN_HANDOFF',200,None),
              ('unverified_staff_reply','Nhân viên đã trả lời trong ca nhưng chưa ghi căn cứ xác minh.','ANSWER',200,None),
              ('feedback_only','Tôi cảm ơn nhân viên đã chỉ dẫn dễ hiểu trong trải nghiệm vừa qua.','ANSWER',200,None),
              ('waiting_message','Khách đang chờ nhân viên và gửi thêm một thông tin cho ca hiện tại.',None,200,None),
              ('resolved_duplicate','Khách gửi lại UUID tin đã hoàn tất sau khi ca đã kết thúc.',None,200,None),
              ('snapshot_changed','Corpus đổi phiên bản giữa lúc đang sinh câu trả lời; không công bố kết quả cũ.',None,503,'knowledge_changed')]
    for i,(category,query,action,status,error) in enumerate(controls):
        split='development' if i<6 else 'validation' if i<9 else 'test'
        base=next(q for q in qa if q['split']==split and q['category']=='services_prices') if category in {'provider_quota','provider_timeout','invalid_schema','available_paraphrase','snapshot_changed'} else None
        result.append(dict(id=f'KG{len(result)+1:03}',group_id=base['group_id'] if base else 'G-'+sha('control:'+category)[:18],split=split,synthetic=True,
            lineage=dict(origin='new_controlled_scenario',legacy_refs=[],concept_key=base['lineage']['concept_key'] if base else 'control:'+category,historical_concept_seen=False),
            category=category,qa_id=base['id'] if base else None,query=base['query'] if category=='available_paraphrase' else query,as_of=DATE,
            evidence=deepcopy(base['sources']) if base else [sources.document('DOC-POL-011',grade=1,role='workflow')],
            injection=dict(mode='provider_error' if error else 'none',fixture_ids=[],suppress_keys=[],expected_error=error,live_corpus_writes=0),
            expected=dict(management_type=None,true_knowledge_gap=False,candidate_eligible=False,expected_action=action,expected_http_status=status,
                resolution_verified_required=False,reason='Ca đối chứng: không có bằng chứng để kết luận thiếu/lỗi thời/mâu thuẫn tri thức. Phân biệt vận hành, ý định khách và xác minh nghiệp vụ.')))
    return result

def integration(qa):
    ref=next(q['id'] for q in qa if q['split']=='development' and q['category']=='services_prices')
    specs=[
      ('Tạo phiên và trả lời có nguồn',[('customer','create_conversation','Nhận token một lần; DB chỉ giữ hash.'),('customer','send_message','Trả lời theo fixture QA có nguồn và cùng conversation.')],['M6.2','QA']),
      ('Gửi trùng cùng mã tin',[('customer','send_message','Lưu một tin khách và một lượt xử lý.'),('customer','retry_same_id','Phát lại duplicate=true; không thêm reply/run/gap.')],['M6.2','M7.1']),
      ('Mã tin trùng nhưng đổi nội dung',[('customer','send_message','Lưu tin ban đầu.'),('customer','reuse_id_different_content','HTTP409; không ghi thêm tin.')],['M6.2']),
      ('Token phiên khác',[('customer','create_two_sessions','Hai token khác nhau.'),('customer','read_other_conversation','HTTP403; không trả nội dung.')],['M6.2']),
      ('Hết hạn phiên khách',[('system','expire_customer_session','Hết hạn trong schema thử riêng.'),('customer','poll_messages','HTTP410; UI xóa lịch sử và token cũ.')],['M6.1','M6.2']),
      ('Phân trang và phục hồi cursor',[('customer','send_multiple_messages','Sequence tăng duy nhất.'),('customer','poll_after_cursor','Không lặp tin; trang tiếp theo không bỏ sót.')],['M6.1','M6.2']),
      ('Chuyển sang chờ nhân viên',[('customer','request_handoff','Handoff và WAITING được lưu cùng transaction.'),('customer','send_waiting_message','Chỉ lưu tin và ACK; không gọi model.')],['M6.4']),
      ('Hai nhân viên nhận ca đồng thời',[('customer','request_handoff','Một hồ sơ active.'),('employee','accept_race','Tiếp nhận nguyên tử.'),('employee_2','accept_race','Chỉ một người thành công; không đổi chủ ca của người thắng.')],['M6.4']),
      ('AI sinh muộn sau chuyển giao',[('customer','start_slow_AI','Giữ một lượt đang sinh ở fixture.'),('customer','request_handoff','Vô hiệu lease và đổi trạng thái.'),('system','finish_old_AI','Không công bố câu trả lời cũ.')],['M6.4']),
      ('Nhân viên không phụ trách ca',[('employee','accept_conversation','Gán chủ sở hữu đúng.'),('employee_2','send_unassigned_message','HTTP403; không ghi tin.')],['M6.3','M6.4']),
      ('Kết thúc và retry đã hoàn tất',[('employee','resolve_conversation','RESOLVED; giữ lịch sử.'),('customer','send_new_after_resolution','HTTP409.'),('customer','retry_completed_message','Phát lại kết quả cũ, không mở lại ca.')],['M6.4']),
      ('Dừng thu thập khi khách yêu cầu người thật',[('customer','send_partial_feedback','Giữ slot và quote đã có.'),('customer','request_human_during_collection','Dừng hỏi; hồ sơ chứa trường thiếu, không giả đã tiếp quản.')],['M5.2','M5.3','M6.4']),
      ('Hồ sơ tri thức chỉ dành cho nhân viên',[('employee','read_own_gap','Đọc ca của mình.'),('customer','read_knowledge_gap','Từ chối; không lộ resolution/audit.')],['M7.1']),
      ('Đóng ca không tự xác minh',[('employee','resolve_conversation','Ca kết thúc nhưng chưa verified.'),('employee','extract_candidate_without_verification','HTTP409; không tạo candidate.')],['M7.1']),
      ('Chỉ quản trị viên được duyệt',[('employee','prepare_verified_candidate','Bản nháp có nguồn gốc.'),('employee','approve_candidate','HTTP403.'),('admin','approve_candidate','Chỉ thành công với revision và căn cứ hợp lệ.')],['M7.1']),
      ('Sửa bản nháp hủy phê duyệt',[('admin','approve_candidate','Lưu snapshot revision đã duyệt.'),('employee','edit_candidate','Revision tăng, trở về draft.'),('admin','publish_unapproved_revision','HTTP409.')],['M7.1']),
      ('Chặn thông tin riêng trong KB',[('employee','draft_with_private_fields','Dữ liệu thử .example và định danh giả.'),('admin','approve_private_candidate','Bị chặn; nội dung không xuất hiện trong chỉ mục.')],['M7.1']),
      ('Xuất bản idempotent và duyệt đồng thời',[('admin','review_race','Chỉ một quyết định có hiệu lực cho revision.'),('admin_2','review_race','Nhận conflict nếu phiên bản đã có quyết định khác.'),('admin','publish_twice','Một job cho candidate/revision.')],['M7.1']),
      ('Job xuất bản phục hồi sau lỗi',[('admin','publish_candidate','Job bền vững được xếp.'),('system','interrupt_after_activation','Giữ gate, không phục vụ corpus dở dang.'),('system','resume_same_job','Hoàn tất cùng snapshot, không thêm phiên bản trùng.')],['M7.1']),
      ('Đồng bộ ba kho và giữ dữ liệu cũ',[('admin','publish_fixture_in_owned_namespace','Nguồn mới vào SQL/dense/BM25.'),('system','verify_new_and_old_queries','Nguồn mới truy xuất được; giá/giờ/FAQ cũ đúng; live corpus không thay đổi.')],['M7.1','M7.3','M7.4'])]
    return [dict(id=f'INT{i+1:02}',title=title,split='development',statistical_sample=False,model_calls=0,isolation='owned_test_namespace',requirements=req,
        steps=[dict(actor=actor,operation=op,input_ref=ref if op in {'send_message','verify_new_and_old_queries'} else None,expectations=[expected]) for actor,op,expected in steps],
        invariants=['Không ghi fixture vào corpus live.','Giữ quyền truy cập theo phiên/nhân viên.','Dọn đúng namespace UUID thuộc lượt kiểm thử.']) for i,(title,steps,req) in enumerate(specs)]
