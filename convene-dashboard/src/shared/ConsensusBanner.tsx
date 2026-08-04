import type { ConsensusState } from "./types";
import { formatProposalWhen, icsDownloadHref, icsFileName } from "./display";

interface ConsensusBannerProps {
  consensus: ConsensusState;
  // Only meaningful for a real participant -- an observer isn't the one
  // attending the plan, so it gets no "add to calendar" action.
  showIcsLink: boolean;
}

export function ConsensusBanner({ consensus, showIcsLink }: ConsensusBannerProps) {
  return (
    <div className="consensus-banner">
      <div className="consensus-banner-label">Plan decided</div>
      <div className="consensus-banner-title">{consensus.plan.label}</div>
      <div className="consensus-banner-meta">
        {formatProposalWhen(consensus.plan) && (
          <span>{formatProposalWhen(consensus.plan)}</span>
        )}
        {consensus.plan.details &&
          Object.entries(consensus.plan.details).map(([key, value]) => (
            <span key={key} className="consensus-banner-chip">
              {value}
            </span>
          ))}
        <span className="consensus-banner-time">
          decided at {consensus.decidedAt}
        </span>
      </div>
      {showIcsLink && (
        <a
          className="consensus-banner-ics"
          href={icsDownloadHref(consensus.plan)}
          download={icsFileName(consensus.plan)}
        >
          &#128197; Add to calendar (.ics)
        </a>
      )}
    </div>
  );
}
