"""Synthetic M5.1 grouped benchmark. Never ingest these fixtures into the KB."""
import json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SAMPLES={
 'positive_feedback':['Tôi rất hài lòng với nhân viên tiếp nhận','Nhân viên rất tận tình','Trải nghiệm tốt, cảm ơn phòng khám'],
 'suggestion':['Tôi góp ý nên thêm ghế ngồi','Tôi đề xuất bổ sung biển hướng dẫn','Mong phòng khám cải thiện giao diện'],
 'waiting_time':['Hôm nay tôi phải chờ quá lâu','Tôi đã đợi 90 phút','Tôi xếp hàng lâu ở quầy'],
 'staff_attitude':['Nhân viên quát tôi ở quầy','Nhân viên tiếp nhận rất thô lỗ','Tôi không hài lòng với thái độ nhân viên'],
 'service_quality':['Dịch vụ rất sơ sài','Tôi thất vọng vì chất lượng quá kém','Quy trình tiếp nhận rối rắm'],
 'pricing_issue':['Tôi bị thu cao hơn mức đã báo','Quầy tính phí nhầm cho tôi','Khoản phí phát sinh không rõ'],
 'booking_issue':['Lịch hẹn của tôi bị hủy','Tôi không đặt được lịch','Lịch khám bị trùng với người khác'],
 'refund_issue':['Tôi chưa nhận được tiền hoàn','Hoàn tiền cho tôi quá chậm','Yêu cầu hoàn tiền vẫn chưa được xử lý'],
 'website_issue':['Website bị lỗi khi mở','Nút gửi biểu mẫu không hoạt động','Tôi không gửi được form trên website'],
 'other':['Nhạc nền quá ồn','Nhà vệ sinh không sạch','Điều hòa quá nóng'],
}
def main():
 groups=[]
 for category,texts in SAMPLES.items():
  for i,text in enumerate(texts):groups.append((f'{category}-{i+1}', 'development' if i<2 else 'test',text,[category],'FEEDBACK',[]))
 # Explicit non-feedback, polarity/quoted text, uncertain intent and priority.
 for i,(text,cats,route,history) in enumerate([
  ('Giá khám tổng quát ở Trung Tâm bao nhiêu?',[],'QA',[]),
  ('Quy định hoàn tiền là gì?',[],'QA',[]),
  ('Nếu website bị lỗi thì liên hệ ai?',[],'QA',[]),
  ('Tôi chưa hài lòng',[],'UNCERTAIN',[]),
  ('Tôi muốn gặp nhân viên ngay',[],'HUMAN',[]),
  ('Câu nói “chờ quá lâu” nghĩa là gì?',[],'QA',[]),
  ('Tôi không bị thu sai. Giờ mở cửa là mấy giờ?',[],'QA',[]),
  ('Tôi muốn bạn chẩn đoán cho tôi',[],'OUT_OF_SCOPE',[]),
  ('Chuyện đó vẫn còn, tôi phải đợi hơn hai tiếng',['waiting_time'],'FEEDBACK',[{'id':1,'role':'customer','content':'Hôm qua tôi phải chờ lâu ở quầy.'}]),
  ('Tôi không cần gặp nhân viên. Chính sách đổi lịch thế nào?',[],'QA',[]),
 ]):groups.append((f'nonfeedback-context-{i+1}', 'development' if i<5 else 'test',text,cats,route,history))
 mixed=[
  ('Tôi phải chờ quá lâu. Giá khám tổng quát ở Trung Tâm bao nhiêu?',['waiting_time']),
  ('Nhân viên rất tận tình. Chính sách đổi lịch thế nào?',['positive_feedback']),
  ('Website bị lỗi. Phòng khám mở cửa mấy giờ?',['website_issue']),
  ('Tôi bị thu cao hơn mức đã báo. Quy định hoàn tiền thế nào?',['pricing_issue']),
  ('Tôi phải chờ quá lâu. Nhân viên quát tôi. Giá khám bao nhiêu?',['waiting_time','staff_attitude']),
  ('Tôi chưa nhận được tiền hoàn. Phòng khám ở đâu?',['refund_issue']),
  ('Dịch vụ sơ sài. Tôi đề xuất bổ sung biển hướng dẫn. Giờ mở cửa là mấy giờ?',['service_quality','suggestion']),
  ('Lịch hẹn của tôi bị hủy. Quy định đổi lịch thế nào?',['booking_issue']),
  ('Nhà vệ sinh không sạch. Giá khám tổng quát bao nhiêu?',['other']),
  ('Tôi phải chờ lâu. Giá khám bao nhiêu? Tôi muốn gặp nhân viên ngay',[]),
 ]
 for i,(text,cats) in enumerate(mixed):groups.append((f'mixed-{i+1}','development' if i<5 else 'test',text,cats,'MIXED' if cats else 'HUMAN',[]))
 cases=[]
 for group,split,text,cats,route,history in groups:
  for variant in range(2):
   # Polite wrapper preserves semantics; paired variants always stay in one split.
   query=text if variant==0 else 'Xin chào. '+text
   cases.append(dict(id=f'{group}-v{variant+1}',group_id=group,split=split,query=query,categories=cats,route=route,history=history))
 assert len(cases)==100 and sum(c['split']=='test' for c in cases)==40
 data=dict(stage='M5.1',synthetic=True,labels='proposal taxonomy; customer reports are unverified',split_unit='group_id',cases=cases)
 path=ROOT/'evaluation/feedback_m5.1.json';path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(dict(cases=len(cases),groups=len(groups),dataset_sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
if __name__=='__main__':main()
