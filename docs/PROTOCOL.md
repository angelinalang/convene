# Convene — Negotiation Protocol Spec

> **Owned by Sanket (SWE-2).** Phase 0 deliverable. Grounded in
> `docs/CONTRACTS.md` (v3.1), `data/fixtures/scenario_team_dinner.json`, and `evals/run_scenario.py`.
> Field names, payload shapes, and scoring math match CONTRACTS.md exactly — do not diverge without PM + all-engineer sign-off. Model-agnostic: assume a model sits behind an interface; the protocol does not couple to NPU/CPU.
> **v3:** reworked from a coordinator-decides model to peer consensus, per Aaqel's review — see **§8 Decisions log** item 8.
> **v3.1 correction (M.):** §1 and §3's envelope shape corrected to `{ from, to, payload }` (matching `server.py`'s real transport contract), with `type`/`session_id`/`data` nested inside `payload` rather than flat alongside it. No negotiation semantics, field names, or payload contents changed — see `CONTRACTS.md`'s v3.1 note for the full explanation.
> **v4 (Aug 6, backend):** adds §9 venue negotiation and §10 booking/reservation — Phase 2 scope (`ROADMAP.md`). **Not yet reviewed/signed off by the team** — implemented and live-tested (`agent/test_negotiation.py`) but goes through the same PM + all-engineer sign-off as any CONTRACTS.md change before merging past this branch.
> **v5 (Aug 7):** §8 decisions log item 9's hard local availability cutoff is revised — see item 11 below. The model is no longer purely "agnostic, sitting behind an interface" for the time-phase decision specifically: `agent/npu_reasoning.decide_vote()` now runs as a verification gate on every time-phase vote, on-device. This section is intentionally not model-agnostic about that one gate; the rest of the protocol (envelope, scoring, consensus) is unaffected.

---

## 1. Roles

