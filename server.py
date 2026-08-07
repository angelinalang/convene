# server.py
#
# Protocol-agnostic message bus.
#
# The server has no concept of message-type awareness, and still treats
# `payload` as fully opaque -- it is a message highway with three kinds
# of connections:
#
#   - Participants (`/ws/{room_id}/{client_id}`)
#       Equal peers once admitted. Can send and receive. Routed by the
#       `to` field:
#         - `to` is a specific client_id  -> deliver directly to that
#           participant only.
#         - `to` is omitted / null / "*"  -> broadcast to every other
#           participant in the room.
#       Participants never know observers exist -- observer ids are never
#       resolvable as a `to` target.
#
#   - Pending clients (also `/ws/{room_id}/{client_id}`, held apart)
#       NEW: the server now has one narrow, explicitly-scoped concept of
#       role -- host-controlled admission. The first client to connect
#       into a fresh room becomes that room's host; every subsequent
#       connection is held in `room.pending`, structurally separate from
#       `room.participants`, until the host admits it (same inertness
#       pattern as observers below: pending clients can't send or receive
#       negotiation traffic, and their ids are never resolvable as a `to`
#       target). This is driven entirely by a new envelope-level `control`
#       field -- a sibling of `payload`, not nested inside it, so
#       `payload` remains exactly as opaque to the transport as it always
#       was. See docs/CONTRACTS.md's `control` section for the full
#       shape/rules.
#
#   - Observers (`/observe/{room_id}/{client_id}`)
#       Read-only. Never send traffic into the system. Every envelope that
#       the server actually dispatches to a participant -- direct,
#       broadcast, or an error frame -- is also mirrored to every observer
#       in the room, verbatim. Detaching all observers changes nothing
#       about how participants communicate; it only removes visibility.
#       This is the dashboard's sole way of seeing the system. `control`
#       envelopes (admission handshake) are never mirrored to observers --
#       they're plumbing for the host, not negotiation traffic.
#
# `payload` is never inspected or mutated. Every envelope actually
# dispatched to a participant (direct, broadcast, or error) is mirrored to
# observers exactly once -- a broadcast to N participants is one mirror
# copy, not N, even though it fans out to N sockets. On successful
# delivery, nothing is sent back to the sender (messages are assumed
# delivered). On failure,
# the server sends one error envelope back down the sender's own socket,
# using the same envelope shape as everything else -- and that error frame
# is mirrored to observers too, since it's still real traffic on the bus.
#
# Participant join/leave is also announced -- a factual presence report,
# broadcast to other participants and mirrored to observers, the same way
# as any other traffic. Observer presence is never announced to anyone,
# even to each other. Pending-queue membership (who's waiting, who got
# admitted/rejected) is never announced either, except to the host --
# from every other participant's point of view, an admitted client simply
# appears exactly like any join always has.

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("convene.server")

app = FastAPI()

BROADCAST_SENTINEL = "*"
SERVER_SENDER_ID = "_server"

# Bundle-relative paths, not CWD-relative ones. Source checkouts resolve this
# to the repo root (Path(__file__).parent) same as always; a PyInstaller
# --onefile build extracts everything under a temp dir at sys._MEIPASS, and
# the process's actual CWD when double-clicked is unrelated to either --
# reading `Path("data/fixtures/...")` directly (CWD-relative) would silently
# break in exactly that case. Both the fixture default below and the
# dashboard dist mount route through this so they agree on the same base.
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).parent)

