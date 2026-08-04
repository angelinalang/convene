import { useEffect, useRef, useState } from "react";
import type { Envelope, LogEntry } from "./protocol";

export type ConnectionStatus = "Connected" | "Disconnected";

// Connects to the given websocket URL, accumulates every received
// envelope into a log, and exposes a way to append locally-originated
// envelopes too (used by the client view, which sends into the room and
// wants to see its own outgoing traffic immediately -- the server never
// echoes a broadcast back to its own sender).
export function useEnvelopeLog(wsUrl: string) {
  const [status, setStatus] = useState<ConnectionStatus>("Disconnected");
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const nextId = useRef(0);
  const socketRef = useRef<WebSocket | null>(null);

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
      let envelope: Envelope;
      try {
        envelope = JSON.parse(event.data);
      } catch {
        // Not JSON -- still show it, so nothing silently vanishes.
        envelope = { from: "?", to: null, payload: event.data };
      }
      appendLocal(envelope);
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

  return { status, entries, send };
}
