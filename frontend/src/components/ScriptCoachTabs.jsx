import React, { useEffect, useRef, useState } from "react";
import {
  BarChart3,
  Bot,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  MessageSquare,
  Send,
  Sparkles,
  User,
  Volume2,
} from "lucide-react";

import ComparisonReport from "./ComparisonReport.jsx";
import { chatPractice, enhanceScript, generateDemo } from "../services/api.js";

const STUDIO_TABS = [
  { id: "enhance", label: "Script Enhancement", icon: Sparkles },
  { id: "practice", label: "AI Practice Coach", icon: MessageSquare },
  { id: "report", label: "Before & After Report", icon: BarChart3 },
];

const STARTER_PROMPTS = [
  "Ask me a tough audience follow-up question.",
  "Challenge how clear my opening hook is.",
  "Test if my conclusion leaves a lasting takeaway.",
];

/**
 * Render an enhanced script string while turning ``[PAUSE 1.5s]`` and
 * ``[EMPHASIS]`` markers into colored inline badges for quick rehearsal reading.
 */
function HighlightedEnhancedScript({ text }) {
  if (!text) {
    return (
      <p className="text-sm italic text-[#736B55]">
        Click &ldquo;Enhance My Script&rdquo; to generate a polished version with pause and emphasis cues.
      </p>
    );
  }

  const tokens = text.split(/(\[PAUSE(?:\s+\d+(?:\.\d+)?s?)?\]|\[EMPHASIS\])/gi);

  return (
    <p className="whitespace-pre-wrap text-sm leading-relaxed text-[#242424]">
      {tokens.map((part, idx) => {
        if (/^\[PAUSE/i.test(part)) {
          return (
            <span
              key={idx}
              className="mx-1 inline-block rounded-full bg-[#A8381B] px-2.5 py-0.5 text-xs font-bold tracking-wide text-white"
            >
              {part}
            </span>
          );
        }
        if (/^\[EMPHASIS\]$/i.test(part)) {
          return (
            <span
              key={idx}
              className="mx-1 inline-block rounded-full bg-[#6F7D50] px-2.5 py-0.5 text-xs font-bold tracking-wide text-white"
            >
              {part}
            </span>
          );
        }
        return <React.Fragment key={idx}>{part}</React.Fragment>;
      })}
    </p>
  );
}

/**
 * Tabbed coaching & reporting workspace placed below the main dashboard card:
 * - Tab 1: Script Enhancement (Original vs Hydrogen Enhanced Script + Demo Voiceover)
 * - Tab 2: AI Practice Coach (Interactive Audience Q&A chatbot)
 * - Tab 3: Before & After Report (Attempt 1 vs Attempt 2 / Improved Demo + Print PDF)
 */
export default function ScriptCoachTabs({ analysis, attempt1, attempt2 }) {
  const [activeTab, setActiveTab] = useState("enhance");
  const tabRefs = useRef({});

  // Script Enhancement & Improved Demo state
  const [draftTranscript, setDraftTranscript] = useState(analysis?.transcript || "");
  const [enhancedResult, setEnhancedResult] = useState(null);
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [enhanceError, setEnhanceError] = useState("");
  const [copiedScript, setCopiedScript] = useState(false);

  const [demoResult, setDemoResult] = useState(null);
  const [isGeneratingDemo, setIsGeneratingDemo] = useState(false);
  const [demoError, setDemoError] = useState("");

  // AI Practice Coach tab state
  const [chatMessages, setChatMessages] = useState([]);
  const [userInput, setUserInput] = useState("");
  const [isChatting, setIsChatting] = useState(false);
  const [chatError, setChatError] = useState("");

  // Sync draftTranscript whenever a new recording is analyzed
  useEffect(() => {
    setDraftTranscript(analysis?.transcript || "");
    setEnhancedResult(null);
    setDemoResult(null);
    setCopiedScript(false);
  }, [analysis?.transcript]);

  /**
   * Keyboard navigation for WAI-ARIA tabs (ArrowLeft / ArrowRight / Home / End).
   */
  const handleTabKeyDown = (event, currentIndex) => {
    const ids = STUDIO_TABS.map((t) => t.id);
    let nextIndex = null;

    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % ids.length;
    else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + ids.length) % ids.length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = ids.length - 1;

    if (nextIndex !== null) {
      event.preventDefault();
      const nextId = ids[nextIndex];
      setActiveTab(nextId);
      tabRefs.current[nextId]?.focus();
    }
  };

  /**
   * Copy the enhanced script text cleanly to clipboard with confirmation feedback.
   */
  const handleCopyEnhancedScript = async () => {
    const text = enhancedResult?.enhanced_script;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedScript(true);
      setTimeout(() => setCopiedScript(false), 2000);
    } catch {
      // Ignore clipboard failures in restricted embedded frames
    }
  };

  /**
   * Request a fluent, marker-annotated script from Google Hydrogen.
   */
  const handleEnhanceClick = async () => {
    setEnhanceError("");
    setIsEnhancing(true);
    try {
      const res = await enhanceScript({
        transcript: draftTranscript,
        fillerWords: analysis?.filler_words,
        pauseTimestamps: analysis?.pause_timestamps,
      });
      setEnhancedResult(res);
    } catch (err) {
      setEnhanceError(err?.message || "Could not enhance script right now.");
    } finally {
      setIsEnhancing(false);
    }
  };

  /**
   * Synthesize Improved Demonstration audio via ElevenLabs (with pyttsx3 offline fallback).
   */
  const handleGenerateDemo = async () => {
    const scriptToSpeak = enhancedResult?.enhanced_script || draftTranscript;
    if (!scriptToSpeak?.trim()) return;

    setDemoError("");
    setIsGeneratingDemo(true);
    try {
      const res = await generateDemo({ enhancedScript: scriptToSpeak });
      setDemoResult(res);
    } catch (err) {
      setDemoError(err?.message || "Could not synthesize demo voiceover.");
    } finally {
      setIsGeneratingDemo(false);
    }
  };

  /**
   * Send a user message (or trigger an initial Q&A question) to Hydrogen Practice Coach.
   */
  const handleSendChat = async (customMessage = null) => {
    const textToSend = (customMessage !== null ? customMessage : userInput).trim();
    const isStarter = customMessage !== null && textToSend === "";

    if (!isStarter && !textToSend) return;

    setChatError("");
    setIsChatting(true);

    const updatedHistory = isStarter
      ? chatMessages
      : [...chatMessages, { role: "user", content: textToSend }];

    if (!isStarter) {
      setChatMessages(updatedHistory);
      setUserInput("");
    }

    try {
      const res = await chatPractice({
        transcript: draftTranscript,
        chatHistory: updatedHistory,
        userMessage: textToSend,
      });
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          usedFallback: res.used_fallback,
        },
      ]);
    } catch (err) {
      setChatError(err?.message || "Practice Coach is temporarily unavailable.");
    } finally {
      setIsChatting(false);
    }
  };

  return (
    <section className="rounded-2xl border border-[#DCE1CD] bg-[#FAFBF6] p-5 shadow-card">
      {/* Single-Row Accessible WAI-ARIA Tab Header Strip (hidden during PDF printing) */}
      <div className="no-print mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-[#E4E9D3] pb-3">
        <div
          role="tablist"
          aria-label="Presentation coaching tools"
          className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0"
        >
          {STUDIO_TABS.map(({ id, label, icon: Icon }, index) => {
            const isSelected = activeTab === id;
            return (
              <button
                key={id}
                ref={(el) => {
                  tabRefs.current[id] = el;
                }}
                id={`tab-${id}`}
                type="button"
                role="tab"
                aria-selected={isSelected}
                aria-controls={`panel-${id}`}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => setActiveTab(id)}
                onKeyDown={(e) => handleTabKeyDown(e, index)}
                className={`inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl border-b-2 px-4 py-2 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55] ${
                  isSelected
                    ? "border-[#A8381B] bg-[#736B55] text-white shadow-sm"
                    : "border-transparent bg-[#E4E9D3] text-[#242424] hover:bg-[#d8dfc2]"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            );
          })}
        </div>

        <span className="rounded-full bg-[#F2F4EA] px-3 py-1 text-xs font-medium text-[#736B55]">
          Google Hydrogen &amp; ElevenLabs
        </span>
      </div>

      {/* TAB 1: Script Enhancement */}
      {activeTab === "enhance" && (
        <div
          id="panel-enhance"
          role="tabpanel"
          aria-labelledby="tab-enhance"
          className="animate-studio-in space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-[#736B55]">
              Polish your transcript with filler cleanup and{" "}
              <span className="font-semibold text-[#A8381B]">[PAUSE 1.5s]</span> /{" "}
              <span className="font-semibold text-[#6F7D50]">[EMPHASIS]</span> delivery cues.
            </p>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={isEnhancing}
                onClick={handleEnhanceClick}
                className="inline-flex items-center gap-2 rounded-xl bg-[#A8381B] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#8e2f16] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#A8381B] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isEnhancing ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Enhancing...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" />
                    Enhance My Script
                  </>
                )}
              </button>

              <button
                type="button"
                disabled={isGeneratingDemo || !(enhancedResult?.enhanced_script || draftTranscript?.trim())}
                onClick={handleGenerateDemo}
                className="inline-flex items-center gap-2 rounded-xl bg-[#6F7D50] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#5e6b43] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6F7D50] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isGeneratingDemo ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Generating...
                  </>
                ) : (
                  <>
                    <Volume2 className="h-4 w-4" />
                    Generate Improved Demo
                  </>
                )}
              </button>
            </div>
          </div>

          {(enhanceError || demoError) && (
            <div role="alert" className="rounded-xl bg-[#A8381B]/10 px-4 py-2.5 text-sm text-[#A8381B]">
              {enhanceError || demoError}
            </div>
          )}

          {/* Side-by-side Original vs Enhanced Script */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-[#DCE1CD] bg-[#E4E9D3]/60 p-4">
              <label
                htmlFor="original-transcript-input"
                className="mb-2 block text-xs font-bold uppercase tracking-wider text-[#736B55]"
              >
                Original Transcript
              </label>
              <textarea
                id="original-transcript-input"
                rows={6}
                value={draftTranscript}
                onChange={(e) => setDraftTranscript(e.target.value)}
                placeholder="Upload/record a presentation or paste your script here..."
                className="w-full resize-y rounded-lg border border-[#DCE1CD] bg-[#FAFBF6] p-3 text-sm leading-relaxed text-[#242424] focus:border-[#736B55] focus:outline-none focus:ring-2 focus:ring-[#736B55]/20"
              />
            </div>

            <div className="rounded-xl border border-[#DCE1CD] bg-[#E4E9D3] p-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#A8381B]">
                  Hydrogen Enhanced Script
                </h3>
                <div className="flex items-center gap-2">
                  {enhancedResult?.used_fallback && (
                    <span className="rounded-full bg-[#736B55] px-2 py-0.5 text-[10px] font-semibold text-white">
                      Offline Cleanup
                    </span>
                  )}
                  {enhancedResult?.enhanced_script && (
                    <button
                      type="button"
                      onClick={handleCopyEnhancedScript}
                      className="inline-flex items-center gap-1 rounded-lg border border-[#DCE1CD] bg-[#FAFBF6] px-2.5 py-1 text-[11px] font-semibold text-[#242424] transition hover:bg-[#F2F4EA] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#736B55]"
                    >
                      {copiedScript ? (
                        <>
                          <Check className="h-3 w-3 text-[#6F7D50]" />
                          <span className="text-[#6F7D50]">Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3 text-[#736B55]" />
                          <span>Copy Script</span>
                        </>
                      )}
                    </button>
                  )}
                </div>
              </div>
              <div className="min-h-[144px] rounded-lg border border-[#DCE1CD]/70 bg-[#FAFBF6] p-3">
                <HighlightedEnhancedScript text={enhancedResult?.enhanced_script} />
              </div>
            </div>
          </div>

          {/* Inline ElevenLabs Improved Demo Player when generated */}
          {demoResult && (
            <div className="flex flex-wrap items-center gap-3 rounded-xl bg-[#242424] px-4 py-3 text-white shadow-card">
              <Volume2 className="h-4 w-4 text-[#E4E9D3]" />
              <span className="text-xs font-semibold">Improved Demo:</span>
              <audio controls src={demoResult.fullAudioUrl} className="h-9 flex-1" />
              <span className="rounded-full bg-[#6F7D50] px-2.5 py-0.5 text-[11px] font-semibold">
                {demoResult.provider === "elevenlabs" ? "ElevenLabs" : "pyttsx3 Offline"}
              </span>
            </div>
          )}

          {/* Improvements Bullet List */}
          {enhancedResult?.changes_made?.length > 0 && (
            <div className="rounded-xl border border-[#DCE1CD] bg-[#F2F4EA] p-4">
              <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-[#736B55]">
                Key Improvements Made
              </h4>
              <ul className="space-y-1.5 text-sm text-[#242424]">
                {enhancedResult.changes_made.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#6F7D50]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: AI Practice Coach */}
      {activeTab === "practice" && (
        <div
          id="panel-practice"
          role="tabpanel"
          aria-labelledby="tab-practice"
          className="animate-studio-in space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-[#736B55]">
              Rehearse answering realistic audience questions generated from your talk.
            </p>
            <button
              type="button"
              disabled={isChatting}
              onClick={() => handleSendChat("")}
              className="inline-flex items-center gap-2 rounded-xl bg-[#6F7D50] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#5d6a42] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6F7D50] disabled:opacity-60"
            >
              {isChatting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <MessageSquare className="h-4 w-4" />
              )}
              {chatMessages.length === 0 ? "Start Audience Q&A" : "Ask Another Question"}
            </button>
          </div>

          {chatError && (
            <div role="alert" className="rounded-xl bg-[#A8381B]/10 px-4 py-2.5 text-sm text-[#A8381B]">
              {chatError}
            </div>
          )}

          <div className="max-h-72 min-h-[190px] space-y-3 overflow-y-auto rounded-xl border border-[#DCE1CD] bg-[#F2F4EA] p-4">
            {chatMessages.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-6 text-center">
                <p className="text-sm italic text-[#736B55]">
                  Click &ldquo;Start Audience Q&amp;A&rdquo; above or pick a starter prompt:
                </p>
                <div className="mt-3 flex flex-wrap justify-center gap-2">
                  {STARTER_PROMPTS.map((promptText) => (
                    <button
                      key={promptText}
                      type="button"
                      disabled={isChatting}
                      onClick={() => handleSendChat(promptText)}
                      className="rounded-full border border-[#DCE1CD] bg-[#FAFBF6] px-3 py-1.5 text-xs font-medium text-[#242424] transition hover:border-[#6F7D50] hover:bg-[#E4E9D3] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6F7D50] disabled:opacity-50"
                    >
                      {promptText}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              chatMessages.map((msg, idx) => (
                <div
                  key={idx}
                  className={`flex items-end gap-2 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role !== "user" && (
                    <span
                      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#736B55] text-white"
                      aria-hidden="true"
                    >
                      <Bot className="h-3.5 w-3.5" />
                    </span>
                  )}
                  <div
                    className={`max-w-[82%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "rounded-br-sm bg-[#6F7D50] text-white"
                        : "rounded-bl-sm border border-[#DCE1CD] bg-[#E4E9D3] text-[#242424]"
                    }`}
                  >
                    {msg.content}
                  </div>
                  {msg.role === "user" && (
                    <span
                      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#6F7D50]/20 text-[#6F7D50]"
                      aria-hidden="true"
                    >
                      <User className="h-3.5 w-3.5" />
                    </span>
                  )}
                </div>
              ))
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSendChat();
            }}
            className="flex items-center gap-2"
          >
            <input
              type="text"
              aria-label="Your answer to the audience question"
              value={userInput}
              onChange={(e) => setUserInput(e.target.value)}
              placeholder="Type your answer to the audience question..."
              disabled={isChatting}
              className="flex-1 rounded-xl border border-[#736B55]/40 bg-[#FAFBF6] px-4 py-2.5 text-sm text-[#242424] focus:border-[#736B55] focus:outline-none focus:ring-2 focus:ring-[#736B55]/20"
            />
            <button
              type="submit"
              disabled={isChatting || !userInput.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#A8381B] px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#8e2f16] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#A8381B] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              Send
            </button>
          </form>
        </div>
      )}

      {/* TAB 3: Before & After Comparison Report */}
      {activeTab === "report" && (
        <div
          id="panel-report"
          role="tabpanel"
          aria-labelledby="tab-report"
          className="animate-studio-in"
        >
          <ComparisonReport
            attempt1={attempt1}
            attempt2={attempt2}
            demoResult={demoResult}
            isGeneratingDemo={isGeneratingDemo}
            demoError={demoError}
            onGenerateDemo={handleGenerateDemo}
            hasScriptToDemo={Boolean((enhancedResult?.enhanced_script || draftTranscript)?.trim())}
          />
        </div>
      )}
    </section>
  );
}
