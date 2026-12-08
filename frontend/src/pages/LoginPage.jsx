import React, { useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  AudioLines,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Mic,
  Sparkles,
  User,
  Users,
} from "lucide-react";

import { loginUser, registerUser, saveStoredAuth } from "../services/api.js";

/**
 * Editorial split-layout authentication page (Sign In / Create Free Account / Demo Guest)
 * following accessible autofill & post-interaction validation best practices while staying
 * strictly aligned with the AI Presentation Coach color palette.
 */
export default function LoginPage({ onAuthSuccess }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  // Track interaction per field so inline validation only appears after blur or submit
  const [touched, setTouched] = useState({ fullName: false, email: false, password: false });
  const [hasSubmitted, setHasSubmitted] = useState(false);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const emailInvalid =
    (touched.email || hasSubmitted) && (!email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email));
  const passwordInvalid =
    (touched.password || hasSubmitted) && password.length < 6;
  const fullNameInvalid =
    mode === "register" && (touched.fullName || hasSubmitted) && fullName.trim().length < 2;

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setErrorMessage("");
    setHasSubmitted(false);
    setTouched({ fullName: false, email: false, password: false });
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setHasSubmitted(true);
    setErrorMessage("");

    if (
      (mode === "register" && fullName.trim().length < 2) ||
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ||
      password.length < 6
    ) {
      return;
    }

    setIsSubmitting(true);

    try {
      const authData =
        mode === "register"
          ? await registerUser({ fullName: fullName.trim(), email: email.trim(), password })
          : await loginUser({ email: email.trim(), password });
      onAuthSuccess(authData);
    } catch (err) {
      setErrorMessage(
        err?.message || "Unable to connect to authentication server."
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

  const highlights = [
    {
      icon: AudioLines,
      title: "Multimodal Speech & Pace",
      desc: "Tracks WPM, long pauses, filler words, and vocal expressiveness.",
    },
    {
      icon: Users,
      title: "2D & 3D Virtual Audience",
      desc: "Watch live attentive, neutral, and distracted room reactions.",
    },
    {
      icon: Sparkles,
      title: "AI Script & Demo Coach",
      desc: "Google Hydrogen feedback, improved rewrite, and before/after PDF.",
    },
  ];

  return (
    <div className="animate-studio-in grid grid-cols-1 gap-6 p-5 sm:p-8 lg:grid-cols-12 lg:items-stretch lg:gap-8">
      {/* Left Studio Editorial Showcase */}
      <section className="flex flex-col justify-between rounded-2xl border border-[#DCE1CD] bg-[#E4E9D3]/75 p-6 shadow-card lg:col-span-5">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#6F7D50]/25 bg-[#FAFBF6] px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-[#6F7D50]">
            <Mic className="h-3.5 w-3.5" />
            Voice · Vision · AI Coach
          </span>

          <h2 className="mt-4 font-display text-2xl font-bold leading-snug text-[#242424] sm:text-3xl">
            Rehearse clearly before the room goes quiet.
          </h2>
          <p className="mt-2.5 text-sm leading-relaxed text-[#736B55]">
            Record live or upload a talk to measure pacing, delivery warmth, and visual presence in one focused studio.
          </p>

          <ul className="mt-6 space-y-3">
            {highlights.map(({ icon: Icon, title, desc }) => (
              <li
                key={title}
                className="flex items-start gap-3 rounded-xl border border-[#DCE1CD]/90 bg-[#FAFBF6]/90 p-3"
              >
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#6F7D50]/15 text-[#6F7D50]">
                  <Icon className="h-4 w-4" />
                </span>
                <div>
                  <p className="text-xs font-bold text-[#242424]">{title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-[#736B55]">{desc}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        {/* Instant Free Demo Guest Card */}
        <div className="mt-6 rounded-xl border border-[#A8381B]/20 bg-[#FAFBF6] p-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-xs font-bold text-[#242424]">Want a quick walkthrough?</p>
              <p className="mt-0.5 text-[11px] text-[#736B55]">
                Jump straight into the studio with no sign-up required.
              </p>
            </div>
            <button
              type="button"
              onClick={handleDemoGuest}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[#A8381B] px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-[#8e2f16] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#A8381B]"
            >
              <span>Demo Guest</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </section>

      {/* Right Accessible Auth Card */}
      <section className="flex items-center justify-center lg:col-span-7">
        <div className="w-full max-w-md rounded-2xl border border-[#DCE1CD] bg-[#F2F4EA] p-6 shadow-card sm:p-8">
          <div className="mb-5">
            <h2 className="font-display text-xl font-bold text-[#242424] sm:text-2xl">
              {mode === "login" ? "Welcome back" : "Create your studio account"}
            </h2>
            <p className="mt-1 text-xs text-[#736B55]">
              Private presentation history & personalized coaching feedback.
            </p>
          </div>

          {/* Sign In / Create Account Mode Switcher with non-color-only border indicator */}
          <div className="mb-5 grid grid-cols-2 rounded-xl bg-[#E4E9D3] p-1 text-xs font-semibold">
            <button
              type="button"
              aria-pressed={mode === "login"}
              onClick={() => switchMode("login")}
              className={`rounded-lg border-b-2 py-2 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55] ${
                mode === "login"
                  ? "border-[#A8381B] bg-[#736B55] text-white shadow-sm"
                  : "border-transparent text-[#242424] hover:text-[#736B55]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              aria-pressed={mode === "register"}
              onClick={() => switchMode("register")}
              className={`rounded-lg border-b-2 py-2 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55] ${
                mode === "register"
                  ? "border-[#A8381B] bg-[#736B55] text-white shadow-sm"
                  : "border-transparent text-[#242424] hover:text-[#736B55]"
              }`}
            >
              Create Account
            </button>
          </div>

          {/* Server / Auth Error Banner */}
          {errorMessage && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-xl border border-[#A8381B]/35 bg-[#A8381B]/10 px-3.5 py-2.5 text-xs font-medium text-[#A8381B]"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}

          {/* Auth Form */}
          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {mode === "register" && (
              <div>
                <label
                  htmlFor="auth-full-name"
                  className="mb-1 block text-xs font-semibold text-[#242424]"
                >
                  Full Name
                </label>
                <div className="relative">
                  <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
                  <input
                    id="auth-full-name"
                    name="name"
                    type="text"
                    required
                    autoComplete="name"
                    enterKeyHint="next"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    onBlur={() => setTouched((prev) => ({ ...prev, fullName: true }))}
                    aria-invalid={fullNameInvalid}
                    aria-describedby={fullNameInvalid ? "auth-name-error" : undefined}
                    placeholder="Samarth Kudari"
                    className="studio-input w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-3 text-sm text-[#242424] transition focus:border-[#736B55] focus:outline-none focus:ring-2 focus:ring-[#736B55]/20"
                  />
                </div>
                {fullNameInvalid && (
                  <p id="auth-name-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#A8381B]">
                    <AlertCircle className="h-3 w-3 shrink-0" />
                    Please enter your name (at least 2 characters).
                  </p>
                )}
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="mb-1 block text-xs font-semibold text-[#242424]"
              >
                Email Address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  required
                  spellCheck={false}
                  autoCapitalize="none"
                  autoComplete="username"
                  enterKeyHint="next"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onBlur={() => setTouched((prev) => ({ ...prev, email: true }))}
                  aria-invalid={emailInvalid}
                  aria-describedby={emailInvalid ? "auth-email-error" : undefined}
                  placeholder="you@college.edu"
                  className="studio-input w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-3 text-sm text-[#242424] transition focus:border-[#736B55] focus:outline-none focus:ring-2 focus:ring-[#736B55]/20"
                />
              </div>
              {emailInvalid && (
                <p id="auth-email-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#A8381B]">
                  <AlertCircle className="h-3 w-3 shrink-0" />
                  Enter a valid email address (for example, name@college.edu).
                </p>
              )}
            </div>

            <div>
              <div className="mb-1 flex items-baseline justify-between gap-2">
                <label
                  htmlFor="auth-password"
                  className="block text-xs font-semibold text-[#242424]"
                >
                  Password
                </label>
                {/* Password rule placed ABOVE input so autofill popups or mobile keyboards never cover it */}
                <span id="auth-password-hint" className="text-[11px] text-[#736B55]">
                  Minimum 6 characters
                </span>
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#736B55]" />
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={6}
                  autoComplete={mode === "register" ? "new-password" : "current-password"}
                  enterKeyHint="go"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onBlur={() => setTouched((prev) => ({ ...prev, password: true }))}
                  aria-invalid={passwordInvalid}
                  aria-describedby={
                    passwordInvalid ? "auth-password-hint auth-password-error" : "auth-password-hint"
                  }
                  placeholder="Enter your password"
                  className="studio-input w-full rounded-xl border border-[#DCE1CD] bg-[#FAFBF6] py-2 pl-9 pr-10 text-sm text-[#242424] transition focus:border-[#736B55] focus:outline-none focus:ring-2 focus:ring-[#736B55]/20"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute right-2.5 top-2 rounded-md p-0.5 text-[#736B55] transition hover:text-[#242424] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55]"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {passwordInvalid && (
                <p id="auth-password-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#A8381B]">
                  <AlertCircle className="h-3 w-3 shrink-0" />
                  Password must be at least 6 characters long.
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#6F7D50] py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#5e6b43] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6F7D50] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{mode === "login" ? "Sign In" : "Create Free Account"}</span>
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