# --- Auto-launched coordinator (zero user-intervention) --------------------
#
# Previously the coordinator was a standalone script a human had to launch
# manually per room (`python -m agent.coordinator --room-id ...`). That's
# real "user intervention," which defeats the "walk away" pitch even once
# the transport itself is reachable from anywhere. Instead, the moment a
# room's HOST connects (i.e. the room is created), server.py spawns
# run_coordinator() itself as a background asyncio task, connecting back
# into its own room over a normal loopback websocket connection -- exactly
# like any other participant, just started by the server instead of a
# person. This reuses agent/coordinator.py entirely unmodified, including
# the start_negotiation gate (see ROOM-ADMISSION-PLAN.md section 4.3):
# the coordinator connects immediately but sits idle until the host clicks
# "Start Negotiation," so there's no race with the room still being empty.
#
# Scope note: which scenario/fixture a room negotiates is not yet
# host-selectable from the UI -- every auto-launched coordinator currently
# uses the same default fixture every CLI-launched coordinator used
# before this change. Wiring a host-chosen topic through is a separate,
# still-open product decision (see ROOM-ADMISSION-PLAN.md), not something
# this change silently decides.
COORDINATOR_CLIENT_ID = "coordinator"
DEFAULT_FIXTURE_PATH = str(_BUNDLE_DIR / "data" / "fixtures" / "scenario_team_dinner.json")

# Host/port the coordinator's own outbound websocket connects back to,
# to reach this same server. Configurable via env vars because the
# server can't reliably introspect the address uvicorn was actually
# bound to/exposed as (this matters once deployed -- see DEPLOYMENT.md).
# Defaults match this file's own historical local-dev default (port 8000
# on loopback), so nothing changes for anyone running exactly as before.
COORDINATOR_SELF_HOST = os.environ.get("CONVENE_COORDINATOR_HOST", "127.0.0.1")
COORDINATOR_SELF_PORT = os.environ.get("CONVENE_COORDINATOR_PORT", "8000")


class Room:
    """A room's participant, pending, and observer connections.

    Kept as separate pools -- not one dict with a "role" flag -- so that
    observers and pending clients are structurally unreachable as a `to`
    target. There's no branch in the routing logic that could
    accidentally address either; their ids simply aren't in the pool that
    `to` is resolved against.
    """

    def __init__(self) -> None:
        self.participants: dict[str, WebSocket] = {}
        self.observers: dict[str, WebSocket] = {}
        # Connected, but not yet admitted by the host. A pending client
        # can't send or receive negotiation traffic -- same inertness
        # pattern as observers -- until a control{action:"admit"} moves
        # it into `participants`.
        self.pending: dict[str, WebSocket] = {}
        # The first client to connect into a fresh room becomes its host
        # (i.e. "create a room" == "be the first to connect into a fresh
        # room_id"). `None` until that first connection happens. If the
        # host later disconnects, this resets to `None` so the next
        # connecting client becomes the new host -- see the `finally`
        # block in `participant_endpoint`.
        self.host_id: str | None = None
        # The auto-launched coordinator's own background task (see module
        # docstring above) -- `None` until the room's host has connected
        # at least once. Tracked so it can be cancelled once the room's
        # real occupants are gone, rather than leaking a live task/socket
        # connected into a room nobody is using anymore.
        self.coordinator_task: "asyncio.Task | None" = None

    def is_empty(self) -> bool:
        """True once no *real* occupant remains.

        The coordinator's own connection lives in `self.participants`
        (it's just another participant, by design), but it must not
        count toward keeping a room alive -- otherwise a room would
        never be cleaned up once a coordinator was spawned into it, even
        after every human has left. Excluded here rather than kept out
        of `participants` entirely, so it still behaves exactly like any
        other participant for routing/broadcast purposes.
        """
        real_participants = {cid for cid in self.participants if cid != COORDINATOR_CLIENT_ID}
        return not real_participants and not self.observers and not self.pending


rooms: dict[str, Room] = {}


def get_room(room_id: str) -> Room:
    return rooms.setdefault(room_id, Room())


async def _safe_send(websocket: WebSocket, envelope: dict) -> None:
    """Send, swallowing failures so one dead socket can't disrupt anything
    else. Used for observer mirrors and presence fan-out, where the rest
    of the system must keep working regardless of one recipient's health."""
    try:
        await websocket.send_text(json.dumps(envelope))
    except Exception:
        logger.exception("failed to send to a socket (mirror or delivery)")


