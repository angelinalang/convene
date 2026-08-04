// Shared envelope/payload parsing for BOTH views (observer dashboard and
// client/participant view). The transport (server.py) never inspects or
// enforces any of this -- `payload` is opaque to it. Everything in this
// file is a DASHBOARD-SIDE CONVENTION, not a protocol. It exists so both
// views can render something concrete before Sanket's real agent/protocol
// exists, and is expected to be reworked once it does.

export interface Envelope {
  from: string;
  to?: string | null;
  payload: unknown;
}

export interface LogEntry {
  id: number;
  receivedAt: string;
  envelope: Envelope;
}

export const SERVER_SENDER_ID = "_server";

export type EnvelopeKind =
  | "chat"
  | "message"
  | "error"
  | "presence"
  | "proposal"
  | "consensus"
  | "preferences";

// --- chat: { name?, message } -----------------------------------------

export interface ChatPayload {
  name?: string;
  message: string;
}

export function isChatPayload(payload: unknown): payload is ChatPayload {
  return (
    typeof payload === "object" &&
    payload !== null &&
    "message" in payload &&
    typeof (payload as { message: unknown }).message === "string"
  );
}

// --- proposal / consensus: { name?, proposal: {...}, score? } ---------

export interface ProposalDetails {
  id: string;
  label: string;
  date?: string;
  start_time?: string;
  end_time?: string;
  // Free-form extra facts about the plan (cuisine, location, budget...).
  details?: Record<string, string>;
}

export interface ProposalPayload {
  name?: string;
  proposal: ProposalDetails;
  // The sending agent's own score for this candidate. Optional: an agent
  // can float a candidate without scoring it (yet).
  score?: number;
}

export interface ConsensusPayload {
  name?: string;
  consensus: ProposalDetails;
}

export function isProposalDetails(value: unknown): value is ProposalDetails {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as { id: unknown }).id === "string" &&
    typeof (value as { label: unknown }).label === "string"
  );
}

export function isProposalPayload(payload: unknown): payload is ProposalPayload {
  return (
    typeof payload === "object" &&
    payload !== null &&
    "proposal" in payload &&
    isProposalDetails((payload as { proposal: unknown }).proposal)
  );
}

export function isConsensusPayload(payload: unknown): payload is ConsensusPayload {
  return (
    typeof payload === "object" &&
    payload !== null &&
    "consensus" in payload &&
    isProposalDetails((payload as { consensus: unknown }).consensus)
  );
}

// --- preferences: { name?, preferences: {...} } ------------------------
//
// Broadcast whenever a participant's agent updates what it knows about
// that person's preferences (see ClientApp's Preferences tab). Silent,
// automatic -- no approval step. Rendered everywhere else (Room tab,
// observer dashboard) as a low-key system-style line, not a chat bubble.

export interface PreferencesPayload {
  name?: string;
  preferences: Record<string, string>;
}

export function isPreferencesPayload(payload: unknown): payload is PreferencesPayload {
  if (typeof payload !== "object" || payload === null || !("preferences" in payload)) {
    return false;
  }
  const prefs = (payload as { preferences: unknown }).preferences;
  return typeof prefs === "object" && prefs !== null && !Array.isArray(prefs);
}

// --- envelope classification --------------------------------------------

export function envelopeKind(envelope: Envelope): EnvelopeKind {
  if (envelope.from !== SERVER_SENDER_ID) {
    if (isConsensusPayload(envelope.payload)) return "consensus";
    if (isProposalPayload(envelope.payload)) return "proposal";
    if (isPreferencesPayload(envelope.payload)) return "preferences";
    return isChatPayload(envelope.payload) ? "chat" : "message";
  }
  const payload = envelope.payload as { event?: string } | null | undefined;
  if (payload && typeof payload === "object" && "event" in payload) {
    return "presence";
  }
  return "error";
}
