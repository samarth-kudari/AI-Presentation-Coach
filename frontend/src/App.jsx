import React from "react";
import Dashboard from "./pages/Dashboard.jsx";

/**
 * Top-level Desktop-Style Window Frame wrapping the AI Presentation Coach dashboard.
 *
 * Colors strictly follow AGENTS.md:
 * - Canvas background: #FAFBF6 (off-white)
 * - Window border & title bar: #736B55 (olive-taupe)
 * - Window control dots: #E6E7D5 (cream)
 */
export default function App() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAFBF6] p-4 sm:p-8">
      <div className="w-full max-w-5xl overflow-hidden rounded-2xl border-2 border-[#736B55] bg-[#FAFBF6] shadow-lg">
        {/* Desktop Window Title Bar */}
        <header className="relative flex h-11 items-center bg-[#736B55] px-4">
          {/* 3 Circular Cream Window Dots on the Left */}
          <div className="flex items-center gap-2" aria-hidden="true">
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
          </div>

          {/* Centered Bold White Window Title */}
          <h1 className="pointer-events-none absolute inset-x-0 text-center text-base font-bold tracking-wide text-white sm:text-lg">
            AI Presentation Coach
          </h1>
        </header>

        {/* Window Content Body */}
        <main>
          <Dashboard />
        </main>
      </div>
    </div>
  );
}