async def _send_control(websocket: WebSocket, to: str | None, control: dict) -> None:
    """Send a transport-level control envelope -- the host-admission
    handshake (connected / pending_joined / admitted / rejected /
    start_negotiation). `control` is a sibling of `payload`, not nested
    inside it: `{"from": "_server", "to": ..., "control": {...}}`. Never
    mirrored to observers -- see module docstring."""
    await _safe_send(websocket, {
        "from": SERVER_SENDER_ID,
        "to": to,
        "control": control,
    })


async def mirror_to_observers(room: Room, envelope: dict) -> None:
    """Copy an envelope, verbatim, to every observer in the room.

    Iterates over a snapshot (`list(...)`) of the observers, not the live
    dict view. `_safe_send` awaits, which yields control -- if another
    observer connects or disconnects on this room while we're mid-loop,
    mutating `room.observers` underneath a live dict view would raise
    `RuntimeError: dictionary changed size during iteration`. A snapshot
    is immune to that: it's a fixed list taken before mutation could
    happen, so any concurrent join/leave just gets included or excluded
    from this one mirror pass, never blows up the loop.
    """
    for observer_ws in list(room.observers.values()):
        await _safe_send(observer_ws, envelope)


async def _send_to_participant(target_ws: WebSocket, envelope: dict) -> None:
    """Raw delivery to one participant socket. No mirroring -- callers are
    responsible for mirroring exactly once per envelope, even when an
    envelope fans out to multiple participants (broadcast)."""
    await target_ws.send_text(json.dumps(envelope))


async def dispatch(room: Room, target_ws: WebSocket, envelope: dict) -> None:
    """Deliver an envelope to a single participant and mirror it to
    observers once. Use this for direct messages and error frames --
    anything where exactly one participant receives the envelope."""
    await _send_to_participant(target_ws, envelope)
    await mirror_to_observers(room, envelope)


async def dispatch_broadcast(room: Room, target_wss: list[WebSocket], envelope: dict) -> None:
    """Deliver one envelope to many participants (broadcast fan-out), but
    mirror to observers exactly once for the whole broadcast -- not once
    per recipient. This is the single choke point for broadcasts,
    specifically to avoid the bug where an observer sees N-1 copies of a
    broadcast to N participants."""
    for target_ws in target_wss:
        await _send_to_participant(target_ws, envelope)
    await mirror_to_observers(room, envelope)


async def send_error(room: Room, websocket: WebSocket, to: str | None, reason: str, detail: str = "") -> None:
    """Send an error envelope back down the sender's own socket, and
    mirror it to observers like any other traffic."""
    envelope = {
        "from": SERVER_SENDER_ID,
        "to": to,
        "payload": {"error": reason, "detail": detail},
    }
    logger.info("error -> %s: %s (%s)", to, reason, detail)
    await dispatch(room, websocket, envelope)


async def broadcast_presence_event(
    room: Room,
    room_id: str,
    event: str,
    client_id: str,
    exclude_client_id: str | None = None,
) -> None:
    """Notify every other participant, and every observer, that a
    participant joined or left.

    This is purely a factual report -- the server is not deciding
    anything, just announcing a membership change it already observed.
    Only ever sent for *participant* presence. Observers are invisible by
    design, even to each other -- no event is ever emitted for an
    observer connecting or disconnecting. Pending clients are likewise
    invisible until admitted -- landing in `room.pending` never fires
    this event; only the later move into `room.participants` (on admit)
    does, and at that point it's indistinguishable from any other join.

    Mirrors to observers directly, rather than only as a side effect of
    `dispatch()` on a participant send -- otherwise a "last participant
    left" event would never reach observers, since there'd be no
    remaining participant to dispatch to.
    """
    envelope = {
        "from": SERVER_SENDER_ID,
        "to": None,
        "payload": {"event": event, "client_id": client_id, "room_id": room_id},
    }
    logger.info("presence -> room %s: %s %s", room_id, client_id, event)

    # Snapshot with list(...) for the same reason as mirror_to_observers:
    # `_safe_send` awaits, so a concurrent join/leave on this room could
    # otherwise mutate `room.participants` while this loop is still
    # iterating its live view, raising `RuntimeError: dictionary changed
    # size during iteration`. Iterating a fixed snapshot instead sidesteps
    # that entirely.
    for cid, ws in list(room.participants.items()):
        if cid == exclude_client_id:
            continue
        await _safe_send(ws, envelope)

    await mirror_to_observers(room, envelope)


