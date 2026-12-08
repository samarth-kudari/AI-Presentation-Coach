import React, { useState } from "react";
import { Box, Users } from "lucide-react";

import VirtualAudience3D from "./VirtualAudience3D.jsx";

const REACTION_STYLES = {
  attentive: {
    color: "#2563EB", // Cobalt blue
    label: "Attentive",
  },
  neutral: {
    color: "#F59E0B", // Warm amber
    label: "Neutral",
  },
  distracted: {
    color: "#64748B", // Cool slate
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
    <div className="mt-4 rounded-2xl border border-[#E2E8F0] bg-white px-4 py-4 shadow-card">
      {/* Header + Live Count Pills + 2D / 3D Pill Toggle */}
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-sm font-extrabold text-[#EF4444] sm:text-base">
            Live Crowd Vibe
          </h2>
          <p className="mt-0.5 text-[11px] font-medium text-[#475569]">
            {counts.attentive} Hooked · {counts.neutral} Listening · {counts.distracted} Drifting
          </p>
        </div>

        <div
          className="inline-flex rounded-full bg-[#F1F5F9] p-0.5 text-xs font-semibold"
          role="group"
          aria-label="Audience view mode"
        >
          <button
            type="button"
            onClick={() => setViewMode("2d")}
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 transition active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
              viewMode === "2d"
                ? "bg-[#1E293B] text-white shadow-sm"
                : "text-[#0F172A] hover:text-[#2563EB]"
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            2D Room
          </button>
          <button
            type="button"
            onClick={() => setViewMode("3d")}
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 transition active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
              viewMode === "3d"
                ? "bg-[#1E293B] text-white shadow-sm"
                : "text-[#0F172A] hover:text-[#2563EB]"
            }`}
          >
            <Box className="h-3.5 w-3.5" />
            3D Stage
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
                className="group flex flex-col items-center justify-center rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-2 transition duration-200 hover:-translate-y-1 hover:border-[#2563EB]/45 hover:shadow-sm"
              >
                <PersonSilhouette
                  color={style.color}
                  title={`Seat ${idx + 1}: ${style.label}`}
                />
                <span className="mt-1 text-[10px] font-semibold text-[#475569]">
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
      <div className="mt-3.5 flex flex-wrap items-center justify-center gap-4 text-xs text-[#475569]">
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
