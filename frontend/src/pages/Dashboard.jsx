import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertCircle,
  Camera,
  CheckCircle2,
  Eye,
  Lightbulb,
  MessageSquareWarning,
  Timer,
} from "lucide-react";

import MediaPlayer from "../components/MediaPlayer.jsx";
import ScoreBars from "../components/ScoreBars.jsx";
import ScriptCoachTabs from "../components/ScriptCoachTabs.jsx";
import VirtualAudienceCard from "../components/VirtualAudienceCard.jsx";
import WaveformVisualizer from "../components/WaveformVisualizer.jsx";
import { analyzeRecording, PREVIEW_ANALYSIS } from "../services/api.js";
import {
  extractHighResWaveformBars,
  mergeWaveformWithPauses,
} from "../utils/audioWaveform.js";

/**
 * Main two-column Dashboard view matching our Warm Editorial Studio design.
 *
 * Beginner guide to how state works here:
 * - `analysis`: Holds scores, 60 waveform bars, 8 audience states, and the coaching
 *   suggestion. Starts with `PREVIEW_ANALYSIS` (`0/100`) until a recording is uploaded.
 * - `mediaRef`: A React ref pointing directly to the HTML5 <video> or <audio> element
 *   so clicking a waveform bar can set `mediaRef.current.currentTime` immediately.
 * - `mediaRecorderRef`: Manages live microphone recording via the browser MediaRecorder API.
 */
