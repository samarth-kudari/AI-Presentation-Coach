import React from "react";
import { Loader2, Printer, TrendingUp, Volume2 } from "lucide-react";

/**
 * Derive a 0-100 Posture & Eye Contact composite score when visual_metrics
 * are present, or estimate calmly from clarity/expressiveness on audio-only clips.
 */
function getPostureEyeScore(attempt) {
  if (!attempt) return 0;
  const vm = attempt.visual_metrics;
  if (vm && vm.eye_contact_pct != null && vm.posture_score != null) {
    return Math.round((Number(vm.eye_contact_pct) + Number(vm.posture_score)) / 2);
  }
  const expr = attempt.scores?.expressiveness ?? 0;
  const pace = attempt.scores?.clarity_pace ?? 0;
  if (expr === 0 && pace === 0) return 0;
  return Math.round((expr + pace) / 2);
}

/**
 * Build synthetic "Improved Demo" comparison targets when the user hasn't uploaded
 * Attempt 2 yet, or keep everything at 0 when no recording has been analyzed yet.
 */
function buildProjectedDemoAttempt(attempt1, demoResult) {
  const baseExpr = attempt1?.scores?.expressiveness ?? 0;
  const baseEnj = attempt1?.scores?.audience_enjoyment ?? 0;
  const basePace = attempt1?.scores?.clarity_pace ?? 0;
  const hasRealAttempt = !attempt1?.isPreviewBaseline || Boolean(demoResult) || baseExpr > 0;

  if (!hasRealAttempt) {
    return {
      label: "Improved Demo",
      scores: { expressiveness: 0, audience_enjoyment: 0, clarity_pace: 0 },
      wpm: 0,
      filler_words: { total: 0 },
      visual_metrics: null,
      isDemoProjection: false,
    };
  }

  return {
    label: "Improved Demo (Projected)",
    scores: {
      expressiveness: Math.min(96, Math.round(baseExpr + 12)),
      audience_enjoyment: Math.min(95, Math.round(baseEnj + 15)),
      clarity_pace: Math.min(98, Math.round(basePace + 11)),
    },
    wpm: 150,
    filler_words: { total: 0 },
    visual_metrics: attempt1?.visual_metrics || {
      eye_contact_pct: 84,
      posture_score: 86,
    },
    isDemoProjection: Boolean(demoResult),
  };
}

/**
 * Compute percentage delta and whether the change represents an improvement.
 */
function computeDelta(beforeVal, afterVal, lowerIsBetter = false) {
  const b = Number(beforeVal ?? 0);
  const a = Number(afterVal ?? 0);
  if (b === 0 && a === 0) {
    return { text: "0%", improved: true };
  }
  if (lowerIsBetter) {
    if (b === 0) return { text: a === 0 ? "0%" : `+${a}`, improved: a === 0 };
    const pct = Math.round(((b - a) / Math.max(1, b)) * 100);
    if (pct >= 0) {
      return { text: `-${pct}% fillers`, improved: true };
    }
    return { text: `+${Math.abs(pct)}%`, improved: false };
  }
  const pct = b > 0 ? Math.round(((a - b) / b) * 100) : Math.round(a);
  return {
    text: `${pct >= 0 ? "+" : ""}${pct}%`,
    improved: pct >= 0,
  };
}

/**
 * Before & After Comparison Report comparing Attempt 1 (Initial Recording) vs
 * Attempt 2 (Latest Re-recording or Improved Demo) with embedded ElevenLabs audio
 * and clean A4 PDF print support (`window.print()`).
 */
