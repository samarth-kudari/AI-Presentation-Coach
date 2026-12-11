"""Machine Learning scoring, TED-LIUM calibration, and presentation prediction module.

This module trains and serves the presentation coaching models using
``data/processed/features.parquet``:
1. Calibrates speaking-pace (WPM) and natural pause-ratio bounds from TED-LIUM
   ``val`` and ``test`` talks so ``clarity_pace`` reflects real-world speakers.
2. Trains modality-specific classifiers & regressors ONLY on ``split == "train"``
   rows from ``pusq``, ``pom``, and ``ravdess`` using ``StandardScaler``,
   ``PCA(n_components=0.95)``, and ``SMOTETomek``:
   - ``SVC(kernel="rbf", probability=True)`` on acoustic features -> ``expressiveness``
   - ``XGBClassifier`` on 768-d ``BERT`` embeddings (plus comparison vs 300-d
     ``FastText`` embeddings) -> ``audience_enjoyment``
   - ``LogisticRegression`` & ``GaussianNB`` meta-classifiers combining audio,
     text, and pace features -> overall presentation quality
3. Evaluates F1-score and Pearson correlation on the held-out ``test`` split and
   saves artifacts via ``joblib`` into ``backend/saved_models/``.
4. Provides ``predict_presentation(audio_path, transcript)`` for real-time API scoring.

Train models from ``backend/`` with:
    python -m app.models.ml_scoring
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import argparse
import logging
from collections import Counter
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from imblearn.combine import SMOTETomek
from imblearn.over_sampling import SMOTE
from scipy.stats import pearsonr
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import f1_score
from sklearn.naive_bayes import GaussianNB
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.svm import SVC, SVR
from xgboost import XGBClassifier, XGBRegressor

from app.pipelines.audio_pipeline import (
    bar_overlaps_long_pause,
    classify_pauses,
    extract_audio_features,
)
from app.pipelines.dataset_loader import standardize_audio_to_16k
from app.pipelines.text_pipeline import (
    BERT_EMBEDDING_DIM,
    FASTTEXT_EMBEDDING_DIM,
    extract_long_pauses_from_words,
    extract_text_features,
)
from app.pipelines.video_pipeline import analyze_video_file

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FEATURES_PATH = PROJECT_ROOT / "data" / "processed" / "features.parquet"
SAVED_MODELS_DIR = PROJECT_ROOT / "backend" / "saved_models"
MODEL_BUNDLE_PATH = SAVED_MODELS_DIR / "presentation_scoring_bundle.joblib"

# Discrete class mapping used across all classifiers
QUALITY_CLASSES = ["low", "medium", "high"]
LABEL_TO_INT = {"low": 0, "medium": 1, "high": 2}
INT_TO_LABEL = {0: "low", 1: "medium", 2: "high"}
CLASS_CENTROID_SCORES = np.array([25.0, 60.0, 90.0], dtype=np.float32)

# Feature column groups matching feature_fusion.py
ACOUSTIC_BASE_NAMES = (
    ["zcr", "energy"]
    + [f"mfcc_{i}" for i in range(1, 14)]
    + [f"chroma_{i}" for i in range(1, 13)]
)
AUDIO_FEATURE_COLS = [
    f"{name}_{stat}" for name in ACOUSTIC_BASE_NAMES for stat in ("mean", "std")
]
PACE_FEATURE_COLS = [
    "wpm",
    "pause_count",
    "avg_pause_length",
    "long_pause_count",
    "total_duration_sec",
    "active_speech_sec",
    "word_count",
    "filler_word_count",
    "grammar_error_count",
]
BERT_FEATURE_COLS = [f"bert_{i}" for i in range(BERT_EMBEDDING_DIM)]
FASTTEXT_FEATURE_COLS = [f"ft_{i}" for i in range(FASTTEXT_EMBEDDING_DIM)]

# In-memory cache so FastAPI doesn't reload joblib weights from disk on every request
_MODEL_CACHE: dict[str, Any] = {"bundle": None, "path": None}


def _safe_pearsonr(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute Pearson correlation safely, returning 0.0 if either vector is constant."""
    if len(y_true) < 2 or np.std(y_true) == 0.0 or np.std(y_pred) == 0.0:
        return 0.0
    corr, _p = pearsonr(y_true, y_pred)
    return 0.0 if np.isnan(corr) else round(float(corr), 4)


def _score_to_class_int(score: float) -> int:
    """Map a continuous 0-100 rating to ``0 (low)``, ``1 (medium)``, or ``2 (high)``."""
    if score >= 70.0:
        return 2
    if score >= 40.0:
        return 1
    return 0


