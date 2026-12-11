"""Train and evaluate the JFLEG Fluency & Grammar classifier.

Reads JFLEG ``dev`` and ``test`` splits from ``data/raw/jfleg/jfleg-master``
(or extracts ``--zip-path`` such as ``D:\\jfleg-master.zip`` first if supplied),
trains a TF-IDF word + character n-gram classifier, evaluates on held-out
``test``, and saves ``backend/saved_models/jfleg_fluency_model.joblib``.

Usage (from ``backend/``):
    python -m scripts.train_jfleg
"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

from app.models.jfleg_fluency import DEFAULT_JFLEG_DIR, JFLEG_MODEL_PATH, train_jfleg_model

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_JFLEG_ROOT = PROJECT_ROOT / "data" / "raw" / "jfleg"


def ensure_jfleg_dir(jfleg_dir: Path, zip_path: Path | None) -> Path:
    """Ensure the JFLEG directory exists, extracting ``zip_path`` if requested."""
    if zip_path is not None and zip_path.exists():
        RAW_JFLEG_ROOT.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(RAW_JFLEG_ROOT)
        extracted = RAW_JFLEG_ROOT / "jfleg-master"
        if extracted.exists():
            return extracted
    return jfleg_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Train JFLEG fluency & grammar scoring model.")
    parser.add_argument(
        "--jfleg-dir",
        type=Path,
        default=DEFAULT_JFLEG_DIR,
        help="Path to extracted jfleg-master directory.",
    )
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=None,
        help="Optional path to jfleg-master.zip (e.g., D:\\jfleg-master.zip).",
    )
    parser.add_argument(
        "--save-path",
        type=Path,
        default=JFLEG_MODEL_PATH,
        help="Destination path for saved joblib model.",
    )
    args = parser.parse_args()

    resolved_dir = ensure_jfleg_dir(args.jfleg_dir, args.zip_path)
    result = train_jfleg_model(jfleg_dir=resolved_dir, save_path=args.save_path)
    m = result["metrics"]
    print("=== JFLEG Fluency & Grammar Model ===")
    print(f"Saved model: {result['save_path']}")
    print(
        f"Train (dev split): {m['train_samples']} sentences "
        f"({m['train_fluent']} fluent, {m['train_disfluent']} disfluent)"
    )
    print(
        f"Test (test split): {m['test_samples']} sentences "
        f"({m['test_fluent']} fluent, {m['test_disfluent']} disfluent)"
    )
    print(
        f"Test Accuracy: {m['test_accuracy']} | "
        f"Test Weighted F1: {m['test_f1_weighted']} | "
        f"Test ROC-AUC: {m['test_roc_auc']}"
    )


if __name__ == "__main__":
    main()
