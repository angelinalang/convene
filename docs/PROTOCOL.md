# Convene — Negotiation Protocol Spec

> **DRAFT for Sanket (SWE-2) to review and own.** Phase 0 deliverable. Grounded in
> `docs/CONTRACTS.md` (v2), `data/fixtures/scenario_team_dinner.json`, and `evals/run_scenario.py`.
> Field names, payload shapes, and scoring math match CONTRACTS.md exactly — do not diverge without PM + all-engineer sign-off. Model-agnostic: assume a model sits behind an interface; the protocol does not couple to NPU/CPU.

---

## 1. Roles

- **Coordinator** — one agent (any device, or a simulated agent on the PC). Announces the shared candidate slots, collects derived availability, runs the consensus scoring pass, and broadcasts the result. Never sees a raw calendar.
- **Participant** — one agent per owner's device. Loads *only its own* fixture, derives its availability against the shared slots locally, and emits derived data only.

One device may play both roles. Every message rides M.'s envelope: `{ type, from, session_id, payload }`.

---

## 2. Message sequence

```
Coordinator                     Participant devices (001, 002, 003)
    |                                        |
    |---- plan_request (candidates) -------->|   (broadcast to all)
    |                                        |
    |                                        |-- derive availability + time_scores LOCALLY
    |                                        |   (raw busy_blocks never leave device)
    |                                        |
    |<---------- availability ---------------|   (one per device)
    |<---------- availability ---------------|
    |<---------- availability ---------------|
    |                                        |
    |-- score all candidates (single pass) --|
    |                                        |
    |------------- consensus --------------->|   (broadcast winner to all)
```

1. Coordinator broadcasts **plan_request** with the shared candidate slot ids.
2. Each device computes, locally, per-slot availability + its `time_scores`, and replies with one **availability** message.
3. Coordinator waits for all expected devices, runs the consensus rule (§5) once, then broadcasts **consensus**.

---

## 3. Message definitions

Envelope (unchanged, from CONTRACTS.md §3): `{ "type": "plan_request | availability | consensus", "from": "device_id", "session_id": "string", "payload": { ... } }`

**plan_request** — coordinator → all devices
```json
{ "event_type": "dinner", "request": "Plan a team dinner this Friday evening.",
  "candidates": ["friday_1800", "friday_1830", "friday_1900", "friday_1930"] }
```

**availability** — each device → coordinator (derived locally; **NO** busy_blocks)
```json
{ "device_id": "device_002",
  "available":   { "friday_1800": false, "friday_1830": true, "friday_1900": true, "friday_1930": true },
  "time_scores": { "friday_1800": 4,     "friday_1830": 10,   "friday_1900": 9,    "friday_1930": 8 } }
```

**consensus** — coordinator → all devices, once scoring completes
```json
{ "winner": "friday_1830", "label": "Friday 6:30 PM", "date": "2026-08-07", "start_time": "18:30",
  "final_score": 9.87, "availability_count": 3, "agreed_by": ["device_001", "device_002", "device_003"] }
```

---

## 4. Local availability derivation (on-device, before emitting)

For each candidate slot, a device is **available** unless one of its own busy blocks strictly overlaps:
```
conflict  ⇔  block_day == slot_day  AND  busy_start < slot_end  AND  busy_end > slot_start
```
Boundary touches are **not** conflicts (e.g. gym `17:00–18:30` vs slot `18:30–19:30` → available). `slot_day` resolves the block's day-of-week label against the slot's `date`. Times compare as minutes-since-midnight. Only the resulting `available` map + `time_scores` go on the wire.

---

## 5. Consensus rule (matches `run_scenario.py` exactly)

For each candidate, across all `total` participants (`available_count` = devices reporting `available[slot] == true`):
- `availability_score = (available_count / total) * 10`
- `preference_score   = mean(time_scores[slot] of available participants)`  (`0.0` if none available)
- `final_score        = 0.6 * availability_score + 0.4 * preference_score`

Weights come from the fixture's `scoring_weights` (`availability` 0.6, `time_preference` 0.4). **Winner = highest `final_score`.** Reported values are rounded to 2 decimals.

Reproduces the fixture's `expected_scores` — winner **`friday_1830`** (3/3 available, avail 10.0, pref 9.67, final **9.87**). This is the pass condition.

| Slot | Avail | Avail score | Pref score | Final |
|------|:-----:|:-----------:|:----------:|:-----:|
| friday_1800 | 2/3 | 6.67 | 9.50 | 7.80 |
| **friday_1830** | **3/3** | **10.00** | **9.67** | **9.87** ← winner |
| friday_1900 | 1/3 | 3.33 | 9.00 | 5.60 |
| friday_1930 | 1/3 | 3.33 | 8.00 | 5.20 |

---

## 6. Privacy boundary (the whole pitch — non-negotiable)

`calendar.busy_blocks` **never leave the device**. Each device loads its own fixture, derives §4 locally, and emits only the `available` map + `time_scores`. The coordinator scores on those derived values and never sees a busy block. (`run_scenario.py` reads all calendars from one file — correct for an offline eval, but the live system keeps raw calendars on-device.)

---

## 7. Rounds & termination

**Demo:** a **single scoring pass**. The protocol terminates when the coordinator has one `availability` per expected device, scores once, and broadcasts `consensus`. No re-bidding.

**Multi-round extension (future):** if no slot clears a quality threshold (e.g. no slot ≥ N/total available, or top `final_score` below a floor), the coordinator issues a new `plan_request` with a revised candidate set — devices re-derive and re-emit. Same message types, looped. Out of scope for the vertical slice.

---

## 8. Open questions for Sanket

1. **Coordinator election** — who is coordinator in the demo? Assumed: a fixed/simulated agent on the PC (per ROADMAP's "demo on 2 devices, 3rd simulated").
2. **Quorum / timeouts** — assumed the coordinator waits for *all* expected devices with no timeout (deterministic demo). Live system needs a wait policy and a partial-quorum rule.
3. **`session_id` origin** — assumed the coordinator mints it in `plan_request` and all replies echo it.
4. **Tie-break** — spec follows `sorted(..., reverse=True)` (first of the highest `final_score` wins). Fixture has a unique max, so unspecified for ties — confirm desired tie-break.
5. **Candidate authorship** — assumed candidate slots are part of the shared scenario (known to all), coordinator only references ids. Confirm devices never propose slots in v1.
6. **`agreed_by` semantics** — assumed = all devices that responded (participation), not an explicit accept vote. Confirm whether a final accept round is wanted.
7. **Scope** — time-only per Nishi's fixture; venue/cuisine deferred to Phase 2 (pending PM's open decision in CONTRACTS.md).
