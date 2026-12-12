import { useEffect, useState } from "react";
import { Coachmark } from "../../components/ui/Coachmark";
import { useI18n, type MessageKey } from "../../lib/i18n";

// First-run walkthrough: four short steps that point at the real controls (no slide deck).
// Shown once; "Skip" and "Finish" both mark it done. Replayable from Settings and the Guide.

const STORAGE_KEY = "musyric.walkthrough.v1";

export const walkthroughSeen = (): boolean => {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "done";
  } catch {
    return false; // storage unavailable: show the tour; it just won't be remembered
  }
};

const markSeen = (): void => {
  try {
    window.localStorage.setItem(STORAGE_KEY, "done");
  } catch {
    // ignore: see walkthroughSeen
  }
};

type Step = { target: string; title: MessageKey; body: MessageKey; fallback?: MessageKey };

const STEPS: readonly Step[] = [
  { target: '[data-tour="search"]', title: "tour.1.title", body: "tour.1.body" },
  { target: '[data-tour="albums"]', title: "tour.2.title", body: "tour.2.body" },
  { target: '[data-tour="download"]', title: "tour.3.title", body: "tour.3.body", fallback: "tour.3.fallback" },
  { target: '[data-tour="library-tab"]', title: "tour.4.title", body: "tour.4.body" },
];

type Props = { engineReady: boolean; onDone: () => void; onStepChange: (step: number) => void };

export function Walkthrough({ engineReady, onDone, onStepChange }: Props) {
  const { t } = useI18n();
  const [index, setIndex] = useState(0);
  const step = STEPS[index];

  useEffect(() => { onStepChange(index); }, [index, onStepChange]);

  if (!step) return null;
  const finish = () => {
    markSeen();
    onDone();
  };
  const targetVisible = document.querySelector(step.target) !== null;

  return (
    <Coachmark target={step.target} title={t(step.title)} step={index + 1} total={STEPS.length}
      labels={{ step: t("tour.step", { n: index + 1, total: STEPS.length }), skip: t("tour.skip"),
        back: t("tour.back"), next: t("tour.next"), finish: t("tour.finish") }}
      onBack={index > 0 ? () => setIndex(index - 1) : undefined}
      onNext={() => (index === STEPS.length - 1 ? finish() : setIndex(index + 1))}
      onSkip={finish}>
      <p>{t(step.body)}</p>
      {!targetVisible && step.fallback && <p className="muted">{t(step.fallback)}</p>}
      {index === 0 && !engineReady && <p className="muted">{t("tour.engineStarting")}</p>}
    </Coachmark>
  );
}
