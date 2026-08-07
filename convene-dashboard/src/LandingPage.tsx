import { useState } from "react";
import "./App.css";

// The actual front door of the app. Two cards:
//
//   - Create Room: generates a random 4-digit room code (not chosen by
//     the creator) and navigates the creator straight in as that room's
//     (soon-to-be) host. server.py determines who's actually host by
//     who connects first into a fresh room_id -- this card's whole job
//     is just to mint a fresh code and get the creator there first.
//   - Join Room: unchanged shape from before (room code + name). Landing
//     in the room is now explicitly gated by the host's admission queue
//     (see ClientApp.tsx's pending/waiting-screen handling) rather than
//     walking straight into the negotiation view -- but from this card's
//     point of view, nothing changed.
//
// "Observe a Room" is intentionally no longer here -- see main.tsx,
// ?view=observe still works, it's just not linked from the homepage
// anymore (ROOM-ADMISSION-PLAN.md section 4.1).
//
// This page holds no room state itself and makes no network connection --
// it only ever navigates (a full page load, not client-side routing) to
// ClientApp, which independently owns its own connection exactly as
// before. See main.tsx for how the `?view=` param is resolved.

function slugify(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

// A short random suffix so two people who both type "Alex" don't collide
// on the same client_id in a room -- server.py rejects a second connection
// under an already-active client_id rather than silently overwriting it.
function shortId(): string {
  return Math.random().toString(36).slice(2, 7);
}

// Random 4-digit room code (1000-9999), per ROOM-ADMISSION-PLAN.md
// section 4.1 -- the creator doesn't choose it, it's generated for them.
function randomRoomCode(): string {
  return String(Math.floor(1000 + Math.random() * 9000));
}

function CreateRoomCard() {
  const [name, setName] = useState("");

  const nameSlug = slugify(name);
  const canCreate = nameSlug.length > 0;

  function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!canCreate) return;
    const roomCode = randomRoomCode();
    const clientId = `${nameSlug}-${shortId()}`;
    const params = new URLSearchParams({
      view: "client",
      room: roomCode,
      id: clientId,
      name: name.trim(),
    });
    window.location.href = `/?${params.toString()}`;
  }

  return (
    <form className="landing-card" onSubmit={handleCreate}>
      <h2 className="landing-card-title">Create Room</h2>
      <p className="landing-card-sub">
        Get a fresh room code and go in as its host. You'll control who
        gets in, and when the negotiation starts.
      </p>
      <label className="landing-field">
        <span>Your name</span>
        <input
          type="text"
          placeholder="e.g. Alex"
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoComplete="off"
        />
      </label>
      <button type="submit" className="landing-cta" disabled={!canCreate}>
        Create Room
      </button>
    </form>
  );
}

function LandingPage() {
  // If a `?room=` param is already present (e.g. from a host's copied
  // join link), pre-fill the Join Room panel's room code so the friend
  // only has to type their name -- see ROOM-ADMISSION-PLAN.md section
  // 4.1. The Join panel below reads this same param on first render via
  // its own component state initializer.
  const prefillRoom = new URLSearchParams(window.location.search).get("room") || "";

  return (
    <section id="center" className="landing">
      <div className="landing-brand">
        <h1 className="landing-wordmark">Convene</h1>
        <p className="landing-tagline">
          Personal agents negotiate on your behalf. You just tell yours what you need.
        </p>
      </div>

      <div className="landing-cards">
        <CreateRoomCard />
        <JoinCardWithPrefill prefillRoom={prefillRoom} />
      </div>
    </section>
  );
}

// Separate wrapper so useState's initial value can depend on the room
// param without re-deriving it on every render of the plain JoinCard.
function JoinCardWithPrefill({ prefillRoom }: { prefillRoom: string }) {
  const [room, setRoom] = useState(prefillRoom);
  const [name, setName] = useState("");

  const roomSlug = slugify(room);
  const nameSlug = slugify(name);
  const canJoin = roomSlug.length > 0 && nameSlug.length > 0;

  function handleJoin(e: React.FormEvent) {
    e.preventDefault();
    if (!canJoin) return;
    const clientId = `${nameSlug}-${shortId()}`;
    const params = new URLSearchParams({
      view: "client",
      room: roomSlug,
      id: clientId,
      name: name.trim(),
    });
    window.location.href = `/?${params.toString()}`;
  }

  return (
    <form className="landing-card landing-card--secondary" onSubmit={handleJoin}>
      <h2 className="landing-card-title">Join Room</h2>
      <p className="landing-card-sub">
        Connect as a participant. Your agent will speak on your behalf,
        once the host lets you in.
      </p>
      <label className="landing-field">
        <span>Room code</span>
        <input
          type="text"
          placeholder="e.g. 4821"
          value={room}
          onChange={(e) => setRoom(e.target.value)}
          autoComplete="off"
        />
      </label>
      <label className="landing-field">
        <span>Your name</span>
        <input
          type="text"
          placeholder="e.g. Alex"
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoComplete="off"
        />
      </label>
      <button type="submit" className="landing-cta landing-cta--secondary" disabled={!canJoin}>
        Join Room
      </button>
    </form>
  );
}

export default LandingPage;