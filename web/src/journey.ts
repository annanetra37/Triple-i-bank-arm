// Typed access to the shared A-to-Z journey content in /public/journey.js
// (loaded by index.html before the app, and by /guide.html for the map).

export type Phase = { key: string; name: string; icon: string; goal: string; steps: number[] };
export type JourneyStep = {
  n: number; phase: string; title: string; route: string | null; tab?: string; planned?: boolean;
  plain: string; why: string; need: string[]; how: string[]; done: string; where: string; note: string;
};
type Journey = {
  PHASES: Phase[]; STEPS: JourneyStep[]; TERMS: Record<string, [string, string]>;
};

declare global {
  interface Window { EMT_JOURNEY?: Journey }
}

const J: Journey = window.EMT_JOURNEY || { PHASES: [], STEPS: [], TERMS: {} };
export const PHASES = J.PHASES;
export const STEPS = J.STEPS;
export const TERMS = J.TERMS;
export const stepByNo = (n: number) => STEPS.find((s) => s.n === n);
export const phaseOfStep = (n: number) => PHASES.find((p) => p.steps.includes(n));

/** Steps a user sees: bank users only take part in documents (1) and results (9). */
export function visibleSteps(bankOnly: boolean) {
  return STEPS.filter((s) => (bankOnly ? [1, 9].includes(s.n) : true));
}

/** Link to a step's page inside an engagement. */
export function stepHref(eid: string, s: JourneyStep) {
  if (!s.route) return null;
  return `/e/${eid}/${s.route}${s.tab ? `?tab=${s.tab}` : ""}`;
}

/** Which journey step(s) a page belongs to, from its route segment (and tab). */
export function stepsForPage(segment: string, tab: string | null): number[] {
  switch (segment) {
    case "profile": return [0];
    case "documents": return [1];
    case "loanbook": return [2];
    case "value-chain": return [3];
    case "topics": return tab === "l2" ? [5] : tab === "l3" ? [6] : [4];
    case "peers": return [6];
    case "grouping": return [7];
    case "scoring": return [8];
    case "results": return [9, 10];
    case "checks": return [9];
    case "exports": return [13];
    default: return [];
  }
}

/** The first step that is not approved yet: "where you are" on the journey. */
export function nextStep(statuses: Record<number, string>, bankOnly: boolean) {
  return visibleSteps(bankOnly).find((s) => !s.planned && statuses[s.n] !== "Approved") || null;
}

export const LAST_ENGAGEMENT_KEY = "emt_last_engagement";
