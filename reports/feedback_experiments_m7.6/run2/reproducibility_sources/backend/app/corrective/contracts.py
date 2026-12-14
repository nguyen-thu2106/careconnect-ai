"""Typed evaluator outputs; these labels are decisions, never calibrated confidence."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

class RequirementResult(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id: str
    status: Literal['supported','missing','conflict']
    source_ids: list[str]=Field(default_factory=list,max_length=12)
    reason: str=Field(min_length=1,max_length=500)

class PartReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    part: int=Field(ge=1,le=3)
    relevance: Literal['relevant','irrelevant','uncertain']
    requirements: list[RequirementResult]=Field(min_length=1,max_length=12)

class SemanticReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    parts: list[PartReview]=Field(min_length=1,max_length=3)

def requirements(sub):
    from app.understanding.planner import normalized
    text=normalized(sub.query)
    if sub.intent=='PRICE':return ['current_listed_price']
    if sub.intent=='HOURS':return ['branch_opening_hours']
    if sub.intent=='PROMOTION':return ['promotion_scope','discount','validity_period','eligibility_conditions','non_stacking','staff_confirmation']
    if sub.intent=='SERVICE':
        if any(x in text for x in ['bao nhieu phut','thoi luong','mat bao lau','keo dai']):return ['estimated_duration','information_timing']
        return ['service_description']
    return ['answer_to_question']

DESCRIPTIONS={
    'current_listed_price':'Giá niêm yết còn hiệu lực, đúng dịch vụ/chi nhánh/ngày; phải có SQL giá.',
    'branch_opening_hours':'Giờ hoặc trạng thái đóng cửa đúng chi nhánh/ngày/thứ; không dùng giờ hành chính thay giờ chi nhánh.',
    'promotion_scope':'Đúng mã/chương trình, dịch vụ và chi nhánh.',
    'discount':'Mức giảm được công bố trong SQL.',
    'validity_period':'Ngày bắt đầu/kết thúc hoặc thông tin không có chương trình hiệu lực tại thời điểm yêu cầu.',
    'eligibility_conditions':'Điều kiện cụ thể của chương trình, không chỉ mức giảm.',
    'non_stacking':'Quy định không cộng dồn ưu đãi.',
    'staff_confirmation':'Cần nhân viên xác nhận điều kiện trước áp dụng, không tự chốt ưu đãi.',
    'estimated_duration':'Thời lượng dự kiến của đúng dịch vụ.',
    'information_timing':'Khi nào thông tin/kết quả được trao đổi, không hứa chắc lịch hoặc kết quả cá nhân.',
    'service_description':'Nội dung dịch vụ được công bố, đúng dịch vụ đang hỏi.',
    'answer_to_question':'Đủ các phần của câu hỏi hành chính cụ thể; mọi mốc/giới hạn/điều kiện chính phải có nguồn.'
}
