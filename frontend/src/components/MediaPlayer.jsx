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
  uploadProgress = null,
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
      className={`relative flex h-64 w-full flex-col justify-between overflow-hidden rounded-2xl border bg-[#0F172A] p-4 text-white shadow-card transition sm:h-72 lg:h-80 ${
        isDraggingFile
          ? "border-2 border-dashed border-[#60A5FA] ring-4 ring-[#2563EB]/35"
          : "border-[#1E293B]"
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
        className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#0F172A]/60 via-transparent to-[#0F172A]/75"
        aria-hidden="true"
      />

      {/* Drag-and-drop highlight overlay */}
      {isDraggingFile && (
        <div className="animate-studio-pop absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 bg-[#0F172A]/90 backdrop-blur-sm">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#2563EB] text-white animate-studio-float">
            <Upload className="h-6 w-6" />
          </div>
          <p className="text-sm font-bold text-[#F8FAFC]">
            Drop your take right here!
          </p>
          <p className="text-xs text-[#BFDBFE]">.mp4, .webm, or .wav — we&apos;ll analyze it instantly</p>
        </div>
      )}

      {/* Top Action Strip: Upload Recording & Record Live */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isAnalyzing || isRecording}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-[#1D4ED8] active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#DBEAFE] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload Take
          </button>

          <button
            type="button"
            disabled={isAnalyzing}
            onClick={onToggleRecording}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-white transition active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#DBEAFE] disabled:cursor-not-allowed disabled:opacity-50 ${
              isRecording
                ? "bg-[#EF4444] shadow-sm hover:bg-[#DC2626]"
                : "bg-white/15 hover:bg-white/25"
            }`}
          >
            {isRecording ? (
              <>
                <Square className="h-3.5 w-3.5 fill-current" />
                Wrap Recording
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
        <span className="rounded-md border border-white/15 bg-black/50 px-2.5 py-0.5 font-mono text-xs tabular-nums text-white/95">
          {formatTime(currentTime)} / {formatTime(duration)}
        </span>
      </div>

      {/* Centered White Play / Pause Triangle Button with Subtle Stage Ring */}
      <div className="relative z-10 flex flex-1 items-center justify-center">
        {isAnalyzing ? (
          <div className="animate-studio-pop flex w-64 flex-col items-center gap-2 rounded-2xl border border-white/15 bg-black/75 px-5 py-3.5 text-center backdrop-blur-sm">
            <Loader2 className="h-7 w-7 animate-spin text-[#60A5FA]" />
            {uploadProgress && uploadProgress.pct < 100 ? (
              <>
                <span className="text-xs font-semibold text-[#F8FAFC]">
                  Uploading: {uploadProgress.pct}% ({uploadProgress.loadedMb} / {uploadProgress.totalMb} MB)
                </span>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/15">
                  <div
                    className="h-full rounded-full bg-[#2563EB] transition-[width] duration-200"
                    style={{ width: `${uploadProgress.pct}%` }}
                  />
                </div>
              </>
            ) : (
              <span className="text-xs font-semibold text-[#F8FAFC]">
                Listening closely &amp; scoring your vibe...
              </span>
            )}
          </div>
        ) : (
          <div className="relative flex items-center justify-center">
            {(mediaUrl || isRecording) && (
              <span
                aria-hidden="true"
                className={`animate-stage-ping pointer-events-none absolute h-16 w-16 rounded-full ${
                  isRecording ? "bg-[#EF4444]/40" : "bg-[#2563EB]/40"
                }`}
              />
            )}
            <button
              type="button"
              onClick={onTogglePlay}
              aria-label={isPlaying ? "Pause recording" : "Play recording"}
              className="group relative flex h-16 w-16 items-center justify-center rounded-full border border-[#60A5FA]/50 bg-[#2563EB]/25 shadow-lg backdrop-blur-sm transition hover:scale-110 hover:bg-[#2563EB]/45 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#DBEAFE]"
            >
              {isPlaying ? (
                <Pause className="h-8 w-8 fill-white text-white" />
              ) : (
                <Play className="ml-1 h-8 w-8 fill-white text-white transition-transform group-hover:scale-105" />
              )}
            </button>
          </div>
        )}
      </div>

      {/* Bottom Status Strip & Live Animated Equalizer */}
      <div className="relative z-10 flex items-center justify-between gap-2 pb-1">
        <span className="inline-flex items-center gap-2 truncate text-xs font-medium tracking-wide text-white/95 sm:text-sm">
          {isPlaying || isRecording ? (
            <span className="inline-flex h-3.5 items-end gap-0.5" aria-hidden="true">
              <span className="h-3.5 w-0.5 rounded-full bg-[#60A5FA] animate-eq-1" />
              <span className="h-3.5 w-0.5 rounded-full bg-[#EF4444] animate-eq-2" />
              <span className="h-3.5 w-0.5 rounded-full bg-[#60A5FA] animate-eq-3" />
            </span>
          ) : (
            <Film className="h-3.5 w-3.5 shrink-0 text-[#93C5FD]" />
          )}
          <span className="truncate">{fileName || "Your stage take"}</span>
        </span>
        {isRecording ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#EF4444] px-2.5 py-0.5 text-[11px] font-semibold text-white">
            <span className="h-2 w-2 rounded-full bg-white" />
            On Air
          </span>
        ) : !mediaUrl ? (
          <span className="hidden rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-[#DBEAFE] sm:inline-flex">
            Drop .mp4 / .wav or tap Record
          </span>
        ) : null}
      </div>

      {/* Thin playback progress bar pinned to the bottom edge */}
      <div
        className="absolute inset-x-0 bottom-0 z-10 h-1 bg-white/15"
        aria-hidden="true"
      >
        <div
          className="h-full bg-[#2563EB] transition-[width] duration-100"
          style={{ width: `${progressPct}%` }}
        />
      </div>
    </div>
  );
}