- **Coordinator** — a fixed/simulated agent on the PC (per ROADMAP's "demo on 2 devices, 3rd simulated"). Announces the shared candidate slots, proposes them one at a time, tallies each round's votes, and declares the result. **Never sees a raw calendar, and cannot override a vote** — it routes and tallies, it does not decide. No runtime election in v1 — the coordinator role is assigned, not negotiated.
- **Participant** — one agent per owner's device. Loads *only its own* fixture. On each proposed candidate, checks its own local availability and votes `agree` or `disagree` — the decision never leaves the device unverified; only the vote does.

One device may play both roles. Every message rides M.'s envelope: `{ from, to, payload }`, per `CONTRACTS.md` §3 (v3.1) — `payload` is opaque to the transport, and everything the negotiation protocol needs (`type`, `session_id`, message body) lives *inside* `payload`, not at the envelope's top level. The coordinator mints `session_id` when it sends `plan_request`; every reply in that negotiation echoes it unchanged.

---

## 2. Message sequence

```
Coordinator                     Participant devices (001, 002, 003)
    |                                        |
    |---- plan_request (candidates) -------->|   (broadcast to all, once)
    |                                        |
    |==== round 1: propose candidate[0] ====>|   (broadcast)
    |                                        |-- check own availability LOCALLY
    |                                        |   (acceptability matrix, §4)
    |<------------- vote (agree/disagree) ---|   (one per device)
    |<------------- vote (agree/disagree) ---|
    |<------------- vote (agree/disagree) ---|
    |-- unanimous? no -> next round ---------|
    |                                        |
    |==== round 2: propose candidate[1] ====>|   (broadcast)
    |                                        |-- check own availability LOCALLY
    |<------------- vote (agree/disagree) ---|
    |<------------- vote (agree/disagree) ---|
    |<------------- vote (agree/disagree) ---|
    |-- unanimous? yes ----------------------|
    |                                        |
    |------------- consensus --------------->|   (broadcast winner to all)
```

1. Coordinator broadcasts **plan_request** once, announcing the shared candidate slot ids.
2. For each candidate, in order, the coordinator broadcasts **propose**. Each device checks *that one candidate* against its own acceptability matrix (§4) and replies with one **vote** (`agree` / `disagree` + its `time_score` for that candidate).
3. If a round's votes are unanimous `agree` (per the active quorum policy, §7), that candidate is the **true consensus** — the coordinator stops and broadcasts **consensus** (`consensus_type: "unanimous"`).
4. If no candidate reaches unanimity after all candidates have been proposed, the coordinator declares the best-effort **compromise** (§5) and broadcasts **consensus** (`consensus_type: "compromise"`).

The coordinator's only judgment call is *which candidate to propose next* (candidate list order, known to all — §8.5) and *whether a round was unanimous* (a fact it tallies, not an opinion). It never scores or ranks candidates on participants' behalf in the normal path.

---

## 3. Message definitions

Envelope (corrected from CONTRACTS.md §3 — see that file's v3.1 note): `{ "from": "device_id", "to": "device_id | null", "payload": { "type": "plan_request | propose | vote | consensus", "session_id": "string", "data": { ... } } }`. `to` is `null`/omitted for every message type below — every message in this negotiation is a broadcast to the whole room, never a direct message to one device. Each payload shown below is the value of `payload.data`, not the full envelope.

**plan_request** — coordinator → all devices, once
```json
{ "event_type": "dinner", "request": "Plan a team dinner this Friday evening.",
  "candidates": ["friday_1800", "friday_1830", "friday_1900", "friday_1930"] }
```

**propose** — coordinator → all devices, once per round
```json
{ "candidate_id": "friday_1830", "round": 2 }
```

**vote** — each device → coordinator, once per round (derived locally; **NO** busy_blocks)
```json
{ "device_id": "device_002", "candidate_id": "friday_1830", "round": 2,
  "decision": "agree", "time_score": 10 }
```

**consensus** — coordinator → all devices, once a round is unanimous or all candidates are exhausted
```json
{ "winner": "friday_1830", "label": "Friday 6:30 PM", "date": "2026-08-07", "start_time": "18:30",
  "consensus_type": "unanimous", "final_score": 9.87, "availability_count": 3,
  "agreed_by": ["device_001", "device_002", "device_003"] }
```
`consensus_type` is `"unanimous"` (every device voted `agree` in that round) or `"compromise"` (no candidate reached unanimity — §5). `final_score` / `availability_count` are reported for dashboard/CONTRACTS.md compatibility but, on the unanimous path, are a description of the agreed round, not the mechanism that picked it.

---

## 4. Local availability derivation (on-device, per round — the acceptability matrix)

Each device's vote is gated by one hard, local cutoff — its **acceptability matrix**: it votes `agree` on the proposed candidate iff it has no conflicting busy block. It votes `disagree` otherwise. (Preference — `time_score` — rides along on every vote for scoring/telemetry, but is not itself part of the agree/disagree cutoff; see §8.9.)

```
conflict  ⇔  block_day == slot_day  AND  busy_start < slot_end  AND  busy_end > slot_start
```
Boundary touches are **not** conflicts (e.g. gym `17:00–18:30` vs slot `18:30–19:30` → available → agree). `slot_day` resolves the block's day-of-week label against the slot's `date`. Times compare as minutes-since-midnight. This check runs fresh for each round's proposed candidate — a device never precomputes or discloses its full availability map up front.

---

## 5. Consensus rule (matches `run_scenario.py`'s formula, applied per-round)

**True consensus (normal path):** a round is unanimous when every expected device's vote for that round is `decision: "agree"`. The coordinator tallies this — it is a fact about the votes, not a score it computes to pick a winner. When a round is unanimous:
- `availability_score = 10.0` (by construction — everyone agreed)
- `preference_score = mean(time_score of all devices in that round)`
- `final_score = 0.6 * availability_score + 0.4 * preference_score`

These numbers are *reported* alongside the winner (for the dashboard and CONTRACTS.md compatibility) — the winner itself was decided by unanimity, not by this formula.

**Compromise (fallback):** if every candidate has been proposed and none reached unanimity, the coordinator declares the best-effort pick across all rounds tried, ranked by:
1. Highest `availability_count` (agree-votes) — favor whoever most people could actually make;
2. then highest `final_score` (same formula as above, computed per §8.4's stable-sort tie-break: first-highest in candidate list order);
3. then original candidate order.

A compromise is reported with `consensus_type: "compromise"` — it is never confused with a true unanimous consensus on the wire or in the dashboard.

Reproduces the fixture's `expected_scores` — round 2 (`friday_1830`) is unanimous (3/3 agree, avail 10.0, pref 9.67, final **9.87**), so the demo always resolves via true consensus, never the compromise fallback. This is the pass condition.

| Round | Slot | Agree | Avail score | Pref score | Final |
|:-:|------|:-----:|:-----------:|:----------:|:-----:|
| 1 | friday_1800 | 2/3 (Jordan disagrees) | — | — | not unanimous |
| **2** | **friday_1830** | **3/3** | **10.00** | **9.67** | **9.87** ← unanimous consensus |

(Rounds 3–4, `friday_1900`/`friday_1930`, never run — negotiation stops at the first unanimous round.)

---

## 6. Privacy boundary (the whole pitch — non-negotiable)

`calendar.busy_blocks` **never leave the device**. Each device loads its own fixture, checks §4 locally per proposed candidate, and emits only one `agree`/`disagree` decision + its `time_score` for *that* candidate — never a precomputed map for every slot. The coordinator tallies votes and never sees a busy block, and (unlike a coordinator-scores-everything design) never sees more than one candidate's worth of preference data per round. (`run_scenario.py` reads all calendars from one file — correct for an offline eval, but the live system keeps raw calendars on-device.)

---

## 7. Rounds, quorum & termination

**Demo:** the coordinator proposes candidates in order until a round is unanimous (true consensus) or all candidates are exhausted (compromise, §5). No re-bidding on a candidate once voted.

**Quorum policy — chosen per session, not hardcoded, applies within each round's vote collection:** the coordinator is configured with one of the following before `plan_request` goes out.

| Policy | Behavior | When to use |
|---|---|---|
| `wait_all` (default) | Waits for *all* expected devices to vote, no timeout. Deterministic. A round can only be unanimous under this policy — every expected device's vote is counted. | Rehearsed demo on a controlled network — this is the mode the fixture/eval assumes. |
| `timeout_partial` | Waits up to `T` seconds per round; tallies whichever votes arrived. A round with missing votes can **never** be reported as unanimous (unanimity requires all *expected* devices, not all *responding* devices) — it just doesn't block the negotiation on a dropped device. | Live/venue WiFi where a dropped device shouldn't hang the whole negotiation. |
| `timeout_safe_mode` | Waits up to `T` seconds per round; on timeout, abandons the live negotiation and triggers the Phase 3 "demo safe mode" replay (`DEMO.md`) instead of continuing with partial votes. | On-stage fallback if live inference/transport misbehaves. |

`T` and the policy are session config, not part of the wire messages. Default to `wait_all` unless the deployment context (rehearsal vs. stage vs. flaky network) calls for one of the others.

**Multi-round extension (already native to this design):** unlike the old single-pass model, re-proposing is now the normal mechanism, not a future extension — §2 already loops per candidate. A further extension (out of scope for the vertical slice) would let a `disagree` vote carry a counter-proposal instead of just rejecting.

---

## 8. Decisions log

Resolved open questions. Changes to any of these go through PM + all-engineer sign-off, same as CONTRACTS.md.

1. **Coordinator election** — fixed/simulated agent on the PC (ROADMAP's "demo on 2 devices, 3rd simulated"). No runtime election in v1; role is assigned ahead of time, not negotiated between devices.
2. **Quorum / timeouts** — no single fixed policy. Coordinator picks `wait_all` / `timeout_partial` / `timeout_safe_mode` per session per §7, based on network conditions (rehearsal vs. stage vs. flaky venue WiFi). Demo defaults to `wait_all`.
3. **`session_id` origin** — coordinator mints it in `plan_request`; all replies echo it unchanged.
4. **Tie-break** — first candidate at the top `final_score`, in `candidates` list order (stable sort, matches `sorted(..., reverse=True)` in `run_scenario.py`). Used only inside the compromise fallback (§5) now, since the normal path is decided by unanimity, not score.
5. **Candidate authorship** — candidate slots are part of the shared scenario (known to all devices ahead of time); the coordinator only references ids in `plan_request`/`propose`. Devices never propose slots in v1.
6. **`agreed_by` semantics** — for a unanimous consensus, `agreed_by` = every device (unanimity means all of them). For a compromise, `agreed_by` = the devices that voted `agree` in that round (not everyone, by definition of "compromise").
7. **Scope** — time-only per Nishi's fixture; venue/cuisine deferred to Phase 2 (pending PM's decision in CONTRACTS.md).
8. **Coordinator-decides vs. peer consensus** — superseded the v2 model, where the coordinator collected every device's full availability map and computed/declared the winner unilaterally. Aaqel's review: that design moved deciding power from the agents to the coordinator, making it an unaccountable single point of decision rather than a router. v3 (this version) has the coordinator propose one candidate at a time and tally votes; it can declare a round unanimous or exhausted, but it cannot pick a winner participants didn't actually agree to except via the explicitly-labeled compromise fallback.
9. **Acceptability matrix cutoff** — availability alone is the hard agree/disagree cutoff (§4). `time_score` rides along on every vote (for scoring/telemetry/compromise ranking) but is not itself a threshold a device checks before voting — a device that's available always votes `agree`, regardless of how much it likes the slot. Considered and rejected: gating agreement on `time_score >= own threshold`, which would let a device block consensus on a slot it's free for but doesn't love; kept out for the vertical slice to keep the demo deterministic against the fixture's numbers.
10. **Exhaustion fallback** — chosen: **aggressive compromise** (best-effort majority pick, §5), not a hard "no consensus" failure. Rationale: the demo must always produce an answer; a stalled negotiation on stage is worse than an honestly-labeled compromise. `consensus_type` distinguishes the two on the wire so the dashboard can visually differentiate "we agreed" from "we settled."
11. **LLM-verified time votes (v5, Aug 7)** — supersedes item 9's rationale for keeping any model out of the agree/disagree decision. Explicitly directed: make the time-phase vote actually answered by the on-device model, not just narrated after the fact.
    - **First attempt (rejected on measurement, not principle):** made `agent/npu_reasoning.decide_vote()` the sole decision-maker (`qwen2.5-1.5b-instruct-onnx-qnn`, real NPU inference confirmed via `onnxruntime.get_ep_devices()` reporting the Hexagon HTP EP active). Result in a live run: the model answered `DISAGREE` for every candidate, for all 3 devices, across all 4 rounds — 0/12 agreements, negotiation collapsed to a degenerate compromise (`final_score=0.0`, `agreed_by=[]`). Isolated testing confirmed why: ~37% accuracy against the deterministic ground truth, statistically indistinguishable from always guessing the majority class.
    - **Model-swap attempts:** `llama-3.2-3b-onnx-qnn` (worse — ignored the one-word answer format entirely) and `qwen2.5-7b-instruct-onnx-qnn` (better isolated accuracy, 5/8, but a trivial-case sanity check — identical time slot as the proposal itself, an unambiguous conflict — still returned `AGREE`, and gave the same `AGREE` answer to three deliberately distinguishable prompts). Conclusion: this is a real limitation of quantized on-device NPU builds at short structured comparisons in the 1.5B–7B range tried, not something fixable by picking a bigger model from this option set.
    - **Shipped design:** `protocol.vote_for()`'s deterministic availability check (§4) remains authoritative on the wire — unchanged from item 9. `decide_vote()` runs as an independent verification gate using `qwen2.5-7b-instruct-onnx-qnn` (best measured accuracy of the three tried): the model reasons over the same device's real busy_blocks and must reach the same conclusion; agreement is logged as `[NPU verify] LLM independently confirmed`, disagreement as a warning, either way the deterministic answer is what's actually voted. A missing/unparseable model degrades to "unverified," never to blocking the negotiation. Full rationale and the accuracy numbers behind this call: `agent/npu_reasoning.py`'s module docstring.

---

## 9. Venue negotiation (v4, Phase 2)

Runs immediately after the time phase's `consensus` (§2) is broadcast, over the same
connection, same `session_id`. **Time-phase messages are unchanged** — no new fields, so
existing peers/tests see zero difference in that phase. Venue-phase messages reuse the same
four envelope types, marked with an explicit `"phase": "venue"` key.

**Why a separate scoring rule instead of reusing §5's unanimity model:** a venue has no hard
availability cutoff — nobody's calendar conflicts with a restaurant. Gating on unanimous
agreement would either be vacuous (everyone always "agrees") or would require inventing a
fake rejection criterion. Instead, every venue candidate is proposed and scored (no early
stop), and the coordinator picks the highest average preference — a preference vote, not an
availability vote.

**plan_request** (venue) — coordinator → all, once, after time consensus
```json
{ "phase": "venue", "event_type": "dinner_venue", "request": "Pick a venue for the group dinner.",
  "candidates": ["trattoria_milano", "green_bowl", "burger_shack"] }
```

**propose** (venue) — coordinator → all, once per venue candidate (no early stop)
```json
{ "phase": "venue", "candidate_id": "trattoria_milano", "round": 1 }
```

**vote** (venue) — each device → coordinator, once per round. Derived locally from
`preferences.venue_scores` (mirrors §6's privacy boundary: only *this* venue's score, never
the participant's whole `venue_scores` map, and never the qualitative `location`/`budget`/
`dietary` fields). No `decision` key — see the decision log below.
```json
{ "device_id": "device_002", "candidate_id": "trattoria_milano", "round": 1,
  "phase": "venue", "preference_score": 10 }
```

**consensus** (venue) — coordinator → all, once every venue has been proposed and scored
```json
{ "phase": "venue", "winner": "trattoria_milano", "label": "Trattoria Milano (Italian, near office)",
  "cuisine": "Italian", "location": "near_office", "budget_tier": "medium",
  "consensus_type": "highest_preference", "preference_score": 8.67,
  "agreed_by": ["device_001", "device_002", "device_003"] }
```
`consensus_type: "highest_preference"` — a third value alongside `unanimous`/`compromise`
(§5), never conflated with either: this phase has no availability dimension at all.
Winner = highest average `preference_score` across all devices' votes for that venue,
tie-broken by original `venue_candidates` order (same rule as §8.4).

**Decision log (venue phase):**
- **Why no early stop on a "unanimous" venue** — unlike time slots, there's no fixed number
  of venues a device can veto; running all candidates and ranking is simpler and just as
  deterministic as long as the fixture avoids ties (it does: `scenario_team_dinner.json`'s
  hand-tuned `venue_scores` produce a clear winner, avg 8.67 vs. 7.33 vs. 4.33).
- **Why venue votes drop `decision`** — there's no agree/disagree concept for a preference-only
  vote; including a always-`"agree"` field would be dead weight on the wire and could be
  mistaken for a real availability signal by anything consuming the log later.
- **Runs unconditionally after time consensus** — Phase 2 supersedes the vertical slice's
  "time-only" scope (`DEMO.md`'s "What we deliberately DON'T show" venue/cuisine/budget
  line is now out of date and needs a follow-up pass, same as the v2→v3 reconciliation noted
  at the top of `CONTRACTS.md`).

---

## 10. Booking / reservation (v4, Phase 2)

Not part of the wire protocol — this happens after both consensus messages have been
received, locally, in whichever process is acting as organizer (today: the coordinator CLI,
behind `--auto-approve`). Implemented in `agent/booking.py`, mock backend per `ROADMAP.md`
("mock the booking backend" is explicit scope) — no network call, no real reservation system.

```
build_reservation_draft(time_consensus, venue_consensus, attendees) -> {"status": "draft", ...}
approve_reservation(draft)                                          -> {"status": "confirmed", ...}
write_ics_file(confirmed_reservation, path)                         -> real .ics file on disk
```

`approve_reservation()` is the function call standing in for the "organizer clicks Approve"
UI step from `DEMO.md`'s happy path — there is no dashboard button yet (backend-only scope,
see the v4 header note above). Whoever wires the dashboard to this protocol next should call
these three functions from wherever the approval click lands, rather than re-deriving the
`.ics` logic — `convene-dashboard/src/shared/display.ts`'s `buildIcsContent()` already does
the client-side equivalent; `agent/booking.py`'s `build_ics()` mirrors its field choices
(SUMMARY/DTSTART/DTEND/DESCRIPTION/LOCATION) on purpose.
