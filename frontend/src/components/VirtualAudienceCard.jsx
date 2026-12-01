import React from "react";

const REACTION_STYLES = {
  attentive: {
    color: "#6F7D50", // Olive green
    label: "Attentive",
  },
  neutral: {
    color: "#D97E24", // Warm amber
    label: "Neutral",
  },
  distracted: {
    color: "#736B55", // Olive-taupe
    label: "Distracted",
  },
};

/**
 * Minimalist person-silhouette SVG icon colored dynamically by audience state.
 */
function PersonSilhouette({ color, title }) {
  return (
    <svg
      viewBox="0 0 36 44"
      className="h-11 w-9 transition-transform duration-300 hover:scale-110"
      role="img"
      aria-label={title}
    >
      <title>{title}</title>
      {/* Head */}
      <circle cx="18" cy="11" r="7" fill={color} />
      {/* Rounded shoulders / torso */}
      <path
        d="M5 40 C5 27, 11 22, 18 22 C25 22, 31 27, 31 40 Z"
        fill={color}
      />
    </svg>
  );
}

/**
 * Light-sage card (#F2F4EA) displaying 8 dynamic virtual audience seat silhouettes.
 */
export default function VirtualAudienceCard({ reaction = [] }) {
  // Always ensure exactly 8 seats render cleanly
  const seats = Array.from({ length: 8 }, (_, idx) => reaction[idx] || "neutral");

  return (
    <div className="mt-6 rounded-2xl border border-[#DCE1CD] bg-[#F2F4EA] px-5 py-5">
      <h2 className="mb-4 text-center text-base font-bold text-[#A8381B]">
        Virtual audience reaction
      </h2>

      <div className="grid grid-cols-4 justify-items-center gap-y-4 sm:grid-cols-8">
        {seats.map((state, idx) => {
          const style = REACTION_STYLES[state] || REACTION_STYLES.neutral;
          return (
            <PersonSilhouette
              key={idx}
              color={style.color}
              title={`Seat ${idx + 1}: ${style.label}`}
            />
          );
        })}
      </div>

      {/* Compact color legend so instructors/students can read the 8 seats at a glance */}
      <div className="mt-4 flex flex-wrap items-center justify-center gap-4 text-xs text-[#736B55]">
        {Object.entries(REACTION_STYLES).map(([key, info]) => (
          <span key={key} className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: info.color }}
            />
            {info.label}
          </span>
        ))}
      </div>
    </div>
  );
}
