import { useEffect, useRef, useState } from "react";
import "./App.css";
import { useEnvelopeLog } from "./shared/useEnvelopeLog";
import { useNegotiationState } from "./shared/useNegotiationState";
import { ConsensusBanner } from "./shared/ConsensusBanner";
import { ProposalSidebar } from "./shared/ProposalSidebar";
import { NegotiationLog } from "./shared/NegotiationLog";
import { processMessage, summarizePreferences, type AgentPreferences } from "./client/mockAgent";
import type { ClientRole, ControlMessage } from "./shared/protocol";
import { wsOrigin } from "./shared/wsBase";

// This is the PARTICIPANT-FACING view -- what a real user sees on their
// own device. It connects as a genuine participant (not an observer),
// over the same real transport (server.py) as everything else.
//
// It has NO knowledge of observers or the dashboard. A participant
// cannot tell, from this view or from the traffic it sends/receives,
// that anything is watching. That's intentional (see ObserverApp.tsx for
// the separate, unrelated observer front door onto the same room).
//
// Message visibility here needs no client-side filtering: the transport
// itself only ever delivers a direct message to its sender and its
// recipient, and broadcasts to everyone. This view simply renders
// whatever this participant's own socket receives -- correctness is
// already enforced by server.py, not re-implemented here.
//
// NEW (ROOM-ADMISSION-PLAN.md section 4): this connection now also
// carries the host-admission handshake, over the envelope-level
// `control` field (a sibling of `payload`, handled entirely by
// useEnvelopeLog's `onControl` callback -- never mixed into the
// negotiation log). Depending on the `role` the server assigns on
// connect:
//   - "host": this device is the room's host. It gets the pending-queue
//     panel, a copyable join link, and the "Start Negotiation" button.
//   - "pending": this device is held in the host's queue. It sees a
//     holding screen instead of the normal room view until it's
//     admitted (or rejected).
//   - "participant": normal room view, no host controls -- this is what
//     an admitted non-host device (and every device once the room was
//     created before this feature existed) looks like.
//
// Transport origin (host/port/scheme) is derived from wherever this page
// itself was loaded from -- see shared/wsBase.ts -- rather than a
// hardcoded "localhost:8000". This is what makes the same build work
// unmodified whether it's opened from the laptop serving the app itself,
// a phone on the same LAN, or a phone anywhere on the internet once
// server.py is deployed to a public host.

type Tab = "room" | "preferences";

interface AgentChatMessage {
  id: number;
  from: "you" | "agent";
  text: string;
}

interface PendingEntry {
  clientId: string;
  name: string;
}