async def deliver(room: Room, sender_id: str, envelope: dict) -> None:
    """Route a single envelope from a participant based on its `to` field.
    `to` is only ever resolved against `room.participants` -- observers
    and pending clients are not addressable."""
    sender_ws = room.participants[sender_id]
    to = envelope.get("to")

    # Direct message
    if to and to != BROADCAST_SENTINEL:
        target_ws = room.participants.get(to)
        if target_ws is None:
            await send_error(
                room, sender_ws, sender_id, "recipient_not_found",
                f"client_id '{to}' not in room",
            )
            return

        await dispatch(room, target_ws, envelope)
        return

    # Broadcast to every other participant in the room
    recipients = [ws for cid, ws in room.participants.items() if cid != sender_id]
    if not recipients:
        await send_error(
            room, sender_ws, sender_id, "room_empty",
            "no other participants in room to broadcast to",
        )
        return

    await dispatch_broadcast(room, recipients, envelope)


async def _admit(room: Room, room_id: str, client_id: str | None) -> None:
    """Move a client from `room.pending` into `room.participants`, tell
    it it's in, then broadcast the *existing* `participant_joined`
    presence event as normal -- to everyone else already in the room, an
    admitted client simply appears exactly like any join today. The
    queue itself stays invisible to non-hosts."""
    if not client_id:
        return
    target_ws = room.pending.pop(client_id, None)
    if target_ws is None:
        logger.warning(
            "admit for client_id %s in room %s ignored: not in pending",
            client_id, room_id,
        )
        return
    room.participants[client_id] = target_ws
    logger.info("host admitted %s into room %s", client_id, room_id)
    await _send_control(target_ws, client_id, {"action": "admitted"})
    await broadcast_presence_event(
        room, room_id, "participant_joined", client_id, exclude_client_id=client_id,
    )


async def _reject(room: Room, room_id: str, client_id: str | None) -> None:
    """Remove a client from `room.pending`, tell it it was rejected, then
    close its socket. Never touches `room.participants` -- a rejected
    client was never admitted, so there is no presence event to walk
    back."""
    if not client_id:
        return
    target_ws = room.pending.pop(client_id, None)
    if target_ws is None:
        logger.warning(
            "reject for client_id %s in room %s ignored: not in pending",
            client_id, room_id,
        )
        return
    logger.info("host rejected %s from room %s", client_id, room_id)
    await _send_control(target_ws, client_id, {"action": "rejected"})
    await target_ws.close()


async def _start_negotiation(room: Room, room_id: str) -> None:
    """Broadcast the host's green light to every current participant
    (this is how the coordinator, itself just another participant
    connection, learns it's allowed to send its first `plan_request` --
    see agent/coordinator.py). Snapshot the pool for the same
    concurrent-mutation reason as everywhere else in this file."""
    logger.info("host started negotiation in room %s", room_id)
    for ws in list(room.participants.values()):
        await _send_control(ws, None, {"action": "start_negotiation"})


