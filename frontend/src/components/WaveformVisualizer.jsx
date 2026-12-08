import React, { useState } from "react";

/**
 * 60-bar vertical audio waveform visualizer with interactive click-to-seek,
 * hover timestamp inspection, and a live playback playhead.
 *
 * - Olive green (#6F7D50) bars = normal speech segments
 * - Terracotta red (#A8381B) bars = long pauses (> 1.2s detected by AssemblyAI / VAD)
 *
 * Beginner tip: Clicking any bar reads `bar.timestamp` (in seconds) and calls
 * `onSeek(bar.timestamp)`, which updates `mediaRef.current.currentTime` directly.
 */
export default function WaveformVisualizer({
  bars = [],
  currentTime = 0,
  duration = 0,
  onSeek,
}) {
  const [hoveredBar, setHoveredBar] = useState(null);
  const hasAudio = duration > 0;
  const progressPct = hasAudio
    ? Math.min(100, Math.max(0, (currentTime / duration) * 100))
    : 0;

  return (
    <div className="mt-4 rounded-2xl border border-[#E2E8F0] bg-white p-3.5 shadow-card">
      {/* Compact studio header + live hover timestamp preview */}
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
            {hoveredBar.timestamp?.toFixed(1)}s ·{" "}
            {hoveredBar.is_long_pause ? "Long Pause Caught" : "Clean Flow"}
          </span>
        ) : (
          <span className="text-[#64748B]">
            {hasAudio ? "Click any bar to jump right there" : "Your voice wave will dance here"}
          </span>
        )}
      </div>

      <div
        className="relative flex h-24 w-full items-end justify-between gap-[3px] rounded-xl bg-[#F1F5F9] px-3 py-3"
        role="region"
        aria-label="Audio waveform visualizer"
        onMouseLeave={() => setHoveredBar(null)}
      >
        {/* Vertical playhead with top cap tracking currentTime across all 60 bars */}
        {hasAudio && (
          <div
            className="pointer-events-none absolute bottom-2 top-2 z-10 w-[2px] rounded-full bg-[#0F172A]/85 transition-[left] duration-75"
            style={{ left: `calc(${progressPct}% - 1px)` }}
          >
            <span className="absolute -left-[3px] -top-1 h-2 w-2 rounded-full bg-[#0F172A]" />
          </div>
        )}

        {bars.map((bar, index) => {
          // Ensure even quiet pause bars stay clearly visible & clickable
          const heightPct = hasAudio
            ? Math.max(14, Math.min(100, Math.round((bar.amplitude ?? 0.2) * 100)))
            : 16;
          const isPause = Boolean(bar.is_long_pause);
          const barPassed = hasAudio && (bar.timestamp ?? 0) <= currentTime;

          return (
            <button
              key={index}
              type="button"
              disabled={!hasAudio}
              onClick={() => hasAudio && onSeek?.(bar.timestamp ?? 0)}
              onMouseEnter={() => hasAudio && setHoveredBar(bar)}
              onFocus={() => hasAudio && setHoveredBar(bar)}
              title={
                !hasAudio
                  ? "Upload or record audio to inspect waveform"
                  : isPause
                    ? `${bar.timestamp?.toFixed(1)}s — Long pause (>1.2s) • Click to jump`
                    : `${bar.timestamp?.toFixed(1)}s — Click to jump`
              }
              aria-label={`Jump to ${bar.timestamp?.toFixed(1)} seconds`}
              style={{ height: `${heightPct}%` }}
              className={`min-w-[2px] flex-1 origin-bottom rounded-full transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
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
    </div>
  );
}
