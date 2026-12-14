import argparse
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

import numpy as np

from app.embeddings.service import EmbeddingError, InputTooLong, get_embedding_service


def check_embedding(ensure_collection=False):
    service=get_embedding_service()
    samples=['Tôi muốn biết giá dịch vụ khám tổng quát tại chi nhánh Trung Tâm.',
             'Chi phí khám tổng quát ở cơ sở Trung Tâm là bao nhiêu?',
             'Tôi cần đổi mật khẩu mạng Wi-Fi tại nhà.']
    started=time.perf_counter()
    vectors=service.embed_queries(samples)
    elapsed=time.perf_counter()-started
    related=float(vectors[0]@vectors[1]); unrelated=float(vectors[0]@vectors[2])
    if related<=unrelated:
        raise EmbeddingError('Semantic smoke pair did not outrank the unrelated sample.')
    if not np.allclose(service.embed_queries([samples[0]])[0],vectors[0],atol=1e-5):
        raise EmbeddingError('Repeated embedding is not deterministic within tolerance.')
    try:
        service.embed_documents(['dịch vụ '*400])
    except InputTooLong:
        pass
    else:
        raise EmbeddingError('Long input was silently accepted/truncated.')
    report=dict(status='ok',model=service.settings.model_id,revision=service.settings.revision,
                dimension=vectors.shape[1],max_tokens_including_special=service.max_tokens,
                special_token_count=service.model.tokenizer.num_special_tokens_to_add(pair=False),
                segmentation=service.settings.segmentation,device=service.settings.device,
                normalized=True,related_cosine=related,unrelated_cosine=unrelated,
                first_load_and_three_samples_seconds=round(elapsed,3),
                sample_token_counts=[service.token_count(text) for text in samples],
                segmented_sample=service.preprocess(samples[0]),long_input_rejected=True)
    if ensure_collection:
        from app.db.check import qdrant_client
        from app.embeddings.collection import ensure_embedding_collection
        from qdrant_client import models
        report['collection']=ensure_embedding_collection(service.settings)
        # Write real 768D vectors only into a dedicated temporary collection.
        client=qdrant_client(); name='__careconnect_embedding_'+uuid4().hex; created=False
        try:
            client.create_collection(name,vectors_config={'dense':models.VectorParams(size=service.dimension,distance=models.Distance.COSINE)})
            created=True
            client.upsert(name,points=[models.PointStruct(id=i+1,vector={'dense':v.tolist()}) for i,v in enumerate(vectors)],wait=True)
            result=client.query_points(name,query=vectors[0].tolist(),using='dense',limit=3).points
            if not result or result[0].id!=1 or result[1].id!=2:
                raise EmbeddingError('Real embedding Qdrant roundtrip returned unexpected ranking.')
            report['qdrant_real_vector_roundtrip']='passed'
        finally:
            if created: client.delete_collection(name)
            client.close()
    return report


def main():
    parser=argparse.ArgumentParser(description='Check the downloaded local embedding model without calling Gemini.')
    parser.add_argument('--ensure-collection',action='store_true')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    try:
        report=check_embedding(args.ensure_collection)
    except EmbeddingError as error:
        print(json.dumps(dict(status='error',message=str(error)),ensure_ascii=True))
        return 1
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2))
    return 0


if __name__=='__main__':
    sys.exit(main())
