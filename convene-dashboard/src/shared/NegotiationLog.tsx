import type { ReactNode, RefObject } from "react";
import {
  envelopeKind,
  type LogEntry,
  type ChatPayload,
  type ProposalPayload,
  type ConsensusPayload,
  type PreferencesPayload,
  type NegotiationEnvelopePayload,
  type NpuNarrationData,
  type Envelope,
} from "./protocol";
import { colorForSender, destinationLabel, formatProposalWhen, initials } from "./display";

function presenceLabel(envelope: Envelope): string {
  const payload = envelope.payload as { event?: string; client_id?: string };
  const clientId = payload.client_id ?? "unknown";
  switch (payload.event) {
    case "participant_joined":
      return `${clientId} joined the room`;
    case "participant_left":
      return `${clientId} left the room`;
    default:
      return `${clientId}: ${payload.event ?? "unknown event"}`;
  }
}

function preferencesLabel(payload: PreferencesPayload, from: string): string {
  const who = payload.name || from;
  const summary = Object.values(payload.preferences).filter(Boolean).join(", ");
  return summary ? `${who} updated preferences: ${summary}` : `${who} updated preferences`;
}

// Readable one-line renderings of the real negotiation-protocol messages
// (agent/protocol.py's plan_request | propose | vote | consensus) --
// these carry {type, session_id, data} inside `payload` (see
// docs/CONTRACTS.md v3.1), distinct from the dashboard's own provisional
// chat/proposal/consensus conventions elsewhere in this file.
function negotiationLabel(payload: NegotiationEnvelopePayload, from: string): string {
  const d = payload.data;
  switch (payload.type) {
    case "plan_request":
      return `${from} started planning: "${d.request ?? d.event_type ?? "..."}"`;
    case "propose":
      return `${from} proposed ${d.candidate_id} (round ${d.round})`;
    case "vote":
      return `${d.device_id ?? from} voted ${d.decision} on ${d.candidate_id} (round ${d.round}, time_score ${d.time_score})`;
    case "consensus": {
      const kind = d.consensus_type === "compromise" ? "Compromise" : "Consensus";
      return `${kind} reached: ${d.label ?? d.winner} (final_score ${d.final_score})`;
    }
    default:
      return `${from}: ${payload.type}`;
  }
}

// Readable one-line rendering of an NPU_NARRATION message (see
// agent/protocol.py) -- the on-device model's own answer for one
// candidate, broadcast separately from the vote it never influences.
function npuNarrationLabel(d: NpuNarrationData): string {
  const who = d.device_id;
  if (d.llm_decision === null && d.phase === "time") {
    return `${who}: on-device LLM unavailable for ${d.candidate_id} (round ${d.round}) -- using the deterministic answer`;
  }
  const via = d.backend ? ` via ${d.backend}` : "";
  const quote = d.explanation ? ` -- "${d.explanation}"` : "";
  if (d.phase === "venue") {
    return `${who}: on-device LLM on ${d.candidate_id}${via}${quote}`;
  }
  if (d.matched_deterministic) {
    return `${who}: on-device LLM independently confirmed ${d.llm_decision} on ${d.candidate_id} (round ${d.round})${via}${quote}`;
  }
  return `${who}: on-device LLM answered ${d.llm_decision}, but the deterministic check disagreed on ${d.candidate_id} (round ${d.round}) -- verified answer used instead${quote}`;
}

interface NegotiationLogProps {
  entries: LogEntry[];
  emptyMessage: ReactNode;
  logEndRef: RefObject<HTMLDivElement | null>;
}

