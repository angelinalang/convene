import { useEffect, useRef } from "react";
import "./App.css";
import { useEnvelopeLog } from "./shared/useEnvelopeLog";
import { useNegotiationState } from "./shared/useNegotiationState";
import { ConsensusBanner } from "./shared/ConsensusBanner";
import { ProposalSidebar } from "./shared/ProposalSidebar";
import { NegotiationLog } from "./shared/NegotiationLog";
import { wsOrigin } from "./shared/wsBase";

// The dashboard is an OBSERVER, not a participant. It never sends traffic
// into the system -- it only watches. The server mirrors every envelope
// dispatched between participants (direct, broadcast, and error frames)
// to every observer in the room. If this connection is detached, the
// system keeps running exactly as before; the dashboard just loses
// visibility. That's the point.
//
// This view is only ever reached at its own URL (no ?view= param, or an
// unrecognized one) -- see main.tsx. It has no knowledge of ClientApp and
// vice versa; they are two independent front doors onto the same room.
//
// Transport origin derived from the page's own origin -- see
// shared/wsBase.ts -- not a hardcoded "localhost:8000". Same reasoning
// as ClientApp.tsx: this is what lets the identical build work whether
// reached from the machine serving it, a phone on the LAN, or a phone
// on the internet once server.py is deployed publicly.

function ObserverApp() {
  const logEndRef = useRef<HTMLDivElement | null>(null);

  const roomId = new URLSearchParams(window.location.search).get("room") || "demo-room";
  const observerId = new URLSearchParams(window.location.search).get("id") || "dashboard";

  const { status, entries } = useEnvelopeLog(`${wsOrigin()}/observe/${roomId}/${observerId}`);
  const { proposals, consensus } = useNegotiationState(entries);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [entries]);

  return (
    <section id="center">
      <div className="dashboard-header">
        <a href="/" className="home-link">&larr; Convene</a>
        <h1>Convene Dashboard</h1>
        <p>
          <strong>Status:</strong>{" "}
          <span className={status === "Connected" ? "status-ok" : "status-down"}>
            {status}
          </span>
          {" \u00b7 "}
          <strong>Room:</strong> <code>{roomId}</code>
          {" \u00b7 "}
          <span className="observer-note">
            observing only &mdash; this view cannot send traffic
          </span>
        </p>
      </div>

      {consensus && <ConsensusBanner consensus={consensus} showIcsLink={false} />}

      <div className="main-layout">
        <NegotiationLog
          entries={entries}
          logEndRef={logEndRef}
          emptyMessage={
            <>
              No traffic observed yet. Waiting for participants in room{" "}
              <code>{roomId}</code>...
            </>
          }
        />
        <ProposalSidebar proposals={proposals} consensus={consensus} />
      </div>
    </section>
  );
}

export default ObserverApp;
