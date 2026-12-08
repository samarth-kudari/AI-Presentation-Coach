import React, { useEffect, useState } from "react";
import { LogOut, Sparkles } from "lucide-react";

import Dashboard from "./pages/Dashboard.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import {
  clearStoredAuth,
  fetchCurrentUser,
  getStoredAuth,
} from "./services/api.js";

/**
 * Top-level Desktop-Style Window Frame wrapping Authentication & the AI Presentation Coach dashboard.
 *
 * Colors follow the Modern Cobalt & Coral Studio palette in AGENTS.md:
 * - Canvas background: #F8FAFC (crisp snow white)
 * - Window border & title bar: #1E293B (deep slate navy)
 * - Primary Accent: #2563EB (cobalt blue) | Alert/Emphasis: #EF4444 (coral red)
 */
export default function App() {
  const [auth, setAuth] = useState(() => getStoredAuth());

  // Validate stored JWT token with backend on startup (keep guest sessions intact)
  useEffect(() => {
    if (!auth?.access_token || auth.isGuest) return;

    fetchCurrentUser(auth.access_token).catch((err) => {
      if (err?.status === 401) {
        clearStoredAuth();
        setAuth(null);
      }
    });
  }, []);

  const handleLogout = () => {
    clearStoredAuth();
    setAuth(null);
  };

  // Compute crisp 1-2 letter initials for the logged-in user badge
  const userInitials = (auth?.user?.full_name || "P")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("");

  return (
    <div className="flex min-h-screen items-center justify-center p-3 sm:p-6 lg:p-8">
      <div className="print-report-root w-full max-w-6xl overflow-hidden rounded-2xl border-2 border-[#1E293B] bg-[#F8FAFC] shadow-studio">
        {/* Desktop Window Title Bar */}
        <header className="relative flex h-12 items-center justify-between border-b border-[#0F172A] bg-[#1E293B] px-4 sm:px-5">
          {/* 3 Vibrant Studio Window Dots + Animated Stage Badge on the Left */}
          <div className="no-print flex items-center gap-3">
            <div className="flex items-center gap-2" aria-hidden="true">
              <span className="h-3 w-3 rounded-full bg-[#EF4444] shadow-inner transition-transform hover:scale-125" />
              <span className="h-3 w-3 rounded-full bg-[#F59E0B] shadow-inner transition-transform hover:scale-125" />
              <span className="h-3 w-3 rounded-full bg-[#38BDF8] shadow-inner transition-transform hover:scale-125" />
            </div>
            <span className="hidden items-center gap-1.5 rounded-full bg-[#2563EB]/25 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-widest text-[#DBEAFE] md:inline-flex">
              <Sparkles className="h-3 w-3 animate-studio-float text-[#60A5FA]" />
              Stage Studio
            </span>
          </div>

          {/* Centered Expressive Display Title */}
          <h1 className="pointer-events-none absolute inset-x-0 text-center font-display text-base font-extrabold tracking-tight text-white sm:text-lg">
            AI Presentation Coach
          </h1>

          {/* Logged-in User Pill & Log Out Button */}
          {auth?.user ? (
            <div className="no-print relative z-10 flex items-center gap-2">
              <span className="hidden items-center gap-2 rounded-full bg-white/10 py-0.5 pl-1 pr-2.5 text-xs font-medium text-[#F8FAFC] sm:inline-flex">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[#2563EB] text-[10px] font-bold text-white">
                  {userInitials}
                </span>
                <span className="max-w-[140px] truncate">{auth.user.full_name}</span>
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#EF4444] px-2.5 py-1 text-xs font-semibold text-white shadow-sm transition hover:bg-[#DC2626] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#DBEAFE]"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Log Out</span>
              </button>
            </div>
          ) : (
            <div className="w-16" aria-hidden="true" />
          )}
        </header>

        {/* Window Content Body: Show LoginPage until authenticated, then Dashboard */}
        <main>
          {auth?.user ? (
            <Dashboard user={auth.user} />
          ) : (
            <LoginPage onAuthSuccess={(session) => setAuth(session)} />
          )}
        </main>
      </div>
    </div>
  );
}
