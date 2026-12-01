import React from "react";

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
      value: Math.round(scores?.expressiveness ?? 0),
      fillColor: "#A8381B",
    },
    {
      key: "audience_enjoyment",
      label: "Audience Enjoyment",
      value: Math.round(scores?.audience_enjoyment ?? 0),
      fillColor: "#6F7D50",
    },
    {
      key: "clarity_pace",
      label: "Clarity & Pace",
      value: Math.round(scores?.clarity_pace ?? 0),
      fillColor: "#A8381B",
    },
  ];

  return (
    <div className="space-y-5">
      {rows.map((row) => {
        const clamped = Math.max(0, Math.min(100, row.value));

        return (
          <div key={row.key}>
            <div className="mb-1.5 flex items-baseline justify-between">
              <span className="text-base font-bold text-[#242424]">{row.label}</span>
              <span className="text-base font-bold tabular-nums text-[#242424]">
                {clamped}/100
              </span>
            </div>

            {/* Pale sage (#E4E9D3) rounded pill progress track */}
            <div className="h-4 w-full overflow-hidden rounded-full bg-[#E4E9D3]">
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
  );
}
