from dataclasses import dataclass,field


@dataclass
class Candidate:
    hit: object
    rrf_score: float=0
    ranks: dict=field(default_factory=dict)
    channel_scores: dict=field(default_factory=dict)
    rerank_score: float|None=None


def reciprocal_rank_fusion(channels,k=60,limit=20,by_document=True):
    if type(k) is not int or k<1:raise ValueError('RRF k must be a positive integer')
    pool={}
    for channel,hits in channels.items():
        seen=set()
        for hit in hits:
            identity=(hit.document_id,hit.version) if by_document else hit.chunk_id
            if identity in seen:continue
            seen.add(identity);rank=len(seen)
            candidate=pool.setdefault(identity,Candidate(hit))
            candidate.rrf_score+=1/(k+rank)
            candidate.ranks[channel]=rank;candidate.channel_scores[channel]=hit.score
    return sorted(pool.values(),key=lambda x:(-x.rrf_score,x.hit.chunk_id))[:limit]
