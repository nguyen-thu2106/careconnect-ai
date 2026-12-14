import hashlib
import json

from qdrant_client import models

from app.config import environment_value
from app.db.check import qdrant_client
from app.embeddings.service import EmbeddingError, EmbeddingSettings


def collection_metadata(settings):
    return dict(embedding_model=settings.model_id,embedding_revision=settings.revision,
                dimension=settings.dimension,max_tokens=settings.max_tokens,normalization='L2',
                segmentation=settings.segmentation,segmenter_version='0.1.1' if settings.segmentation=='pyvi' else None,
                pooling='mean',provider=settings.provider)


def validate_collection(info, settings):
    vectors=info.config.params.vectors
    if not isinstance(vectors,dict) or 'dense' not in vectors or vectors['dense'].size!=settings.dimension or vectors['dense'].distance!=models.Distance.COSINE:
        raise EmbeddingError('Existing Qdrant collection has incompatible dense vectors; it was not overwritten.')
    sparse=info.config.params.sparse_vectors or {}
    if 'bm25' not in sparse or sparse['bm25'].modifier!=models.Modifier.IDF:
        raise EmbeddingError('Existing Qdrant collection has no bm25 sparse vector configuration.')
    if info.config.metadata!=collection_metadata(settings):
        raise EmbeddingError('Existing Qdrant collection has a different embedding space/provenance. Use another collection and re-index.')


def ensure_embedding_collection(settings):
    name=environment_value('QDRANT_COLLECTION','clinic_knowledge')
    if not name or '/' in name or '\\' in name:
        raise EmbeddingError('Invalid QDRANT_COLLECTION name.')
    client=qdrant_client()
    try:
        created=False
        if not client.collection_exists(name):
            client.create_collection(name,vectors_config={'dense':models.VectorParams(size=settings.dimension,distance=models.Distance.COSINE)},
                                     sparse_vectors_config={'bm25':models.SparseVectorParams(modifier=models.Modifier.IDF)},
                                     metadata=collection_metadata(settings))
            created=True
        info=client.get_collection(name)
        validate_collection(info,settings)
        indexes={'document_id':models.PayloadSchemaType.KEYWORD,'category':models.PayloadSchemaType.KEYWORD,
                 'branch_id':models.PayloadSchemaType.KEYWORD,'approval_status':models.PayloadSchemaType.KEYWORD,
                 'version':models.PayloadSchemaType.INTEGER,'effective_from':models.PayloadSchemaType.DATETIME,
                 'effective_to':models.PayloadSchemaType.DATETIME}
        for field,schema in indexes.items():
            if field not in info.payload_schema:
                client.create_payload_index(name,field_name=field,field_schema=schema,wait=True)
            else:
                if info.payload_schema[field].data_type!=schema:
                    raise EmbeddingError('Existing payload index type is incompatible: '+field)
        return dict(name=name,created=created,dimension=settings.dimension,dense_vector_name='dense',
                    sparse_vector_name='bm25',distance='Cosine',points=info.points_count,
                    embedding_space_sha256=hashlib.sha256(json.dumps(collection_metadata(settings),sort_keys=True).encode()).hexdigest())
    finally:
        client.close()
