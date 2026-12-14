"""Supplemental replay diagnostics and coverage figure, never changes grade rows."""
import argparse,json,copy
from collections import Counter,defaultdict
from pathlib import Path
from feedback_experiments_m76 import ROOT,OUT,DATA,read,digest,lock,stable
from m74_io import write_atomic as write
from app.feedback.collection_schema import validate_updates,required_slots,collection_policy

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',default=str(OUT));a=p.parse_args();folder=Path(a.run_dir).resolve();lock(folder)
    cases={c['id']:c for c in read(DATA/'feedback.json')};rows=[read(f) for f in sorted((folder/'controlled').glob('FB*.json'))]
    stops=[];rejections=[];mismatches=[];outcomes={};primary=read(folder/'summary.json')
    for row in rows:
        gold={t['source_message_id']:t for t in cases[row['id']]['turns']}
        for arm,result in row['arms'].items():
            for turn in result['turns']:
                source=gold[turn['source_message_id']]
                if source['stop_collection'] and turn['question']:
                    first=result.get('first_terminal');stops.append({'id':row['id'],'arm':arm,'source_message_id':turn['source_message_id'],'query':turn['query'],'question':turn['question'],
                        'after_first_terminal':bool(first and int(turn['source_message_id'][1:])>int(first['source_message_id'][1:]))})
                extraction=turn['collection_audit'].get('audit',{}).get('extraction',{})
                if extraction.get('status')=='unavailable':
                    allowed=required_slots(turn.get('draft',{}).get('categories',source['categories']),collection_policy())+collection_policy()['optional_slots']
                    value={'updates':[{k:u[k] for k in ['slot','operation','quote','start','end']} for u in source['updates']],'ambiguous':False}
                    try:validate_updates(value,turn['query'],allowed);reason='native_extraction_rejected_other_reason'
                    except ValueError as error:reason=str(error).splitlines()[0][:150]
                    rejections.append({'id':row['id'],'arm':arm,'source_message_id':turn['source_message_id'],'error':reason,'http_requests':len(turn['http'])})
            if result.get('metrics') and result['metrics'].get('source_supported_but_strict_gold_mismatch'):
                mismatches.append({'id':row['id'],'arm':arm,'slots':result['metrics']['source_supported_but_strict_gold_mismatch']})
    for arm in ['baseline','proposed']:
        selected=[r['arms'][arm] for r in rows];censored=[r for r in selected if r['status']=='script_exhausted_without_terminal']
        counts=[r['metrics']['observed_ai_collection_questions'] if r.get('metrics') else sum(bool(t['question']) for t in r.get('turns',[])) for r in selected]
        outcomes[arm]={'attempted':len(selected),'statuses':dict(Counter(r['status'] for r in selected)),'first_decisions':dict(Counter((r.get('first_terminal') or {}).get('decision','none') for r in selected)),
            'mean_questions_all_observed_prefixes':sum(counts)/len(counts) if counts else None,'censored_cases':len(censored),'actual_employee_questions':None}
    diagnostics={'controlled_only_not_live_model_quality':True,'qa_policy_condition':'intentionally unavailable','outcomes':outcomes,'followup_after_gold_stop':stops,
        'native_update_contract_rejections':rejections,'source_supported_strict_gold_mismatches':mismatches,'analysis_source_sha256':digest(__file__),'model_api_requests':0}
    write(folder/'diagnostics.json',diagnostics)
    lines=['# M7.6 — Chẩn đoán controlled replay','',
        '**Không phải benchmark Gemini.** Oracle cung cấp nhãn/update; câu hỏi và tóm tắt dùng template; QA/policy cố ý unavailable. Primary live vẫn chưa chạy.',
        '',f'Đã replay {len(rows)} hội thoại × 2 arms. Baseline có {outcomes["baseline"]["statuses"].get("terminal",0)} terminal packets; proposed có {outcomes["proposed"]["statuses"].get("terminal",0)}, {outcomes["proposed"]["censored_cases"]} script exhausted/censored.',
        '', '## Các trường hợp cần rà soát','',
        f'- {len(rejections)} arm/turn có update bị native validator từ chối. Đây là xung đột giữa annotation và hợp đồng cập nhật, không phải HTTP provider error.',
        f'- {len(stops)} câu hỏi sau turn được gold gán stop_collection. Có phân biệt trước/sau first terminal trong JSON. Đây là regression candidates từ kịch bản, chưa phải thống kê người dùng thực.',
        f'- {len(mismatches)} primary arm có ít nhất một slot tóm tắt đúng nguồn nhưng không khớp gold nghiêm ngặt. Không tự coi là unfaithful; strict exact-match không thay thế semantic review.',
        '', '| Case | Arm | Turn | Chẩn đoán |','|---|---|---|---|']
    for r in rejections:lines.append(f'| [{r["id"]}](controlled/{r["id"]}.json) | {r["arm"]} | {r["source_message_id"]} | Update validator: `{r["error"]}` |')
    for r in stops:lines.append(f'| [{r["id"]}](controlled/{r["id"]}.json) | {r["arm"]} | {r["source_message_id"]} | Follow-up sau gold stop; after-first-terminal={r["after_first_terminal"]} |')
    pair=primary['modes']['controlled']['paired_both_handoff']
    lines+=['','## Đọc so sánh đúng cohort','',f'Giao hai arm cùng có human-handoff và không technical degradation: {pair["pairs"]} cases / {pair["groups"]} scenario groups.',
        'Trung bình handoff của baseline trên mọi ca và proposed trên tập có handoff có mẫu số khác nhau; không dùng hai số đó để tuyên bố mức cải thiện. Xem paired group-macro deltas trong summary.json.',
        '','Các chỉ số SCR/weighted structured completeness dùng khớp canonical gold nghiêm ngặt, có thể đánh giá thấp mô tả dài hơn nhưng vẫn hợp lệ. Extractive summary support chỉ kiểm nguồn, qualifier chưa xác minh, clear/correct và không thêm lời ngoài contract; không đo incident truth hoặc chất lượng diễn đạt.',
        '','Raw transcript được giữ cả hai arm. Thiếu slot cấu trúc không có nghĩa nhân viên chưa được cung cấp thông tin; Agent Additional Questions thực tế là N/A. Annotation information-gap proxy và missing-structured-field proxy được tách riêng.',
        '','First-terminal metrics không đọc đính chính tương lai. Post-handoff revision diagnostics tiếp tục đọc kịch bản để tìm vấn đề cập nhật; không dùng các lượt sau đó để thay điểm packet ban đầu.',
        '','High source-support ở controlled template/oracle là kết quả mong đợi theo thiết kế, không chứng minh Gemini extraction, classification hoặc summarization đạt điểm tương tự.',
        '','[JSON diagnostics](diagnostics.json) · [Summary đầy đủ](summary.json) · [Reference opportunity](reference.json).']
    (folder/'findings.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    labels=[];good=[];degraded=[];censored=[];pending=[]
    for mode in ['controlled','live']:
        for arm in ['baseline','proposed']:
            v=primary['modes'][mode]['arms'][arm];labels.append(mode+' / '+arm);good.append(v['terminal_scored']-v['technically_degraded']);degraded.append(v['technically_degraded']);censored.append(v['censored_without_terminal']);pending.append(120-v['scheduled_arms'])
    fig,ax=plt.subplots(figsize=(10,4.6),layout='constrained');left=[0]*4
    for values,label,color in [(good,'Terminal replay packet','#2563eb'),(degraded,'Native contract rejection','#f59e0b'),(censored,'Script exhausted / censored','#a78bfa'),(pending,'Not attempted','#e2e8f0')]:
        ax.barh(labels,values,left=left,label=label,color=color,height=.6)
        for i,(start,n) in enumerate(zip(left,values)):
            if n>=8:ax.text(start+n/2,i,str(n),ha='center',va='center',color='white' if color=='#2563eb' else '#0f172a')
        left=[x+y for x,y in zip(left,values)]
    ax.invert_yaxis();ax.set_xlim(0,120);ax.set_xlabel('Scripted feedback dialogues per arm (planned 120)');ax.set_title('M7.6 coverage: controlled oracle regression vs live benchmark\nControlled counts are not Gemini accuracy',loc='left')
    ax.spines[['top','right','left']].set_visible(False);ax.grid(axis='x',alpha=.15);ax.set_axisbelow(True);ax.legend(loc='upper center',bbox_to_anchor=(.5,-.18),ncol=2,frameon=False,fontsize=9)
    fig.savefig(folder/'coverage.png',dpi=160);plt.close(fig)
    print(json.dumps({'controlled_pairs':len(rows),'native_update_rejections':len(rejections),'followup_after_gold_stop':len(stops),'live_pairs':primary['modes']['live']['pairs_attempted']}))

if __name__=='__main__':main()
