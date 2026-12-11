"""Webcam and video body-language analysis pipeline (OpenCV + MediaPipe).

Samples video at 3 frames per second (to keep CPU/GPU usage light on Windows 11)
and computes three 0-100 visual presentation metrics:
1. ``eye_contact_pct``: how consistently the speaker faces the camera.
2. ``posture_score``: level shoulders and upright head alignment.
3. ``gesture_activity``: natural open-hand / upper-body movement.

Safely skips audio-only files (``.wav``, ``.mp3``, ``.flac``) and supports
calibrating baseline thresholds from POM ``.mp4`` clips in ``dataset_manifest.csv``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import joblib
import mediapipe as mp
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "processed" / "dataset_manifest.csv"
SAVED_MODELS_DIR = PROJECT_ROOT / "backend" / "saved_models"
POM_VISUAL_BASELINES_PATH = SAVED_MODELS_DIR / "pom_visual_baselines.joblib"
MEDIAPIPE_MODELS_DIR = SAVED_MODELS_DIR / "mediapipe"

TARGET_SAMPLE_FPS = 3.0
AUDIO_ONLY_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv"}

DEFAULT_POM_BASELINES: dict[str, float] = {
    "eye_contact_mean": 72.0,
    "posture_mean": 76.0,
    "gesture_mean": 55.0,
}


def is_audio_only_file(media_path: str | Path) -> bool:
    """Return True for audio-only extensions so video analysis is skipped cleanly."""
    return Path(media_path).suffix.lower() in AUDIO_ONLY_EXTENSIONS


def _load_pom_baselines(baseline_path: Path = POM_VISUAL_BASELINES_PATH) -> dict[str, float]:
    """Load saved POM visual baselines if calibrated, otherwise return defaults."""
    if baseline_path.exists():
        try:
            loaded = joblib.load(baseline_path)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass
    return dict(DEFAULT_POM_BASELINES)


def _create_mediapipe_legacy_models() -> dict[str, Any] | None:
    """Create ``mp.solutions`` FaceMesh, Pose, and Hands if using legacy MediaPipe (<0.10.20)."""
    solutions = getattr(mp, "solutions", None)
    if solutions is None:
        return None
    try:
        return {
            "mode": "solutions",
            "face_mesh": solutions.face_mesh.FaceMesh(
                static_image_mode=False,
                max_num_faces=1,
                refine_landmarks=False,
                min_detection_confidence=0.5,
            ),
            "pose": solutions.pose.Pose(
                static_image_mode=False,
                model_complexity=0,
                min_detection_confidence=0.5,
            ),
            "hands": solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                min_detection_confidence=0.5,
            ),
        }
    except Exception as exc:
        logger.debug("Legacy mp.solutions unavailable (%s).", exc)
        return None


def _create_mediapipe_task_models(models_dir: Path = MEDIAPIPE_MODELS_DIR) -> dict[str, Any] | None:
    """Create MediaPipe Tasks Landmarkers if ``.task`` bundles exist locally."""
    face_task = models_dir / "face_landmarker.task"
    pose_task = models_dir / "pose_landmarker_lite.task"
    hand_task = models_dir / "hand_landmarker.task"
    if not (face_task.exists() and pose_task.exists() and hand_task.exists()):
        return None

    try:
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        return {
            "mode": "tasks",
            "face": vision.FaceLandmarker.create_from_options(
                vision.FaceLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(face_task)),
                    num_faces=1,
                )
            ),
            "pose": vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(pose_task)),
                    num_poses=1,
                )
            ),
            "hands": vision.HandLandmarker.create_from_options(
                vision.HandLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(hand_task)),
                    num_hands=2,
                )
            ),
        }
    except Exception as exc:
        logger.debug("MediaPipe Tasks landmarker initialization skipped (%s).", exc)
        return None


def _create_opencv_cascades() -> dict[str, cv2.CascadeClassifier]:
    """Load OpenCV built-in Haar cascades for zero-download face & eye fallback."""
    cascade_dir = Path(cv2.data.haarcascades)
    return {
        "face": cv2.CascadeClassifier(str(cascade_dir / "haarcascade_frontalface_default.xml")),
        "eye": cv2.CascadeClassifier(str(cascade_dir / "haarcascade_eye.xml")),
    }


def _analyze_frame_with_solutions(
    rgb_frame: np.ndarray,
    mp_ctx: dict[str, Any],
) -> tuple[bool, float, float | None, list[tuple[float, float]]]:
    """Extract per-frame eye-contact flag, posture score, and hand centers via mp.solutions."""
    face_res = mp_ctx["face_mesh"].process(rgb_frame)
    pose_res = mp_ctx["pose"].process(rgb_frame)
    hands_res = mp_ctx["hands"].process(rgb_frame)

    eye_contact = False
    if face_res.multi_face_landmarks:
        lm = face_res.multi_face_landmarks[0].landmark
        # Landmark 1 = nose tip, 33 = left eye outer, 263 = right eye outer
        nose_x = lm[1].x
        eye_mid_x = (lm[33].x + lm[263].x) / 2.0
        eye_span = max(1e-4, abs(lm[263].x - lm[33].x))
        yaw_ratio = abs(nose_x - eye_mid_x) / eye_span
        eye_contact = yaw_ratio < 0.35

    posture_val: float | None = None
    if pose_res.pose_landmarks:
        plm = pose_res.pose_landmarks.landmark
        # 11: left shoulder, 12: right shoulder, 0: nose
        shoulder_tilt = abs(plm[11].y - plm[12].y)
        shoulder_mid_x = (plm[11].x + plm[12].x) / 2.0
        head_offset = abs(plm[0].x - shoulder_mid_x)
        upright_ok = 1.0 if plm[0].y < min(plm[11].y, plm[12].y) else 0.5
        raw_posture = 100.0 - (shoulder_tilt * 320.0) - (head_offset * 180.0)
        posture_val = float(np.clip(raw_posture * upright_ok, 0.0, 100.0))

    hand_centers: list[tuple[float, float]] = []
    if hands_res.multi_hand_landmarks:
        for hand_lm in hands_res.multi_hand_landmarks:
            wrist = hand_lm.landmark[0]
            hand_centers.append((float(wrist.x), float(wrist.y)))

    return eye_contact, (posture_val if posture_val is not None else 70.0), posture_val, hand_centers


def _analyze_frame_with_tasks(
    rgb_frame: np.ndarray,
    mp_ctx: dict[str, Any],
) -> tuple[bool, float, float | None, list[tuple[float, float]]]:
    """Extract per-frame metrics using MediaPipe Tasks (``FaceLandmarker``, ``PoseLandmarker``, ``HandLandmarker``)."""
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
    face_res = mp_ctx["face"].detect(mp_image)
    pose_res = mp_ctx["pose"].detect(mp_image)
    hands_res = mp_ctx["hands"].detect(mp_image)

    eye_contact = False
    if face_res.face_landmarks:
        lm = face_res.face_landmarks[0]
        nose_x = lm[1].x
        eye_mid_x = (lm[33].x + lm[263].x) / 2.0
        eye_span = max(1e-4, abs(lm[263].x - lm[33].x))
        eye_contact = (abs(nose_x - eye_mid_x) / eye_span) < 0.35

    posture_val: float | None = None
    if pose_res.pose_landmarks:
        plm = pose_res.pose_landmarks[0]
        shoulder_tilt = abs(plm[11].y - plm[12].y)
        shoulder_mid_x = (plm[11].x + plm[12].x) / 2.0
        head_offset = abs(plm[0].x - shoulder_mid_x)
        raw_posture = 100.0 - (shoulder_tilt * 320.0) - (head_offset * 180.0)
        posture_val = float(np.clip(raw_posture, 0.0, 100.0))

    hand_centers: list[tuple[float, float]] = []
    for hand_lm in hands_res.hand_landmarks or []:
        wrist = hand_lm[0]
        hand_centers.append((float(wrist.x), float(wrist.y)))

    return eye_contact, (posture_val if posture_val is not None else 70.0), posture_val, hand_centers


def _analyze_frame_with_opencv(
    bgr_frame: np.ndarray,
    cascades: dict[str, cv2.CascadeClassifier],
) -> tuple[bool, float]:
    """Lightweight OpenCV Haar-cascade fallback for eye contact and head alignment."""
    gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    faces = cascades["face"].detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(48, 48))

    if len(faces) == 0:
        return False, 55.0

    # Pick largest detected face
    x, y, fw, fh = max(faces, key=lambda rect: rect[2] * rect[3])
    roi_gray = gray[y : y + fh, x : x + fw]
    eyes = cascades["eye"].detectMultiScale(roi_gray, scaleFactor=1.1, minNeighbors=3, minSize=(14, 14))

    # Facing camera with at least one clear eye detected -> eye contact
    face_center_x = (x + fw / 2.0) / max(1.0, float(w))
    face_center_y = (y + fh / 2.0) / max(1.0, float(h))
    centered_x = abs(face_center_x - 0.5) < 0.25
    eye_contact = bool(len(eyes) >= 1 and centered_x)

    # Upright posture estimate from head centering and upper-frame position
    x_penalty = abs(face_center_x - 0.5) * 90.0
    y_penalty = max(0.0, face_center_y - 0.58) * 100.0
    posture = float(np.clip(92.0 - x_penalty - y_penalty, 25.0, 100.0))
    return eye_contact, posture


def build_visual_tips_list(
    eye_contact_pct: float,
    posture_score: float,
    gesture_activity: float,
) -> list[str]:
    """Return detailed, multi-pillar body-capture coaching tips for Eye Contact, Posture, and Gestures."""
    tips: list[str] = []

    if eye_contact_pct < 55.0:
        tips.append(
            f"Eye Contact ({eye_contact_pct:.0f}%): Your gaze moved away from the lens frequently. "
            "Anchor your eyes directly on the camera during key claims and transitions, and glance at notes only briefly."
        )
    elif eye_contact_pct < 80.0:
        tips.append(
            f"Eye Contact ({eye_contact_pct:.0f}%): Solid camera focus overall. Hold steady eye contact "
            "for 2–3 seconds when delivering opening hooks and closing takeaways to deepen audience trust."
        )
    else:
        tips.append(
            f"Eye Contact ({eye_contact_pct:.0f}%): Strong, consistent lens connection—keep projecting "
            "warmth as if addressing attentive front-row listeners."
        )

    if posture_score < 65.0:
        tips.append(
            f"Posture & Framing ({posture_score:.0f}/100): Keep your shoulders level, chin parallel to the floor, "
            "and your upper torso centered in the frame so your stance feels grounded and assured."
        )
    elif posture_score < 85.0:
        tips.append(
            f"Posture & Framing ({posture_score:.0f}/100): Balanced upright alignment. Relax your shoulders "
            "between sections and avoid leaning awkwardly toward or away from the screen."
        )
    else:
        tips.append(
            f"Posture & Framing ({posture_score:.0f}/100): Confident, centered framing with steady shoulder posture."
        )

    if gesture_activity < 30.0:
        tips.append(
            f"Hand Gestures ({gesture_activity:.0f}/100): Upper-body movement was quite still. Bring open hands "
            "into the chest-to-waist 'power zone' to enumerate points (1, 2, 3) and reinforce key contrasts."
        )
    elif gesture_activity <= 82.0:
        tips.append(
            f"Hand Gestures ({gesture_activity:.0f}/100): Natural, purposeful movement. Pair open-palm gestures "
            "with your vocal emphasis words for stronger stage energy."
        )
    else:
        tips.append(
            f"Hand Gestures ({gesture_activity:.0f}/100): Very energetic hand movement—slow transitions slightly "
            "and hold brief 1-second stillness when landing your main conclusion."
        )

    if eye_contact_pct < 45.0 or posture_score < 65.0:
        tips.append(
            "Camera Setup Tip: Raise the camera closer to eye level with even front lighting so your face "
            "and expressions are captured clearly."
        )

    return tips


def build_visual_suggestion(
    eye_contact_pct: float,
    posture_score: float,
    gesture_activity: float,
) -> str:
    """Return a cohesive body-language coaching summary combining visual pillars."""
    tips = build_visual_tips_list(eye_contact_pct, posture_score, gesture_activity)
    return " ".join(tips[:3])


def analyze_video_file(
    media_path: str | Path,
    sample_fps: float = TARGET_SAMPLE_FPS,
    max_frames: int = 45,
) -> dict[str, Any]:
    """Analyze body language in a ``.mp4`` or ``.webm`` recording efficiently.

    Samples up to ``sample_fps`` frames per second on short clips and caps long talks
    at ``max_frames`` evenly spaced samples (using ``cap.grab()`` to skip intermediate
    frames without decoding pixels) so 5-minute videos complete in ~1-2 seconds.
    """
    path = Path(media_path)
    empty_result = {
        "has_video": False,
        "eye_contact_pct": None,
        "posture_score": None,
        "gesture_activity": None,
        "frames_analyzed": 0,
        "backend": "skipped",
        "suggestion_tip": "",
        "visual_tips": [],
    }

    if not path.exists() or is_audio_only_file(path):
        return empty_result

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return empty_result

    native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if native_fps <= 0.0 or native_fps > 240.0:
        native_fps = 30.0
    frame_step = max(1, int(round(native_fps / max(0.5, sample_fps))))

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if max_frames > 0 and total_frames > 0 and (total_frames // frame_step) > max_frames:
        frame_step = max(frame_step, int(np.ceil(total_frames / float(max_frames))))

    mp_ctx = _create_mediapipe_legacy_models() or _create_mediapipe_task_models()
    cascades = _create_opencv_cascades() if mp_ctx is None else None
    backend_name = f"mediapipe_{mp_ctx['mode']}" if mp_ctx is not None else "opencv_cascade"

    eye_hits: list[bool] = []
    posture_scores: list[float] = []
    gesture_signals: list[float] = []

    prev_gray: np.ndarray | None = None
    prev_hands: list[tuple[float, float]] = []
    frame_idx = 0

    try:
        while True:
            # Skip non-sampled frames with grab() to avoid decoding unused video pixels
            if frame_idx % frame_step != 0:
                if not cap.grab():
                    break
                frame_idx += 1
                continue

            ret, bgr_frame = cap.read()
            if not ret or bgr_frame is None:
                break
            frame_idx += 1

            # Resize large 1080p/4K frames down to max 640px width for fast CPU processing
            h, w = bgr_frame.shape[:2]
            if w > 640:
                scale = 640.0 / float(w)
                bgr_frame = cv2.resize(bgr_frame, (640, max(1, int(h * scale))))

            if mp_ctx is not None:
                rgb_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
                if mp_ctx["mode"] == "solutions":
                    eye_ok, posture_val, _raw_p, hands = _analyze_frame_with_solutions(rgb_frame, mp_ctx)
                else:
                    eye_ok, posture_val, _raw_p, hands = _analyze_frame_with_tasks(rgb_frame, mp_ctx)
                eye_hits.append(eye_ok)
                posture_scores.append(posture_val)

                # Hand gesture displacement + open-hand presence score
                if hands:
                    disp = 0.0
                    if prev_hands:
                        disp = float(
                            np.mean(
                                [
                                    np.hypot(c[0] - p[0], c[1] - p[1])
                                    for c, p in zip(hands, prev_hands)
                                ]
                            )
                        )
                    gesture_signals.append(float(np.clip(45.0 + disp * 450.0, 0.0, 100.0)))
                else:
                    gesture_signals.append(15.0)
                prev_hands = hands
            else:
                assert cascades is not None
                eye_ok, posture_val = _analyze_frame_with_opencv(bgr_frame, cascades)
                eye_hits.append(eye_ok)
                posture_scores.append(posture_val)

                # Frame-difference motion energy inside lower-half speaking zone
                small_gray = cv2.resize(cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY), (160, 120))
                if prev_gray is not None:
                    diff = cv2.absdiff(small_gray[45:, :], prev_gray[45:, :])
                    motion = float(np.mean(diff))
                    # Scale typical webcam movement (1..18 intensity) onto 0-100
                    gesture_signals.append(float(np.clip((motion / 12.0) * 100.0, 0.0, 100.0)))
                prev_gray = small_gray

            if max_frames > 0 and len(eye_hits) >= max_frames:
                break
    finally:
        cap.release()
        if mp_ctx is not None and mp_ctx["mode"] == "solutions":
            for key in ("face_mesh", "pose", "hands"):
                try:
                    mp_ctx[key].close()
                except Exception:
                    pass

    if not eye_hits:
        # File had .webm/.mp4 extension but zero video frames (e.g., mic-only .webm)
        return empty_result

    eye_contact_pct = round(float(np.mean(eye_hits) * 100.0), 2)
    posture_score = round(float(np.mean(posture_scores)), 2) if posture_scores else 70.0
    gesture_activity = round(float(np.mean(gesture_signals)), 2) if gesture_signals else 35.0
    visual_tips = build_visual_tips_list(eye_contact_pct, posture_score, gesture_activity)
    tip = " ".join(visual_tips[:2])

    return {
        "has_video": True,
        "eye_contact_pct": eye_contact_pct,
        "posture_score": posture_score,
        "gesture_activity": gesture_activity,
        "frames_analyzed": len(eye_hits),
        "backend": backend_name,
        "suggestion_tip": tip,
        "visual_tips": visual_tips,
    }


def calibrate_pom_visual_baselines(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    save_path: Path = POM_VISUAL_BASELINES_PATH,
    max_clips: int = 25,
) -> dict[str, float]:
    """Calibrate baseline eye contact, posture, and gesture metrics from POM ``.mp4`` clips."""
    if not manifest_path.exists():
        return dict(DEFAULT_POM_BASELINES)

    df = pd.read_csv(manifest_path)
    pom_df = df[df["dataset_source"] == "pom"]
    if pom_df.empty or "video_path" not in pom_df.columns:
        return dict(DEFAULT_POM_BASELINES)

    eye_vals: list[float] = []
    posture_vals: list[float] = []
    gesture_vals: list[float] = []

    for raw_vpath in pom_df["video_path"].dropna().head(max_clips):
        vpath = Path(str(raw_vpath).strip())
        if not vpath.exists() or vpath.suffix.lower() != ".mp4":
            continue
        metrics = analyze_video_file(vpath)
        if metrics["has_video"]:
            eye_vals.append(float(metrics["eye_contact_pct"]))
            posture_vals.append(float(metrics["posture_score"]))
            gesture_vals.append(float(metrics["gesture_activity"]))

    if not eye_vals:
        return dict(DEFAULT_POM_BASELINES)

    baselines = {
        "eye_contact_mean": round(float(np.mean(eye_vals)), 2),
        "posture_mean": round(float(np.mean(posture_vals)), 2),
        "gesture_mean": round(float(np.mean(gesture_vals)), 2),
        "clips_calibrated": len(eye_vals),
    }
    save_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(baselines, save_path)
    logger.info("Saved POM visual baselines: %s", baselines)
    return baselines
