import React from "react";
import { Gauge, Sparkles, Users } from "lucide-react";

/**
 * Returns a concise status badge label & color pairing for a 0-100 score.
 */
function getScoreBadge(value) {
  if (value <= 0) {
    return { text: "Warming Up", classes: "bg-[#F1F5F9] text-[#475569]" };
  }
  if (value >= 80) {
    return { text: "Showstopper!", classes: "bg-[#2563EB]/15 text-[#1D4ED8]" };
  }
  if (value >= 55) {
    return { text: "Crowd Pleaser", classes: "bg-[#F59E0B]/15 text-[#B45309]" };
  }
  return { text: "Keep Practicing", classes: "bg-[#EF4444]/12 text-[#DC2626]" };
}

/**
 * Three rounded pill progress bars matching the Modern Cobalt & Coral Studio palette:
 * 1. Expressiveness (coral red #EF4444)
 * 2. Audience Enjoyment (cobalt blue #2563EB)
 * 3. Clarity & Pace (coral red #EF4444)
 */
export default function ScoreBars({ scores }) {
  const rows = [
    {
      key: "expressiveness",
      label: "Expressiveness",
      subtitle: "Vocal sparkle & stage energy",
      icon: Sparkles,
      value: Math.round(scores?.expressiveness ?? 0),
      fillColor: "#EF4444",
    },
    {
      key: "audience_enjoyment",
      label: "Audience Enjoyment",
      subtitle: "How hooked the crowd feels",
      icon: Users,
      value: Math.round(scores?.audience_enjoyment ?? 0),
      fillColor: "#2563EB",
    },
    {
      key: "clarity_pace",
      label: "Clarity & Pace",
      subtitle: "Crisp speed & breathing room",
      icon: Gauge,
      value: Math.round(scores?.clarity_pace ?? 0),
      fillColor: "#EF4444",
    },
  ];

  return (
    <div className="space-y-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-card">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[#475569]">
          Performance Scorecard
        </h2>
        <span className="text-[11px] font-medium text-[#64748B]">Out of 100</span>
      </div>

      <div className="space-y-2.5">
        {rows.map((row) => {
          const clamped = Math.max(0, Math.min(100, row.value));
          const badge = getScoreBadge(clamped);
          const Icon = row.icon;

          return (
            <div
              key={row.key}
              className="group rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 transition duration-200 hover:-translate-y-0.5 hover:border-[#CBD5E1] hover:shadow-sm"
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition-transform duration-200 group-hover:scale-110 group-hover:-rotate-6"
                    style={{
                      backgroundColor: `${row.fillColor}18`,
                      color: row.fillColor,
                    }}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <div>
                    <span className="block text-sm font-semibold text-[#0F172A]">
                      {row.label}
                    </span>
                    <span className="block text-[11px] text-[#475569]">
                      {row.subtitle}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${badge.classes}`}
                  >
                    {badge.text}
                  </span>
                  <span className="font-mono text-sm font-bold tabular-nums text-[#0F172A]">
                    {clamped}/100
                  </span>
                </div>
              </div>

              {/* Rounded pill progress track */}
              <div
                className="h-2.5 w-full overflow-hidden rounded-full bg-[#E2E8F0]"
                role="progressbar"
                aria-label={row.label}
                aria-valuenow={clamped}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div
                  className="h-full rounded-full transition-all duration-500 ease-out"
                  style={{
                    width: `${clamped}%`,
                    backgroundColor: row.fillColor,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
