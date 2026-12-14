"""Metrics for the frozen M2.3 evaluation; no model/network calls."""
import math
import statistics


def unique(values):
    return list(dict.fromkeys(values))


def ranking_metrics(ranked, relevant):
    ranked = unique(ranked)
    relevant = set(relevant)
    if not relevant:
        return None
    return {
        **{f'recall_at_{k}': len(set(ranked[:k]) & relevant) / len(relevant) for k in (1, 3, 5)},
        'mrr_at_5': next((1 / (i + 1) for i, value in enumerate(ranked[:5]) if value in relevant), 0.0),
    }


def record_coverage(sources, expected):
    expected = set(expected)
    if not expected:
        return None
    found = {source.get('record_id') for source in sources if source.get('kind') == 'sql'}
    return len(expected & found) / len(expected)


def percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    index = (len(values) - 1) * p
    low, high = math.floor(index), math.ceil(index)
    return values[low] + (values[high] - values[low]) * (index - low)


def distribution(values):
    values = list(values)
    return dict(n=len(values), mean=statistics.mean(values) if values else None,
                p50=percentile(values, 0.5), p95=percentile(values, 0.95),
                minimum=min(values) if values else None, maximum=max(values) if values else None)


def mean(values):
    values = [x for x in values if x is not None]
    return dict(n=len(values), value=statistics.mean(values) if values else None)


def validate_grade(grade, attempt):
    """Fail closed on incomplete/manual review or grades attached to the wrong answer."""
    import hashlib
    text = attempt.get('result', {}).get('answer', '')
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
    if grade.get('answer_sha256') != digest or grade.get('attempt') != attempt['attempt']:
        raise ValueError('Review does not match the saved answer/attempt')
    if not grade.get('correctness_reason') or not grade.get('faithfulness_reason'):
        raise ValueError('Both review rationales are required')
    if attempt['status'] == 'failed':
        if grade['correctness'] != 0 or grade['faithfulness'] is not None:
            raise ValueError('Failure must be correctness=0, faithfulness=null')
    elif grade['correctness'] not in (0, 0.5, 1) or grade['faithfulness'] not in (0, 0.5, 1):
        raise ValueError('Grade outside the frozen rubric')