async def _run_coordinator_in_room(room_id: str) -> None:
    """Background task body: run the (unmodified) coordinator agent
    against this room, over a normal websocket connection back into this
    same server -- see module docstring above for why. Any exception
    (including the coordinator's own websocket closing normally once
    consensus is reached) is caught and logged rather than propagated,
    since this runs detached via `asyncio.create_task` with nothing
    awaiting its result."""
    # Imported lazily, inside the task, rather than at module load time --
    # agent/coordinator.py pulls in `websockets` (the client library) as
    # a dependency distinct from `fastapi`'s own websocket support, and
    # there's no reason to pay that import cost for every server.py
    # process that never ends up spawning a coordinator (e.g. tests that
    # only exercise routing).
    from agent.coordinator import run_coordinator
    from agent import protocol as agent_protocol

    uri = f"ws://{COORDINATOR_SELF_HOST}:{COORDINATOR_SELF_PORT}/ws/{room_id}/{COORDINATOR_CLIENT_ID}"
    try:
        fixture = agent_protocol.load_fixture(DEFAULT_FIXTURE_PATH)
        expected_devices = [p["device_id"] for p in fixture["participants"]]
        logger.info(
            "auto-launching coordinator into room %s (uri=%s, expected_devices=%s)",
            room_id, uri, expected_devices,
        )
        await run_coordinator(COORDINATOR_CLIENT_ID, DEFAULT_FIXTURE_PATH, uri, expected_devices)
        logger.info("coordinator in room %s finished (consensus reached)", room_id)
    except asyncio.CancelledError:
        logger.info("coordinator in room %s cancelled (room emptied)", room_id)
        raise
    except Exception:
        logger.exception("coordinator in room %s exited unexpectedly", room_id)


def _ensure_coordinator_running(room: Room, room_id: str) -> None:
    """Spawn the auto-launched coordinator for this room exactly once,
    the moment the room's host connects (i.e. the room is created).
    Idempotent -- safe to call even if somehow invoked twice, since a
    live task already occupies `room.coordinator_task`."""
    if room.coordinator_task is not None and not room.coordinator_task.done():
        return
    room.coordinator_task = asyncio.create_task(_run_coordinator_in_room(room_id))


def _cancel_coordinator(room: Room) -> None:
    """Cancel this room's auto-launched coordinator task, if one is
    running. Called once a room has no real occupants left (see
    `Room.is_empty`) -- cancelling closes the coordinator's own websocket
    connection from its end, which in turn triggers the ordinary
    disconnect/cleanup path on that connection's own
    `participant_endpoint` coroutine, same as any participant leaving.
    Safe to call multiple times (e.g. once from the last human's
    disconnect, and again from the coordinator's own resulting
    disconnect) -- a second call sees a task that's already done/
    cancelled and is a no-op.
    """
    if room.coordinator_task is not None and not room.coordinator_task.done():
        room.coordinator_task.cancel()


async def _handle_control(
    room: Room,
    room_id: str,
    sender_id: str,
    sender_ws: WebSocket,
    control: dict,
) -> None:
    """Handle an inbound control envelope. Only the room's host may issue
    admit / reject / start_negotiation -- everyone else gets a
    `not_authorized` error frame instead of being silently ignored, so a
    misbehaving client finds out immediately rather than wondering why
    nothing happened."""
    action = control.get("action")

    if sender_id != room.host_id:
        await send_error(
            room, sender_ws, sender_id, "not_authorized",
            "only the room's host can send control actions",
        )
        return

    if action == "admit":
        await _admit(room, room_id, control.get("client_id"))
    elif action == "reject":
        await _reject(room, room_id, control.get("client_id"))
    elif action == "start_negotiation":
        await _start_negotiation(room, room_id)
    else:
        await send_error(
            room, sender_ws, sender_id, "unknown_control_action",
            f"unrecognized control action '{action}'",
        )


