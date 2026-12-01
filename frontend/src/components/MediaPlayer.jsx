import React, { useRef } from "react";
import { Loader2, Mic, Pause, Play, Square, Upload } from "lucide-react";

/**
 * Formats seconds (e.g., 65.4) into "1:05" for the player timestamp readout.
 */
function formatTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

/**
 * Charcoal video/audio player with Upload Recording (.mp4/.webm/.wav) and
 * browser-native Record Live (MediaRecorder API) controls.
 *
 * Beginner tip: `mediaRef` is passed down from Dashboard so both this player and
 * the 60-bar WaveformVisualizer control the exact same HTML5 `<video>` or `<audio>`
 * DOM element.
 */
export default function MediaPlayer({
  mediaRef,
  mediaUrl,
  isVideo,
  isPlaying,
  isRecording,
  isAnalyzing,
  currentTime,
  duration,
  onTogglePlay,
  onFileSelected,
  onToggleRecording,
  onTimeUpdate,
  onLoadedMetadata,
  onEnded,
}) {
  const fileInputRef = useRef(null);

  const handleFileChange = (event) => {
    const selectedFile = event.target.files?.[0];
    if (selectedFile) {
      onFileSelected(selectedFile);
      // Reset input value so selecting the same file again still triggers onChange
      event.target.value = "";
    }
  };

  return (
    <div className="relative flex h-64 w-full flex-col justify-between overflow-hidden rounded-2xl bg-[#242424] p-4 text-white shadow-sm">
      {/* Hidden native file picker restricted to approved formats */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".mp4,.webm,.wav,audio/wav,video/mp4,video/webm,audio/webm"
        onChange={handleFileChange}
        className="hidden"
      />

      {/* Underlying HTML5 media element: <video> for .mp4/.webm video, <audio> for .wav */}
      {mediaUrl && isVideo && (
        <video
          ref={mediaRef}
          src={mediaUrl}
          onTimeUpdate={onTimeUpdate}
          onLoadedMetadata={onLoadedMetadata}
          onEnded={onEnded}
          playsInline
          className="absolute inset-0 h-full w-full object-cover opacity-80"
        />
      )}
      {mediaUrl && !isVideo && (
        <audio
          ref={mediaRef}
          src={mediaUrl}
          onTimeUpdate={onTimeUpdate}
          onLoadedMetadata={onLoadedMetadata}
          onEnded={onEnded}
        />
      )}

      {/* Top Action Strip: Upload Recording & Record Live */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isAnalyzing || isRecording}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#6F7D50] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#5e6b43] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload Recording
          </button>

          <button
            type="button"
            disabled={isAnalyzing}
            onClick={onToggleRecording}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white transition disabled:cursor-not-allowed disabled:opacity-50 ${
              isRecording
                ? "animate-pulse bg-[#A8381B] hover:bg-[#8e2f16]"
                : "bg-white/15 hover:bg-white/25"
            }`}
          >
            {isRecording ? (
              <>
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop Recording
              </>
            ) : (
              <>
                <Mic className="h-3.5 w-3.5" />
                Record Live
              </>
            )}
          </button>
        </div>

        {/* Live time readout */}
        <span className="rounded-md bg-black/40 px-2 py-0.5 font-mono text-xs text-white/85">
          {formatTime(currentTime)} / {formatTime(duration)}
        </span>
      </div>

      {/* Centered White Play / Pause Triangle Button */}
      <div className="relative z-10 flex flex-1 items-center justify-center">
        {isAnalyzing ? (
          <div className="flex flex-col items-center gap-2 rounded-xl bg-black/55 px-4 py-3 text-center">
            <Loader2 className="h-8 w-8 animate-spin text-[#E4E9D3]" />
            <span className="text-xs font-medium text-[#FAFBF6]">
              Analyzing with AssemblyAI &amp; ML models...
            </span>
          </div>
        ) : (
          <button
            type="button"
            onClick={onTogglePlay}
            aria-label={isPlaying ? "Pause recording" : "Play recording"}
            className="group flex h-16 w-16 items-center justify-center rounded-full bg-white/10 transition hover:scale-105 hover:bg-white/20 focus:outline-none focus:ring-2 focus:ring-[#E4E9D3]"
          >
            {isPlaying ? (
              <Pause className="h-9 w-9 fill-white text-white" />
            ) : (
              <Play className="ml-1 h-9 w-9 fill-white text-white" />
            )}
          </button>
        )}
      </div>

      {/* White bottom label matching the Dashboard Concept mockup */}
      <div className="relative z-10 flex items-center justify-between">
        <span className="text-sm font-medium tracking-wide text-white/95">
          Your recording
        </span>
        {isRecording && (
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#E4E9D3]">
            <span className="h-2 w-2 rounded-full bg-[#A8381B]" />
            Recording mic...
          </span>
        )}
      </div>
    </div>
  );
}
