import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import threading
from typing import Protocol, Sequence

import numpy as np

from app.config import ENV_FILE, environment_value
from app.text_preprocessing import TextPreprocessingError, prepare_embedding_text


class EmbeddingError(ValueError):
    pass


class InputTooLong(EmbeddingError):
    pass


@dataclass(frozen=True)
class EmbeddingSettings:
    model_id: str
    revision: str
    model_path: Path
    dimension: int = 768
    max_tokens: int = 256
    segmentation: str = 'pyvi'
    device: str = 'cpu'
    batch_size: int = 2
    cpu_threads: int = 2
    provider: str = 'sentence_transformers'

    @classmethod
    def from_environment(cls):
        root=ENV_FILE.parent
        spec=json.loads((root/'config/embedding_model.json').read_text(encoding='utf-8'))
        defaults=dict(EMBEDDING_DIMENSION=spec['dimension'],EMBEDDING_MAX_TOKENS=256,
                      EMBEDDING_BATCH_SIZE=2,EMBEDDING_CPU_THREADS=2)
        numbers={}
        for key,default in defaults.items():
            raw=environment_value(key,str(default))
            if not raw.isascii() or not raw.isdigit() or int(raw)<1:
                raise EmbeddingError(f'{key} must be a positive integer.')
            numbers[key]=int(raw)
        if numbers['EMBEDDING_MAX_TOKENS']>256 or numbers['EMBEDDING_BATCH_SIZE']>64 or numbers['EMBEDDING_CPU_THREADS']>32:
            raise EmbeddingError('Invalid embedding token/batch/thread limit.')
        settings=cls(environment_value('EMBEDDING_MODEL',spec['model_id']),
                     environment_value('EMBEDDING_REVISION',spec['revision']),
                     Path(environment_value('EMBEDDING_MODEL_PATH',str(root/'.local/models/bkai-vietnamese-bi-encoder'/spec['revision']))),
                     numbers['EMBEDDING_DIMENSION'],numbers['EMBEDDING_MAX_TOKENS'],
                     environment_value('EMBEDDING_WORD_SEGMENTATION','pyvi'),environment_value('EMBEDDING_DEVICE','cpu'),
                     numbers['EMBEDDING_BATCH_SIZE'],numbers['EMBEDDING_CPU_THREADS'],environment_value('EMBEDDING_PROVIDER','sentence_transformers'))
        if settings.segmentation not in {'pyvi','none'} or settings.device not in {'cpu','cuda'}:
            raise EmbeddingError('Unsupported segmentation or device.')
        if settings.model_id==spec['model_id'] and settings.segmentation!='pyvi':
            raise EmbeddingError('The selected BKAI model requires Vietnamese word segmentation (pyvi).')
        return settings


class EmbeddingProvider(Protocol):
    dimension: int
    max_tokens: int
    def embed_queries(self, texts: Sequence[str]) -> np.ndarray: ...
    def embed_documents(self, texts: Sequence[str]) -> np.ndarray: ...
    def embed_preprocessed_documents(self, texts: Sequence[str]) -> np.ndarray: ...