@app.websocket("/ws/{room_id}/{client_id}")
async def participant_endpoint(websocket: WebSocket, room_id: str, client_id: str):
    await websocket.accept()

    room = get_room(room_id)

    if client_id in room.participants or client_id in room.pending:
        # Refuse the new connection rather than silently overwriting the
        # dict entry. Overwriting would orphan the FIRST connection: its
        # socket would stay open, but the pool entry for `client_id`
        # would now point at the second socket, so nothing routed
        # afterward (broadcasts, direct messages, anything) would ever
        # reach the first one again -- a confusing, silent failure mode.
        # The existing connection is left completely untouched. Checked
        # against both pools since a not-yet-admitted client also holds
        # its client_id.
        logger.warning(
            "rejecting duplicate connection for client_id %s in room %s "
            "(an existing connection is already active)",
            client_id, room_id,
        )
        await _safe_send(websocket, {
            "from": SERVER_SENDER_ID,
            "to": client_id,
            "payload": {
                "error": "duplicate_client_id",
                "detail": f"client_id '{client_id}' already has an active connection in room '{room_id}'",
            },
        })
        await websocket.close()
        return

    # `?name=` is an optional query param the dashboard sets when
    # connecting (see ClientApp.tsx) purely so the host's pending-queue
    # notification has something human-readable to show -- server.py
    # still only ever routes on `client_id`; `name` is never used for
    # addressing.
    display_name = websocket.query_params.get("name") or client_id

    is_host = room.host_id is None
    is_coordinator = client_id == COORDINATOR_CLIENT_ID

    if is_host:
        room.host_id = client_id
        room.participants[client_id] = websocket
        logger.info("participant %s connected to room %s as HOST", client_id, room_id)

        await _send_control(websocket, client_id, {"action": "connected", "role": "host"})
        await broadcast_presence_event(
            room, room_id, "participant_joined", client_id, exclude_client_id=client_id,
        )

        # The room now has a host, so it's safe to spawn its coordinator
        # -- see _ensure_coordinator_running's docstring. The coordinator
        # itself connects back in as a normal participant a moment later
        # (handled by the `is_coordinator` branch below), same as any
        # other client, just auto-admitted rather than queued.
        _ensure_coordinator_running(room, room_id)
    elif is_coordinator:
        # The auto-launched coordinator (see _run_coordinator_in_room) is
        # server-spawned, not a human walking in off the street -- it
        # bypasses the pending queue entirely rather than sitting in
        # room.pending waiting for a host to manually admit it, which
        # would defeat the entire point of automating this. It still
        # participates in ordinary presence/broadcast exactly like any
        # other participant from here on.
        room.participants[client_id] = websocket
        logger.info("coordinator %s connected to room %s (auto-admitted)", client_id, room_id)

        await _send_control(websocket, client_id, {"action": "connected", "role": "participant"})
        await broadcast_presence_event(
            room, room_id, "participant_joined", client_id, exclude_client_id=client_id,
        )
    else:
        room.pending[client_id] = websocket
        logger.info(
            "client %s connected to room %s as PENDING (awaiting host admission)",
            client_id, room_id,
        )

        await _send_control(websocket, client_id, {"action": "connected", "role": "pending"})

        host_ws = room.participants.get(room.host_id) if room.host_id else None
        if host_ws is not None:
            await _send_control(host_ws, room.host_id, {
                "action": "pending_joined",
                "client_id": client_id,
                "name": display_name,
            })

    try:
        while True:
            raw = await websocket.receive_text()

            try:
                envelope = json.loads(raw)
            except json.JSONDecodeError:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    "message was not valid JSON",
                )
                continue

            sender = envelope.get("from")
            if not sender:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    "envelope missing 'from'",
                )
                continue

            if sender != client_id:
                await send_error(
                    room, websocket, client_id, "malformed_envelope",
                    f"'from' ({sender}) does not match connection client_id ({client_id})",
                )
                continue

            control = envelope.get("control")
            if control is not None:
                logger.info(
                    "%s -> control in room %s: %s", client_id, room_id, raw,
                )
                await _handle_control(room, room_id, client_id, websocket, control)
                continue

            if client_id in room.pending:
                # Pending clients are inert, same pattern as observers:
                # they can't send negotiation traffic into the system
                # until the host admits them. Logged and dropped, never
                # routed.
                logger.warning(
                    "pending client %s in room %s sent data before admission (ignored): %s",
                    client_id, room_id, raw,
                )
                continue

            logger.info(
                "%s -> %s in room %s: %s",
                client_id, envelope.get("to") or "*", room_id, raw,
            )

            await deliver(room, client_id, envelope)

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unexpected error on participant connection %s/%s", room_id, client_id)
    finally:
        logger.info("client %s disconnected from room %s", client_id, room_id)
        was_participant = room.participants.pop(client_id, None) is not None
        room.pending.pop(client_id, None)
        if room.host_id == client_id:
            # Reset rather than leave dangling -- the next client to
            # connect into this still-alive room becomes its new host.
            # Whoever's currently in `room.pending` simply stays pending
            # until a new host shows up to admit or reject them; nothing
            # else in this file assumes `host_id` is always populated.
            room.host_id = None
        if was_participant:
            await broadcast_presence_event(room, room_id, "participant_left", client_id)
        if room.is_empty():
            _cancel_coordinator(room)
            rooms.pop(room_id, None)


