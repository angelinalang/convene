import type { ProposalDetails } from "./protocol";

export type { ProposalDetails };

// A tracked candidate plan, as seen by the sidebar: the latest-known
// details for it, plus every score any agent has contributed so far,
// keyed by sender client_id so re-scoring the same candidate updates in
// place instead of duplicating.
export interface ProposalTrack extends ProposalDetails {
  scores: Record<string, { name: string; score: number }>;
  lastUpdated: string;
}

export interface ConsensusState {
  plan: ProposalDetails;
  decidedAt: string;
}