class SentenceTransformerEmbedding:
    """Symmetric bi-encoder; segments queries and documents identically.

    Loading is lazy, local-only and uses safetensors with remote code disabled.
    Long inputs are rejected instead of being silently truncated.
    """
    def __init__(self, settings: EmbeddingSettings):
        self.settings=settings
        self.dimension=settings.dimension
        self.max_tokens=settings.max_tokens
        self._model=None
        self._load_lock=threading.Lock()
        self._encode_lock=threading.RLock()

    @property
    def model(self):
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    if not (self.settings.model_path/'model.safetensors').is_file():
                        raise EmbeddingError('Model is not downloaded. Run scripts/setup_embedding.py first.')
                    provenance_path=self.settings.model_path/'careconnect_model.json'
                    if not provenance_path.is_file():
                        raise EmbeddingError('Local model provenance is missing. Run scripts/setup_embedding.py.')
                    provenance=json.loads(provenance_path.read_text(encoding='utf-8'))
                    if provenance.get('model_id')!=self.settings.model_id or provenance.get('revision')!=self.settings.revision:
                        raise EmbeddingError('Configured model ID/revision does not match local model provenance.')
                    try:
                        import torch
                        from sentence_transformers import SentenceTransformer
                    except ImportError:
                        raise EmbeddingError('Install backend/requirements-embedding.txt to use local embeddings.') from None
                    torch.set_num_threads(self.settings.cpu_threads)
                    if self.settings.device=='cuda' and not torch.cuda.is_available():
                        raise EmbeddingError('CUDA was requested but is not available.')
                    model=SentenceTransformer(str(self.settings.model_path),device=self.settings.device,
                                              trust_remote_code=False,local_files_only=True,
                                              model_kwargs={'use_safetensors':True})
                    if model.get_sentence_embedding_dimension()!=self.dimension:
                        raise EmbeddingError('Embedding dimension differs from the configured collection dimension.')
                    if self.max_tokens>model.max_seq_length:
                        raise EmbeddingError('Configured token limit exceeds the model limit.')
                    model.max_seq_length=self.max_tokens
                    model.eval()
                    self._model=model
        return self._model

    def preprocess(self, text: str) -> str:
        try:
            return prepare_embedding_text(text, self.settings.segmentation)
        except TextPreprocessingError as exc:
            raise EmbeddingError(str(exc)) from None

    def token_count(self, text: str) -> int:
        return len(self.model.tokenizer.encode(self.preprocess(text),add_special_tokens=True,truncation=False,verbose=False))

    def _encode_preprocessed(self, texts):
        if not texts:
            return np.empty((0,self.dimension),dtype=np.float32)
        for index,text in enumerate(texts):
            length=len(self.model.tokenizer.encode(text,add_special_tokens=True,truncation=False,verbose=False))
            if length>self.max_tokens:
                raise InputTooLong(f'Input {index} has {length} tokens; maximum is {self.max_tokens}. Split it explicitly.')
        with self._encode_lock:
            vectors=self.model.encode(texts,batch_size=self.settings.batch_size,normalize_embeddings=True,
                                      convert_to_numpy=True,show_progress_bar=False)
        vectors=np.asarray(vectors,dtype=np.float32)
        if vectors.shape!=(len(texts),self.dimension) or not np.isfinite(vectors).all():
            raise EmbeddingError('Model returned invalid embedding dimensions or values.')
        if not np.allclose(np.linalg.norm(vectors,axis=1),1.,atol=1e-4):
            raise EmbeddingError('Model returned embeddings that are not unit-normalized.')
        return vectors

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        if isinstance(texts,str): raise EmbeddingError('Expected a sequence of texts, not one string.')
        return self._encode_preprocessed([self.preprocess(text) for text in texts])

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        return self.embed_queries(texts)

    def embed_preprocessed_documents(self, texts: Sequence[str]) -> np.ndarray:
        """Encode explicitly word-segmented ingestion chunks without segmenting again."""
        if isinstance(texts, (str, bytes)):
            raise EmbeddingError('Expected a sequence of preprocessed document strings.')
        texts = list(texts)
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise EmbeddingError('Preprocessed documents must be nonempty strings.')
        return self._encode_preprocessed(texts)

    def evaluation_windows(self, text: str, overlap_tokens: int = 32) -> list[str]:
        """Explicit token-budget windows for M1.4 measurements, not the M2 ingestion pipeline.

        The returned strings are already segmented, and keep complete segmented words.
        Call embed_windows for them; raw query/document methods always segment input.
        """
        if not 0<=overlap_tokens<self.max_tokens-2:
            raise EmbeddingError('Overlap must be below the usable token budget.')
        words=self.preprocess(text).split()
        tokenizer=self.model.tokenizer
        budget=self.max_tokens-tokenizer.num_special_tokens_to_add(pair=False)
        pieces=[len(tokenizer.encode(word,add_special_tokens=False,truncation=False,verbose=False)) for word in words]
        if any(size>budget for size in pieces):
            raise InputTooLong('One word exceeds the usable token budget.')
        result=[]; start=0
        while start<len(words):
            end=start; total=0
            while end<len(words) and total+pieces[end]<=budget:
                total+=pieces[end]; end+=1
            if end==start: raise InputTooLong('Unable to advance token window.')
            window=' '.join(words[start:end])
            if len(tokenizer.encode(window,add_special_tokens=True,truncation=False,verbose=False))>self.max_tokens:
                raise InputTooLong('Tokenizer window exceeds the configured token budget.')
            result.append(window)
            if end==len(words): break
            next_start=end; overlap=0
            while next_start>start+1 and overlap+pieces[next_start-1]<=overlap_tokens:
                next_start-=1; overlap+=pieces[next_start]
            start=next_start
        return result

    def embed_windows(self, windows: Sequence[str]) -> np.ndarray:
        if isinstance(windows,str): raise EmbeddingError('Expected a sequence of windows, not one string.')
        return self._encode_preprocessed(list(windows))


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingProvider:
    settings=EmbeddingSettings.from_environment()
    if settings.provider!='sentence_transformers':
        raise EmbeddingError('Unknown embedding provider. Register a provider before changing EMBEDDING_PROVIDER.')
    return SentenceTransformerEmbedding(settings)
