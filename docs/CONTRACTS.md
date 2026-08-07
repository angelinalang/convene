# Convene — Shared Contracts

**Owner:** Angelina (PM) · **Purpose:** the single source of truth all engineers build against, so integration is *assembly, not renegotiation*.

**v3 (Aug 2):** Reworked to match `PROTOCOL.md` v3's peer-consensus model (Sanket, per Aaqel's review) — the coordinator proposes candidates one at a time and tallies votes; it no longer computes every candidate's score from participants' data and declares a winner unilaterally. Envelope types, payload shapes, and the consensus rule below are updated accordingly. `DEMO.md`/`STATUS.md` still describe the prior v2 single-pass flow and need a follow-up reconciliation pass (tracked as an open item, not done in this edit).

**v3.1 (M.):** Corrected §3's envelope shape to match `server.py`'s actual transport contract — `{ from, to, payload }`, with `type`/`session_id`/`data` nested inside `payload` rather than flat alongside it. The v3 text above described a flat `{ type, from, session_id, payload }` shape that was never valid on the real transport; this was caught when wiring `agent/` (Sanket's implementation, built against the flat description) against the live `server.py` and fixed on the code side first (see `agent/protocol.py`), then reflected back here. No payload *contents*, field names, or negotiation semantics changed — routing/nesting only.

**v4 (Aug 6, backend, unreviewed):** Adds venue negotiation (§6 below) and a mock booking/reservation contract (§7), implementing `ROADMAP.md` Phase 2. Matches `PROTOCOL.md` v4 §§9-10. **Not yet through PM + all-engineer sign-off** — same process this file requires for any change (see the compatibility checklist below); flagging here so it gets routed there before merging past this branch. Live-tested end-to-end via `agent/test_negotiation.py`. Now integrated with the frontend/host-admission work below (§3.1) as part of the frontend+backend merge.

**v5 (Aug 7, unreviewed):** The vote payload shape in §4 is unchanged, but how `decision` is arrived at is not: `agent/npu_reasoning.decide_vote()` now runs on-device as an independent verification gate on every time-phase vote, per explicit direction to make votes actually answered by an LLM rather than only narrated. `protocol.vote_for()`'s deterministic availability check (§4/§5, PROTOCOL.md §4) remains authoritative on the wire — a first attempt at making the model solely decide was tried and measured, not just assumed: on `qwen2.5-1.5b-instruct-onnx-qnn`, real on-device NPU inference confirmed working, but the model answered `DISAGREE` for every candidate in a live run regardless of actual availability, collapsing consensus entirely. Two further models were tried (`llama-3.2-3b`, worse; `qwen2.5-7b`, best measured but still wrong on a trivial sanity case) before landing on the shipped verify-not-decide design. Full accuracy numbers and reasoning: PROTOCOL.md §8 item 11, `agent/npu_reasoning.py`'s module docstring. **Not yet through PM + all-engineer sign-off.**

---

## The seams this protects

```
Nishi's fixture ──load──> Sanket's agent ──messages──> M.'s transport ──render──> M.'s dashboard
   (per-device            (checks local availability   (envelope shape)      (shows round-by-round
    fixture shape)         per round, votes)                                  votes + consensus)
```

**Privacy boundary (non-negotiable — this is the whole pitch):** a participant's raw `calendar.busy_blocks` **never leave the device**. Each device loads its own fixture locally, and on each proposed candidate checks *that one slot* against its own busy blocks, then emits only one `agree`/`disagree` vote + its `time_score` for that candidate — never a precomputed map for every slot. The coordinator tallies votes — it never sees a busy block, and never aggregates more than one candidate's preference data per round.

> Note: Nishi's `run_scenario.py` reads all participants' calendars from one file and scores every candidate up front — correct for an offline *eval/test* of the scoring math, but the live system negotiates round-by-round per the boundary above.

---

## 1. Per-device fixture (Nishi produces; each device loads only its own)

One participant block, exactly as in `scenario_team_dinner.json`:

```json
{
  "id": "participant_jordan",
  "name": "Jordan Rivera",
  "device_id": "device_002",
  "preferences": {
    "time_of_day": "evening",
    "preferred_start_window": { "earliest": "18:30", "latest": "21:00" },
    "location": "flexible",
    "dietary": "vegetarian",
    "budget": "medium",
    "time_scores": { "friday_1800": 4, "friday_1830": 10, "friday_1900": 9, "friday_1930": 8 }
  },
  "calendar": { "week_of": "2026-08-03", "busy_blocks": [ { "day": "friday", "start": "17:00", "end": "18:30", "label": "Gym" } ] }
}
```

`calendar.busy_blocks` is **device-local only**, and never crosses the wire even indirectly — each round's vote only reveals whether *one specific* candidate conflicts. `preferences.time_scores` is looked up one entry at a time as candidates are proposed; a device never emits its whole `time_scores` map.

---

## 2. Shared candidate slots (part of the scenario; known to all)

```json
{ "id": "friday_1830", "date": "2026-08-07", "start_time": "18:30", "end_time": "19:30", "duration_minutes": 60, "label": "Friday 6:30 PM" }
```

---

## 3. Message envelope (M.'s transport carries these)

**v3.1 (this edit):** the wire envelope is `{ from, to, payload }`, matching `server.py`'s actual transport contract exactly — `payload` is fully opaque to the transport (never inspected, never mutated), and `to` is either a specific `device_id` (direct message) or omitted/`null` (broadcast to every other device in the room). Everything the negotiation protocol itself needs — `type`, `session_id`, and the message body — lives *inside* `payload`, not at the envelope's top level, so a negotiation message is indistinguishable, transport-wise, from any other traffic on the bus:

```json
{
  "from": "device_id",
  "to": null,
  "payload": {
    "type": "plan_request | propose | vote | consensus",
    "session_id": "string",
    "data": { ... }
  }
}
```

(An earlier draft of this contract put `type`/`session_id` at the envelope's top level — flat alongside `payload`. That shape is not valid on `server.py`, which only ever routes on `from`/`to` and treats everything else as opaque. This section now reflects what the code actually does; see `PROTOCOL.md` §1/§3 for the same correction.)

Transport delivers `payload` intact, byte-for-byte, and routes purely on `from` / `to` — it does not inspect, parse, or care about anything inside `payload`, including `type` and `session_id`. A receiver distinguishes an actual negotiation message from other traffic on the bus (e.g. `server.py`'s own presence/error frames, which are real `{from, to, payload}` envelopes but have no `type` key inside `payload`) by checking for `payload.type` and skipping anything that doesn't have one.

**Room scoping (transport-level, not part of the envelope):** `server.py` routes connections per-room — `/ws/{room_id}/{device_id}` — so `room_id` is a connection-time detail (which socket you're on), never a field inside the envelope or `payload`. The negotiation protocol itself has no concept of rooms; all devices negotiating together simply connect into the same `room_id`.

---

## 4. Message payloads (Sanket's protocol)

Each example below shows the value of `payload.data` for that message `type` — i.e. drop it into the envelope shape from §3 (`{ from, to, payload: { type, session_id, data } }`) to get what's actually on the wire.

**plan_request** — coordinator → all devices, once (announces the shared candidate slots)
```json
{ "event_type": "dinner", "request": "Plan a team dinner this Friday evening.", "candidates": ["friday_1800", "friday_1830", "friday_1900", "friday_1930"] }
```

**propose** — coordinator → all devices, once per round (announces the candidate under discussion)
```json
{ "candidate_id": "friday_1830", "round": 2 }
```

**vote** — each device → coordinator, once per round (derived locally; NO busy_blocks)
```json
{ "device_id": "device_002", "candidate_id": "friday_1830", "round": 2, "decision": "agree", "time_score": 10 }
```

**consensus** — coordinator → all, once a round is unanimous or all candidates are exhausted
```json
{ "winner": "friday_1830", "label": "Friday 6:30 PM", "date": "2026-08-07", "start_time": "18:30",
  "consensus_type": "unanimous", "final_score": 9.87, "availability_count": 3,
  "agreed_by": ["device_001", "device_002", "device_003"] }
```
`consensus_type` is `"unanimous"` (every device voted `agree` that round) or `"compromise"` (no candidate reached unanimity — see PROTOCOL.md §5). `final_score`/`availability_count` describe the agreed round for the dashboard; on the unanimous path they don't decide the winner.

---

## 5. Consensus rule (Sanket implements — matches `PROTOCOL.md` §5)

**Normal path — unanimous vote, not coordinator scoring:** a round is unanimous when every expected device votes `agree`. The coordinator tallies this fact; it does not rank candidates to pick a winner. `availability_score` (10.0 by construction), `preference_score` (mean of that round's `time_score`s), and `final_score = 0.6 * availability_score + 0.4 * preference_score` are computed and reported *alongside* the already-decided winner, using the same weights as before (`scoring_weights` in the fixture).

**Compromise fallback:** if no candidate reaches unanimity after all are proposed, the coordinator declares the best-effort pick: highest agree-count, then highest `final_score`, then original candidate order. Reported as `consensus_type: "compromise"`, never conflated with a true unanimous consensus.

> Demo scenario reaches true unanimous consensus on **`friday_1830`** in round 2 of the fixture's candidate order (3/3 agree, final_score 9.87) — the compromise path never fires in the demo. Sanket's agent must reproduce the fixture's `expected_scores` for that round — that's the pass condition.

---

## 3.1 Control field (host-admission handshake — added for host-controlled rooms)

**New, transport-level, deliberately a SIBLING of `payload` — not nested inside it.** This preserves the promise above that `payload` is fully opaque to `server.py`: `control` is a narrow, explicitly-scoped exception, same category as the presence events `server.py` already emits unprompted (§3). A `control` envelope never carries a `payload`, and vice versa — the two are mutually exclusive on the wire.

```json
{ "from": "device_id | _server", "to": "device_id | null", "control": { "action": "...", ... } }
```

**Why this exists:** rooms are now host-controlled (Kahoot-style). The *first* client to connect into a fresh `room_id` becomes that room's host. Every subsequent connecting client is held in a server-side pending pool — inert, same pattern as observers — until the host admits or rejects them. The host also gives the negotiation coordinator its "green light" to send `plan_request`, instead of the coordinator firing it immediately on connect.

| Direction | `control.action` | Extra fields | Purpose |
|---|---|---|---|
| Server → connecting client | `connected` | `role`: `"host" \| "pending" \| "participant"` | Tells the client which UI to show immediately on connect. |
| Server → host | `pending_joined` | `client_id`, `name` | Notifies the host someone is waiting. |
| Host → server | `admit` | `client_id` | Admits one pending client into the room. |
| Host → server | `reject` | `client_id` | Rejects one pending client; server closes their socket. |
| Server → admitted/rejected client | `admitted` \| `rejected` | — | Tells that client what happened. |
| Host → server | `start_negotiation` | — | The green light — broadcast to every current participant, including the coordinator. |
| Server → sender | `not_authorized` | — | Sent instead of acting, if a non-host device sends any host-only action above. |

**Rules:**
- Only the room's host may send `admit` / `reject` / `start_negotiation`. `server.py` checks the sender's `client_id` against the room's recorded host and returns a `not_authorized` error `payload` frame (not a `control` frame) otherwise — see §3 for the ordinary error-frame shape.
- On `admit`, the server moves the client from the pending pool into `room.participants`, then broadcasts the *existing* `participant_joined` presence event exactly as it would for any other join (§3's presence report) — to everyone else in the room, an admitted client is indistinguishable from any join today. The pending queue itself is invisible to non-hosts.
- `control` envelopes are never mirrored to observers (`/observe/{room_id}/{client_id}`) — they're host/admission plumbing, not negotiation traffic on the bus.
- If the host disconnects, the room's host slot resets; the next client to connect into that still-live room becomes its new host. Anyone still in the pending pool at that point simply stays pending until a host shows up to act on them.
- `agent/coordinator.py` now blocks on receiving `{"control": {"action": "start_negotiation"}}` before sending its first `plan_request` — everything after that point (rounds, voting, consensus) is unchanged.

## 6. Venue negotiation (v4 — Sanket's protocol, Nishi's fixture data)

Runs after time consensus, same session. Full message shapes in `PROTOCOL.md` §9. Summary:

- Fixture adds `venue_candidates` (id/name/cuisine/location/budget_tier/dietary_friendly/label)
  and each participant gets `preferences.venue_scores: {venue_id: 0-10}` — same pattern as
  `time_scores`, same privacy rule: a device only ever emits one venue's score per vote, never
  its whole map, never the qualitative `location`/`budget`/`dietary` fields.
- No availability/decision concept — every venue is proposed and scored, no early stop.
- Winner = highest average `preference_score`, tie-break by original `venue_candidates`
  order. Reported as `consensus_type: "highest_preference"`, a value distinct from
  `unanimous`/`compromise`.
- Demo scenario converges on `trattoria_milano` (avg preference_score 8.67) — matches the
  cuisine/location/budget flavor already scripted in `tools/fixture_conversation.py`'s mock
  demo, so the real backend and the mock demo agree on the same answer.

## 7. Booking / reservation (v4 — mock backend, `agent/booking.py`)

Not on the wire — a local post-processing step once both consensus messages exist. Mock
backend per `ROADMAP.md` (explicit scope: "mock the booking backend"), no network call.

```
build_reservation_draft(time_consensus, venue_consensus, attendees) -> draft (status: "draft")
approve_reservation(draft)                                          -> confirmed (status: "confirmed")
write_ics_file(confirmed, path)                                     -> real .ics file on disk
```

`approve_reservation()` stands in for `DEMO.md`'s "organizer clicks Approve" — there is no
dashboard button for it yet (backend-only scope for this change; see the v4 header note
above). Whoever wires the dashboard to the real protocol should call these three functions
rather than re-deriving `.ics` generation — `agent/booking.py`'s `build_ics()` deliberately
mirrors `convene-dashboard/src/shared/display.ts`'s `buildIcsContent()` field choices.

---

## PM compatibility checklist (sign off before wiring the loop)

- [ ] Sanket's scoring reproduces `expected_scores` in `scenario_team_dinner.json` for the unanimous round (winner `friday_1830`).
- [ ] Devices emit **`vote` (decision + time_score for one candidate) only** — `busy_blocks` and full `time_scores` maps never appear in any on-the-wire payload.
- [ ] M.'s envelope preserves `from`, `to`, and `payload` (with `type`/`session_id`/`data` intact inside it) unmodified; dashboard renders round-by-round votes + final consensus (including `consensus_type`).
- [ ] Field names match the fixture exactly (`time_scores`, `preferred_start_window`, `candidates`, `scoring_weights`).
- [ ] All engineers have read this file and agree.
- [ ] **Follow-up (not blocking):** reconcile `DEMO.md`/`STATUS.md` to the v3 peer-consensus flow — they still describe v2's single coordinator-scored pass.
- [ ] **v4 follow-up (not blocking, not yet signed off):** venue negotiation (§6) and booking (§7) are implemented and live-tested but need the same all-engineer sign-off as the rest of this file before merging past this branch. Dashboard is not wired to any of v4 yet.

---

## ⚠️ Open decision — demo narrative (PM to resolve)

Nishi's fixture is **3 participants, Friday dinner, time-only** (no cuisine/venue). `DEMO.md` still describes **2 participants (Alice/Bob), "dinner this week" → Thursday Italian downtown**. These must be reconciled:
- **Adopt Nishi's** (3 people, Friday, time-only) → simplest, matches working code; update `DEMO.md`. Note: roadmap says demo on **2 devices** — the 3rd can be a simulated agent on the PC.
- **Keep venue/cuisine** → someone must extend the fixture + scoring to include it (added scope).

Recommendation: adopt Nishi's shape as-is for the vertical slice; treat venue/cuisine as Phase 2 upside.
