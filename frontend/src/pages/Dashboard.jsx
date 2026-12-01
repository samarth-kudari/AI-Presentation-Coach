import React, { useEffect, useRef, useState } from "react";
import { AlertCircle } from "lucide-react";

import MediaPlayer from "../components/MediaPlayer.jsx";
import ScoreBars from "../components/ScoreBars.jsx";
import ScriptCoachTabs from "../components/ScriptCoachTabs.jsx";
import VirtualAudienceCard from "../components/VirtualAudienceCard.jsx";
import WaveformVisualizer from "../components/WaveformVisualizer.jsx";
import { analyzeRecording, PREVIEW_ANALYSIS } from "../services/api.js";

/**
 * Main two-column Dashboard view matching our Dashboard Concept mockup.
 *
 * Beginner guide to how state works here:
 * - `analysis`: Holds scores, 60 waveform bars, 8 audience states, and the coaching
 *   suggestion. Starts with `PREVIEW_ANALYSIS` so the dashboard looks complete right away.
 * - `mediaRef`: A React ref pointing directly to the HTML5 <video> or <audio> element
 *   so clicking a waveform bar can set `mediaRef.current.currentTime` immediately.
 * - `mediaRecorderRef`: Manages live microphone recording via the browser MediaRecorder API.
 */
export default function Dashboard() {
  // Dashboard data state (pre-loaded with preview values on initial render)
  const [analysis, setAnalysis] = useState(PREVIEW_ANALYSIS);
  // Track Attempt 1 (initial real recording) vs Attempt 2 (latest re-recording) for Step 3.3 Report
  const [attempt1, setAttempt1] = useState({ ...PREVIEW_ANALYSIS, isPreviewBaseline: true });
  const [attempt2, setAttempt2] = useState(null);

  // Media playback state
  const [mediaUrl, setMediaUrl] = useState(null);
  const [isVideo, setIsVideo] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(PREVIEW_ANALYSIS.previewDurationSec);

  // Upload & recording status state
  const [isRecording, setIsRecording] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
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

    // Create a local browser URL so the user can immediately play their clip
    const nextUrl = URL.createObjectURL(fileOrBlob);
    const lowerName = filename.toLowerCase();
    const mime = (fileOrBlob.type || "").toLowerCase();
    const treatAsVideo = mime.startsWith("video/") || lowerName.endsWith(".mp4");

    setMediaUrl(nextUrl);
    setIsVideo(treatAsVideo);
    setIsAnalyzing(true);

    try {
      const apiResult = await analyzeRecording(fileOrBlob, filename);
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
          "Could not reach the backend at http://127.0.0.1:8000. Make sure Uvicorn is running."
      );
    } finally {
      setIsAnalyzing(false);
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

  // Check whether the playback cursor is currently inside a terracotta-red long pause (>1.2s)
  const barStep = duration > 0 ? duration / Math.max(1, analysis.waveform_bars?.length || 60) : 0.25;
  const isAtLongPause =
    (analysis.pause_timestamps || []).some(
      ([pStart, pEnd]) => currentTime >= pStart && currentTime <= pEnd
    ) ||
    (analysis.waveform_bars || []).some(
      (bar) => bar.is_long_pause && Math.abs((bar.timestamp ?? 0) - currentTime) <= barStep * 0.6
    );

  return (
    <div className="space-y-6 p-6 sm:p-8">
      {/* Error Alert Banner (only shown if upload/mic fails) */}
      {errorMessage && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-[#A8381B]/30 bg-[#A8381B]/10 px-4 py-3 text-sm text-[#A8381B]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Two-Column Dashboard Grid */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Left Column: Charcoal Player & 60-Bar Pause-Aligned Waveform */}
        <div className="lg:col-span-6">
          <MediaPlayer
            mediaRef={mediaRef}
            mediaUrl={mediaUrl}
            isVideo={isVideo}
            isPlaying={isPlaying}
            isRecording={isRecording}
            isAnalyzing={isAnalyzing}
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
            bars={analysis.waveform_bars}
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

      {/* Bottom Full-Width Coaching Suggestion Banner */}
      <div className="rounded-xl bg-[#E4E9D3] px-5 py-3.5 text-sm leading-relaxed text-[#242424] sm:text-base">
        <span className="font-bold text-[#A8381B]">Suggestion: </span>
        <span>{analysis.suggestion}</span>
      </div>

      {/* Step 3.1 & 3.3: Script Enhancement, AI Practice Coach & Before/After Report Tabs */}
      <ScriptCoachTabs
        analysis={analysis}
        attempt1={attempt1}
        attempt2={attempt2}
      />
    </div>
  );
}