def _fit_scaler_pca_smote(
    X_train: np.ndarray,
    y_train: np.ndarray,
    random_state: int = 42,
    apply_smote: bool = True,
) -> tuple[StandardScaler, PCA | None, np.ndarray, np.ndarray]:
    """Fit ``StandardScaler``, ``PCA(n_components=0.95)``, and ``SMOTETomek`` on train data only.

    Beginner tip: Fitting scalers/PCA/SMOTE strictly on the training split prevents
    data leakage—meaning the model never peeks at validation or test distributions.
    """
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_train)

    # Guard against zero-variance inputs (e.g., if all transcripts are blank in a subset)
    total_variance = float(np.sum(np.var(X_scaled, axis=0)))
    if total_variance <= 1e-12 or X_scaled.shape[0] < 2 or X_scaled.shape[1] < 2:
        pca = None
        X_reduced = X_scaled
    else:
        pca = PCA(n_components=0.95, svd_solver="full", random_state=random_state)
        X_reduced = pca.fit_transform(X_scaled)
        if X_reduced.shape[1] == 0:
            pca = None
            X_reduced = X_scaled

    X_out, y_out = X_reduced, y_train
    if apply_smote:
        counts = Counter(y_train.tolist())
        if len(counts) > 1 and min(counts.values()) >= 2:
            k_neighbors = min(5, min(counts.values()) - 1)
            sampler = SMOTETomek(
                smote=SMOTE(k_neighbors=k_neighbors, random_state=random_state),
                random_state=random_state,
            )
            try:
                X_out, y_out = sampler.fit_resample(X_reduced, y_train)
            except Exception as exc:
                logger.warning("SMOTETomek skipped due to small/degenerate class geometry (%s).", exc)

    return scaler, pca, X_out, y_out


def _transform_scaler_pca(
    X: np.ndarray,
    scaler: StandardScaler,
    pca: PCA | None,
) -> np.ndarray:
    """Apply already-fitted ``StandardScaler`` and optional ``PCA`` to val/test/live data."""
    X_scaled = scaler.transform(X)
    return pca.transform(X_scaled) if pca is not None else X_scaled


def _proba_to_score(proba_row: np.ndarray, classes_present: np.ndarray) -> float:
    """Convert class probabilities into a smooth 0-100 score via expected value."""
    centroids = np.array([CLASS_CENTROID_SCORES[int(c)] for c in classes_present], dtype=np.float32)
    score = float(np.dot(proba_row, centroids))
    return round(float(np.clip(score, 0.0, 100.0)), 2)


def compute_tedlium_calibration(df: pd.DataFrame) -> dict[str, float]:
    """Compute reference WPM mean/std and natural pause-ratio bounds from TED-LIUM ``val``/``test``.

    These bounds calibrate ``clarity_pace`` so speakers matching TED-talk pacing
    and natural breathing pauses score highest.
    """
    ted_df = df[(df["dataset_source"] == "tedlium") & (df["split"].isin(["val", "test"]))].copy()

    # Use reference_wpm when > 0, otherwise fall back to computed wpm
    if not ted_df.empty:
        wpm_series = ted_df["reference_wpm"].where(ted_df["reference_wpm"] > 0, ted_df["wpm"])
        valid_wpm = wpm_series[wpm_series > 0].to_numpy(dtype=np.float32)
    else:
        valid_wpm = np.array([], dtype=np.float32)

    if len(valid_wpm) > 0:
        wpm_mean = float(np.mean(valid_wpm))
        wpm_std = max(15.0, float(np.std(valid_wpm)))
    else:
        # Sensible presentation benchmark fallback if TED-LIUM rows are absent
        wpm_mean = 155.0
        wpm_std = 25.0

    # Natural pause ratio = silent/non-speech fraction of total talk duration
    if not ted_df.empty and "total_duration_sec" in ted_df.columns:
        dur = np.maximum(ted_df["total_duration_sec"].to_numpy(dtype=np.float32), 1e-3)
        active = np.clip(ted_df["active_speech_sec"].to_numpy(dtype=np.float32), 0.0, dur)
        ratios = (dur - active) / dur
        pause_low = float(np.percentile(ratios, 10))
        pause_high = float(np.percentile(ratios, 90))
        pause_mean = float(np.mean(ratios))
    else:
        pause_low, pause_high, pause_mean = 0.08, 0.35, 0.20

    calibration = {
        "wpm_mean": round(wpm_mean, 2),
        "wpm_std": round(wpm_std, 2),
        "pause_ratio_low": round(pause_low, 4),
        "pause_ratio_high": round(max(pause_low + 0.05, pause_high), 4),
        "pause_ratio_mean": round(pause_mean, 4),
    }
    logger.info("TED-LIUM Calibration: %s", calibration)
    return calibration


def compute_clarity_pace_score(
    wpm: float,
    total_duration_sec: float,
    active_speech_sec: float,
    long_pause_count: int,
    filler_word_count: int,
    calibration: dict[str, float],
    fluency_penalty: float = 0.0,
) -> float:
    """Calculate a 0-100 ``clarity_pace`` score using TED-LIUM calibration bounds."""
    wpm_mean = calibration["wpm_mean"]
    wpm_std = max(10.0, calibration["wpm_std"])

    # 1. Pace score (0..65 pts): Gaussian curve centered on TED-LIUM WPM mean
    if wpm <= 0.0:
        pace_pts = 20.0
    else:
        z_wpm = (wpm - wpm_mean) / (1.5 * wpm_std)
        pace_pts = 65.0 * float(np.exp(-0.5 * (z_wpm ** 2)))

    # 2. Pause ratio score (0..35 pts): full marks inside natural TED-LIUM pause bounds
    dur = max(total_duration_sec, 1e-3)
    pause_ratio = max(0.0, dur - active_speech_sec) / dur
    low = calibration["pause_ratio_low"]
    high = calibration["pause_ratio_high"]
    if low <= pause_ratio <= high:
        pause_pts = 35.0
    else:
        dist = (low - pause_ratio) if pause_ratio < low else (pause_ratio - high)
        pause_pts = max(0.0, 35.0 * (1.0 - dist / 0.45))

    # 3. Gentle deductions for awkward >1.2s freezes, frequent filler words, and JFLEG disfluencies
    penalty = min(20.0, long_pause_count * 4.0) + min(15.0, filler_word_count * 2.5) + max(0.0, fluency_penalty)
    return round(float(np.clip(pace_pts + pause_pts - penalty, 0.0, 100.0)), 2)


