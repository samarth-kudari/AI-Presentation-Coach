import React, { useState } from "react";
import { Box, Users } from "lucide-react";

import VirtualAudience3D from "./VirtualAudience3D.jsx";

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
 * Light-sage card (#F2F4EA) displaying 8 dynamic virtual audience seats with a
 * clean pill toggle between "2D View" and interactive Three.js "3D Room".
 */
export default function VirtualAudienceCard({
  reaction = [],
  isPlaying = false,
  isAtLongPause = false,
}) {
  const [viewMode, setViewMode] = useState("2d");

  // Always ensure exactly 8 seats render cleanly
  const seats = Array.from({ length: 8 }, (_, idx) => reaction[idx] || "neutral");

  const counts = seats.reduce(
    (acc, seat) => {
      if (seat === "attentive") acc.attentive += 1;
      else if (seat === "distracted") acc.distracted += 1;
      else acc.neutral += 1;
      return acc;
    },
    { attentive: 0, neutral: 0, distracted: 0 }
  );

  return (
    <div className="mt-4 rounded-2xl border border-[#DCE1CD] bg-[#F2F4EA] px-4 py-4 shadow-card">
      {/* Header + Live Count Pills + 2D / 3D Pill Toggle */}
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-[#A8381B] sm:text-base">
            Virtual audience reaction
          </h2>
          <p className="mt-0.5 text-[11px] font-medium text-[#736B55]">
            {counts.attentive} Attentive · {counts.neutral} Neutral · {counts.distracted} Distracted
          </p>
        </div>

        <div
          className="inline-flex rounded-full bg-[#E4E9D3] p-0.5 text-xs font-semibold"
          role="group"
          aria-label="Audience view mode"
        >
          <button
            type="button"
            onClick={() => setViewMode("2d")}
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55] ${
              viewMode === "2d"
                ? "bg-[#736B55] text-white shadow-sm"
                : "text-[#242424] hover:text-[#736B55]"
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            2D View
          </button>
          <button
            type="button"
            onClick={() => setViewMode("3d")}
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55] ${
              viewMode === "3d"
                ? "bg-[#736B55] text-white shadow-sm"
                : "text-[#242424] hover:text-[#736B55]"
            }`}
          >
            <Box className="h-3.5 w-3.5" />
            3D Room
          </button>
        </div>
      </div>

      {viewMode === "2d" ? (
        <div className="grid grid-cols-4 gap-2 py-1 sm:grid-cols-8">
          {seats.map((state, idx) => {
            const style = REACTION_STYLES[state] || REACTION_STYLES.neutral;
            return (
              <div
                key={idx}
                className="flex flex-col items-center justify-center rounded-xl border border-[#DCE1CD]/80 bg-[#FAFBF6]/85 px-1.5 py-2 transition hover:border-[#736B55]/40"
              >
                <PersonSilhouette
                  color={style.color}
                  title={`Seat ${idx + 1}: ${style.label}`}
                />
                <span className="mt-1 text-[10px] font-semibold text-[#736B55]">
                  S{idx + 1}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <VirtualAudience3D
          seats={seats}
          isPlaying={isPlaying}
          isAtLongPause={isAtLongPause}
        />
      )}

      {/* Compact color legend so instructors/students can read the 8 seats at a glance */}
      <div className="mt-3.5 flex flex-wrap items-center justify-center gap-4 text-xs text-[#736B55]">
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
