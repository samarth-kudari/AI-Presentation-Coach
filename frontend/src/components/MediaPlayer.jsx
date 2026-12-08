import React, { useRef, useState } from "react";
import { Film, Loader2, Mic, Pause, Play, Square, Upload } from "lucide-react";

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
 * Charcoal video/audio player with Upload Recording (.mp4/.webm/.wav),
 * drag-and-drop file dropzone, and browser-native Record Live controls.
 *
 * Beginner tip: `mediaRef` is passed down from Dashboard so both this player and
 * the 60-bar WaveformVisualizer control the exact same HTML5 `<video>` or `<audio>`
 * DOM element.
 */
export default function MediaPlayer({
  mediaRef,
  mediaUrl,
  fileName = "",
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
  const [isDraggingFile, setIsDraggingFile] = useState(false);

  const progressPct =
    duration > 0 ? Math.min(100, Math.max(0, (currentTime / duration) * 100)) : 0;

  const handleFileChange = (event) => {
    const selectedFile = event.target.files?.[0];
    if (selectedFile) {
      onFileSelected(selectedFile);
      // Reset input value so selecting the same file again still triggers onChange
      event.target.value = "";
    }
  };

  const handleDragOver = (event) => {
    event.preventDefault();
    if (!isAnalyzing && !isRecording) {
      setIsDraggingFile(true);
    }
  };

  const handleDragLeave = (event) => {
    event.preventDefault();
    setIsDraggingFile(false);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDraggingFile(false);
    if (isAnalyzing || isRecording) return;
    const droppedFile = event.dataTransfer?.files?.[0];
    if (droppedFile) {
      onFileSelected(droppedFile);
    }
  };

  return (
    <div
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`relative flex h-64 w-full flex-col justify-between overflow-hidden rounded-2xl border bg-[#242424] p-4 text-white shadow-card transition ${
        isDraggingFile
          ? "border-2 border-dashed border-[#E4E9D3] ring-4 ring-[#6F7D50]/35"
          : "border-[#383838]"
      }`}
    >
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
          className="absolute inset-0 h-full w-full object-cover opacity-85"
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

      {/* Subtle studio vignette over media */}
      <div
        className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/55 via-transparent to-black/65"
        aria-hidden="true"
      />

      {/* Drag-and-drop highlight overlay */}
      {isDraggingFile && (
        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 bg-[#242424]/90 backdrop-blur-sm">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#6F7D50] text-white">
            <Upload className="h-6 w-6" />
          </div>
          <p className="text-sm font-semibold text-[#FAFBF6]">
            Drop your .mp4, .webm, or .wav recording
          </p>
          <p className="text-xs text-[#E4E9D3]">Analysis begins automatically</p>
        </div>
      )}

      {/* Top Action Strip: Upload Recording & Record Live */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isAnalyzing || isRecording}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#6F7D50] px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-[#5e6b43] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E4E9D3] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload Recording
          </button>

          <button
            type="button"
            disabled={isAnalyzing}
            onClick={onToggleRecording}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E4E9D3] disabled:cursor-not-allowed disabled:opacity-50 ${
              isRecording
                ? "bg-[#A8381B] shadow-sm hover:bg-[#8e2f16]"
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

        {/* Live tabular time readout */}
        <span className="rounded-md border border-white/10 bg-black/50 px-2.5 py-0.5 font-mono text-xs tabular-nums text-white/90">
          {formatTime(currentTime)} / {formatTime(duration)}
        </span>
      </div>

      {/* Centered White Play / Pause Triangle Button */}
      <div className="relative z-10 flex flex-1 items-center justify-center">
        {isAnalyzing ? (
          <div className="flex flex-col items-center gap-2 rounded-2xl border border-white/15 bg-black/65 px-5 py-3.5 text-center backdrop-blur-sm">
            <Loader2 className="h-8 w-8 animate-spin text-[#E4E9D3]" />
            <span className="text-xs font-semibold text-[#FAFBF6]">
              Analyzing with AssemblyAI &amp; ML models...
            </span>
          </div>
        ) : (
          <button
            type="button"
            onClick={onTogglePlay}
            aria-label={isPlaying ? "Pause recording" : "Play recording"}
            className="group flex h-16 w-16 items-center justify-center rounded-full border border-white/25 bg-white/15 shadow-lg backdrop-blur-sm transition hover:scale-105 hover:bg-white/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E4E9D3]"
          >
            {isPlaying ? (
              <Pause className="h-8 w-8 fill-white text-white" />
            ) : (
              <Play className="ml-1 h-8 w-8 fill-white text-white" />
            )}
          </button>
        )}
      </div>

      {/* Bottom Status Strip & Thin Live Progress Track */}
      <div className="relative z-10 flex items-center justify-between gap-2 pb-1">
        <span className="inline-flex items-center gap-1.5 truncate text-xs font-medium tracking-wide text-white/95 sm:text-sm">
          <Film className="h-3.5 w-3.5 shrink-0 text-[#E4E9D3]" />
          <span className="truncate">{fileName || "Your recording"}</span>
        </span>
        {isRecording ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#A8381B]/90 px-2.5 py-0.5 text-[11px] font-semibold text-white">
            <span className="h-2 w-2 rounded-full bg-[#FAFBF6]" />
            Live Mic
          </span>
        ) : !mediaUrl ? (
          <span className="hidden rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-[#E4E9D3] sm:inline-flex">
            Drop .mp4 / .wav to start
          </span>
        ) : null}
      </div>

      {/* Thin playback progress bar pinned to the bottom edge */}
      <div
        className="absolute inset-x-0 bottom-0 z-10 h-1 bg-white/10"
        aria-hidden="true"
      >
        <div
          className="h-full bg-[#6F7D50] transition-[width] duration-100"
          style={{ width: `${progressPct}%` }}
        />
      </div>
    </div>
  );
}
