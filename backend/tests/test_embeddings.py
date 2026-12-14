import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from qdrant_client import models

from app.embeddings.collection import collection_metadata, validate_collection
from app.embeddings.service import EmbeddingError, EmbeddingSettings, InputTooLong, SentenceTransformerEmbedding


class FakeTokenizer:
    """Budget-contract test double, not used for retrieval/quality measurements."""
    def encode(self,text,add_special_tokens=True,truncation=False,verbose=False):
        return list(range(len(text.split())+(2 if add_special_tokens else 0)))
    def num_special_tokens_to_add(self,pair=False): return 2


class FakeModel:
    def __init__(self): self.tokenizer=FakeTokenizer()
    def encode(self,texts,**kwargs):
        vectors=np.array([[1+byte for byte in hashlib.sha256(t.encode()).digest()[:3]] for t in texts],dtype=np.float32)
        return vectors/np.linalg.norm(vectors,axis=1,keepdims=True)


class EmbeddingContractTests(unittest.TestCase):
    def setUp(self):
        self.settings=EmbeddingSettings('unit-test-model','revision',Path('not-a-downloaded-model'),
                                        dimension=3,max_tokens=8,segmentation='none')
        self.service=SentenceTransformerEmbedding(self.settings)
        self.service._model=FakeModel()

    def test_unicode_and_whitespace_normalization(self):
        self.assertEqual(self.service.preprocess('  Tiếng\n Việt  '),'Tiếng Việt')

    def test_query_document_use_the_same_pipeline(self):
        np.testing.assert_allclose(self.service.embed_queries(['  xin\nchào ']),self.service.embed_documents(['xin chào']))

    def test_token_limit_includes_special_tokens(self):
        self.assertEqual(self.service.token_count('a b c d e f'),8)
        self.assertEqual(self.service.embed_queries(['a b c d e f']).shape,(1,3))
        with self.assertRaises(InputTooLong): self.service.embed_queries(['a b c d e f g'])

    def test_windows_cover_words_and_obey_budget(self):
        text=' '.join('word'+str(i) for i in range(20))
        windows=self.service.evaluation_windows(text,overlap_tokens=2)
        seen=list(dict.fromkeys(word for window in windows for word in window.split()))
        self.assertEqual(seen,text.split())
        self.assertTrue(all(self.service.token_count(window)<=8 for window in windows))
        self.assertEqual(self.service.embed_windows(windows).shape,(len(windows),3))

    def test_invalid_overlap_is_rejected(self):
        for overlap in [-1,6,8]:
            with self.assertRaises(EmbeddingError): self.service.evaluation_windows('a b c',overlap)

    def test_empty_batch_does_not_load_model(self):
        unloaded=SentenceTransformerEmbedding(self.settings)
        self.assertEqual(unloaded.embed_queries([]).shape,(0,3))
        self.assertIsNone(unloaded._model)

    def test_empty_invalid_and_scalar_input(self):
        for value in ['', '  ',None]:
            with self.assertRaises(EmbeddingError): self.service.embed_queries([value])
        with self.assertRaises(EmbeddingError): self.service.embed_queries('a string')
        with self.assertRaises(EmbeddingError): self.service.embed_windows('a string')

    def test_invalid_vectors_are_not_returned(self):
        for bad in [np.ones((1,4)),np.full((1,3),np.nan),np.zeros((1,3))]:
            with patch.object(self.service.model,'encode',return_value=bad):
                with self.assertRaises(EmbeddingError): self.service.embed_queries(['valid text'])

    def test_missing_model_fails_without_network_download(self):
        with self.assertRaises(EmbeddingError): SentenceTransformerEmbedding(self.settings).model

    def test_settings_validate_budget_and_threads(self):
        for key,value in [('EMBEDDING_MAX_TOKENS','257'),('EMBEDDING_CPU_THREADS','0'),('EMBEDDING_BATCH_SIZE','abc')]:
            with patch('app.embeddings.service.environment_value',side_effect=lambda name,default='': value if name==key else default):
                with self.assertRaises(EmbeddingError): EmbeddingSettings.from_environment()

    def test_bkai_requires_vietnamese_segmentation(self):
        with patch('app.embeddings.service.environment_value',side_effect=lambda name,default='': 'none' if name=='EMBEDDING_WORD_SEGMENTATION' else default):
            with self.assertRaises(EmbeddingError): EmbeddingSettings.from_environment()

    def collection(self,dimension=3,metadata=None):
        return SimpleNamespace(config=SimpleNamespace(params=SimpleNamespace(
            vectors={'dense':models.VectorParams(size=dimension,distance=models.Distance.COSINE)},
            sparse_vectors={'bm25':models.SparseVectorParams(modifier=models.Modifier.IDF)}),
            metadata=collection_metadata(self.settings) if metadata is None else metadata))

    def test_compatible_collection_passes(self):
        validate_collection(self.collection(),self.settings)

    def test_collection_dimension_and_provenance_mismatch_rejected(self):
        with self.assertRaises(EmbeddingError): validate_collection(self.collection(dimension=4),self.settings)
        with self.assertRaises(EmbeddingError): validate_collection(self.collection(metadata={'embedding_model':'another-model'}),self.settings)


if __name__=='__main__': unittest.main()