export default function ComparisonReport({
  attempt1,
  attempt2,
  demoResult,
  isGeneratingDemo,
  demoError,
  onGenerateDemo,
  hasScriptToDemo,
}) {
  const afterAttempt = attempt2 || buildProjectedDemoAttempt(attempt1, demoResult);
  const afterLabel = attempt2
    ? "Attempt 2 (Latest Re-recording)"
    : demoResult
      ? "Improved Demo Target"
      : "Improved Demo (Target Preview)";

  const beforePostureEye = getPostureEyeScore(attempt1);
  const afterPostureEye = attempt2
    ? getPostureEyeScore(attempt2)
    : beforePostureEye > 0 || demoResult
      ? Math.min(95, beforePostureEye + 10)
      : 0;

  const metrics = [
    {
      label: "Expressiveness",
      unit: "/100",
      before: Math.round(attempt1?.scores?.expressiveness ?? 0),
      after: Math.round(afterAttempt?.scores?.expressiveness ?? 0),
      maxBar: 100,
      lowerIsBetter: false,
    },
    {
      label: "Audience Enjoyment",
      unit: "/100",
      before: Math.round(attempt1?.scores?.audience_enjoyment ?? 0),
      after: Math.round(afterAttempt?.scores?.audience_enjoyment ?? 0),
      maxBar: 100,
      lowerIsBetter: false,
    },
    {
      label: "Clarity & Pace",
      unit: "/100",
      before: Math.round(attempt1?.scores?.clarity_pace ?? 0),
      after: Math.round(afterAttempt?.scores?.clarity_pace ?? 0),
      maxBar: 100,
      lowerIsBetter: false,
    },
    {
      label: "Speaking Rate",
      unit: " WPM",
      before: Math.round(attempt1?.wpm ?? 0),
      after: Math.round(afterAttempt?.wpm ?? 0),
      maxBar: 220,
      lowerIsBetter: false,
    },
    {
      label: "Filler Word Count",
      unit: "",
      before: Math.round(attempt1?.filler_words?.total ?? 0),
      after: Math.round(afterAttempt?.filler_words?.total ?? 0),
      maxBar: Math.max(10, attempt1?.filler_words?.total ?? 5, afterAttempt?.filler_words?.total ?? 5),
      lowerIsBetter: true,
    },
    {
      label: "Posture & Eye Contact",
      unit: "/100",
      before: beforePostureEye,
      after: afterPostureEye,
      maxBar: 100,
      lowerIsBetter: false,
    },
  ];

  const beforeComposite = Math.round(
    ((attempt1?.scores?.expressiveness ?? 0) +
      (attempt1?.scores?.audience_enjoyment ?? 0) +
      (attempt1?.scores?.clarity_pace ?? 0)) /
      3
  );
  const afterComposite = Math.round(
    ((afterAttempt?.scores?.expressiveness ?? 0) +
      (afterAttempt?.scores?.audience_enjoyment ?? 0) +
      (afterAttempt?.scores?.clarity_pace ?? 0)) /
      3
  );
  const compositeDelta = computeDelta(beforeComposite, afterComposite, false);

  return (
    <div className="space-y-5">
      {/* Report Header & Print / Save PDF Button */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 font-display text-base font-bold text-[#242424] sm:text-lg">
            <TrendingUp className="h-4 w-4 text-[#6F7D50]" />
            Before &amp; After Presentation Report
          </h3>
          <p className="text-xs text-[#736B55]">
            Comparing <span className="font-semibold text-[#A8381B]">Attempt 1 (Initial)</span> vs{" "}
            <span className="font-semibold text-[#6F7D50]">{afterLabel}</span>
          </p>
        </div>

        <button
          type="button"
          onClick={() => window.print()}
          className="no-print inline-flex items-center gap-2 rounded-xl bg-[#736B55] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#615a47] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55]"
        >
          <Printer className="h-4 w-4" />
          Print / Save PDF Report
        </button>
      </div>

      {/* Overall Readiness Summary Pill Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#DCE1CD] bg-[#E4E9D3]/75 px-4 py-3">
        <div>
          <span className="text-xs font-bold uppercase tracking-wider text-[#736B55]">
            Overall Presentation Readiness
          </span>
          <p className="mt-0.5 text-xs text-[#736B55]">
            {beforeComposite === 0 && afterComposite === 0
              ? "Record or upload your first take to establish a before/after baseline."
              : `Composite average across Expressiveness, Enjoyment, and Clarity & Pace`}
          </p>
        </div>
        <div className="flex items-center gap-2.5 font-mono text-sm font-bold tabular-nums">
          <span className="rounded-lg bg-[#FAFBF6] px-2.5 py-1 text-[#A8381B]">
            {beforeComposite}/100
          </span>
          <span className="text-[#736B55]">→</span>
          <span className="rounded-lg bg-[#FAFBF6] px-2.5 py-1 text-[#6F7D50]">
            {afterComposite}/100
          </span>
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs ${
              compositeDelta.improved
                ? "bg-[#6F7D50]/15 text-[#6F7D50]"
                : "bg-[#A8381B]/15 text-[#A8381B]"
            }`}
          >
            {compositeDelta.text}
          </span>
        </div>
      </div>

      {/* Dual Olive / Terracotta Comparison Bars */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {metrics.map((m) => {
          const delta = computeDelta(m.before, m.after, m.lowerIsBetter);
          const beforePct = Math.min(100, Math.max(4, Math.round((m.before / m.maxBar) * 100)));
          const afterPct = Math.min(100, Math.max(4, Math.round((m.after / m.maxBar) * 100)));

          return (
            <div
              key={m.label}
              className="rounded-xl border border-[#DCE1CD] bg-[#F2F4EA] p-4 shadow-card"
            >
              <div className="mb-3 flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-[#242424]">{m.label}</span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                    delta.improved
                      ? "bg-[#6F7D50]/15 text-[#6F7D50]"
                      : "bg-[#A8381B]/15 text-[#A8381B]"
                  }`}
                >
                  {delta.text}
                </span>
              </div>

              {/* Attempt 1 (Terracotta Red) */}
              <div className="mb-2">
                <div className="mb-1 flex justify-between text-xs text-[#736B55]">
                  <span>Attempt 1</span>
                  <span className="font-semibold tabular-nums text-[#242424]">
                    {m.before}
                    {m.unit}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#E4E9D3]">
                  <div
                    className="h-full rounded-full bg-[#A8381B] transition-all duration-500"
                    style={{ width: `${beforePct}%` }}
                  />
                </div>
              </div>

              {/* Attempt 2 / Improved Demo (Olive Green) */}
              <div>
                <div className="mb-1 flex justify-between text-xs text-[#736B55]">
                  <span>{attempt2 ? "Attempt 2" : "Improved"}</span>
                  <span className="font-semibold tabular-nums text-[#242424]">
                    {m.after}
                    {m.unit}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#E4E9D3]">
                  <div
                    className="h-full rounded-full bg-[#6F7D50] transition-all duration-500"
                    style={{ width: `${afterPct}%` }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Embedded ElevenLabs Improved Demonstration Player */}
      <div className="rounded-2xl border border-[#DCE1CD] bg-[#E4E9D3] p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="flex items-center gap-2 text-sm font-bold text-[#242424]">
              <Volume2 className="h-4 w-4 text-[#A8381B]" />
              ElevenLabs Improved Demonstration
            </h4>
            <p className="text-xs text-[#736B55]">
              Natural voiceover synthesized with real 1.5s pauses between key points.
            </p>
          </div>

          <button
            type="button"
            disabled={isGeneratingDemo || !hasScriptToDemo}
            onClick={onGenerateDemo}
            className="no-print inline-flex items-center gap-2 rounded-xl bg-[#6F7D50] px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-[#5e6b43] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isGeneratingDemo ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Synthesizing Demo...
              </>
            ) : (
              <>
                <Volume2 className="h-3.5 w-3.5" />
                {demoResult ? "Regenerate Improved Demo" : "Generate Improved Demo"}
              </>
            )}
          </button>
        </div>

        {demoError && (
          <p className="mb-2 rounded-lg bg-[#A8381B]/10 px-3 py-2 text-xs text-[#A8381B]">
            {demoError}
          </p>
        )}

        {demoResult ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3 rounded-xl bg-[#242424] px-4 py-3 text-white">
              <audio
                controls
                src={demoResult.fullAudioUrl}
                className="h-9 flex-1"
              />
              <span className="rounded-full bg-[#6F7D50] px-2.5 py-0.5 text-[11px] font-semibold">
                {demoResult.provider === "elevenlabs" ? "ElevenLabs" : "pyttsx3 Offline"} •{" "}
                {demoResult.pause_count} pause(s) ({demoResult.pause_duration_sec}s)
              </span>
            </div>

            {demoResult.captions?.length > 0 && (
              <div className="space-y-1.5 rounded-xl bg-[#FAFBF6] p-3 text-xs text-[#242424]">
                <div className="font-bold uppercase tracking-wider text-[#736B55]">
                  Timed Demo Captions
                </div>
                {demoResult.captions.map((cap) => (
                  <div key={cap.index} className="flex items-start gap-2">
                    <span className="shrink-0 font-mono text-[#A8381B]">
                      [{cap.start_sec.toFixed(1)}s–{cap.end_sec.toFixed(1)}s]
                    </span>
                    <span>{cap.text}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className="rounded-xl bg-[#FAFBF6] px-4 py-3 text-xs italic text-[#736B55]">
            Click &ldquo;Generate Improved Demo&rdquo; (or enhance your script in Tab 1 first) to hear
            the AI demonstration with 1.5-second pauses.
          </p>
        )}
      </div>
    </div>
  );
}