export function NegotiationLog({ entries, emptyMessage, logEndRef }: NegotiationLogProps) {
  return (
    <div className="chatroom">
      {entries.length === 0 && <p className="chatroom-empty">{emptyMessage}</p>}

      {entries.map(({ id, receivedAt, envelope }) => {
        const kind = envelopeKind(envelope);

        if (kind === "presence") {
          return (
            <div key={id} className="system-row">
              <span className="system-dot" />
              <span className="system-text">{presenceLabel(envelope)}</span>
              <span className="system-time">{receivedAt}</span>
            </div>
          );
        }

        if (kind === "preferences") {
          const payload = envelope.payload as PreferencesPayload;
          return (
            <div key={id} className="system-row system-row--preferences">
              <span className="system-dot" />
              <span className="system-text">{preferencesLabel(payload, envelope.from)}</span>
              <span className="system-time">{receivedAt}</span>
            </div>
          );
        }

        if (kind === "agent_npu_narration") {
          const { data } = envelope.payload as NegotiationEnvelopePayload;
          const narration = data as unknown as NpuNarrationData;
          const mismatched = narration.phase === "time" && narration.matched_deterministic === false;
          return (
            <div
              key={id}
              className={"system-row system-row--npu" + (mismatched ? " system-row--npu-mismatch" : "")}
            >
              <span className="system-dot" />
              <span className="system-text">{"\u{1F916} " + npuNarrationLabel(narration)}</span>
              <span className="system-time">{receivedAt}</span>
            </div>
          );
        }

        if (
          kind === "agent_plan_request" ||
          kind === "agent_propose" ||
          kind === "agent_vote" ||
          kind === "agent_consensus"
        ) {
          const payload = envelope.payload as NegotiationEnvelopePayload;
          return (
            <div
              key={id}
              className={
                "system-row system-row--negotiation" +
                (kind === "agent_consensus" ? " system-row--negotiation-consensus" : "")
              }
            >
              <span className="system-dot" />
              <span className="system-text">{negotiationLabel(payload, envelope.from)}</span>
              <span className="system-time">{receivedAt}</span>
            </div>
          );
        }

        if (kind === "chat" || kind === "proposal" || kind === "consensus") {
          const payload = envelope.payload as ChatPayload | ProposalPayload | ConsensusPayload;
          const displayName = payload.name || envelope.from;
          const color = colorForSender(envelope.from);
          const isDirect = !!envelope.to && envelope.to !== "*";

          return (
            <div key={id} className="chat-bubble-row">
              <div className="chat-avatar" style={{ background: color }} title={displayName}>
                {initials(displayName)}
              </div>
              <div
                className={
                  "chat-bubble" +
                  (kind === "proposal" ? " chat-bubble--proposal" : "") +
                  (kind === "consensus" ? " chat-bubble--consensus" : "")
                }
              >
                <div className="chat-bubble-meta">
                  <span className="chat-bubble-name" style={{ color }}>
                    {displayName}
                  </span>
                  {isDirect && (
                    <span className="chat-bubble-to">
                      &rarr; {destinationLabel(envelope.to)}
                    </span>
                  )}
                  <span className="chat-bubble-time">{receivedAt}</span>
                </div>

                {kind === "chat" && (
                  <div className="chat-bubble-text">{(payload as ChatPayload).message}</div>
                )}

                {kind === "proposal" &&
                  (() => {
                    const p = payload as ProposalPayload;
                    return (
                      <div className="chat-bubble-text">
                        Proposed <strong>{p.proposal.label}</strong>
                        {formatProposalWhen(p.proposal) && <> ({formatProposalWhen(p.proposal)})</>}
                        {typeof p.score === "number" && (
                          <> &mdash; scored it <strong>{p.score.toFixed(1)}</strong></>
                        )}
                      </div>
                    );
                  })()}

                {kind === "consensus" &&
                  (() => {
                    const c = payload as ConsensusPayload;
                    return (
                      <div className="chat-bubble-text">
                        Consensus reached: <strong>{c.consensus.label}</strong>
                        {formatProposalWhen(c.consensus) && <> ({formatProposalWhen(c.consensus)})</>}
                      </div>
                    );
                  })()}
              </div>
            </div>
          );
        }

        return (
          <div
            key={id}
            className={"chat-message" + (kind === "error" ? " chat-message--error" : "")}
          >
            <div className="chat-message-meta">
              <span className="chat-from">{envelope.from}</span>
              <span className="chat-arrow">&rarr;</span>
              <span className="chat-to">{destinationLabel(envelope.to)}</span>
              <span className="chat-time">{receivedAt}</span>
            </div>
            <pre className="chat-payload">{JSON.stringify(envelope.payload, null, 2)}</pre>
          </div>
        );
      })}

      <div ref={logEndRef} />
    </div>
  );
}
