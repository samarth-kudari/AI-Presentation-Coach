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
      title: "Pace, Pitch & Pause Radar",
      desc: "Spots nervous rush, catches filler words, and maps your vocal flow.",
    },
    {
      icon: Users,
      title: "Live 2D & 3D Crowd Vibe",
      desc: "Watch 8 virtual listeners react in real time to your delivery energy.",
    },
    {
      icon: Sparkles,
      title: "Mic-Drop Script Polish",
      desc: "Turns rough drafts into punchy cues + an AI voiceover demo.",
    },
  ];

  return (
    <div className="animate-studio-in grid w-full flex-1 grid-cols-1 gap-6 p-5 sm:p-8 lg:grid-cols-12 lg:items-stretch lg:gap-10 lg:px-12 lg:py-10">
      {/* Left Studio Editorial Showcase */}
      <section className="flex flex-col justify-between rounded-2xl border border-[#BFDBFE] bg-[#EFF6FF] p-6 shadow-card lg:col-span-6 lg:p-8">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2563EB]/25 bg-white px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-[#2563EB] shadow-sm">
            <Mic className="h-3.5 w-3.5 animate-studio-float text-[#EF4444]" />
            Your Stage Rehearsal Studio
          </span>

          <h2 className="mt-4 font-display text-2xl font-extrabold leading-tight text-[#0F172A] sm:text-3xl">
            Turn every rehearsal into a{" "}
            <span className="bg-gradient-to-r from-[#2563EB] to-[#EF4444] bg-clip-text text-transparent">
              standing ovation.
            </span>
          </h2>
          <p className="mt-2.5 text-sm leading-relaxed text-[#475569]">
            Speak out loud, dodge pesky &ldquo;um&rdquo;s, win over a virtual room, and watch your confidence soar before the real talk!
          </p>

          <ul className="mt-6 space-y-3">
            {highlights.map(({ icon: Icon, title, desc }) => (
              <li
                key={title}
                className="group flex items-start gap-3 rounded-xl border border-[#DBEAFE] bg-white p-3 shadow-sm transition duration-200 hover:-translate-y-0.5 hover:border-[#2563EB]/40 hover:shadow-md"
              >
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#2563EB]/12 text-[#2563EB] transition-transform duration-200 group-hover:scale-110 group-hover:-rotate-6">
                  <Icon className="h-4 w-4" />
                </span>
                <div>
                  <p className="text-xs font-bold text-[#0F172A]">{title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-[#475569]">{desc}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        {/* Instant Free Demo Guest Card */}
        <div className="mt-6 rounded-xl border border-[#FECACA] bg-white p-4 shadow-sm transition duration-200 hover:-translate-y-0.5 hover:shadow-md">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-xs font-bold text-[#0F172A]">Ready to jump right in?</p>
              <p className="mt-0.5 text-[11px] text-[#475569]">
                Take the mic instantly—zero sign-up required!
              </p>
            </div>
            <button
              type="button"
              onClick={handleDemoGuest}
              className="group inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[#EF4444] px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-[#DC2626] active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#EF4444]"
            >
              <span>Try Stage Demo</span>
              <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </button>
          </div>
        </div>
      </section>

      {/* Right Accessible Auth Card */}
      <section className="flex items-center justify-center lg:col-span-6">
        <div className="animate-studio-pop w-full max-w-lg rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-card sm:p-8 lg:p-10">
          <div className="mb-5">
            <h2 className="font-display text-xl font-extrabold text-[#0F172A] sm:text-2xl">
              {mode === "login" ? "Welcome back, Speaker!" : "Grab your stage pass"}
            </h2>
            <p className="mt-1 text-xs text-[#475569]">
              {mode === "login"
                ? "Pick up right where your last rehearsal left off."
                : "Save your takes, track your glow-up, and spar with AI Q&A."}
            </p>
          </div>

          {/* Sign In / Create Account Mode Switcher with non-color-only border indicator */}
          <div className="mb-5 grid grid-cols-2 rounded-xl bg-[#F1F5F9] p-1 text-xs font-semibold">
            <button
              type="button"
              aria-pressed={mode === "login"}
              onClick={() => switchMode("login")}
              className={`rounded-lg border-b-2 py-2 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                mode === "login"
                  ? "border-[#EF4444] bg-[#1E293B] text-white shadow-sm"
                  : "border-transparent text-[#0F172A] hover:text-[#2563EB]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              aria-pressed={mode === "register"}
              onClick={() => switchMode("register")}
              className={`rounded-lg border-b-2 py-2 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                mode === "register"
                  ? "border-[#EF4444] bg-[#1E293B] text-white shadow-sm"
                  : "border-transparent text-[#0F172A] hover:text-[#2563EB]"
              }`}
            >
              Create Account
            </button>
          </div>

          {/* Server / Auth Error Banner */}
          {errorMessage && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-xl border border-[#EF4444]/35 bg-[#FEF2F2] px-3.5 py-2.5 text-xs font-medium text-[#DC2626]"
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
                  className="mb-1 block text-xs font-semibold text-[#0F172A]"
                >
                  Full Name
                </label>
                <div className="relative">
                  <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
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
                    className="studio-input w-full rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] py-2 pl-9 pr-3 text-sm text-[#0F172A] transition focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20"
                  />
                </div>
                {fullNameInvalid && (
                  <p id="auth-name-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#DC2626]">
                    <AlertCircle className="h-3 w-3 shrink-0" />
                    Please enter your name (at least 2 characters).
                  </p>
                )}
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="mb-1 block text-xs font-semibold text-[#0F172A]"
              >
                Email Address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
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
                  className="studio-input w-full rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] py-2 pl-9 pr-3 text-sm text-[#0F172A] transition focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20"
                />
              </div>
              {emailInvalid && (
                <p id="auth-email-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#DC2626]">
                  <AlertCircle className="h-3 w-3 shrink-0" />
                  Enter a valid email address (for example, name@college.edu).
                </p>
              )}
            </div>

            <div>
              <div className="mb-1 flex items-baseline justify-between gap-2">
                <label
                  htmlFor="auth-password"
                  className="block text-xs font-semibold text-[#0F172A]"
                >
                  Password
                </label>
                {/* Password rule placed ABOVE input so autofill popups or mobile keyboards never cover it */}
                <span id="auth-password-hint" className="text-[11px] text-[#475569]">
                  Minimum 6 characters
                </span>
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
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
                  className="studio-input w-full rounded-xl border border-[#CBD5E1] bg-[#F8FAFC] py-2 pl-9 pr-10 text-sm text-[#0F172A] transition focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute right-2.5 top-2 rounded-md p-0.5 text-[#475569] transition hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {passwordInvalid && (
                <p id="auth-password-error" className="mt-1 flex items-center gap-1 text-[11px] font-medium text-[#DC2626]">
                  <AlertCircle className="h-3 w-3 shrink-0" />
                  Password must be at least 6 characters long.
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#2563EB] py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#1D4ED8] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{mode === "login" ? "Step Onto the Stage" : "Claim My Stage Pass"}</span>
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
