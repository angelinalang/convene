// PLACEHOLDER AGENT -- pure scaffolding, no real intelligence.
//
// This stands in for Sanket's real agent. It exists so the rest of the
// client view (Preferences tab layout, chat-with-your-agent panel,
// preferences sidebar, auto-broadcast-to-room wiring) can be built and
// demoed now, and swapped for the real thing later without touching
// anything else. Replies are simple keyword matches against a fixed set
// of preference fields -- no model call, no real understanding.
//
// Design point carried over from the room's negotiation model: the
// agent updates and acts on preferences AUTONOMOUSLY. The human is never
// asked to approve anything here either -- typing to the agent is how a
// human corrects/informs it, not a gate it waits behind.

export interface AgentPreferences {
  dietary?: string;
  budget?: string;
  location?: string;
  time_window?: string;
  notes?: string;
}

export interface AgentReply {
  message: string;
  // Only present if this turn actually changed something -- callers use
  // this to decide whether to re-broadcast preferences to the room.
  updatedPreferences?: AgentPreferences;
}

const DIETARY_KEYWORDS: Record<string, string> = {
  vegetarian: "vegetarian",
  vegan: "vegan",
  "gluten free": "gluten-free",
  "gluten-free": "gluten-free",
  halal: "halal",
  kosher: "kosher",
};

const BUDGET_KEYWORDS: Record<string, string> = {
  cheap: "budget-friendly",
  budget: "budget-friendly",
  "budget-friendly": "budget-friendly",
  inexpensive: "budget-friendly",
  "mid-range": "mid-range",
  moderate: "mid-range",
  "high-end": "high-end",
  fancy: "high-end",
  upscale: "high-end",
};

function findKeyword(text: string, table: Record<string, string>): string | undefined {
  const lower = text.toLowerCase();
  for (const [keyword, value] of Object.entries(table)) {
    if (lower.includes(keyword)) return value;
  }
  return undefined;
}

function findLocation(text: string): string | undefined {
  const lower = text.toLowerCase();
  const match = lower.match(/near (the )?([a-z0-9 ]+?)(\.|,|$)/);
  if (match) return `near ${match[2].trim()}`;
  if (lower.includes("near office") || lower.includes("close to the office")) {
    return "near office";
  }
  return undefined;
}

function findTimeWindow(text: string): string | undefined {
  const match = text.match(/\b(\d{1,2}(:\d{2})?\s?(am|pm)?)\s?(-|to|until|before|after)\s?(\d{1,2}(:\d{2})?\s?(am|pm)?)\b/i);
  if (match) return match[0];
  const single = text.match(/\b(before|after|by|around)\s+\d{1,2}(:\d{2})?\s?(am|pm)?\b/i);
  if (single) return single[0];
  return undefined;
}

// Processes one human message and returns the agent's canned reply, plus
// whatever preference fields it "picked up" (keyword-matched) from it.
export function processMessage(
  text: string,
  current: AgentPreferences,
): AgentReply {
  const found: AgentPreferences = {};

  const dietary = findKeyword(text, DIETARY_KEYWORDS);
  if (dietary && dietary !== current.dietary) found.dietary = dietary;

  const budget = findKeyword(text, BUDGET_KEYWORDS);
  if (budget && budget !== current.budget) found.budget = budget;

  const location = findLocation(text);
  if (location && location !== current.location) found.location = location;

  const timeWindow = findTimeWindow(text);
  if (timeWindow && timeWindow !== current.time_window) found.time_window = timeWindow;

  if (Object.keys(found).length > 0) {
    const acknowledged = Object.entries(found)
      .map(([key, value]) => `${key.replace("_", " ")}: ${value}`)
      .join(", ");
    return {
      message: `Got it \u2014 noting ${acknowledged}. I'll factor that in going forward.`,
      updatedPreferences: { ...current, ...found },
    };
  }

  // Nothing recognized -- fall back to a vague, pre-selected response.
  // This is deliberately generic: there's no real model behind this yet.
  const fallbacks = [
    "Noted \u2014 I'll keep that in mind while I'm talking with the group.",
    "Thanks, that helps. Anything else I should know about your preferences?",
    "Got it. I'll bring that up if it becomes relevant to the plan.",
  ];
  const pick = fallbacks[text.length % fallbacks.length];
  return { message: pick };
}

export function summarizePreferences(prefs: AgentPreferences): Record<string, string> {
  const summary: Record<string, string> = {};
  if (prefs.dietary) summary.dietary = prefs.dietary;
  if (prefs.budget) summary.budget = prefs.budget;
  if (prefs.location) summary.location = prefs.location;
  if (prefs.time_window) summary.time_window = prefs.time_window;
  if (prefs.notes) summary.notes = prefs.notes;
  return summary;
}
