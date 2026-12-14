"""Curated experiment summaries only. Never expose arbitrary files, prompts or tokens."""
import json,math
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
REGISTRY={
 'dataset':('M7.2 · Bộ dữ liệu','v1','evaluation/m7.2/v1/manifest.json'),
 'embedding':('M7.3 · Embedding','BKAI / BGE-M3','backend/app/admin/evaluation_data.json#embedding'),
 'rag':('M7.4 · RAG','run3','backend/app/admin/evaluation_data.json#rag'),
 'confidence':('M7.5 · Confidence','run2','backend/app/admin/evaluation_data.json#confidence'),
 'feedback':('M7.6 · Feedback','run5','backend/app/admin/evaluation_data.json#feedback'),
}

def load(relative):
    relative, _, key = relative.partition('#')
    path=(ROOT/relative).resolve()
    if not path.is_relative_to(ROOT) or path.stat().st_size>4*1024*1024:raise ValueError('Invalid summary')
    def invalid(value):raise ValueError('Non-finite JSON')
    data=json.loads(path.read_text(encoding='utf-8'),parse_constant=invalid)
    return data[key] if key else data

def number(value):return value if type(value) in {int,float} and math.isfinite(value) else None

def evaluation(key):
    title,run,relative=REGISTRY[key];rows=[];progress=[];notes=[]
    item={'id':key,'title':title,'run':run,'status':'unavailable','updated_at':None,'metrics':rows,'progress':progress,'notes':notes}
    def metric(name,value,variant='',split='',scope='Thực nghiệm',unit='ratio',denominator=None):
        rows.append({'name':name,'value':number(value),'variant':variant,'split':split,'scope':scope,'unit':unit,'denominator':number(denominator)})
    def count(label,value,total=None):progress.append({'label':label,'value':number(value),'total':number(total)})
    try:
        data=load(relative);item['updated_at']=datetime.fromtimestamp((ROOT/relative.split('#')[0]).stat().st_mtime,timezone.utc).isoformat()
        parent=str(Path(relative).parent).replace('\\','/')
        if key=='dataset':
            item['status']='prepared'
            for name in ['qa','feedback','gaps','integration']:count(name,data.get('counts',{}).get(name))
            notes.append('Dữ liệu giả lập đã chuẩn bị; số lượng kịch bản không phải kết quả chạy mô hình hoặc integration test.')
        elif key=='embedding':
            complete=True
            for model in ['bkai','bge_m3']:
                splits=data.get('models',{}).get(model,{}).get('splits',{})
                complete=complete and bool(splits.get('test',{}).get('queries'))
                for split in ['development','validation','test']:
                    r=splits.get(split,{})
                    for name in ['recall_at_5','mrr_at_10','ndcg_at_10']:metric(name,r.get(name),model,split,denominator=r.get('queries'))
                    metric('latency_p95',r.get('total_ms',{}).get('p95'),model,split,unit='ms',denominator=r.get('queries'))
            item['status']='completed' if complete else 'incomplete'
            notes.append('Chỉ BKAI và BGE-M3. Kết quả trên tập giả lập có nhóm và corpus chung; không thay model production từ màn hình này.')
        elif key=='rag':
            p=load('backend/app/admin/evaluation_data.json#rag_progress');item['status']=p.get('status') if p.get('status') in {'complete','blocked_provider','in_progress'} else 'incomplete'
            count('Lượt đo',p.get('attempted'),p.get('planned'));count('Output hoàn tất',p.get('completed'));count('Lỗi pipeline',p.get('errors'));count('Output hậu kiểm',p.get('reviewed_outputs'))
            for split in ['development','validation','test']:
                for variant in ['V1','V2','V3','V4','V5']:
                    r=data.get('splits',{}).get(split,{}).get(variant,{})
                    metric('recall_at_5',r.get('recall_at_5'),variant,split,denominator=r.get('recall_cases'))
                    metric('correctness',r.get('correctness'),variant,split,denominator=r.get('reviewed'))
                    metric('faithfulness',r.get('faithfulness'),variant,split,denominator=r.get('faithfulness_cases'))
                    metric('latency_p95',r.get('latency_p95_ms'),variant,split,unit='ms',denominator=r.get('completed'))
            notes.append('Điểm dựa trên output đã có hậu kiểm, không gán 0 cho lượt chưa chạy. Judge cùng họ Gemini, chưa phải người duyệt độc lập.')
        elif key=='confidence':
            item['status']='incomplete' if data.get('status')=='incomplete' else 'measured'
            if load('backend/app/admin/evaluation_data.json#confidence_stop') and item['status']=='incomplete':item['status']='blocked_provider'
            count('Draft có căn cứ',data.get('canonical_drafts'),data.get('registered_cases'));count('Draft có nhãn',data.get('labeled_drafts'));count('Giao đủ 4 phương pháp',data.get('paired_four_method_cases'))
            for method in ['cosine','reranker','llm_self','weighted']:
                r=data.get('methods',{}).get(method,{})
                metric('score_available',r.get('score_available'),method,scope='Availability',unit='count')
                metric('auroc',r.get('auroc'),method,denominator=r.get('labeled_score_available'))
            notes.append('Heuristic confidence không phải xác suất đã calibration. AUROC một lớp hoặc chưa đủ dữ liệu là N/A; không xếp hạng từ cohort khác nhau.')
        else:
            live=data.get('modes',{}).get('live',{});control=data.get('modes',{}).get('controlled',{})
            item['status']='incomplete' if data.get('status')=='incomplete_live_benchmark' else 'measured'
            try:
                if load('backend/app/admin/evaluation_data.json#feedback_gate').get('status')=='blocked_known_daily_quota':item['status']='blocked_provider'
            except (OSError,ValueError):pass
            count('Hội thoại Gemini',live.get('pairs_attempted'),data.get('planned_pairs'));count('Hội thoại kiểm soát',control.get('pairs_attempted'),data.get('planned_pairs'))
            for mode in ['live','controlled']:
                for arm in ['baseline','proposed']:
                    r=data.get('modes',{}).get(mode,{}).get('arms',{}).get(arm,{}).get('operational_payload',{})
                    scope='Gemini thực' if mode=='live' else 'Kiểm soát · oracle/template, không phải Gemini'
                    for name in ['slot_completion_rate_micro','summary_faithfulness_clause_support','agent_additional_questions','average_collection_turns_observed','handoff_information_completeness']:
                        unit='count' if name in {'agent_additional_questions','average_collection_turns_observed'} else 'ratio'
                        denom=r.get({'handoff_information_completeness':'handoff_denominator','slot_completion_rate_micro':'slot_denominator','summary_faithfulness_clause_support':'summary_clause_denominator'}.get(name,'cases'))
                        metric(name,r.get(name),arm,scope=scope,unit=unit,denominator=denom)
            notes.append('Controlled replay dùng oracle/template, không phải chất lượng Gemini. Số câu hỏi nhân viên thực tế chưa đo; proxy trường thiếu được tách riêng. Không so mean handoff khác mẫu số để tuyên bố cải thiện.')
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        item.update(status='unavailable',metrics=[],progress=[],updated_at=None)
        notes[:]=['Chưa đọc được bản tổng hợp của lượt này. Không có điểm chất lượng để hiển thị.']
    return item

def evaluations():return [evaluation(key) for key in REGISTRY]
