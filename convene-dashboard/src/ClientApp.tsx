import { useEffect, useRef, useState } from "react";
import "./App.css";
import { useEnvelopeLog } from "./shared/useEnvelopeLog";
import { useNegotiationState } from "./shared/useNegotiationState";
import { ConsensusBanner } from "./shared/ConsensusBanner";
import { ProposalSidebar } from "./shared/ProposalSidebar";
import { NegotiationLog } from "./shared/NegotiationLog";
import { processMessage, summarizePreferences, type AgentPreferences } from "./client/mockAgent";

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

const WS_HOST = "localhost:8000";

type Tab = "room" | "preferences";

interface AgentChatMessage {
  id: number;
  from: "you" | "agent";
  text: string;
}

function ClientApp() {
  const [tab, setTab] = useState<Tab>("room");
  const logEndRef = useRef<HTMLDivElement | null>(null);
  const agentChatEndRef = useRef<HTMLDivElement | null>(null);

  const params = new URLSearchParams(window.location.search);
  const roomId = params.get("room") || "demo-room";
  const clientId = params.get("id") || "device_001";
  const displayName = params.get("name") || clientId;

  const { status, entries, send } = useEnvelopeLog(`ws://${WS_HOST}/ws/${roomId}/${clientId}`);
  const { proposals, consensus } = useNegotiationState(entries);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [entries, tab]);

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

  return (
    <section id="center">
      <div className="dashboard-header">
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
        </p>
      </div>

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
