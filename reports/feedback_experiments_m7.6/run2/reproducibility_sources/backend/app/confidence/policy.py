import hashlib,json,math
from pathlib import Path
from app.config import ENV_FILE

COMPONENTS=('relevance','coverage','grounding','reliability','freshness')

def load_policy():
    path=ENV_FILE.parent/'config/confidence_policy_m4.1.json';raw=path.read_bytes();p=json.loads(raw)
    weights=p['weights']
    if set(weights)!=set(COMPONENTS) or any(type(v) not in {float,int} or not math.isfinite(v) or v<0 for v in weights.values()) or abs(sum(weights.values())-1)>1e-9:
        raise ValueError('Confidence weights must be finite, non-negative and sum to1')
    if p.get('answer_threshold') is not None:raise ValueError('M4.1 does not select an answer threshold')
    if not 1<=p['max_claims']<=32 or not 1<=p['grounding_timeout_seconds']<=15 or p['max_grounding_http_calls_per_draft']!=1:raise ValueError('Invalid bounded grounding policy')
    if p['mandatory_requirement_weight']<=0 or p['optional_requirement_weight']<=0:raise ValueError('Requirement weights must be positive')
    if p['critical_claim_weight']<=0 or p['ordinary_claim_weight']<=0:raise ValueError('Claim weights must be positive')
    return dict(p,sha256=hashlib.sha256(raw).hexdigest())

def weighted_score(components,weights):
    if any(components.get(k) is None for k in COMPONENTS):return None
    if any(not math.isfinite(components[k]) or not 0<=components[k]<=1 for k in COMPONENTS):raise ValueError('Invalid confidence component')
    return round(sum(components[k]*weights[k] for k in COMPONENTS),8)
