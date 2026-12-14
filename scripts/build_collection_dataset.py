"""Independent conversation groups with turn-level expected state; synthetic administrative data only."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 data=[]
 def add(name,split,categories,turns):data.append(dict(id=name,group_id=name,split=split,categories=categories,turns=turns))
 def t(q,slots,missing=None,route='FEEDBACK',stop=None):return dict(query=q,provided_slots=slots,expected_pending=missing,route=route,stop=stop)
 rows=[
 ('waiting_time','Hôm qua tại Trung Tâm tôi đã đặt lịch trước và chờ 90 phút',['branch','incident_time','booking_type','waiting_duration']),
 ('staff_attitude','Hôm nay tại Ven Sông, nhân viên quát tôi ở quầy',['branch','incident_time','description']),
 ('pricing_issue','Tôi dùng dịch vụ khám tổng quát, được báo 180.000 đồng nhưng bị thu cao hơn',['service','quoted_price','description']),
 ('service_quality','Hôm qua dịch vụ tư vấn dinh dưỡng phục vụ sơ sài',['service','incident_time','description']),
 ('booking_issue','Tại Trung Tâm tôi đặt lịch cho 2026-12-09 lúc 14h nhưng lịch bị hủy',['branch','booking_time','description']),
 ('refund_issue','Dịch vụ tư vấn dinh dưỡng: tôi yêu cầu hoàn khoản thu nhưng chưa nhận được tiền hoàn',['service','refund_request','refund_status']),
 ('website_issue','Hôm nay chức năng gửi biểu mẫu trên website báo lỗi khi bấm gửi',['function','incident_time','error_description']),
 ('suggestion','Tôi đề xuất thêm biển hướng dẫn đến quầy tiếp nhận',['description','desired_change']),
 ('positive_feedback','Nhân viên hướng dẫn rất tận tình, tôi rất hài lòng',['description']),
 ('other','Điều hòa ở phòng chờ quá nóng',['description']),
 ]
 for category,q,slots in rows:
  add(category+'-dev','development',[category],[t(q,slots)])
 testrows=[
 ('waiting_time','Sáng nay ở Ven Sông tôi đến trực tiếp, đã chờ khoảng 45 phút',['branch','incident_time','booking_type','waiting_duration']),
 ('staff_attitude','Hôm qua ở Bắc An, nhân viên tiếp nhận nói chuyện thô lỗ với tôi',['branch','incident_time','description']),
 ('pricing_issue','Tư vấn dinh dưỡng báo giá 200 nghìn đồng nhưng quầy tính phí khác',['service','quoted_price','description']),
 ('service_quality','Hôm nay dịch vụ khám tổng quát thực hiện sơ sài',['service','incident_time','description']),
 ('booking_issue','Ở Ven Sông, lịch tôi đặt cho 2026-12-10 lúc 09h không được xác nhận',['branch','booking_time','description']),
 ('refund_issue','Tôi đã yêu cầu hoàn tiền dịch vụ khám tổng quát, hiện vẫn đang chờ phản hồi',['service','refund_request','refund_status']),
 ('website_issue','Sáng nay chức năng đăng nhập website bị treo, không mở được',['function','incident_time','error_description']),
 ('suggestion','Mong phòng khám bổ sung ghế ở khu vực tiếp nhận',['description','desired_change']),
 ('positive_feedback','Tôi rất hài lòng vì nhân viên hướng dẫn chu đáo',['description']),
 ('other','Nhạc nền ở khu vực chờ quá ồn',['description']),
 ]
 for category,q,slots in testrows:add(category+'-test','test',[category],[t(q,slots)])
 for split,branch,duration in [('development','Trung Tâm','90 phút'),('test','Ven Sông','45 phút')]:
  add('followup-'+split,split,['waiting_time'],[
   t('Hôm qua tôi đã đặt lịch trước và phải chờ '+duration,['incident_time','booking_type','waiting_duration'],'branch'),
   t(branch,['incident_time','booking_type','waiting_duration','branch']),
   t('Không phải hôm qua, là sáng nay',['incident_time','booking_type','waiting_duration','branch'])])
  add('unknown-stop-'+split,split,['waiting_time'],[
   t('Tôi phải chờ quá lâu',[],'branch'),t('Tôi không nhớ',[],'incident_time'),
   t('Tôi không muốn trả lời thêm',[],None,stop='STOP')])
  add('pause-human-'+split,split,['staff_attitude'],[
   t('Nhân viên quát tôi',['description'],'branch'),
   t('Giá khám tổng quát bao nhiêu?',['description'],None,route='QA'),
   t('Tôi muốn gặp nhân viên ngay',['description'],None,route='HUMAN')])
  add('limit-'+split,split,['waiting_time'],[t('Tôi phải chờ quá lâu',[],'branch')]+[t('Tôi vẫn chưa bổ sung thông tin',[],s) for s in ['incident_time','booking_type','waiting_duration',None]])
 assert len(data)==28
 (ROOT/'evaluation/collection_m5.2.json').write_text(json.dumps(dict(stage='M5.2',synthetic=True,split_unit='conversation',conversations=data),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(dict(conversations=len(data),turns=sum(len(x['turns']) for x in data))))
if __name__=='__main__':main()
