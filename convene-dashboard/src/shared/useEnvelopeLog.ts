import { useEffect, useRef, useState } from "react";
import type { ControlMessage, Envelope, LogEntry } from "./protocol";
import { isControlEnvelope } from "./protocol";

export type ConnectionStatus = "Connected" | "Disconnected";

// Connects to the given websocket URL, accumulates every received
// envelope into a log, and exposes a way to append locally-originated
// envelopes too (used by the client view, which sends into the room and
// wants to see its own outgoing traffic immediately -- the server never
// echoes a broadcast back to its own sender).
//
// `control` envelopes (the host-admission handshake -- see
// shared/protocol.ts) are handled separately from the negotiation log:
// they're transport-level plumbing, not something a human should see as
// a chat line, so they're routed to `onControl` instead of `entries`.
export function useEnvelopeLog(wsUrl: string, onControl?: (control: ControlMessage) => void) {
  const [status, setStatus] = useState<ConnectionStatus>("Disconnected");
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const nextId = useRef(0);
  const socketRef = useRef<WebSocket | null>(null);
  const onControlRef = useRef(onControl);

  useEffect(() => {
    onControlRef.current = onControl;
  }, [onControl]);

  const appendLocal = (envelope: Envelope) => {
    setEntries((current) => [
      ...current,
      { id: nextId.current++, receivedAt: new Date().toLocaleTimeString(), envelope },
    ]);
  };

  useEffect(() => {
    const ws = new WebSocket(wsUrl);
    socketRef.current = ws;

    ws.onopen = () => setStatus("Connected");

    ws.onmessage = (event) => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(event.data);
      } catch {
        // Not JSON -- still show it, so nothing silently vanishes.
        appendLocal({ from: "?", to: null, payload: event.data });
        return;
      }

      if (isControlEnvelope(parsed)) {
        onControlRef.current?.(parsed.control);
        return;
      }

      appendLocal(parsed as Envelope);
    };

    ws.onclose = () => setStatus("Disconnected");
    ws.onerror = (error) => console.error(error);

    return () => {
      ws.close();
      socketRef.current = null;
    };
  }, [wsUrl]);

  // Send an envelope into the room over the live socket, AND append it
  // to our own local log (the server only mirrors traffic to observers
  // and *other* participants -- it never echoes a sender's own message
  // back to them, so without this, a participant would never see their
  // own agent's outgoing messages in their own view).
  const send = (envelope: Envelope) => {
    socketRef.current?.send(JSON.stringify(envelope));
    appendLocal(envelope);
  };

  // Send a control envelope (admit/reject/start_negotiation -- host-only
  // actions). Never appended to the local log: control traffic isn't
  // negotiation traffic, and server.py never mirrors it to observers
  // either -- see server.py's module docstring.
  const sendControl = (from: string, control: ControlMessage) => {
    socketRef.current?.send(JSON.stringify({ from, to: null, control }));
  };

  return { status, entries, send, sendControl };
}