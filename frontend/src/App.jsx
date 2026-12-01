import React, { useEffect, useState } from "react";
import { LogOut, UserCheck } from "lucide-react";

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
 * Colors strictly follow AGENTS.md:
 * - Canvas background: #FAFBF6 (off-white)
 * - Window border & title bar: #736B55 (olive-taupe)
 * - Window control dots: #E6E7D5 (cream)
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

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAFBF6] p-4 sm:p-8">
      <div className="print-report-root w-full max-w-5xl overflow-hidden rounded-2xl border-2 border-[#736B55] bg-[#FAFBF6] shadow-lg">
        {/* Desktop Window Title Bar */}
        <header className="relative flex h-11 items-center justify-between bg-[#736B55] px-4">
          {/* 3 Circular Cream Window Dots on the Left */}
          <div className="no-print flex items-center gap-2" aria-hidden="true">
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
            <span className="h-3 w-3 rounded-full bg-[#E6E7D5]" />
          </div>

          {/* Centered Bold White Window Title */}
          <h1 className="pointer-events-none absolute inset-x-0 text-center text-base font-bold tracking-wide text-white sm:text-lg">
            AI Presentation Coach
          </h1>

          {/* Logged-in User Pill & Log Out Button */}
          {auth?.user ? (
            <div className="no-print relative z-10 flex items-center gap-2">
              <span className="hidden items-center gap-1 rounded-full bg-[#FAFBF6]/15 px-2.5 py-0.5 text-xs font-medium text-[#FAFBF6] sm:inline-flex">
                <UserCheck className="h-3.5 w-3.5" />
                {auth.user.full_name}
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1 rounded-lg bg-[#A8381B] px-2.5 py-1 text-xs font-semibold text-white transition hover:bg-[#8e2f16]"
              >
                <LogOut className="h-3 w-3" />
                Log Out
              </button>
            </div>
          ) : (
            <div className="w-12" />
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
