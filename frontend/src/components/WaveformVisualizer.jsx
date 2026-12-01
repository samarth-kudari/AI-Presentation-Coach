import React from "react";

/**
 * 60-bar vertical audio waveform visualizer with interactive click-to-seek
 * and a live playback playhead.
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
  duration = 12,
  onSeek,
}) {
  const safeDuration = duration > 0 ? duration : 12;
  const progressPct = Math.min(100, Math.max(0, (currentTime / safeDuration) * 100));

  return (
    <div className="mt-4">
      <div
        className="relative flex h-24 w-full items-end justify-between gap-[3px] rounded-xl bg-[#F2F4EA] px-3 py-3"
        role="region"
        aria-label="Audio waveform visualizer"
      >
        {/* Subtle vertical playhead tracking currentTime across all 60 bars */}
        <div
          className="pointer-events-none absolute bottom-2 top-2 z-10 w-[2px] rounded-full bg-[#242424]/75 transition-[left] duration-75"
          style={{ left: `calc(${progressPct}% - 1px)` }}
        />

        {bars.map((bar, index) => {
          // Ensure even quiet pause bars stay clearly visible & clickable
          const heightPct = Math.max(14, Math.min(100, Math.round((bar.amplitude ?? 0.2) * 100)));
          const isPause = Boolean(bar.is_long_pause);
          const barPassed = (bar.timestamp ?? 0) <= currentTime;

          return (
            <button
              key={index}
              type="button"
              onClick={() => onSeek?.(bar.timestamp ?? 0)}
              title={
                isPause
                  ? `${bar.timestamp?.toFixed(1)}s — Long pause (>1.2s) • Click to jump`
                  : `${bar.timestamp?.toFixed(1)}s — Click to jump`
              }
              aria-label={`Jump to ${bar.timestamp?.toFixed(1)} seconds`}
              style={{ height: `${heightPct}%` }}
              className={`min-w-[2px] flex-1 rounded-full transition-all duration-150 hover:opacity-100 focus:outline-none ${
                isPause
                  ? "bg-[#A8381B] hover:brightness-110"
                  : barPassed
                    ? "bg-[#6F7D50]"
                    : "bg-[#6F7D50]/75 hover:bg-[#6F7D50]"
              }`}
            />
          );
        })}
      </div>

      <p className="mt-2 text-center text-xs italic text-[#736B55]">
        Live pace and pitch (highlighted: long pause)
      </p>
    </div>
  );
}
