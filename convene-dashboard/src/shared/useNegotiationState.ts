import { useMemo } from "react";
import {
  envelopeKind,
  type LogEntry,
  type ProposalPayload,
  type ConsensusPayload,
  type NegotiationEnvelopePayload,
} from "./protocol";
import type { ProposalTrack, ConsensusState } from "./types";
import { averageScore } from "./display";

// Derived, not separately-tracked, state: `entries` (the observed log)
// is the single source of truth, and the scoreboard/consensus banner are
// just different views over it. Replaying the same log always
// reproduces the same sidebar/banner -- nothing is mutated in place.
//
// Two DIFFERENT wire shapes feed this, both handled here so the
// sidebar/banner populate regardless of which produced the traffic:
//
//   1. The dashboard's own provisional `proposal`/`consensus` payload
//      convention (envelopeKind "proposal"/"consensus") -- used by
//      tools/fixture_conversation.py's scripted demo chat.
//   2. The REAL negotiation protocol (agent/protocol.py's
//      plan_request/propose/vote/consensus, nested inside
//      `payload: {type, session_id, data}` -- envelopeKind
//      "agent_propose"/"agent_vote"/"agent_consensus"). This is what
//      agent/coordinator.py and agent/participant.py actually put on
//      the wire once server.py auto-launches a real coordinator into a
//      room. Before this, only NegotiationLog rendered these as text
//      lines; the sidebar/banner silently never populated for a real
//      negotiation -- this was the CONTRACTS.md-flagged "known gap".
//
// For the real protocol: `propose` announces a candidate_id (no label
// yet -- plan_request only ever sent bare ids), `vote` supplies each
// device's time_score for whichever candidate is currently proposed,
// and `consensus` finally supplies the winning candidate's full
// label/date/start_time. Non-winning candidates therefore only ever get
// their bare id as a label (see `candidate_id` fallback below) -- there
// is no wire message that ever sends a losing candidate's friendly
// label, so this can't be filled in any more precisely without
// changing the protocol itself.
export function useNegotiationState(entries: LogEntry[]) {
  const proposals: ProposalTrack[] = useMemo(() => {
    const tracks: Record<string, ProposalTrack> = {};

    function ensureTrack(id: string, label: string, receivedAt: string) {
      const existing = tracks[id];
      tracks[id] = {
        id,
        label: existing?.label || label,
        date: existing?.date,
        start_time: existing?.start_time,
        end_time: existing?.end_time,
        details: existing?.details,
        scores: { ...existing?.scores },
        lastUpdated: receivedAt,
      };
      return tracks[id];
    }

    for (const { receivedAt, envelope } of entries) {
      const kind = envelopeKind(envelope);

      if (kind === "proposal") {
        const payload = envelope.payload as ProposalPayload;
        const { proposal } = payload;
        const track = ensureTrack(proposal.id, proposal.label, receivedAt);
        Object.assign(track, proposal);
        if (typeof payload.score === "number") {
          track.scores[envelope.from] = {
            name: payload.name || envelope.from,
            score: payload.score,
          };
        }
        continue;
      }

      if (kind === "agent_propose") {
        const { data } = envelope.payload as NegotiationEnvelopePayload;
        const candidateId = data.candidate_id as string;
        ensureTrack(candidateId, candidateId, receivedAt);
        continue;
      }

      if (kind === "agent_vote") {
        const { data } = envelope.payload as NegotiationEnvelopePayload;
        const candidateId = data.candidate_id as string;
        const deviceId = (data.device_id as string) || envelope.from;
        const timeScore = data.time_score;
        const track = ensureTrack(candidateId, candidateId, receivedAt);
        if (typeof timeScore === "number") {
          track.scores[deviceId] = { name: deviceId, score: timeScore };
        }
        continue;
      }

      if (kind === "agent_consensus") {
        // Fill in the winning candidate's real label/date/start_time,
        // now that the wire has finally supplied them -- earlier
        // `propose`/`vote` traffic for this same id only ever had the
        // bare id to go on.
        const { data } = envelope.payload as NegotiationEnvelopePayload;
        const winnerId = data.winner as string;
        const track = ensureTrack(winnerId, (data.label as string) || winnerId, receivedAt);
        track.label = (data.label as string) || track.label;
        track.date = (data.date as string) || track.date;
        track.start_time = (data.start_time as string) || track.start_time;
      }
    }

    return Object.values(tracks).sort((a, b) => {
      const avgA = averageScore(a) ?? -Infinity;
      const avgB = averageScore(b) ?? -Infinity;
      return avgB - avgA;
    });
  }, [entries]);

  const consensus: ConsensusState | null = useMemo(() => {
    const consensusEntry = entries
      .filter(({ envelope }) => {
        const kind = envelopeKind(envelope);
        return kind === "consensus" || kind === "agent_consensus";
      })
      .at(-1);
    if (!consensusEntry) return null;

    const kind = envelopeKind(consensusEntry.envelope);
    if (kind === "agent_consensus") {
      const { data } = consensusEntry.envelope.payload as NegotiationEnvelopePayload;
      return {
        plan: {
          id: data.winner as string,
          label: (data.label as string) || (data.winner as string),
          date: data.date as string | undefined,
          start_time: data.start_time as string | undefined,
          details: {
            consensus_type: String(data.consensus_type ?? ""),
            final_score: String(data.final_score ?? ""),
          },
        },
        decidedAt: consensusEntry.receivedAt,
      };
    }

    const payload = consensusEntry.envelope.payload as ConsensusPayload;
    return { plan: payload.consensus, decidedAt: consensusEntry.receivedAt };
  }, [entries]);

  return { proposals, consensus };
}
