"""Unit tests for the JFLEG Fluency & Grammar ML model and pipeline integration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from app.models import jfleg_fluency as jf
from app.pipelines import text_pipeline as tp


def _create_mini_jfleg_dir(root: Path) -> Path:
    """Create minimal JFLEG dev/test splits on disk with distinct grammar vs fluent phrasing."""
    dev_dir = root / "dev"
    test_dir = root / "test"
    dev_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    dev_src = [
        "So I can not live if old people did not developped it .",
        "Many students goes to school for study more.",
        "He do n't want to go there yesterday .",
        "There is many reasons for using clean energy .",
        "They is waiting for a apple in the room .",
    ]
    dev_ref0 = [
        "So I could not live if older generations had not developed it.",
        "Many students go to school to study more.",
        "He did not want to go there yesterday.",
        "There are many reasons for using clean energy.",
        "They are waiting for an apple in the room.",
    ]
    test_src = [
        "She have many book to read today .",
        "We was happy about the news yesterday .",
    ]
    test_ref0 = [
        "She has many books to read today.",
        "We were happy about the news yesterday.",
    ]

    (dev_dir / "dev.src").write_text("\n".join(dev_src), encoding="utf-8")
    (dev_dir / "dev.ref0").write_text("\n".join(dev_ref0), encoding="utf-8")
    (test_dir / "test.src").write_text("\n".join(test_src), encoding="utf-8")
    (test_dir / "test.ref0").write_text("\n".join(test_ref0), encoding="utf-8")
    return root


def test_normalize_and_load_jfleg_split(tmp_path: Path) -> None:
    assert jf.normalize_jfleg_text("We do n't know , right ?") == "We don't know, right?"
    jfleg_dir = _create_mini_jfleg_dir(tmp_path / "jfleg")

    texts, labels = jf.load_jfleg_split(jfleg_dir, "dev")
    assert len(texts) == 10
    assert sum(labels) == 5
    assert labels.count(0) == 5


def test_train_and_score_jfleg_fluency_and_fallback(tmp_path: Path) -> None:
    jfleg_dir = _create_mini_jfleg_dir(tmp_path / "jfleg")
    model_path = tmp_path / "jfleg_fluency_model.joblib"

    # Missing model path returns safe offline fallback
    missing_score = jf.score_jfleg_fluency("Clear presentation opening.", model_path=model_path)
    assert missing_score["jfleg_used"] is False
    assert missing_score["fluency_score"] == 100.0

    # Train on mini split and score real text
    res = jf.train_jfleg_model(jfleg_dir=jfleg_dir, save_path=model_path)
    assert Path(res["save_path"]).exists()
    assert res["metrics"]["test_samples"] == 4

    scored = jf.score_jfleg_fluency(
        "We were happy about the news today. Clear phrasing helps listeners.",
        model_path=model_path,
    )
    assert scored["jfleg_used"] is True
    assert 0.0 <= scored["fluency_score"] <= 100.0
    assert scored["sentence_count"] == 2

    with (
        patch.object(tp, "_get_bert_components", return_value=(None, None)),
        patch.object(jf, "JFLEG_MODEL_PATH", model_path),
    ):
        text_res = tp.extract_text_features(text="We were happy about the news today.")
    assert "fluency_score" in text_res
    assert "jfleg_flagged_sentences" in text_res