@app.websocket("/observe/{room_id}/{client_id}")
async def observer_endpoint(websocket: WebSocket, room_id: str, client_id: str):
    """Read-only connection. Observers receive a mirror of every envelope
    dispatched to participants in this room (including presence events),
    and never send anything into the system. Any inbound content is a
    contract violation -- logged and dropped, never routed. Observer
    connects/disconnects are never announced to anyone, including other
    observers."""
    await websocket.accept()

    room = get_room(room_id)

    if client_id in room.observers:
        # Same reasoning as the participant endpoint above: refuse rather
        # than silently overwrite and orphan the existing connection.
        logger.warning(
            "rejecting duplicate observer connection for client_id %s in room %s "
            "(an existing connection is already active)",
            client_id, room_id,
        )
        await _safe_send(websocket, {
            "from": SERVER_SENDER_ID,
            "to": client_id,
            "payload": {
                "error": "duplicate_client_id",
                "detail": f"client_id '{client_id}' already has an active observer connection in room '{room_id}'",
            },
        })
        await websocket.close()
        return

    room.observers[client_id] = websocket

    logger.info("observer %s attached to room %s", client_id, room_id)

    try:
        while True:
            raw = await websocket.receive_text()
            logger.warning(
                "observer %s in room %s sent data (ignored, observers are read-only): %s",
                client_id, room_id, raw,
            )

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unexpected error on observer connection %s/%s", room_id, client_id)
    finally:
        logger.info("observer %s detached from room %s", client_id, room_id)
        room.observers.pop(client_id, None)
        if room.is_empty():
            _cancel_coordinator(room)
            rooms.pop(room_id, None)


# --- Serving the dashboard from this same process ---------------------
#
# Both deployment routes discussed in DEPLOYMENT.md (cloud-hosted, or
# laptop-as-server on the LAN) want the built dashboard and this
# transport reachable from ONE origin -- that's what lets
# shared/wsBase.ts derive the websocket address from `window.location`
# with zero configuration (see that file's own docstring). Mounted last,
# after every `/ws/...` and `/observe/...` route above, so it only ever
# catches requests those routes didn't already claim; `html=True` makes
# it serve `index.html` for the root and any unmatched path, which is
# what a client-side-routed SPA needs (even though this app's own
# "routing" is just a `?view=` query param read in main.tsx, not path
# based -- `html=True` costs nothing and is the conventional safe
# default for an SPA mount).
#
# If `convene-dashboard/dist` doesn't exist (e.g. a fresh checkout where
# `npm run build` hasn't been run yet), this is skipped with a warning
# instead of crashing the whole server on import -- the transport itself
# has no dependency on the dashboard being built, and local development
# normally uses Vite's own dev server (`npm run dev`) instead of this
# mount anyway.
_dist_dir = _BUNDLE_DIR / "convene-dashboard" / "dist"
if _dist_dir.is_dir():
    from starlette.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(_dist_dir), html=True), name="dashboard")
    logger.info("serving built dashboard from %s", _dist_dir)
else:
    logger.warning(
        "convene-dashboard/dist not found -- dashboard will not be served from this "
        "process (run `npm run build` in convene-dashboard/ first, or use `npm run dev` "
        "separately for local development)",
    )
