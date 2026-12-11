import React, { useRef, useState } from "react";

/**
 * Formats seconds (e.g., 75.4) into "1:15" to match the MediaPlayer timeline.
 */
function formatStamp(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

/**
 * 60-bar vertical audio waveform visualizer with accurate envelope heights,
 * click-and-drag timeline scrubbing, pause jump chips, and a pixel-aligned playhead.
 *
 * - Cobalt blue (#2563EB) bars = speech envelope
 * - Coral red (#EF4444) bars = long pauses (> 1.2s detected by AssemblyAI / VAD)
 */
export default function WaveformVisualizer({
  bars = [],
  pauseTimestamps = [],
  currentTime = 0,
  duration = 0,
  onSeek,
}) {
  const [hoveredBar, setHoveredBar] = useState(null);
  const [isScrubbing, setIsScrubbing] = useState(false);
  const trackRef = useRef(null);

  const hasAudio = duration > 0;
  const progressPct = hasAudio
    ? Math.min(100, Math.max(0, (currentTime / duration) * 100))
    : 0;

  const seekFromClientX = (clientX) => {
    if (!hasAudio || !trackRef.current) return;
    const rect = trackRef.current.getBoundingClientRect();
    if (rect.width <= 0) return;
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    onSeek?.(Number((ratio * duration).toFixed(2)));
  };

  return (
    <div className="mt-4 rounded-2xl border border-[#E2E8F0] bg-white p-3.5 shadow-card">
      {/* Compact studio header + live hover timestamp & energy readout */}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-3 font-medium text-[#475569]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#2563EB]" />
            Speech
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#EF4444]" />
            Long pause (&gt;1.2s)
          </span>
        </div>

        {hasAudio && hoveredBar ? (
          <span
            className={`animate-studio-pop rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums ${
              hoveredBar.is_long_pause
                ? "bg-[#EF4444]/15 text-[#DC2626]"
                : "bg-[#2563EB]/15 text-[#1D4ED8]"
            }`}
          >
            {formatStamp(hoveredBar.timestamp ?? 0)} ·{" "}
            {Math.round((hoveredBar.amplitude ?? 0) * 100)}% energy ·{" "}
            {hoveredBar.is_long_pause ? "Long Pause" : "Speech"}
          </span>
        ) : (
          <span className="text-[#64748B]">
            {hasAudio
              ? `${formatStamp(currentTime)} / ${formatStamp(duration)} · Click or drag to seek`
              : "Your voice wave will dance here"}
          </span>
        )}
      </div>

      {/* Padded wrapper + exact inner bar track so playhead aligns 1:1 with Bar 0..59 */}
      <div className="rounded-xl bg-[#F1F5F9] px-3 py-2.5">
        <div
          ref={trackRef}
          className={`relative flex h-24 w-full select-none items-end justify-between ${
            bars.length > 90 ? "gap-[1px]" : "gap-[3px]"
          } ${hasAudio ? "cursor-pointer" : "cursor-default"}`}
          role="region"
          aria-label="Audio waveform visualizer"
          onMouseLeave={() => {
            setHoveredBar(null);
            setIsScrubbing(false);
          }}
          onPointerDown={(e) => {
            if (!hasAudio) return;
            setIsScrubbing(true);
            seekFromClientX(e.clientX);
          }}
          onPointerMove={(e) => {
            if (isScrubbing && hasAudio) {
              seekFromClientX(e.clientX);
            }
          }}
          onPointerUp={() => setIsScrubbing(false)}
        >
          {/* Pixel-accurate vertical playhead inside the exact bar track */}
          {hasAudio && (
            <div
              className="pointer-events-none absolute bottom-0 top-0 z-10 w-[2px] rounded-full bg-[#0F172A]/90 transition-[left] duration-75"
              style={{ left: `calc(${progressPct}% - 1px)` }}
            >
              <span className="absolute -left-[3px] -top-1 h-2 w-2 rounded-full bg-[#0F172A]" />
            </div>
          )}

          {bars.map((bar, index) => {
            // Allow quiet dips & pauses to visibly drop to 6% while strong speech hits 100%
            const heightPct = hasAudio
              ? Math.max(6, Math.min(100, Math.round((bar.amplitude ?? 0.15) * 100)))
              : 16;
            const isPause = Boolean(bar.is_long_pause);
            const barPassed = hasAudio && (bar.timestamp ?? 0) <= currentTime;

            return (
              <button
                key={index}
                type="button"
                disabled={!hasAudio}
                onClick={(e) => {
                  e.stopPropagation();
                  if (hasAudio) onSeek?.(bar.timestamp ?? 0);
                }}
                onMouseEnter={() => hasAudio && setHoveredBar(bar)}
                onFocus={() => hasAudio && setHoveredBar(bar)}
                title={
                  !hasAudio
                    ? "Upload or record audio to inspect waveform"
                    : isPause
                      ? `${formatStamp(bar.timestamp ?? 0)} — Long pause (>1.2s) • Click to jump`
                      : `${formatStamp(bar.timestamp ?? 0)} — ${Math.round((bar.amplitude ?? 0) * 100)}% energy • Click to jump`
                }
                aria-label={`Jump to ${formatStamp(bar.timestamp ?? 0)}`}
                style={{ height: `${heightPct}%` }}
                className={`flex-1 origin-bottom rounded-full transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                  bars.length > 90 ? "min-w-[1px]" : "min-w-[2px]"
                } ${
                  !hasAudio
                    ? "cursor-default bg-[#94A3B8]/40"
                    : isPause
                      ? "bg-[#EF4444] hover:scale-y-110 hover:brightness-110"
                      : barPassed
                        ? "bg-[#2563EB] hover:scale-y-110"
                        : "bg-[#2563EB]/60 hover:scale-y-110 hover:bg-[#2563EB]"
                }`}
              />
            );
          })}
        </div>

        {/* Clean 5-point timeline ruler synced to recording duration */}
        {hasAudio && (
          <div className="mt-1.5 flex items-center justify-between font-mono text-[10px] tabular-nums text-[#64748B]">
            <span>0:00</span>
            <span>{formatStamp(duration * 0.25)}</span>
            <span>{formatStamp(duration * 0.5)}</span>
            <span>{formatStamp(duration * 0.75)}</span>
            <span>{formatStamp(duration)}</span>
          </div>
        )}
      </div>

      {/* Quick-jump badges for detected long pauses (>1.2s) */}
      {hasAudio && pauseTimestamps.length > 0 && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-[#DC2626]">Jump to pause:</span>
          {pauseTimestamps.slice(0, 6).map(([pStart, pEnd], idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => onSeek?.(pStart)}
              className="rounded-full border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-[#DC2626] transition hover:bg-[#FEE2E2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#EF4444]"
            >
              {formatStamp(pStart)} ({Math.max(0.1, pEnd - pStart).toFixed(1)}s)
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
