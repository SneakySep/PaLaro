"use client";

import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useDialog } from "@/lib/useDialog";

const STORAGE_KEY = "palaro-tour-v1";
const START_EVENT = "palaro:start-tour";

interface Step {
  eyebrow: string;
  title: string;
  body: string;
  extra: React.ReactNode;
}

const STEPS: Step[] = [
  {
    eyebrow: "Welcome",
    title: "Your slate, forecast.",
    body: "PaLaro turns the next seven days of NBA games into a single broadcast board: win probabilities, player projections, and a parlay lab. Here is the quick version.",
    extra: (
      <div className="grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-line bg-line">
        {[
          ["Games", "Win probability"],
          ["Props", "Five markets"],
          ["Parlay", "Joint outcome"],
        ].map(([label, value]) => (
          <div key={label} className="bg-surface px-3 py-3">
            <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
              {label}
            </p>
            <p className="mt-1 text-[13px] font-semibold leading-tight text-ink">
              {value}
            </p>
          </div>
        ))}
      </div>
    ),
  },
  {
    eyebrow: "Step 2 · Read the board",
    title: "The number leads.",
    body: "Every matchup card shows a split win-probability bar in team colors. Tap “Why this prediction” to see the features that moved the model, and open any game for its ledger.",
    extra: (
      <div className="rounded-lg border border-line bg-surface-muted/30 p-4">
        <div className="flex items-end justify-between">
          <span className="stat-value text-[30px] text-ink">
            68<span className="ml-0.5 font-sans text-[14px] text-muted">%</span>
          </span>
          <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
            BOS favored
          </span>
          <span className="stat-value text-[30px] text-ink">
            32<span className="ml-0.5 font-sans text-[14px] text-muted">%</span>
          </span>
        </div>
        <div className="mt-2 flex h-2.5 gap-px overflow-hidden rounded-[3px]">
          <span className="w-[68%] rounded-l-[3px] bg-[#007A33]" />
          <span className="flex-1 rounded-r-[3px] bg-[#1D428A]" />
        </div>
        <p className="mt-3 text-[11px] leading-4 text-muted">
          Team colors only carry data. The chrome stays neutral so the number is
          the story.
        </p>
      </div>
    ),
  },
  {
    eyebrow: "Step 3 · Make it yours",
    title: "Find your way around.",
    body: "Games, Props, Archive, Teams, and Rankings live in the top bar on desktop — and in the bottom dock plus dashboard tabs on a phone. On a keyboard, press ⌘K or Ctrl K to jump straight to any franchise. Your plan, access window, and sessions live under Account.",
    extra: (
      <>
        <div className="flex flex-wrap gap-1.5">
          {["Games", "Props", "Archive", "Teams", "Rankings", "Account"].map(
            (label) => (
              <span
                key={label}
                className="hidden rounded-md border border-line bg-surface px-2.5 py-1.5 text-[12px] font-semibold text-ink sm:inline-flex"
              >
                {label}
              </span>
            )
          )}
          <span className="hidden rounded-md border border-court/30 bg-court-soft px-2.5 py-1.5 text-[12px] font-semibold text-court sm:inline-flex">
            ⌘K / Ctrl K
          </span>
          {["Games", "Props", "Rankings", "Teams", "Account"].map((label) => (
            <span
              key={label}
              className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-[12px] font-semibold text-ink sm:hidden"
            >
              {label}
            </span>
          ))}
        </div>
        <p className="mt-2 text-[11px] leading-4 text-muted sm:hidden">
          These sit in the bottom dock. Archive is the third tab on the Games
          board.
        </p>
      </>
    ),
  },
];

/**
 * Three-step first-run tour.
 *
 * Stored locally so it never blocks the API. Existing members can replay it
 * from Account, which dispatches the same start event.
 */
export function OnboardingTour() {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  const close = useCallback(() => setOpen(false), []);
  const dialogRef = useDialog<HTMLDivElement>(open, close);

  useEffect(() => {
    let stored: string | null = null;
    try {
      stored = window.localStorage.getItem(STORAGE_KEY);
    } catch {
      // Storage disabled: still show the tour once per page load.
    }
    if (stored === "done") return;
    const timer = window.setTimeout(() => setOpen(true), 700);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const start = () => {
      setStep(0);
      setOpen(true);
    };
    window.addEventListener(START_EVENT, start);
    return () => window.removeEventListener(START_EVENT, start);
  }, []);

  const finish = () => {
    try {
      window.localStorage.setItem(STORAGE_KEY, "done");
    } catch {
      // Ignore storage failures; the tour can simply reappear next visit.
    }
    setOpen(false);
  };

  const current = STEPS[step];
  const last = step === STEPS.length - 1;

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            data-dialog-backdrop
            className="fixed inset-0 z-50 bg-league/70 backdrop-blur-[4px]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            aria-hidden="true"
          />
          <motion.div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="tour-title"
            aria-describedby="tour-body"
            tabIndex={-1}
            className="fixed left-1/2 top-1/2 z-50 max-h-[calc(100svh-2rem)] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-line bg-surface shadow-[0_50px_100px_-40px_rgb(0_0_0/0.8)] outline-none"
            initial={{ opacity: 0, y: -8, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 380, damping: 32 }}
          >
            <div className="relative overflow-hidden bg-league px-5 py-5 text-league-ink">
              <div
                className="pointer-events-none absolute inset-0 opacity-20"
                aria-hidden="true"
                style={{
                  backgroundImage:
                    "linear-gradient(to right, rgba(255,255,255,0.18) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.18) 1px, transparent 1px)",
                  backgroundSize: "48px 48px",
                  maskImage:
                    "radial-gradient(circle at 85% 20%, black, transparent 72%)",
                  WebkitMaskImage:
                    "radial-gradient(circle at 85% 20%, black, transparent 72%)",
                }}
              />
              <div className="relative flex items-start justify-between gap-4">
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-league-muted">
                    {current.eyebrow}
                  </p>
                  <h2
                    id="tour-title"
                    className="font-display mt-2 text-[30px] font-black leading-[0.95] tracking-[-0.02em] text-white sm:text-[36px]"
                  >
                    {current.title}
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={finish}
                  className="tap shrink-0 rounded-md px-3 py-2.5 text-[12px] font-semibold text-league-muted transition-colors hover:bg-white/10 hover:text-white"
                >
                  Skip
                </button>
              </div>
            </div>

            <div className="p-5">
              <p
                id="tour-body"
                className="text-[12.5px] leading-6 text-muted"
              >
                {current.body}
              </p>

              <div className="mt-4">{current.extra}</div>

              <div className="mt-5 flex items-center justify-between gap-3 border-t border-line pt-4">
                <div className="flex items-center gap-1.5" aria-hidden="true">
                  {STEPS.map((s, index) => (
                    <span
                      key={s.title}
                      className={`h-1.5 rounded-full transition-all ${
                        index === step
                          ? "w-5 bg-court"
                          : index < step
                            ? "w-1.5 bg-court/50"
                            : "w-1.5 bg-line-strong"
                      }`}
                    />
                  ))}
                </div>

                <div className="flex items-center gap-2">
                  {step > 0 && (
                    <button
                      type="button"
                      onClick={() => setStep((value) => value - 1)}
                      className="btn min-h-11"
                    >
                      Back
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      if (last) finish();
                      else setStep((value) => value + 1);
                    }}
                    className="btn btn-primary min-h-11"
                  >
                    {last ? "Start exploring" : "Next"}
                  </button>
                </div>
              </div>
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}
