"""JFLEG Fluency & Grammar ML scorer trained on the JFLEG parallel corpus.

Trains a lightweight word + character n-gram TF-IDF + LogisticRegression classifier
on JFLEG ``dev`` (ungrammatical ``.src`` vs fluent ``.ref0..ref3`` rewrites) and
evaluates strictly on held-out JFLEG ``test``.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.pipeline import FeatureUnion, Pipeline

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_JFLEG_DIR = PROJECT_ROOT / "data" / "raw" / "jfleg" / "jfleg-master"
JFLEG_MODEL_PATH = PROJECT_ROOT / "backend" / "saved_models" / "jfleg_fluency_model.joblib"

_MODEL_CACHE: dict[str, Any] = {"bundle": None, "path": None}


def normalize_jfleg_text(text: str) -> str:
    """Normalize Penn Treebank punctuation spacing so training matches spoken transcripts."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    # Collapse spaces before punctuation ("word ." -> "word.") and contractions ("do n't" -> "don't")
    cleaned = re.sub(r"\s+([,.!?;:%])", r"\1", cleaned)
    cleaned = re.sub(r"\s+n't\b", "n't", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+'(s|re|ve|ll|d|m)\b", r"'\1", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def load_jfleg_split(jfleg_dir: Path, split: str) -> tuple[list[str], list[int]]:
    """Load deduplicated ``(texts, labels)`` from a JFLEG ``dev`` or ``test`` split.

    Labels: ``0`` = disfluent / ungrammatical (``.src``), ``1`` = fluent (``.ref0..ref3``).
    """
    split_dir = jfleg_dir / split
    src_path = split_dir / f"{split}.src"
    if not src_path.exists():
        raise FileNotFoundError(f"JFLEG source file not found: {src_path}")

    src_lines = [
        normalize_jfleg_text(line)
        for line in src_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    src_set = {s.lower() for s in src_lines}

    texts: list[str] = []
    labels: list[int] = []
    seen_neg: set[str] = set()
    for s in src_lines:
        key = s.lower()
        if key not in seen_neg:
            seen_neg.add(key)
            texts.append(s)
            labels.append(0)

    seen_pos: set[str] = set()
    for ref_idx in range(4):
        ref_path = split_dir / f"{split}.ref{ref_idx}"
        if not ref_path.exists():
            continue
        for raw_line in ref_path.read_text(encoding="utf-8").splitlines():
            norm = normalize_jfleg_text(raw_line)
            if not norm:
                continue
            key = norm.lower()
            # Exclude unmodified sentences identical to .src so positive labels stay clean
            if key in src_set or key in seen_pos:
                continue
            seen_pos.add(key)
            texts.append(norm)
            labels.append(1)

    return texts, labels


def _split_into_sentences(text: str) -> list[str]:
    """Split a transcript into meaningful sentence/clause chunks for fluency scoring."""
    cleaned = normalize_jfleg_text(text)
    if not cleaned:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", cleaned) if p.strip()]
    # Fallback for unpunctuated ASR transcripts: group into ~18-word windows
    if len(parts) == 1 and len(parts[0].split()) > 28:
        words = parts[0].split()
        return [" ".join(words[i : i + 18]) for i in range(0, len(words), 18)]
    return parts


def train_jfleg_model(
    jfleg_dir: Path = DEFAULT_JFLEG_DIR,
    save_path: Path = JFLEG_MODEL_PATH,
) -> dict[str, Any]:
    """Train the JFLEG fluency classifier on ``dev`` and evaluate on held-out ``test``."""
    X_train, y_train = load_jfleg_split(jfleg_dir, "dev")
    X_test, y_test = load_jfleg_split(jfleg_dir, "test")

    # Prevent any accidental overlap between dev and test sentences
    train_keys = {t.lower() for t in X_train}
    filtered_test = [
        (t, y) for t, y in zip(X_test, y_test) if t.lower() not in train_keys
    ]
    X_test_clean = [t for t, _ in filtered_test]
    y_test_clean = [y for _, y in filtered_test]

    features = FeatureUnion(
        [
            (
                "word_ngrams",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    token_pattern=r"(?u)\b\w+\b|[,.!?;:']",
                    min_df=2,
                    max_features=25000,
                    lowercase=False,
                    sublinear_tf=True,
                ),
            ),
            (
                "char_ngrams",
                TfidfVectorizer(
                    analyzer="char",
                    ngram_range=(2, 4),
                    min_df=3,
                    max_features=35000,
                    lowercase=False,
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    pipeline = Pipeline(
        [
            ("features", features),
            (
                "clf",
                LogisticRegression(
                    C=0.5,
                    max_iter=1000,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )

    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test_clean)
    y_prob = pipeline.predict_proba(X_test_clean)[:, 1]

    metrics = {
        "train_samples": len(X_train),
        "train_fluent": int(sum(y_train)),
        "train_disfluent": int(len(y_train) - sum(y_train)),
        "test_samples": len(X_test_clean),
        "test_fluent": int(sum(y_test_clean)),
        "test_disfluent": int(len(y_test_clean) - sum(y_test_clean)),
        "test_accuracy": round(float(accuracy_score(y_test_clean, y_pred)), 4),
        "test_f1_weighted": round(float(f1_score(y_test_clean, y_pred, average="weighted")), 4),
        "test_roc_auc": round(float(roc_auc_score(y_test_clean, y_prob)), 4),
    }

    bundle = {
        "pipeline": pipeline,
        "metrics": metrics,
        "source": "jfleg-master",
    }
    save_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, save_path)

    _MODEL_CACHE["bundle"] = bundle
    _MODEL_CACHE["path"] = str(save_path)
    logger.info("Saved JFLEG fluency model to %s | Metrics: %s", save_path, metrics)
    return {"save_path": str(save_path), "metrics": metrics}


def _load_jfleg_bundle(model_path: Path = JFLEG_MODEL_PATH) -> dict[str, Any] | None:
    """Load cached JFLEG fluency model if saved on disk."""
    resolved = str(model_path)
    if _MODEL_CACHE["bundle"] is not None and _MODEL_CACHE["path"] == resolved:
        return _MODEL_CACHE["bundle"]
    if not model_path.exists():
        return None
    try:
        bundle = joblib.load(model_path)
    except Exception as exc:
        logger.warning("Could not load JFLEG model at %s (%s).", model_path, exc)
        return None
    _MODEL_CACHE["bundle"] = bundle
    _MODEL_CACHE["path"] = resolved
    return bundle


def score_jfleg_fluency(
    text: str,
    model_path: Path = JFLEG_MODEL_PATH,
) -> dict[str, Any]:
    """Score spoken/written transcript fluency (`0-100`) and count flagged sentences."""
    sentences = _split_into_sentences(text)
    if not sentences:
        return {"fluency_score": 100.0, "flagged_sentences": 0, "sentence_count": 0, "jfleg_used": False}

    bundle = _load_jfleg_bundle(model_path=model_path)
    if bundle is None:
        return {
            "fluency_score": 100.0,
            "flagged_sentences": 0,
            "sentence_count": len(sentences),
            "jfleg_used": False,
        }

    pipeline: Pipeline = bundle["pipeline"]
    probs = pipeline.predict_proba(sentences)[:, 1]
    mean_prob = float(np.mean(probs))
    # Conservative threshold (<0.38) prevents false positives on conversational speech
    flagged = int(np.sum(probs < 0.38))
    return {
        "fluency_score": round(float(np.clip(mean_prob * 100.0, 0.0, 100.0)), 2),
        "flagged_sentences": flagged,
        "sentence_count": len(sentences),
        "jfleg_used": True,
    }