function ClientApp() {
  const [tab, setTab] = useState<Tab>("room");
  const logEndRef = useRef<HTMLDivElement | null>(null);
  const agentChatEndRef = useRef<HTMLDivElement | null>(null);

  const params = new URLSearchParams(window.location.search);
  const roomId = params.get("room") || "demo-room";
  const clientId = params.get("id") || "device_001";
  const displayName = params.get("name") || clientId;

  // --- Host-admission state --------------------------------------------
  //
  // All driven by `control` envelopes via useEnvelopeLog's `onControl`
  // callback below -- never part of the negotiation log. `role` starts
  // `null` until the server's `connected` control frame arrives (there's
  // a brief instant between opening the socket and hearing back).
  const [role, setRole] = useState<ClientRole | null>(null);
  const [pendingQueue, setPendingQueue] = useState<PendingEntry[]>([]);
  const [admissionStatus, setAdmissionStatus] = useState<"waiting" | "admitted" | "rejected">("waiting");
  const [negotiationStarted, setNegotiationStarted] = useState(false);

  function handleControl(control: ControlMessage) {
    switch (control.action) {
      case "connected":
        if (control.role) setRole(control.role);
        break;
      case "pending_joined":
        if (control.client_id) {
          setPendingQueue((current) => {
            if (current.some((p) => p.clientId === control.client_id)) return current;
            return [...current, { clientId: control.client_id!, name: control.name || control.client_id! }];
          });
        }
        break;
      case "admitted":
        setAdmissionStatus("admitted");
        setRole("participant");
        break;
      case "rejected":
        setAdmissionStatus("rejected");
        break;
      case "start_negotiation":
        setNegotiationStarted(true);
        break;
      default:
        break;
    }
  }

  // `?name=` on the connection URL itself -- server.py reads this purely
  // to give the host's pending-queue notification something readable to
  // show (see server.py's participant_endpoint); it's never used for
  // addressing.
  const wsUrl = `${wsOrigin()}/ws/${roomId}/${clientId}?name=${encodeURIComponent(displayName)}`;
  const { status, entries, send, sendControl } = useEnvelopeLog(wsUrl, handleControl);
  const { proposals, consensus } = useNegotiationState(entries);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [entries, tab]);

  const isHost = role === "host";
  const isPending = role === "pending";

  const joinLink = `${window.location.origin}/?room=${encodeURIComponent(roomId)}`;
  const [linkCopied, setLinkCopied] = useState(false);

  function copyJoinLink() {
    navigator.clipboard?.writeText(joinLink).then(
      () => {
        setLinkCopied(true);
        setTimeout(() => setLinkCopied(false), 1500);
      },
      () => {
        /* clipboard unavailable -- link is still visible/selectable, so
           no further fallback needed */
      },
    );
  }

  function admit(entry: PendingEntry) {
    sendControl(clientId, { action: "admit", client_id: entry.clientId });
    setPendingQueue((current) => current.filter((p) => p.clientId !== entry.clientId));
  }

  function reject(entry: PendingEntry) {
    sendControl(clientId, { action: "reject", client_id: entry.clientId });
    setPendingQueue((current) => current.filter((p) => p.clientId !== entry.clientId));
  }

  function startNegotiation() {
    sendControl(clientId, { action: "start_negotiation" });
    setNegotiationStarted(true);
  }

  // --- Preferences tab state -------------------------------------------
  //
  // `preferences` is OWNED BY THE AGENT (currently the placeholder mock
  // agent in client/mockAgent.ts, later Sanket's real one). The human
  // never edits these fields directly -- the sidebar is a pure render of
  // whatever the agent currently believes, and only changes as a side
  // effect of the agent processing a chat message. This is deliberate
  // scaffolding: swapping the mock agent for a real one later shouldn't
  // require changing this component at all.
  const [preferences, setPreferences] = useState<AgentPreferences>({});
  const [agentChat, setAgentChat] = useState<AgentChatMessage[]>([
    {
      id: -1,
      from: "agent",
      text: `Hi, I'm ${displayName}'s agent. Tell me about your dietary needs, budget, timing, or anything else, and I'll take it into account while I talk with the group.`,
    },
  ]);
  const [draft, setDraft] = useState("");
  const nextAgentMsgId = useRef(0);

  useEffect(() => {
    agentChatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [agentChat, tab]);

  function submitToAgent() {
    const text = draft.trim();
    if (!text) return;
    setDraft("");

    const userMsg: AgentChatMessage = { id: nextAgentMsgId.current++, from: "you", text };
    const reply = processMessage(text, preferences);
    const agentMsg: AgentChatMessage = {
      id: nextAgentMsgId.current++,
      from: "agent",
      text: reply.message,
    };
    setAgentChat((current) => [...current, userMsg, agentMsg]);

    if (reply.updatedPreferences) {
      setPreferences(reply.updatedPreferences);

      // Silent, automatic -- no approval step. The agent has updated
      // what it knows and immediately acts on it by informing the room.
      send({
        from: clientId,
        to: null,
        payload: {
          name: `${displayName}'s agent`,
          preferences: summarizePreferences(reply.updatedPreferences),
        },
      });
    }
  }

  const preferenceEntries = Object.entries(summarizePreferences(preferences));

  // --- Pending / rejected holding screen --------------------------------
  //
  // A joined-but-not-yet-admitted client sees this instead of the normal
  // room view entirely -- no Room/Preferences tabs, no negotiation log --
  // until a `control: admitted` frame arrives (or `rejected`, which shows
  // a distinct message). See ROOM-ADMISSION-PLAN.md section 4.4.
  if (isPending && admissionStatus !== "admitted") {
    const rejected = admissionStatus === "rejected";
    return (
      <section id="center">
        <div className="dashboard-header">
          <a href="/" className="home-link">&larr; Convene</a>
          <h1>Convene</h1>
        </div>
        <div className={"waiting-screen" + (rejected ? " waiting-screen--rejected" : "")}>
          {!rejected && <div className="waiting-spinner" />}
          <h2 className="waiting-screen-title">
            {rejected ? "The host didn't let you in" : "Waiting for the host to let you in"}
          </h2>
          <p className="waiting-screen-sub">
            {rejected
              ? "Your request to join this room was declined. You can try a different room code, or ask the host to try again."
              : `You're in room ${roomId}'s queue. Hang tight -- the host will see your name and admit you shortly.`}
          </p>
        </div>
      </section>
    );
  }

  return (
    <section id="center">
      <div className="dashboard-header">
        <a href="/" className="home-link">&larr; Convene</a>
        <h1>Convene</h1>
        <p>
          <strong>Status:</strong>{" "}
          <span className={status === "Connected" ? "status-ok" : "status-down"}>
            {status}
          </span>
          {" \u00b7 "}
          <strong>Room:</strong> <code>{roomId}</code>
          {" \u00b7 "}
          <strong>You:</strong> <code>{displayName}</code>
          {isHost && (
            <>
              {" \u00b7 "}
              <strong className="status-ok">Host</strong>
            </>
          )}
        </p>
      </div>

      {isHost && (
        <div className="host-panel">
          <div className="host-panel-row">
            <span className="host-panel-label">Join link</span>
            <code className="host-join-link">{joinLink}</code>
            <button type="button" className="host-copy-btn" onClick={copyJoinLink}>
              {linkCopied ? "Copied!" : "Copy"}
            </button>
          </div>

          <div>
            <span className="host-panel-label">Waiting to join</span>
            <div className="host-pending-list">
              {pendingQueue.length === 0 && (
                <p className="host-pending-empty">No one's waiting right now.</p>
              )}
              {pendingQueue.map((entry) => (
                <div key={entry.clientId} className="host-pending-row">
                  <span className="host-pending-name">{entry.name}</span>
                  <div className="host-pending-actions">
                    <button type="button" className="host-admit-btn" onClick={() => admit(entry)}>
                      Admit
                    </button>
                    <button type="button" className="host-reject-btn" onClick={() => reject(entry)}>
                      Reject
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <button
            type="button"
            className="host-start-btn"
            onClick={startNegotiation}
            disabled={negotiationStarted}
          >
            {negotiationStarted ? "Negotiation started" : "Start Negotiation"}
          </button>
        </div>
      )}

      {consensus && <ConsensusBanner consensus={consensus} showIcsLink={true} />}

      <div className="client-tabs">
        <button
          className={"client-tab" + (tab === "room" ? " client-tab--active" : "")}
          onClick={() => setTab("room")}
        >
          Room
        </button>
        <button
          className={"client-tab" + (tab === "preferences" ? " client-tab--active" : "")}
          onClick={() => setTab("preferences")}
        >
          Preferences
        </button>
      </div>

      {tab === "room" && (
        <div className="main-layout">
          <NegotiationLog
            entries={entries}
            logEndRef={logEndRef}
            emptyMessage={
              <>
                No messages yet. Your agent will speak here once negotiation starts
                in room <code>{roomId}</code>.
              </>
            }
          />
          <ProposalSidebar proposals={proposals} consensus={consensus} />
        </div>
      )}

      {tab === "preferences" && (
        <div className="main-layout">
          <div className="chatroom agent-chat">
            {agentChat.map((m) => (
              <div
                key={m.id}
                className={"agent-chat-row" + (m.from === "you" ? " agent-chat-row--you" : "")}
              >
                <div className="agent-chat-bubble">{m.text}</div>
              </div>
            ))}
            <div ref={agentChatEndRef} />
            <form
              className="agent-chat-input-row"
              onSubmit={(e) => {
                e.preventDefault();
                submitToAgent();
              }}
            >
              <input
                type="text"
                className="agent-chat-input"
                placeholder="Tell your agent about your preferences..."
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
              <button type="submit" className="agent-chat-send">
                Send
              </button>
            </form>
          </div>

          <aside className="scoreboard">
            <div className="scoreboard-header">Your preferences</div>
            <p className="preferences-note">
              Owned by your agent &mdash; talk to it to update this.
            </p>
            {preferenceEntries.length === 0 && (
              <p className="scoreboard-empty">
                Your agent doesn't know any preferences yet.
              </p>
            )}
            {preferenceEntries.map(([key, value]) => (
              <div key={key} className="preferences-card">
                <span className="preferences-card-key">{key.replace("_", " ")}</span>
                <span className="preferences-card-value">{value}</span>
              </div>
            ))}
          </aside>
        </div>
      )}
    </section>
  );
}

export default ClientApp;