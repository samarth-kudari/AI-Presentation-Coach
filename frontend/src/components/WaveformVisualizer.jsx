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

const PAUSE_STYLE = {
  micro: {
    color: "#F59E0B",
    short: "Micro (0.5–1s)",
    pill: "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309] hover:bg-[#FEF3C7]",
  },
  emphasis: {
    color: "#10B981",
    short: "Emphasis (1.5–3s)",
    pill: "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857] hover:bg-[#D1FAE5]",
  },
  transition: {
    color: "#7C3AED",
    short: "Transition (2–4s)",
    pill: "border-[#DDD6FE] bg-[#F5F3FF] text-[#6D28D9] hover:bg-[#EDE9FE]",
  },
  reflection: {
    color: "#EF4444",
    short: "Reflection (3–5s)",
    pill: "border-[#FECACA] bg-[#FEF2F2] text-[#DC2626] hover:bg-[#FEE2E2]",
  },
  extended: {
    color: "#B91C1C",
    short: "Extended (>5s)",
    pill: "border-[#FCA5A5] bg-[#FEF2F2] text-[#991B1B] hover:bg-[#FEE2E2]",
  },
};

/**
 * High-resolution vertical audio waveform visualizer with differentiated pause colors
 * (Micro, Emphasis, Transition, Reflection), click-and-drag scrubbing, and jump chips.
 */
export default function WaveformVisualizer({
  bars = [],
  pauseTimestamps = [],
  pauseBreakdown = null,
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

  const events =
    pauseBreakdown?.events?.length > 0
      ? pauseBreakdown.events
      : (pauseTimestamps || []).map(([start, end]) => {
          const dur = Number(Math.max(0.1, end - start).toFixed(2));
          const type = dur >= 3.4 ? "reflection" : dur >= 2.25 ? "transition" : "emphasis";
          return {
            type,
            label: PAUSE_STYLE[type].short,
            start,
            end,
            duration: dur,
          };
        });

  return (
    <div className="mt-4 rounded-2xl border border-[#E2E8F0] bg-white p-3.5 shadow-card">
      {/* Compact studio header + 4-pause legend + live hover timestamp */}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-2.5 font-medium text-[#475569]">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[#2563EB]" />
            Speech
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[#F59E0B]" />
            Micro (0.5–1s)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[#10B981]" />
            Emphasis (1.5–3s)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[#7C3AED]" />
            Transition (2–4s)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-[#EF4444]" />
            Reflection (3–5s)
          </span>
        </div>

        {hasAudio && hoveredBar ? (
          <span
            className="animate-studio-pop rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums"
            style={{
              backgroundColor: hoveredBar.pause_type
                ? `${(PAUSE_STYLE[hoveredBar.pause_type] || PAUSE_STYLE.reflection).color}20`
                : "#2563EB20",
              color: hoveredBar.pause_type
                ? (PAUSE_STYLE[hoveredBar.pause_type] || PAUSE_STYLE.reflection).color
                : "#1D4ED8",
            }}
          >
            {formatStamp(hoveredBar.timestamp ?? 0)} ·{" "}
            {Math.round((hoveredBar.amplitude ?? 0) * 100)}% ·{" "}
            {hoveredBar.pause_label ||
              (hoveredBar.is_long_pause ? "Long Pause (>1.2s)" : "Speech")}
          </span>
        ) : (
          <span className="text-[#64748B]">
            {hasAudio
              ? `${formatStamp(currentTime)} / ${formatStamp(duration)} · Click or drag to seek`
              : "Your voice wave will dance here"}
          </span>
        )}
      </div>

      {/* Padded wrapper + exact inner bar track so playhead aligns 1:1 with Bar 0..N */}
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
            const heightPct = hasAudio
              ? Math.max(6, Math.min(100, Math.round((bar.amplitude ?? 0.15) * 100)))
              : 16;
            const pType = bar.pause_type || (bar.is_long_pause ? "reflection" : null);
            const barPassed = hasAudio && (bar.timestamp ?? 0) <= currentTime;
            const barColor = !hasAudio
              ? "rgba(148, 163, 184, 0.4)"
              : pType && PAUSE_STYLE[pType]
                ? PAUSE_STYLE[pType].color
                : barPassed
                  ? "#2563EB"
                  : "rgba(37, 99, 235, 0.58)";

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
                    : pType && PAUSE_STYLE[pType]
                      ? `${formatStamp(bar.timestamp ?? 0)} — ${PAUSE_STYLE[pType].short} • Click to jump`
                      : `${formatStamp(bar.timestamp ?? 0)} — ${Math.round((bar.amplitude ?? 0) * 100)}% energy • Click to jump`
                }
                aria-label={`Jump to ${formatStamp(bar.timestamp ?? 0)}`}
                style={{ height: `${heightPct}%`, backgroundColor: barColor }}
                className={`flex-1 origin-bottom rounded-full transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                  bars.length > 90 ? "min-w-[1px]" : "min-w-[2px]"
                } ${hasAudio ? "hover:scale-y-110 hover:brightness-110" : "cursor-default"}`}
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

      {/* Typed Pause Breakdown Counts & Quick-Jump Chips */}
      {hasAudio && events.length > 0 && (
        <div className="mt-2.5 space-y-2">
          {pauseBreakdown && (
            <div className="flex flex-wrap items-center gap-2 text-[10px] font-bold uppercase tracking-wide text-[#475569]">
              <span className="rounded bg-[#FFFBEB] px-2 py-0.5 text-[#B45309]">
                Micro: {pauseBreakdown.micro ?? 0}
              </span>
              <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[#047857]">
                Emphasis: {pauseBreakdown.emphasis ?? 0}
              </span>
              <span className="rounded bg-[#F5F3FF] px-2 py-0.5 text-[#6D28D9]">
                Transition: {pauseBreakdown.transition ?? 0}
              </span>
              <span className="rounded bg-[#FEF2F2] px-2 py-0.5 text-[#DC2626]">
                Reflection: {pauseBreakdown.reflection ?? 0}
              </span>
              {(pauseBreakdown.extended ?? 0) > 0 && (
                <span className="rounded bg-[#FEF2F2] px-2 py-0.5 text-[#991B1B]">
                  Extended &gt;5s: {pauseBreakdown.extended}
                </span>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="font-semibold text-[#475569]">Jump to pause:</span>
            {events.slice(0, 7).map((ev, idx) => {
              const st = PAUSE_STYLE[ev.type] || PAUSE_STYLE.reflection;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => onSeek?.(ev.start)}
                  className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${st.pill}`}
                >
                  {ev.type[0].toUpperCase() + ev.type.slice(1)} {formatStamp(ev.start)} ({ev.duration}s)
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
