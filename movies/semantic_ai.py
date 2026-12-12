"""
FlickFind Semantic AI (OPTIONAL).

Uses a local Sentence Transformer model to compare movie story meanings.

This needs PyTorch (~1 GB installed), which does NOT fit on free hosting.
So it is OFF by default. To use it on your own computer:

    pip install -r requirements-local-ai.txt
    # then add this line to your .env file:
    USE_LOCAL_EMBEDDINGS=1

When it is off, FlickFind still works: the free LLM (Groq) provides the
"semantic" understanding instead, and TF-IDF / keyword / genre scores
handle the rest of the ranking.
"""

import logging
import os

logger = logging.getLogger(__name__)

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

_model = None
_unavailable = False


def is_enabled():
    return os.getenv("USE_LOCAL_EMBEDDINGS", "0") == "1" and not _unavailable


def get_model():
    """Load the model once (lazily) and reuse it."""
    global _model, _unavailable

    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(MODEL_NAME)
        except Exception as error:  # missing package, no memory, no internet...
            logger.warning("Local embeddings unavailable: %s", error)
            _unavailable = True
            return None

    return _model


def calculate_semantic_similarities(favourite_description, candidate_descriptions):
    """
    Returns one similarity score per candidate, or None when the optional
    local model is turned off / unavailable.
    """
    if not is_enabled():
        return None

    if not candidate_descriptions:
        return []

    favourite_description = str(favourite_description or "").strip()

    if not favourite_description:
        return [0.0] * len(candidate_descriptions)

    model = get_model()
    if model is None:
        return None

    import numpy as np

    descriptions = [
        str(description or "").strip() or "No description available."
        for description in candidate_descriptions
    ]

    embeddings = model.encode(
        [favourite_description] + descriptions,
        batch_size=32,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    similarities = np.dot(embeddings[1:], embeddings[0])

    return [float(score) for score in similarities]