export default function Dashboard({ user }) {
  // Dashboard data state (starts clean at 0/100 until recording/upload)
  const [analysis, setAnalysis] = useState(PREVIEW_ANALYSIS);
  // Track Attempt 1 (initial real recording) vs Attempt 2 (latest re-recording) for Step 3.3 Report
  const [attempt1, setAttempt1] = useState({ ...PREVIEW_ANALYSIS, isPreviewBaseline: true });
  const [attempt2, setAttempt2] = useState(null);

  // Media playback state
  const [mediaUrl, setMediaUrl] = useState(null);
  const [mediaFileName, setMediaFileName] = useState("");
  const [isVideo, setIsVideo] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(PREVIEW_ANALYSIS.previewDurationSec);

  // Upload & recording status state
  const [isRecording, setIsRecording] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [localWaveform, setLocalWaveform] = useState(null);
  const [errorMessage, setErrorMessage] = useState("");

  // DOM & recorder refs (mutable references that do not trigger re-renders)
  const mediaRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordedChunksRef = useRef([]);

  // Clean up object URLs whenever mediaUrl changes or component unmounts
  useEffect(() => {
    return () => {
      if (mediaUrl) {
        URL.revokeObjectURL(mediaUrl);
      }
    };
  }, [mediaUrl]);

  // Animate a smooth preview playhead when playing in startup preview mode (no file loaded yet)
  useEffect(() => {
    if (mediaUrl || !isPlaying) return undefined;

    const intervalId = setInterval(() => {
      setCurrentTime((prev) => {
        const next = prev + 0.1;
        if (next >= duration) {
          setIsPlaying(false);
          return 0;
        }
        return Number(next.toFixed(2));
      });
    }, 100);

    return () => clearInterval(intervalId);
  }, [mediaUrl, isPlaying, duration]);

  /**
   * Load a File/Blob locally for instant playback, then upload it to FastAPI
   * (`POST http://127.0.0.1:8000/api/analyze`) for real AssemblyAI + ML scoring.
   */
  const processAndAnalyzeMedia = async (fileOrBlob, filename) => {
    setErrorMessage("");
    setIsPlaying(false);
    setCurrentTime(0);
    setMediaFileName(filename || "Your recording");

    // Create a local browser URL so the user can immediately play their clip
    const nextUrl = URL.createObjectURL(fileOrBlob);
    const lowerName = filename.toLowerCase();
    const mime = (fileOrBlob.type || "").toLowerCase();
    const treatAsVideo = mime.startsWith("video/") || lowerName.endsWith(".mp4");

    setMediaUrl(nextUrl);
    setIsVideo(treatAsVideo);
    setIsAnalyzing(true);
    setLocalWaveform(null);
    setUploadProgress({ pct: 0, loadedMb: "0.0", totalMb: (fileOrBlob.size / (1024 * 1024)).toFixed(1) });

    // Decode exact 180-bar high-res waveform locally in browser while backend analyzes
    extractHighResWaveformBars(fileOrBlob).then((bars) => {
      if (bars) setLocalWaveform(bars);
    });

    try {
      const apiResult = await analyzeRecording(fileOrBlob, filename, "", (prog) => {
        setUploadProgress(prog);
      });
      setAnalysis(apiResult);
      // Lock the first real recording as Attempt 1, and store subsequent ones as Attempt 2
      setAttempt1((prev) => {
        if (!prev || prev.isPreviewBaseline) {
          return { ...apiResult, isPreviewBaseline: false };
        }
        setAttempt2(apiResult);
        return prev;
      });
    } catch (err) {
      setErrorMessage(
        err?.message ||
          "Could not reach the backend server. Please check your connection and try again."
      );
    } finally {
      setIsAnalyzing(false);
      setUploadProgress(null);
    }
  };

  /**
   * Toggle play/pause on the loaded HTML5 media element.
   */
  const handleTogglePlay = async () => {
    if (!mediaUrl) {
      setErrorMessage("Upload a recording or click Record Live first to play back audio.");
      return;
    }

    const mediaEl = mediaRef.current;
    if (!mediaEl) return;

    if (mediaEl.paused) {
      try {
        await mediaEl.play();
        setIsPlaying(true);
      } catch {
        setIsPlaying(false);
      }
    } else {
      mediaEl.pause();
      setIsPlaying(false);
    }
  };

  /**
   * Seek directly to `timestampSec` when the user clicks any of the 60 waveform bars.
   */
  const handleSeekToTimestamp = (timestampSec) => {
    const targetTime = Math.max(0, Math.min(timestampSec, duration || timestampSec));
    setCurrentTime(targetTime);

    if (mediaRef.current) {
      mediaRef.current.currentTime = targetTime;
    }
  };

  /**
   * Start or stop live microphone recording using the browser's `MediaRecorder` API.
   */
  const handleToggleRecording = async () => {
    setErrorMessage("");

    // Stop active recording -> triggers `onstop`, which uploads the recorded Blob
    if (isRecording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setErrorMessage("Live microphone recording is not supported in this browser.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      recordedChunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          recordedChunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        // Release microphone hardware indicator immediately when recording ends
        stream.getTracks().forEach((track) => track.stop());
        const audioBlob = new Blob(recordedChunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });
        processAndAnalyzeMedia(audioBlob, "live_recording.webm");
      };

      mediaRecorderRef.current = recorder;
      recorder.start();
      setIsRecording(true);
    } catch {
      setErrorMessage("Microphone permission was denied. Please allow mic access and try again.");
    }
  };

  // Merge high-resolution browser-decoded bars with differentiated backend pause types
  const displayedWaveformBars = useMemo(() => {
    const merged = mergeWaveformWithPauses(
      localWaveform,
      analysis.pause_breakdown?.events,
      analysis.pause_timestamps
    );
    return merged || analysis.waveform_bars;
  }, [localWaveform, analysis.pause_breakdown, analysis.pause_timestamps, analysis.waveform_bars]);

  // Check whether the playback cursor is currently inside a >1.2s pause
  const barStep = duration > 0 ? duration / Math.max(1, displayedWaveformBars?.length || 60) : 0.25;
  const isAtLongPause =
    (analysis.pause_timestamps || []).some(
      ([pStart, pEnd]) => currentTime >= pStart && currentTime <= pEnd
    ) ||
    (displayedWaveformBars || []).some(
      (bar) => bar.is_long_pause && Math.abs((bar.timestamp ?? 0) - currentTime) <= barStep * 0.6
    );

  // Derived telemetry values for the 4 studio KPI cards (respect 0/100 fresh startup state)
  const hasAnalysisData =
    (analysis.scores?.expressiveness ?? 0) > 0 ||
    (analysis.wpm ?? 0) > 0 ||
    Boolean(mediaUrl);
  const fillerTotal = analysis.filler_words?.total ?? 0;
  const pb = analysis.pause_breakdown;
  const pauseCount = pb?.total ?? analysis.pause_timestamps?.length ?? 0;
  const pauseHint = pb && pauseCount > 0
    ? `M:${pb.micro ?? 0} · E:${pb.emphasis ?? 0} · T:${pb.transition ?? 0} · R:${pb.reflection ?? 0}`
    : "Micro · Emphasis · Transition · Reflection";
  const visualMetrics = analysis.visual_metrics;
  const visualPresenceValue =
    visualMetrics && visualMetrics.eye_contact_pct != null && visualMetrics.posture_score != null
      ? `${Math.round((Number(visualMetrics.eye_contact_pct) + Number(visualMetrics.posture_score)) / 2)}%`
      : hasAnalysisData && !isVideo
        ? "Audio"
        : "0%";

  const telemetryCards = [
    {
      label: "Speaking Pace",
      value: `${Math.round(analysis.wpm ?? 0)} WPM`,
      hint: "Sweet spot: 120–150 WPM",
      icon: Timer,
      accent: "#2563EB",
    },
    {
      label: "Filler Radar",
      value: `${fillerTotal}`,
      hint: "Watching um, uh, like & basically",
      icon: MessageSquareWarning,
      accent: fillerTotal > 3 ? "#EF4444" : "#2563EB",
    },
    {
      label: "Pause Tracker",
      value: `${pauseCount}`,
      hint: pauseHint,
      icon: Activity,
      accent: (pb?.extended ?? 0) > 0 ? "#EF4444" : "#2563EB",
    },
    {
      label: "Stage Presence",
      value: visualPresenceValue,
      hint: visualMetrics ? "Eye contact & posture poise" : "Drop .mp4 for video poise",
      icon: Eye,
      accent: "#1E293B",
    },
  ];

  return (
    <div className="animate-studio-in flex w-full flex-1 flex-col space-y-6 px-4 py-5 sm:px-6 lg:px-10 lg:py-7">
      {/* Compact Studio Welcome Header & Telemetry Strip */}
      <div className="no-print space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-[#2563EB]">
              Stage Check{user?.full_name ? ` · Welcome, ${user.full_name}` : ""}
            </p>
            <h2 className="font-display text-lg font-extrabold text-[#0F172A] sm:text-xl">
              Your Live Delivery Pulse
            </h2>
          </div>

          <span
            className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-semibold shadow-sm transition ${
              isAnalyzing
                ? "bg-[#F59E0B]/15 text-[#B45309]"
                : isRecording
                  ? "bg-[#EF4444]/15 text-[#DC2626]"
                  : hasAnalysisData
                    ? "bg-[#2563EB]/15 text-[#1D4ED8]"
                    : "bg-[#EFF6FF] text-[#1E40AF]"
            }`}
          >
            {isRecording || isPlaying ? (
              <span className="inline-flex h-3 items-end gap-0.5" aria-hidden="true">
                <span
                  className="h-3 w-0.5 rounded-full animate-eq-1"
                  style={{ backgroundColor: isRecording ? "#EF4444" : "#2563EB" }}
                />
                <span
                  className="h-3 w-0.5 rounded-full animate-eq-2"
                  style={{ backgroundColor: isRecording ? "#EF4444" : "#2563EB" }}
                />
                <span
                  className="h-3 w-0.5 rounded-full animate-eq-3"
                  style={{ backgroundColor: isRecording ? "#EF4444" : "#2563EB" }}
                />
              </span>
            ) : (
              <span
                className="h-2 w-2 rounded-full"
                style={{
                  backgroundColor: isAnalyzing
                    ? "#F59E0B"
                    : hasAnalysisData
                      ? "#2563EB"
                      : "#64748B",
                }}
              />
            )}
            {isAnalyzing
              ? "Crunching Your Take..."
              : isRecording
                ? "Mic is Hot — You're On!"
                : isPlaying
                  ? "Playing Your Take"
                  : hasAnalysisData
                    ? "Bravo! Breakdown Ready"
                    : "Stage Ready — Hit Record or Drop a Clip"}
          </span>
        </div>

        {/* 4-Card Live Telemetry Strip */}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {telemetryCards.map(({ label, value, hint, icon: Icon, accent }) => (
            <div
              key={label}
              className="group rounded-2xl border border-[#E2E8F0] bg-white px-3.5 py-3 shadow-card transition duration-200 hover:-translate-y-0.5 hover:border-[#2563EB]/35 hover:shadow-md"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569]">
                  {label}
                </span>
                <span
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg transition-transform duration-200 group-hover:scale-110 group-hover:-rotate-6"
                  style={{ backgroundColor: `${accent}18`, color: accent }}
                >
                  <Icon className="h-3.5 w-3.5" />
                </span>
              </div>
              <p className="mt-1.5 font-mono text-lg font-bold tabular-nums text-[#0F172A] sm:text-xl">
                {value}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-[#64748B]">{hint}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Error Alert Banner (only shown if upload/mic fails) */}
      {errorMessage && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-[#EF4444]/35 bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Two-Column Dashboard Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:gap-7">
        {/* Left Column: Charcoal Player & 60-Bar Pause-Aligned Waveform */}
        <div className="lg:col-span-6">
          <MediaPlayer
            mediaRef={mediaRef}
            mediaUrl={mediaUrl}
            fileName={mediaFileName}
            isVideo={isVideo}
            isPlaying={isPlaying}
            isRecording={isRecording}
            isAnalyzing={isAnalyzing}
            uploadProgress={uploadProgress}
            currentTime={currentTime}
            duration={duration}
            onTogglePlay={handleTogglePlay}
            onFileSelected={(file) => processAndAnalyzeMedia(file, file.name)}
            onToggleRecording={handleToggleRecording}
            onTimeUpdate={() => {
              if (mediaRef.current) {
                setCurrentTime(mediaRef.current.currentTime);
              }
            }}
            onLoadedMetadata={() => {
              if (mediaRef.current && Number.isFinite(mediaRef.current.duration)) {
                setDuration(mediaRef.current.duration);
              }
            }}
            onEnded={() => setIsPlaying(false)}
          />

          <WaveformVisualizer
            bars={displayedWaveformBars}
            pauseTimestamps={analysis.pause_timestamps}
            pauseBreakdown={analysis.pause_breakdown}
            currentTime={currentTime}
            duration={duration}
            onSeek={handleSeekToTimestamp}
          />
        </div>

        {/* Right Column: 3 Score Progress Bars & 8-Seat Virtual Audience Card */}
        <div className="flex flex-col justify-between lg:col-span-6">
          <ScoreBars scores={analysis.scores} />
          <VirtualAudienceCard
            reaction={analysis.audience_reaction}
            isPlaying={isPlaying}
            isAtLongPause={isAtLongPause}
          />
        </div>
      </div>

      {/* Detailed Coaching Breakdown: Delivery Coach Tip + Body Capture Tips */}
      {(() => {
        const rawSuggestion = analysis.suggestion || "";
        // Split structured coaching clauses like "Pacing (...): ... Pause Control: ..."
        const coachPoints = rawSuggestion
          .split(
            /(?=(?:Pacing\s*\([^)]*\)|Micro-pauses\s*\([^)]*\)|Emphasis & Transition\s*\([^)]*\)|Reflection \/ Question\s*\([^)]*\)|Pause Control|Filler Cleanup|Vocal Expressiveness\s*\([^)]*\)|Script Polish|Eye Contact\s*\([^)]*\)|Posture & Framing\s*\([^)]*\)|Hand Gestures\s*\([^)]*\)|Camera Setup Tip)\s*:)/g
          )
          .map((item) => item.trim())
          .filter(Boolean);

        const pauseSweetSpots = [
          { name: "Micro-pause", range: "0.5 – 1s", use: "Breathe between clauses & replace fillers", pill: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]" },
          { name: "Emphasis pause", range: "1.5 – 3s", use: "Before/after a key stat or punchline", pill: "bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]" },
          { name: "Transition pause", range: "2 – 4s", use: "Switching slides, topics, or stage spot", pill: "bg-[#F5F3FF] text-[#6D28D9] border-[#DDD6FE]" },
          { name: "Reflection / Question", range: "3 – 5s", use: "After rhetorical questions or dense charts", pill: "bg-[#FEF2F2] text-[#DC2626] border-[#FECACA]" },
        ];

        const defaultBodyTips = [
          "Eye Contact: Keep your gaze locked near the camera lens for 70%+ of your talk rather than reading slides.",
          "Posture & Framing: Keep shoulders level, chin parallel to the floor, and center your upper torso in the frame.",
          "Hand Gestures: Use deliberate open-palm gestures inside the chest-to-waist zone to emphasize key points.",
        ];
        const bodyTips =
          visualMetrics?.has_video && visualMetrics?.visual_tips?.length
            ? visualMetrics.visual_tips
            : visualMetrics?.has_video && visualMetrics?.suggestion_tip
              ? [visualMetrics.suggestion_tip]
              : defaultBodyTips;

        return (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:gap-7">
            {/* Left Card: Detailed Delivery Coach Tip */}
            <div className="animate-studio-pop rounded-2xl border border-[#BFDBFE] border-l-4 border-l-[#EF4444] bg-[#EFF6FF] p-5 shadow-card lg:col-span-6">
              <div className="mb-3 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#EF4444]/12 text-[#EF4444]">
                    <Lightbulb className="h-4 w-4 animate-studio-float" />
                  </span>
                  <div>
                    <h3 className="font-display text-sm font-extrabold text-[#EF4444] sm:text-base">
                      Coach Tip &amp; Delivery Breakdown
                    </h3>
                    <p className="text-[11px] text-[#475569]">
                      Actionable voice, pacing &amp; fluency guidance
                    </p>
                  </div>
                </div>
              </div>

              <ul className="space-y-2.5 text-sm leading-relaxed text-[#0F172A]">
                {coachPoints.map((point, idx) => {
                  const colonIdx = point.indexOf(":");
                  const hasHeading = colonIdx > 0 && colonIdx < 36;
                  return (
                    <li
                      key={idx}
                      className="flex items-start gap-2 rounded-xl border border-[#DBEAFE] bg-white/85 px-3.5 py-2.5"
                    >
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#2563EB]" />
                      <span>
                        {hasHeading ? (
                          <>
                            <strong className="font-bold text-[#1E293B]">
                              {point.slice(0, colonIdx + 1)}
                            </strong>
                            {point.slice(colonIdx + 1)}
                          </>
                        ) : (
                          point
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>

              {/* 4-Pause Sweet-Spot Reference Strip */}
              <div className="mt-3.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {pauseSweetSpots.map((ps) => (
                  <div
                    key={ps.name}
                    className={`rounded-xl border px-3 py-2 text-xs ${ps.pill}`}
                  >
                    <div className="flex items-center justify-between font-bold">
                      <span>{ps.name}</span>
                      <span className="font-mono">{ps.range}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] opacity-90">{ps.use}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Right Card: Body Capture Metrics & Stage Presence Tips */}
            <div className="animate-studio-pop rounded-2xl border border-[#E2E8F0] border-l-4 border-l-[#2563EB] bg-white p-5 shadow-card lg:col-span-6">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#2563EB]/12 text-[#2563EB]">
                    <Camera className="h-4 w-4" />
                  </span>
                  <div>
                    <h3 className="font-display text-sm font-extrabold text-[#0F172A] sm:text-base">
                      Body Capture &amp; Stage Presence
                    </h3>
                    <p className="text-[11px] text-[#475569]">
                      {visualMetrics?.has_video
                        ? `Analyzed ${visualMetrics.frames_analyzed || 0} frames (${visualMetrics.backend || "opencv"})`
                        : "Upload .mp4 or .webm for live eye contact, posture & gesture tips"}
                    </p>
                  </div>
                </div>

                {visualMetrics?.has_video && (
                  <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px] font-bold tabular-nums">
                    <span className="rounded-full bg-[#EFF6FF] px-2.5 py-0.5 text-[#1D4ED8]">
                      Eye {Math.round(visualMetrics.eye_contact_pct ?? 0)}%
                    </span>
                    <span className="rounded-full bg-[#EFF6FF] px-2.5 py-0.5 text-[#1D4ED8]">
                      Posture {Math.round(visualMetrics.posture_score ?? 0)}
                    </span>
                    <span className="rounded-full bg-[#FEF2F2] px-2.5 py-0.5 text-[#DC2626]">
                      Gestures {Math.round(visualMetrics.gesture_activity ?? 0)}
                    </span>
                  </div>
                )}
              </div>

              <ul className="space-y-2.5 text-sm leading-relaxed text-[#0F172A]">
                {bodyTips.map((tip, idx) => {
                  const colonIdx = tip.indexOf(":");
                  const hasHeading = colonIdx > 0 && colonIdx < 36;
                  return (
                    <li
                      key={idx}
                      className="flex items-start gap-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5"
                    >
                      <Eye className="mt-0.5 h-4 w-4 shrink-0 text-[#EF4444]" />
                      <span>
                        {hasHeading ? (
                          <>
                            <strong className="font-bold text-[#1E293B]">
                              {tip.slice(0, colonIdx + 1)}
                            </strong>
                            {tip.slice(colonIdx + 1)}
                          </>
                        ) : (
                          tip
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>
        );
      })()}

      {/* Step 3.1 & 3.3: Script Enhancement, AI Practice Coach & Before/After Report Tabs */}
      <ScriptCoachTabs
        analysis={analysis}
        attempt1={attempt1}
        attempt2={attempt2}
      />
    </div>
  );
}
