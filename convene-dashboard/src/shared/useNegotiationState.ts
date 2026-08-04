import { useMemo } from "react";
import { envelopeKind, type LogEntry, type ProposalPayload, type ConsensusPayload } from "./protocol";
import type { ProposalTrack, ConsensusState } from "./types";
import { averageScore } from "./display";

// Derived, not separately-tracked, state: `entries` (the observed log)
// is the single source of truth, and the scoreboard/consensus banner are
// just different views over it. Replaying the same log always
// reproduces the same sidebar/banner -- nothing is mutated in place.
export function useNegotiationState(entries: LogEntry[]) {
  const proposals: ProposalTrack[] = useMemo(() => {
    const tracks: Record<string, ProposalTrack> = {};

    for (const { receivedAt, envelope } of entries) {
      if (envelopeKind(envelope) !== "proposal") continue;
      const payload = envelope.payload as ProposalPayload;
      const { proposal } = payload;

      const existing = tracks[proposal.id];
      tracks[proposal.id] = {
        ...proposal,
        scores: { ...existing?.scores },
        lastUpdated: receivedAt,
      };

      if (typeof payload.score === "number") {
        tracks[proposal.id].scores[envelope.from] = {
          name: payload.name || envelope.from,
          score: payload.score,
        };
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
      .filter(({ envelope }) => envelopeKind(envelope) === "consensus")
      .at(-1);
    if (!consensusEntry) return null;
    const payload = consensusEntry.envelope.payload as ConsensusPayload;
    return { plan: payload.consensus, decidedAt: consensusEntry.receivedAt };
  }, [entries]);

  return { proposals, consensus };
}