def _ensure_feature_columns(df: pd.DataFrame, columns: list[str]) -> np.ndarray:
    """Extract numeric matrix for ``columns`` in fixed order, filling missing values with 0."""
    available = df.reindex(columns=columns, fill_value=0.0)
    return np.nan_to_num(available.to_numpy(dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)


def _evaluate_model_metrics(
    name: str,
    y_true_cls: np.ndarray,
    y_pred_cls: np.ndarray,
    y_true_score: np.ndarray,
    y_pred_score: np.ndarray,
) -> dict[str, float]:
    """Compute weighted F1-score and Pearson correlation on the held-out test split."""
    f1 = round(float(f1_score(y_true_cls, y_pred_cls, average="weighted", zero_division=0)), 4)
    r = _safe_pearsonr(y_true_score, y_pred_score)
    logger.info("[%s] Test Weighted F1: %.4f | Test Pearson r: %.4f", name, f1, r)
    return {"f1_weighted": f1, "pearson_r": r}


def train_and_evaluate(
    features_path: Path = DEFAULT_FEATURES_PATH,
    save_dir: Path = SAVED_MODELS_DIR,
    random_state: int = 42,
) -> dict[str, Any]:
    """Train all scoring models on ``train`` split, evaluate on ``test``, and save with joblib."""
    if not features_path.exists():
        raise FileNotFoundError(
            f"Fused features file not found at '{features_path}'. "
            "Run `python -m app.pipelines.feature_fusion` first."
        )

    df = pd.read_parquet(features_path)
    calibration = compute_tedlium_calibration(df)

    # Filter supervised datasets (pusq, pom, ravdess)
    sup_df = df[df["dataset_source"].isin(["pusq", "pom", "ravdess"])].copy()
    train_df = sup_df[sup_df["split"] == "train"].reset_index(drop=True)
    test_df = sup_df[sup_df["split"] == "test"].reset_index(drop=True)

    if train_df.empty:
        raise ValueError("No training rows found for pusq/pom/ravdess in split == 'train'.")
    if test_df.empty:
        logger.warning("No held-out test rows found; evaluating metrics on training rows as fallback.")
        test_df = train_df.copy()

    # Build modality matrices
    X_audio_tr = _ensure_feature_columns(train_df, AUDIO_FEATURE_COLS)
    X_audio_te = _ensure_feature_columns(test_df, AUDIO_FEATURE_COLS)

    X_bert_tr = _ensure_feature_columns(train_df, BERT_FEATURE_COLS)
    X_bert_te = _ensure_feature_columns(test_df, BERT_FEATURE_COLS)

    X_ft_tr = _ensure_feature_columns(train_df, FASTTEXT_FEATURE_COLS)
    X_ft_te = _ensure_feature_columns(test_df, FASTTEXT_FEATURE_COLS)

    meta_cols = AUDIO_FEATURE_COLS + BERT_FEATURE_COLS + PACE_FEATURE_COLS
    X_meta_tr = _ensure_feature_columns(train_df, meta_cols)
    X_meta_te = _ensure_feature_columns(test_df, meta_cols)

    # Targets: expressiveness (continuous & discrete), audience_enjoyment, overall quality
    y_expr_score_tr = train_df["expressiveness_score"].to_numpy(dtype=np.float32)
    y_expr_score_te = test_df["expressiveness_score"].to_numpy(dtype=np.float32)
    y_expr_cls_tr = np.array([_score_to_class_int(s) for s in y_expr_score_tr], dtype=np.int64)
    y_expr_cls_te = np.array([_score_to_class_int(s) for s in y_expr_score_te], dtype=np.int64)

    y_enj_score_tr = train_df["enjoyment_score"].to_numpy(dtype=np.float32)
    y_enj_score_te = test_df["enjoyment_score"].to_numpy(dtype=np.float32)
    y_enj_cls_tr = np.array([_score_to_class_int(s) for s in y_enj_score_tr], dtype=np.int64)
    y_enj_cls_te = np.array([_score_to_class_int(s) for s in y_enj_score_te], dtype=np.int64)

    y_qual_cls_tr = np.array(
        [LABEL_TO_INT.get(str(q).lower(), 1) for q in train_df["quality_class"]],
        dtype=np.int64,
    )
    y_qual_cls_te = np.array(
        [LABEL_TO_INT.get(str(q).lower(), 1) for q in test_df["quality_class"]],
        dtype=np.int64,
    )
    y_overall_score_te = (y_expr_score_te + y_enj_score_te) / 2.0

    metrics: dict[str, dict[str, float]] = {}

    # ------------------------------------------------------------------
    # 1. Vocal Expressiveness: SVC(kernel="rbf", probability=True) + SVR
    # ------------------------------------------------------------------
    audio_scaler, audio_pca, X_audio_res, y_audio_res = _fit_scaler_pca_smote(
        X_audio_tr, y_expr_cls_tr, random_state=random_state, apply_smote=True
    )
    X_audio_tr_pca = _transform_scaler_pca(X_audio_tr, audio_scaler, audio_pca)
    X_audio_te_pca = _transform_scaler_pca(X_audio_te, audio_scaler, audio_pca)

    svc_model = SVC(kernel="rbf", probability=True, random_state=random_state)
    svc_model.fit(X_audio_res, y_audio_res)

    svr_model = SVR(kernel="rbf")
    svr_model.fit(X_audio_tr_pca, y_expr_score_tr)

    svc_pred_cls = svc_model.predict(X_audio_te_pca)
    svc_proba = svc_model.predict_proba(X_audio_te_pca)
    svc_proba_scores = np.array(
        [_proba_to_score(p, svc_model.classes_) for p in svc_proba], dtype=np.float32
    )
    svr_pred_scores = np.clip(svr_model.predict(X_audio_te_pca), 0.0, 100.0)
    expr_blend_scores = 0.5 * svc_proba_scores + 0.5 * svr_pred_scores
    metrics["svc_expressiveness"] = _evaluate_model_metrics(
        "SVC (Audio Expressiveness)", y_expr_cls_te, svc_pred_cls, y_expr_score_te, expr_blend_scores
    )

    # ------------------------------------------------------------------
    # 2. Audience Enjoyment: XGBClassifier on BERT vs FastText comparison
    # ------------------------------------------------------------------
    def _train_xgb_text(
        X_tr_raw: np.ndarray, X_te_raw: np.ndarray, label_name: str
    ) -> tuple[StandardScaler, PCA | None, LabelEncoder, XGBClassifier, XGBRegressor, dict[str, float]]:
        sc, pc, X_res, y_res = _fit_scaler_pca_smote(
            X_tr_raw, y_enj_cls_tr, random_state=random_state, apply_smote=True
        )
        le = LabelEncoder()
        y_res_enc = le.fit_transform(y_res)

        xgb_cls = XGBClassifier(
            n_estimators=120,
            max_depth=4,
            learning_rate=0.08,
            eval_metric="mlogloss",
            random_state=random_state,
            n_jobs=4,
        )
        xgb_cls.fit(X_res, y_res_enc)

        X_tr_pc = _transform_scaler_pca(X_tr_raw, sc, pc)
        X_te_pc = _transform_scaler_pca(X_te_raw, sc, pc)

        xgb_reg = XGBRegressor(
            n_estimators=120,
            max_depth=4,
            learning_rate=0.08,
            random_state=random_state,
            n_jobs=4,
        )
        xgb_reg.fit(X_tr_pc, y_enj_score_tr)

        pred_enc = xgb_cls.predict(X_te_pc)
        pred_cls = le.inverse_transform(pred_enc)
        proba = xgb_cls.predict_proba(X_te_pc)
        cls_classes = le.inverse_transform(np.arange(len(le.classes_)))
        proba_scores = np.array([_proba_to_score(p, cls_classes) for p in proba], dtype=np.float32)
        reg_scores = np.clip(xgb_reg.predict(X_te_pc), 0.0, 100.0)
        blend_scores = 0.5 * proba_scores + 0.5 * reg_scores

        eval_res = _evaluate_model_metrics(
            label_name, y_enj_cls_te, pred_cls, y_enj_score_te, blend_scores
        )
        return sc, pc, le, xgb_cls, xgb_reg, eval_res

    bert_sc, bert_pca, bert_le, xgb_bert_cls, xgb_bert_reg, bert_metrics = _train_xgb_text(
        X_bert_tr, X_bert_te, "XGBClassifier (BERT Enjoyment)"
    )
    _ft_sc, _ft_pca, _ft_le, _xgb_ft_cls, _xgb_ft_reg, ft_metrics = _train_xgb_text(
        X_ft_tr, X_ft_te, "XGBClassifier (FastText Comparison)"
    )
    metrics["xgb_bert_enjoyment"] = bert_metrics
    metrics["xgb_fasttext_comparison"] = ft_metrics
    logger.info(
        "BERT vs FastText (Audience Enjoyment) -> BERT F1=%.4f (r=%.4f) | FastText F1=%.4f (r=%.4f)",
        bert_metrics["f1_weighted"],
        bert_metrics["pearson_r"],
        ft_metrics["f1_weighted"],
        ft_metrics["pearson_r"],
    )

    # ------------------------------------------------------------------
    # 3. Meta-Classifiers: LogisticRegression & GaussianNB (Audio + Text + Pace)
    # ------------------------------------------------------------------
    meta_sc, meta_pca, X_meta_res, y_meta_res = _fit_scaler_pca_smote(
        X_meta_tr, y_qual_cls_tr, random_state=random_state, apply_smote=True
    )
    X_meta_tr_pca = _transform_scaler_pca(X_meta_tr, meta_sc, meta_pca)
    X_meta_te_pca = _transform_scaler_pca(X_meta_te, meta_sc, meta_pca)

    lr_meta = LogisticRegression(max_iter=1000, random_state=random_state)
    lr_meta.fit(X_meta_res, y_meta_res)
    lr_pred_cls = lr_meta.predict(X_meta_te_pca)
    lr_scores = np.array(
        [_proba_to_score(p, lr_meta.classes_) for p in lr_meta.predict_proba(X_meta_te_pca)],
        dtype=np.float32,
    )
    metrics["meta_logistic_regression"] = _evaluate_model_metrics(
        "LogisticRegression (Meta)", y_qual_cls_te, lr_pred_cls, y_overall_score_te, lr_scores
    )

    gnb_meta = GaussianNB()
    gnb_meta.fit(X_meta_res, y_meta_res)
    gnb_pred_cls = gnb_meta.predict(X_meta_te_pca)
    gnb_scores = np.array(
        [_proba_to_score(p, gnb_meta.classes_) for p in gnb_meta.predict_proba(X_meta_te_pca)],
        dtype=np.float32,
    )
    metrics["meta_gaussian_nb"] = _evaluate_model_metrics(
        "GaussianNB (Meta)", y_qual_cls_te, gnb_pred_cls, y_overall_score_te, gnb_scores
    )

    # Lightweight Ridge regressor on fused meta features for continuous overall smoothing
    ridge_meta = Ridge(alpha=1.0)
    ridge_meta.fit(X_meta_tr_pca, (y_expr_score_tr + y_enj_score_tr) / 2.0)

    # Save all trained artifacts into backend/saved_models/
    save_dir.mkdir(parents=True, exist_ok=True)
    bundle = {
        "calibration": calibration,
        "audio_scaler": audio_scaler,
        "audio_pca": audio_pca,
        "svc_expressiveness": svc_model,
        "svr_expressiveness": svr_model,
        "bert_scaler": bert_sc,
        "bert_pca": bert_pca,
        "bert_label_encoder": bert_le,
        "xgb_bert_enjoyment": xgb_bert_cls,
        "xgb_bert_regressor": xgb_bert_reg,
        "meta_scaler": meta_sc,
        "meta_pca": meta_pca,
        "meta_logreg": lr_meta,
        "meta_gnb": gnb_meta,
        "meta_ridge": ridge_meta,
        "audio_cols": AUDIO_FEATURE_COLS,
        "bert_cols": BERT_FEATURE_COLS,
        "meta_cols": meta_cols,
        "metrics": metrics,
    }
    bundle_path = save_dir / MODEL_BUNDLE_PATH.name
    joblib.dump(bundle, bundle_path)
    # Also save standalone named artifacts for clarity in backend/saved_models/
    joblib.dump(calibration, save_dir / "tedlium_calibration.joblib")
    joblib.dump(svc_model, save_dir / "svc_expressiveness.joblib")
    joblib.dump(xgb_bert_cls, save_dir / "xgb_audience_enjoyment.joblib")
    joblib.dump({"logreg": lr_meta, "gnb": gnb_meta}, save_dir / "meta_classifiers.joblib")

    _MODEL_CACHE["bundle"] = bundle
    _MODEL_CACHE["path"] = str(bundle_path)
    logger.info("Saved trained scoring bundle and artifacts to %s", save_dir)
    return {"bundle_path": str(bundle_path), "metrics": metrics, "calibration": calibration}


def _load_bundle(bundle_path: Path = MODEL_BUNDLE_PATH) -> dict[str, Any] | None:
    """Load the saved joblib scoring bundle if it exists (cached in memory)."""
    resolved = str(bundle_path)
    if _MODEL_CACHE["bundle"] is not None and _MODEL_CACHE["path"] == resolved:
        return _MODEL_CACHE["bundle"]
    if not bundle_path.exists():
        return None
    bundle = joblib.load(bundle_path)
    _MODEL_CACHE["bundle"] = bundle
    _MODEL_CACHE["path"] = resolved
    return bundle


def generate_audience_reaction(
    scores: dict[str, float],
    long_pause_count: int,
    filler_word_count: int,
) -> list[str]:
    """Generate 8 virtual audience seat states (``attentive``, ``neutral``, ``distracted``).

    Used by the frontend Three.js 3D virtual auditorium to animate 8 audience avatars.
    """
    overall = (
        0.40 * scores["expressiveness"]
        + 0.35 * scores["audience_enjoyment"]
        + 0.25 * scores["clarity_pace"]
    )
    overall -= min(12.0, long_pause_count * 3.0 + filler_word_count * 1.5)
    overall = float(np.clip(overall, 0.0, 100.0))

    # Map overall score smoothly to 8 seat counts
    attentive_seats = int(round(np.clip((overall - 20.0) / 10.0, 0, 8)))
    distracted_seats = int(round(np.clip((55.0 - overall) / 12.0, 0, 8 - attentive_seats)))
    neutral_seats = max(0, 8 - attentive_seats - distracted_seats)

    # Interleave states deterministically across the 8 auditorium seats
    pool = (
        ["attentive"] * attentive_seats
        + ["neutral"] * neutral_seats
        + ["distracted"] * distracted_seats
    )[:8]
    while len(pool) < 8:
        pool.append("neutral")

    # Deterministic visual arrangement (front-center attentive, edges varied)
    order = [3, 4, 2, 5, 1, 6, 0, 7]
    arranged = ["neutral"] * 8
    for seat_idx, state in zip(order, pool):
        arranged[seat_idx] = state
    return arranged


def build_tailored_suggestion(
    scores: dict[str, float],
    wpm: float,
    long_pauses: list[list[float]],
    filler_word_count: int,
    grammar_error_count: int,
    calibration: dict[str, float],
    pause_breakdown: dict[str, Any] | None = None,
    fluency_score: float | None = None,
    jfleg_flagged: int = 0,
) -> str:
    """Create a detailed, multi-point coaching summary tailored to pace, 4 pause types, fillers & delivery."""
    tips: list[str] = []
    target_wpm = calibration["wpm_mean"]
    wpm_std = calibration["wpm_std"]

    # 1. Speaking Pace & Rhythm
    if wpm > 0.0:
        if wpm < target_wpm - wpm_std:
            tips.append(
                f"Pacing ({wpm:.0f} WPM): Your delivery is slower than the ~{target_wpm:.0f} WPM conversational target. "
                "Tighten gaps between clauses and lift your vocal energy slightly so listeners stay engaged."
            )
        elif wpm > target_wpm + wpm_std:
            tips.append(
                f"Pacing ({wpm:.0f} WPM): You are rushing past the ~{target_wpm:.0f} WPM benchmark. "
                "Insert crisp 0.5–1s micro-pauses after key data points so complex ideas have room to land."
            )
        else:
            tips.append(
                f"Pacing ({wpm:.0f} WPM): Well-balanced speaking speed near the ~{target_wpm:.0f} WPM sweet spot—use intentional micro-slowdowns before punchlines for extra impact."
            )

    # 2. Differentiated Pause Strategy (Micro 0.5-1s, Emphasis 1.5-3s, Transition 2-4s, Reflection 3-5s)
    pb = pause_breakdown or {}
    micro_n = int(pb.get("micro", 0))
    emph_n = int(pb.get("emphasis", 0))
    trans_n = int(pb.get("transition", 0))
    refl_n = int(pb.get("reflection", 0))
    ext_n = int(pb.get("extended", 0))

    if micro_n == 0 or filler_word_count > 1:
        tips.append(
            f"Micro-pauses (0.5–1s): Detected {micro_n} micro-pause(s) and {filler_word_count} filler word(s). "
            "Pause silently for 0.5–1s between sentences to breathe instead of saying 'um', 'uh', or 'like'."
        )
    else:
        tips.append(
            f"Micro-pauses (0.5–1s): Good breathing rhythm ({micro_n} detected) between clauses, helping keep spoken phrasing clean."
        )

    if emph_n == 0 and trans_n == 0:
        tips.append(
            "Emphasis & Transition (1.5–4s): No 1.5–3s emphasis or 2–4s transition pauses detected. "
            "Hold a 1.5–3s beat before/after surprising stats or punchlines, and take 2–4s when changing slides or moving on stage."
        )
    else:
        tips.append(
            f"Emphasis & Transition (1.5–4s): Used {emph_n} emphasis (1.5–3s) and {trans_n} transition (2–4s) pause(s)—"
            + (
                "try adding a 1.5–3s beat right around your biggest takeaway so it lands clearly."
                if emph_n == 0
                else "great pacing around key takeaways and slide shifts."
            )
        )

    if ext_n > 0:
        tips.append(
            f"Reflection / Question (3–5s): Detected {refl_n} reflection pause(s) plus {ext_n} overlong silence(s) (>5s). "
            "Keep rhetorical question or chart-absorption beats in the 3–5s sweet spot so momentum doesn't stall."
        )
    elif refl_n > 0:
        tips.append(
            f"Reflection / Question (3–5s): Great {refl_n} reflection pause(s) giving listeners time to absorb visuals or rhetorical questions."
        )
    else:
        tips.append(
            "Reflection / Question (3–5s): After asking a rhetorical question or showing a dense chart, let a 3–5s silence hang so the audience processes it."
        )

    # 3. Filler Words
    if filler_word_count > 0:
        tips.append(
            f"Filler Cleanup: Caught {filler_word_count} filler word(s) ('um', 'uh', 'like', 'basically'). "
            "Swap each filler with a 0.5–1s micro-pause to boost speaker confidence."
        )
    else:
        tips.append(
            "Filler Cleanup: Clean phrasing with zero detected filler words ('um', 'uh', 'like'), keeping your authority sharp."
        )

    # 4. Vocal Expressiveness & Grammar
    if scores["expressiveness"] < 65.0:
        tips.append(
            f"Vocal Expressiveness ({scores['expressiveness']:.0f}/100): Vary your pitch inflection and stress key verbs/numbers to avoid sounding flat—try Script Glow-Up for [EMPHASIS] cues."
        )
    else:
        tips.append(
            f"Vocal Expressiveness ({scores['expressiveness']:.0f}/100): Lively tone and energy—contrast rising curiosity on questions with a firm downward cadence on takeaways."
        )

    total_slips = grammar_error_count + jfleg_flagged
    if total_slips > 0:
        fluency_note = f" (JFLEG fluency: {fluency_score:.0f}/100)" if fluency_score is not None else ""
        tips.append(
            f"Script Polish: Review {total_slips} phrasing/grammar slip(s){fluency_note} in the Script Glow-Up tab before your next rehearsal."
        )
    elif fluency_score is not None and fluency_score < 60.0:
        tips.append(
            f"Script Polish: Spoken fluency scored {fluency_score:.0f}/100—tighten awkward transitions in Script Glow-Up for smoother phrasing."
        )

    return " ".join(tips)


def predict_presentation(
    audio_path: str | Path,
    transcript: str = "",
    bundle_path: Path = MODEL_BUNDLE_PATH,
    use_online_asr: bool = True,
) -> dict[str, Any]:
    """Run end-to-end audio/text extraction and ML scoring on a presentation recording.

    Returns ``scores`` (``expressiveness``, ``audience_enjoyment``, ``clarity_pace`` on 0-100),
    ``audience_reaction`` (8 seat states), ``suggestion``, and extracted pipeline diagnostics.
    """
    src_path = Path(audio_path)
    # Standardize non-WAV or arbitrary sample-rate files into a temp 16 kHz mono WAV
    std_wav_path = src_path
    temp_wav: Path | None = None
    if src_path.suffix.lower() != ".wav":
        temp_wav = src_path.with_suffix(".16k.wav")
        std_wav_path = standardize_audio_to_16k(src_path, temp_wav)

    try:
        # Run video frame analysis concurrently while audio/ASR processing executes
        with ThreadPoolExecutor(max_workers=2) as pool:
            video_future = pool.submit(analyze_video_file, src_path)
            audio_res = extract_audio_features(std_wav_path, transcript=transcript or None)
            text_res = extract_text_features(
                text=transcript,
                audio_path=std_wav_path,
                use_online_asr=use_online_asr,
            )
            video_res = video_future.result()

        # Recompute WPM directly with resolved ASR transcript (avoids re-extracting audio twice)
        resolved_transcript = text_res["transcript"]
        if not transcript and resolved_transcript:
            effective_sec = (
                audio_res["active_speech_sec"]
                if audio_res["active_speech_sec"] > 0.2
                else audio_res["total_duration_sec"]
            )
            if effective_sec > 0.0:
                audio_res["wpm"] = round((len(resolved_transcript.split()) / effective_sec) * 60.0, 2)

        # Prefer exact word-timestamp >1.2s silence gaps from AssemblyAI/Groq when available
        word_pauses = text_res.get("long_pauses") or []
        if word_pauses:
            audio_res["long_pauses"] = word_pauses
            dur = max(audio_res["total_duration_sec"], 1e-3)
            bar_dur = dur / float(len(audio_res["waveform_bars"]) or 60)
            for idx, bar in enumerate(audio_res["waveform_bars"]):
                b_start = idx * bar_dur
                b_end = (idx + 1) * bar_dur
                bar["is_long_pause"] = bar_overlaps_long_pause(b_start, b_end, word_pauses)
    finally:
        if temp_wav is not None and temp_wav.exists():
            temp_wav.unlink(missing_ok=True)

    bundle = _load_bundle(bundle_path=bundle_path)
    calibration = (
        bundle["calibration"]
        if bundle is not None
        else {
            "wpm_mean": 155.0,
            "wpm_std": 25.0,
            "pause_ratio_low": 0.08,
            "pause_ratio_high": 0.35,
            "pause_ratio_mean": 0.20,
        }
    )

    jfleg_flagged = int(text_res.get("jfleg_flagged_sentences", 0))
    fluency_score = float(text_res["fluency_score"]) if text_res.get("jfleg_used") else None
    jfleg_penalty = min(6.0, jfleg_flagged * 2.0) if text_res.get("jfleg_used") else 0.0

    clarity_pace = compute_clarity_pace_score(
        wpm=audio_res["wpm"],
        total_duration_sec=audio_res["total_duration_sec"],
        active_speech_sec=audio_res["active_speech_sec"],
        long_pause_count=len(audio_res["long_pauses"]),
        filler_word_count=text_res["filler_word_count"],
        calibration=calibration,
        fluency_penalty=jfleg_penalty,
    )

    if bundle is not None:
        # 1. Audio expressiveness (SVC + SVR)
        X_audio = np.array(
            [[audio_res["acoustic_features"].get(c, 0.0) for c in bundle["audio_cols"]]],
            dtype=np.float32,
        )
        X_audio_pca = _transform_scaler_pca(X_audio, bundle["audio_scaler"], bundle["audio_pca"])
        svc_proba = bundle["svc_expressiveness"].predict_proba(X_audio_pca)[0]
        svc_score = _proba_to_score(svc_proba, bundle["svc_expressiveness"].classes_)
        svr_score = float(np.clip(bundle["svr_expressiveness"].predict(X_audio_pca)[0], 0.0, 100.0))

        # 2. Audience enjoyment (XGBClassifier + XGBRegressor on BERT)
        X_bert = text_res["bert_embedding"].reshape(1, -1).astype(np.float32)
        X_bert_pca = _transform_scaler_pca(X_bert, bundle["bert_scaler"], bundle["bert_pca"])
        xgb_cls = bundle["xgb_bert_enjoyment"]
        le = bundle["bert_label_encoder"]
        xgb_proba = xgb_cls.predict_proba(X_bert_pca)[0]
        xgb_classes = le.inverse_transform(np.arange(len(le.classes_)))
        xgb_score = _proba_to_score(xgb_proba, xgb_classes)
        xgb_reg_score = float(np.clip(bundle["xgb_bert_regressor"].predict(X_bert_pca)[0], 0.0, 100.0))

        # 3. Meta-classifiers (LogisticRegression + GaussianNB + Ridge) blend
        pace_dict = {
            "wpm": audio_res["wpm"],
            "pause_count": audio_res["pause_count"],
            "avg_pause_length": audio_res["avg_pause_length"],
            "long_pause_count": len(audio_res["long_pauses"]),
            "total_duration_sec": audio_res["total_duration_sec"],
            "active_speech_sec": audio_res["active_speech_sec"],
            "word_count": text_res["word_count"],
            "filler_word_count": text_res["filler_word_count"],
            "grammar_error_count": text_res["grammar_error_count"],
        }
        bert_dict = {f"bert_{i}": float(text_res["bert_embedding"][i]) for i in range(BERT_EMBEDDING_DIM)}
        all_meta = {**audio_res["acoustic_features"], **bert_dict, **pace_dict}
        X_meta = np.array([[all_meta.get(c, 0.0) for c in bundle["meta_cols"]]], dtype=np.float32)
        X_meta_pca = _transform_scaler_pca(X_meta, bundle["meta_scaler"], bundle["meta_pca"])

        lr_score = _proba_to_score(
            bundle["meta_logreg"].predict_proba(X_meta_pca)[0],
            bundle["meta_logreg"].classes_,
        )
        gnb_score = _proba_to_score(
            bundle["meta_gnb"].predict_proba(X_meta_pca)[0],
            bundle["meta_gnb"].classes_,
        )
        meta_blend = 0.5 * lr_score + 0.5 * gnb_score

        expressiveness = round(float(np.clip(0.45 * svc_score + 0.35 * svr_score + 0.20 * meta_blend, 0.0, 100.0)), 2)
        audience_enjoyment = round(float(np.clip(0.45 * xgb_score + 0.35 * xgb_reg_score + 0.20 * meta_blend, 0.0, 100.0)), 2)
        used_ml_models = True
    else:
        # Clean heuristic fallback when backend/saved_models/ hasn't been trained yet
        energy_std = audio_res["acoustic_features"].get("energy_std", 0.0)
        expressiveness = round(float(np.clip(45.0 + min(45.0, energy_std * 0.015), 0.0, 100.0)), 2)
        audience_enjoyment = round(
            float(np.clip(0.55 * clarity_pace + 0.45 * expressiveness - text_res["filler_word_count"] * 2.0, 0.0, 100.0)),
            2,
        )
        used_ml_models = False

    # Blend visual body-language engagement computed concurrently above
    if video_res.get("has_video"):
        visual_engagement = (
            0.45 * float(video_res["eye_contact_pct"])
            + 0.35 * float(video_res["posture_score"])
            + 0.20 * float(video_res["gesture_activity"])
        )
        audience_enjoyment = round(
            float(np.clip(0.70 * audience_enjoyment + 0.30 * visual_engagement, 0.0, 100.0)),
            2,
        )

    # Classify every pause >= 0.45s into Micro (0.5-1s), Emphasis (1.5-3s), Transition (2-4s), Reflection (3-5s)
    words_list = text_res.get("words") or []
    all_pauses = (
        extract_long_pauses_from_words(words_list, threshold_sec=0.45)
        if words_list
        else audio_res.get("all_pauses", [])
    )
    pause_breakdown = classify_pauses(all_pauses, words=words_list)

    scores = {
        "expressiveness": expressiveness,
        "audience_enjoyment": audience_enjoyment,
        "clarity_pace": clarity_pace,
    }
    audience_reaction = generate_audience_reaction(
        scores=scores,
        long_pause_count=len(audio_res["long_pauses"]),
        filler_word_count=text_res["filler_word_count"],
    )
    suggestion = build_tailored_suggestion(
        scores=scores,
        wpm=audio_res["wpm"],
        long_pauses=audio_res["long_pauses"],
        filler_word_count=text_res["filler_word_count"],
        grammar_error_count=text_res["grammar_error_count"],
        calibration=calibration,
        pause_breakdown=pause_breakdown,
        fluency_score=fluency_score,
        jfleg_flagged=jfleg_flagged,
    )
    if video_res.get("has_video") and video_res.get("suggestion_tip"):
        suggestion = f"{suggestion} {video_res['suggestion_tip']}".strip()

    return {
        "scores": scores,
        "audience_reaction": audience_reaction,
        "suggestion": suggestion,
        "waveform_bars": audio_res["waveform_bars"],
        "transcript": resolved_transcript,
        "wpm": audio_res["wpm"],
        "filler_words": {
            "total": text_res["filler_word_count"],
            "breakdown": text_res["filler_breakdown"],
        },
        "pause_timestamps": audio_res["long_pauses"],
        "pause_breakdown": pause_breakdown,
        "used_ml_models": used_ml_models,
        "visual_metrics": video_res,
    }


def main() -> None:
    """CLI entry point to train and evaluate scoring models from ``features.parquet``."""
    parser = argparse.ArgumentParser(description="Train AI Presentation Coach ML scoring models.")
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES_PATH, help="Path to features.parquet")
    parser.add_argument("--save-dir", type=Path, default=SAVED_MODELS_DIR, help="Output dir for joblib artifacts")
    args = parser.parse_args()

    train_and_evaluate(features_path=args.features, save_dir=args.save_dir)


if __name__ == "__main__":
    main()
