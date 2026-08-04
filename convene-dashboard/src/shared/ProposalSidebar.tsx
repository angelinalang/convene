import type { ProposalTrack, ConsensusState } from "./types";
import { averageScore, colorForSender, formatProposalWhen } from "./display";

interface ProposalSidebarProps {
  proposals: ProposalTrack[];
  consensus: ConsensusState | null;
}

export function ProposalSidebar({ proposals, consensus }: ProposalSidebarProps) {
  return (
    <aside className="scoreboard">
      <div className="scoreboard-header">Proposed plans</div>

      {proposals.length === 0 && (
        <p className="scoreboard-empty">No plans proposed yet.</p>
      )}

      {proposals.map((track) => {
        const avg = averageScore(track);
        const isWinner = consensus?.plan.id === track.id;
        return (
          <div
            key={track.id}
            className={"scoreboard-card" + (isWinner ? " scoreboard-card--winner" : "")}
          >
            <div className="scoreboard-card-header">
              <span className="scoreboard-card-label">{track.label}</span>
              {avg !== null && (
                <span className="scoreboard-card-avg">{avg.toFixed(1)}</span>
              )}
            </div>
            {formatProposalWhen(track) && (
              <div className="scoreboard-card-when">{formatProposalWhen(track)}</div>
            )}
            <div className="scoreboard-card-scores">
              {Object.entries(track.scores).map(([clientId, s]) => (
                <div key={clientId} className="scoreboard-score-row">
                  <span
                    className="scoreboard-score-dot"
                    style={{ background: colorForSender(clientId) }}
                  />
                  <span className="scoreboard-score-name">{s.name}</span>
                  <span className="scoreboard-score-value">{s.score.toFixed(1)}</span>
                </div>
              ))}
              {Object.keys(track.scores).length === 0 && (
                <div className="scoreboard-score-row scoreboard-score-row--empty">
                  no scores yet
                </div>
              )}
            </div>
          </div>
        );
      })}
    </aside>
  );
}
