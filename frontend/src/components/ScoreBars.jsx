import React from "react";
import { Gauge, Sparkles, Users } from "lucide-react";

/**
 * Returns a concise status badge label & color pairing for a 0-100 score.
 */
function getScoreBadge(value) {
  if (value <= 0) {
    return { text: "Ready", classes: "bg-[#E4E9D3] text-[#736B55]" };
  }
  if (value >= 80) {
    return { text: "Strong", classes: "bg-[#6F7D50]/15 text-[#6F7D50]" };
  }
  if (value >= 55) {
    return { text: "Good", classes: "bg-[#D97E24]/15 text-[#D97E24]" };
  }
  return { text: "Needs Focus", classes: "bg-[#A8381B]/12 text-[#A8381B]" };
}

/**
 * Three rounded pill progress bars matching the exact palette and order
 * in our Dashboard Concept mockup:
 * 1. Expressiveness (terracotta red #A8381B)
 * 2. Audience Enjoyment (olive green #6F7D50)
 * 3. Clarity & Pace (terracotta red #A8381B)
 */
export default function ScoreBars({ scores }) {
  const rows = [
    {
      key: "expressiveness",
      label: "Expressiveness",
      subtitle: "Vocal warmth & facial energy",
      icon: Sparkles,
      value: Math.round(scores?.expressiveness ?? 0),
      fillColor: "#A8381B",
    },
    {
      key: "audience_enjoyment",
      label: "Audience Enjoyment",
      subtitle: "Room engagement prediction",
      icon: Users,
      value: Math.round(scores?.audience_enjoyment ?? 0),
      fillColor: "#6F7D50",
    },
    {
      key: "clarity_pace",
      label: "Clarity & Pace",
      subtitle: "Speed stability & pause control",
      icon: Gauge,
      value: Math.round(scores?.clarity_pace ?? 0),
      fillColor: "#A8381B",
    },
  ];

  return (
    <div className="space-y-3 rounded-2xl border border-[#DCE1CD] bg-[#F2F4EA] p-4 shadow-card">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[#736B55]">
          Performance Scores
        </h2>
        <span className="text-[11px] font-medium text-[#736B55]">0 – 100 Scale</span>
      </div>

      <div className="space-y-2.5">
        {rows.map((row) => {
          const clamped = Math.max(0, Math.min(100, row.value));
          const badge = getScoreBadge(clamped);
          const Icon = row.icon;

          return (
            <div
              key={row.key}
              className="rounded-xl border border-[#DCE1CD]/80 bg-[#FAFBF6] px-3.5 py-2.5"
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
                    style={{
                      backgroundColor: `${row.fillColor}18`,
                      color: row.fillColor,
                    }}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <div>
                    <span className="block text-sm font-semibold text-[#242424]">
                      {row.label}
                    </span>
                    <span className="block text-[11px] text-[#736B55]">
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
                  <span className="font-mono text-sm font-bold tabular-nums text-[#242424]">
                    {clamped}/100
                  </span>
                </div>
              </div>

              {/* Pale sage (#E4E9D3) rounded pill progress track */}
              <div
                className="h-2.5 w-full overflow-hidden rounded-full bg-[#E4E9D3]"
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
