import React, { useState } from "react";
import { AlertCircle, Eye, EyeOff, Loader2, Lock, Mail, Mic, User } from "lucide-react";

import { loginUser, registerUser, saveStoredAuth } from "../services/api.js";

/**
 * Free local authentication page (Sign In / Create Free Account / Demo Guest)
 * styled strictly with the AI Presentation Coach palette.
 */
export default function LoginPage({ onAuthSuccess }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    setErrorMessage("");
    setIsSubmitting(true);

    try {
      const authData =
        mode === "register"
          ? await registerUser({ fullName, email, password })
          : await loginUser({ email, password });
      onAuthSuccess(authData);
    } catch (err) {
      setErrorMessage(
        err?.message || "Unable to connect to authentication server at http://127.0.0.1:8000."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  /**
   * Instant zero-cost Demo Guest sign-in so evaluators/mentors can open the app immediately.
   */
  const handleDemoGuest = () => {
    const guestSession = {
      access_token: "guest-session",
      token_type: "guest",
      isGuest: true,
      user: {
        id: 0,
        full_name: "Demo Presenter",
        email: "guest@local.demo",
      },
    };
    saveStoredAuth(guestSession);
    onAuthSuccess(guestSession);
  };

  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 sm:py-14">
      <div className="w-full max-w-md rounded-2xl border border-[#DCE1CD] bg-[#F2F4EA] p-6 shadow-sm sm:p-8">
        {/* Header Badge */}
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#6F7D50] text-white shadow-sm">
            <Mic className="h-6 w-6" />
          </div>
          <h2 className="text-xl font-bold text-[#242424]">
            {mode === "login" ? "Welcome Back" : "Create Free Account"}
          </h2>
          <p className="mt-1 text-xs text-[#736B55]">
            Free local authentication — your presentations stay private on your device.
          </p>
        </div>

        {/* Sign In / Create Account Mode Switcher */}
        <div className="mb-5 grid grid-cols-2 rounded-xl bg-[#E4E9D3] p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setErrorMessage("");
            }}
            className={`rounded-lg py-2 transition ${
              mode === "login"
                ? "bg-[#736B55] text-white shadow-sm"
                : "text-[#242424] hover:text-[#736B55]"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setErrorMessage("");
            }}
            className={`rounded-lg py-2 transition ${
              mode === "register"
                ? "bg-[#736B55] text-white shadow-sm"
                : "text-[#242424] hover:text-[#736B55]"
            }`}
          >
            Create Account
          </button>
        </div>

        {/* Error Banner */}
        {errorMessage && (
          <div
            role="alert"
            className="mb-4 flex items-start gap-2 rounded-xl border border-[#A8381B]/30 bg-[#A8381B]/10 px-3.5 py-2.5 text-xs text-[#A8381B]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Auth Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#242424]">
                Full Name
              </label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Samarth Kudari"
                  className="w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-3 text-sm text-[#242424] focus:border-[#736B55] focus:outline-none"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold text-[#242424]">
              Email Address
            </label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@college.edu"
                className="w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-3 text-sm text-[#242424] focus:border-[#736B55] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-[#242424]">
              Password
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
              <input
                type={showPassword ? "text" : "password"}
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 6 characters"
                className="w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-10 text-sm text-[#242424] focus:border-[#736B55] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-3 top-2.5 text-[#736B55] hover:text-[#242424]"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#6F7D50] py-2.5 text-sm font-semibold text-white transition hover:bg-[#5e6b43] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
            {mode === "login" ? "Sign In" : "Create Free Account"}
          </button>
        </form>

        {/* Instant Free Guest Mode Divider */}
        <div className="mt-5 border-t border-[#DCE1CD] pt-4 text-center">
          <button
            type="button"
            onClick={handleDemoGuest}
            className="text-xs font-semibold text-[#A8381B] underline-offset-2 hover:underline"
          >
            Continue as Demo Guest (No sign-up needed)
          </button>
        </div>
      </div>
    </div>
  );
}
