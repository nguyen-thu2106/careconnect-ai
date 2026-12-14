import hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]

def load_policy(path=None):
    raw=Path(path or ROOT/'config/decision_policy_m4.2.json').read_bytes();p=json.loads(raw)
    for k in ['answer_threshold','strategy_switch_threshold']:
        value=p[k]
        if type(value) not in {int,float} or not math.isfinite(value) or not 0<=value<=1:raise ValueError('Invalid decision threshold')
    if p['strategy_switch_threshold']>=p['answer_threshold']:raise ValueError('Decision thresholds out of order')
    # Limits are shared with the existing corrective loop, never multiplied by a second loop.
    if (p['max_retrieval_rounds'],p['retrieval_budget_seconds'],p['max_generation_calls'],p['max_grounding_calls'])!=(2,40,1,1):
        raise ValueError('Unsupported shared decision budgets')
    if p['threshold_status']!='provisional_not_validation_selected':raise ValueError('M4.2 thresholds are provisional')
    if not isinstance(p['version'],str) or not p['version']:raise ValueError('Missing decision policy version')
    return dict(p,sha256=hashlib.sha256(raw).hexdigest())
