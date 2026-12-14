"""Shared query/document preprocessing. Importing this module loads no model."""
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
import re
import threading
import unicodedata

PREPROCESSING_VERSION = 'nfc-pyvi-v1'
_SEGMENT_LOCK = threading.RLock()


class TextPreprocessingError(ValueError):
    pass


@lru_cache(maxsize=1)
def segmenter_version() -> str:
    try:
        return version('pyvi')
    except PackageNotFoundError:
        raise TextPreprocessingError('Install pyvi==0.1.1 via backend/requirements-normalization.txt '
                                     'or backend/requirements-embedding.txt.') from None


def normalize_display_text(text: str) -> str:
    if not isinstance(text, str):
        raise TextPreprocessingError('Text must be a string.')
    return unicodedata.normalize('NFC', text)


def prepare_embedding_text(text: str, segmentation: str = 'pyvi') -> str:
    if not isinstance(text, str) or not text.strip():
        raise TextPreprocessingError('Embedding input must be a nonempty string.')
    cleaned = re.sub(r'\s+', ' ', normalize_display_text(text)).strip()
    if segmentation not in {'pyvi', 'none'}:
        raise TextPreprocessingError('Unsupported word segmentation.')
    if segmentation == 'pyvi':
        try:
            from pyvi import ViTokenizer
        except ImportError:
            raise TextPreprocessingError('Install backend/requirements-normalization.txt '
                                         'or backend/requirements-embedding.txt for PyVi.') from None
        with _SEGMENT_LOCK:
            cleaned = ViTokenizer.tokenize(cleaned)
    return cleaned


def segmentation_preserves_content(display: str, segmented: str) -> bool:
    """Allow whitespace changes and inserted word-join underscores, nothing else.

    Original underscores must still be matched; they are not removed from source.
    """
    original = ''.join(display.split())
    candidate = ''.join(segmented.split())
    index = 0
    for char in candidate:
        if index < len(original) and char == original[index]:
            index += 1
        elif char != '_':
            return False
    return index == len(original)
