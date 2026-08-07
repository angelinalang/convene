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

// --- control: host-admission handshake -----------------------------------
//
// NEW, transport-level, and deliberately a SIBLING of `payload` on the
// envelope -- not nested inside it -- so `payload` remains exactly as
// opaque to server.py as it always was (see ROOM-ADMISSION-PLAN.md
// section 4.2 and docs/CONTRACTS.md's `control` section). A `control`
// envelope never carries a `payload` at all; the two are mutually
// exclusive on the wire. Used solely for the host/pending-queue
// admission flow -- it has nothing to do with the negotiation protocol
// itself and is never mirrored to observers.

export type ControlAction =
  | "connected"
  | "pending_joined"
  | "admit"
  | "reject"
  | "admitted"
  | "rejected"
  | "start_negotiation"
  | "not_authorized";

export type ClientRole = "host" | "pending" | "participant";

export interface ControlMessage {
  action: ControlAction;
  role?: ClientRole;
  client_id?: string;
  name?: string;
}

export interface ControlEnvelope {
  from: string;
  to?: string | null;
  control: ControlMessage;
}

export function isControlEnvelope(value: unknown): value is ControlEnvelope {
  return (
    typeof value === "object" &&
    value !== null &&
    "control" in value &&
    (value as { control: unknown }).control !== null &&
    typeof (value as { control: unknown }).control === "object"
  );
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
  | "preferences"
  | "agent_plan_request"
  | "agent_propose"
  | "agent_vote"
  | "agent_consensus"
  | "agent_npu_narration";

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

// --- real negotiation protocol frames -----------------------------------
//
// agent/protocol.py's make_envelope nests {type, session_id, data} inside
// `payload` (see docs/CONTRACTS.md v3.1) -- this is the REAL wire format
// the coordinator/participants use, distinct from the dashboard's own
// provisional chat/proposal/consensus conventions above. Recognized
// separately so plan_request/propose/vote/consensus render as readable
// lines instead of falling through to a raw JSON dump.

const NEGOTIATION_TYPES = ["plan_request", "propose", "vote", "consensus", "npu_narration"] as const;
export type NegotiationType = (typeof NEGOTIATION_TYPES)[number];

export interface NegotiationEnvelopePayload {
  type: NegotiationType;
  session_id: string;
  data: Record<string, unknown>;
}

export function isNegotiationPayload(payload: unknown): payload is NegotiationEnvelopePayload {
  if (typeof payload !== "object" || payload === null) return false;
  const type = (payload as { type?: unknown }).type;
  return (
    typeof type === "string" &&
    (NEGOTIATION_TYPES as readonly string[]).includes(type) &&
    "data" in payload
  );
}

// --- npu_narration: the on-device model's own answer for one candidate --
//
// Broadcast by agent/participant.py (see agent/protocol.py's
// NPU_NARRATION) alongside a vote -- never influences the vote itself,
// purely telemetry so the dashboard can show real on-device LLM output
// instead of only a console log. `llm_decision`/`matched_deterministic`
// are null for venue-phase narration (no decision to make there) and for
// time-phase narration when the model was unavailable/unparseable --
// still broadcast in that case, since "the model didn't answer" is real
// information too.

export interface NpuNarrationData {
  device_id: string;
  candidate_id: string;
  round: number;
  phase: "time" | "venue";
  llm_decision: "agree" | "disagree" | null;
  matched_deterministic: boolean | null;
  explanation: string | null;
  backend: string | null;
  tokens: number | null;
  latency_s: number | null;
}

// --- envelope classification --------------------------------------------

export function envelopeKind(envelope: Envelope): EnvelopeKind {
  if (envelope.from !== SERVER_SENDER_ID) {
    if (isNegotiationPayload(envelope.payload)) {
      return `agent_${envelope.payload.type}` as EnvelopeKind;
    }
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
