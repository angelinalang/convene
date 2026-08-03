# Convene — Negotiation Protocol Spec

> **Owned by Sanket (SWE-2).** Phase 0 deliverable. Grounded in
> `docs/CONTRACTS.md` (v2), `data/fixtures/scenario_team_dinner.json`, and `evals/run_scenario.py`.
> Field names, payload shapes, and scoring math match CONTRACTS.md exactly — do not diverge without PM + all-engineer sign-off. Model-agnostic: assume a model sits behind an interface; the protocol does not couple to NPU/CPU.
> Open questions from the original draft are resolved in **§8 Decisions log**.

---

## 1. Roles

- **Coordinator** — a fixed/simulated agent on the PC (per ROADMAP's "demo on 2 devices, 3rd simulated"). Announces the shared candidate slots, collects derived availability, runs the consensus scoring pass, and broadcasts the result. Never sees a raw calendar. No runtime election in v1 — the coordinator role is assigned, not negotiated.
- **Participant** — one agent per owner's device. Loads *only its own* fixture, derives its availability against the shared slots locally, and emits derived data only.

One device may play both roles. Every message rides M.'s envelope: `{ type, from, session_id, payload }`. The coordinator mints `session_id` when it sends `plan_request`; every reply in that negotiation echoes it unchanged.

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
3. Coordinator collects `availability` messages per its configured quorum policy (§7 — default: waits for all expected devices), runs the consensus rule (§5) once, then broadcasts **consensus**.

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

**Tie-break:** if two or more candidates share the top `final_score`, the winner is the first such candidate in the coordinator's `candidates` list order (i.e. `sorted(scored, key=final_score, reverse=True)[0]`, stable sort) — matches `run_scenario.py` exactly. The fixture has a unique max, so this never fires in the demo; it exists for the general N-candidate case.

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

## 7. Rounds, quorum & termination

**Demo:** a **single scoring pass**. The protocol terminates when the coordinator has one `availability` per expected device, scores once, and broadcasts `consensus`. No re-bidding.

**Quorum policy — chosen per session, not hardcoded:** the coordinator is configured with one of the following before `plan_request` goes out. All three use the same message types; only the coordinator's wait behavior changes.

| Policy | Behavior | When to use |
|---|---|---|
| `wait_all` (default) | Waits for *all* expected devices, no timeout. Deterministic. | Rehearsed demo on a controlled network — this is the mode the fixture/eval assumes. |
| `timeout_partial` | Waits up to `T` seconds; scores on whichever `availability` messages arrived (`total` = devices that responded, not all expected). | Live/venue WiFi where a dropped device shouldn't hang the whole negotiation. |
| `timeout_safe_mode` | Waits up to `T` seconds; on timeout, abandons the live pass and triggers the Phase 3 "demo safe mode" replay (`DEMO.md`) instead of scoring partial data. | On-stage fallback if live inference/transport misbehaves. |

`T` and the policy are session config, not part of the wire messages — a device can't tell from `plan_request` which policy is active. Default to `wait_all` unless the deployment context (rehearsal vs. stage vs. flaky network) calls for one of the others.

**Multi-round extension (future):** if no slot clears a quality threshold (e.g. no slot ≥ N/total available, or top `final_score` below a floor), the coordinator issues a new `plan_request` with a revised candidate set — devices re-derive and re-emit. Same message types, looped. Out of scope for the vertical slice.

---

## 8. Decisions log

Resolved open questions from the original draft. Changes to any of these go through PM + all-engineer sign-off, same as CONTRACTS.md.

1. **Coordinator election** — fixed/simulated agent on the PC (ROADMAP's "demo on 2 devices, 3rd simulated"). No runtime election in v1; role is assigned ahead of time, not negotiated between devices.
2. **Quorum / timeouts** — no single fixed policy. Coordinator picks `wait_all` / `timeout_partial` / `timeout_safe_mode` per session per §7, based on network conditions (rehearsal vs. stage vs. flaky venue WiFi). Demo defaults to `wait_all`.
3. **`session_id` origin** — coordinator mints it in `plan_request`; all replies echo it unchanged.
4. **Tie-break** — first candidate at the top `final_score`, in `candidates` list order (stable sort, matches `sorted(..., reverse=True)` in `run_scenario.py`). Fixture has a unique max so this never fires in the demo; defined for the general N-candidate case.
5. **Candidate authorship** — candidate slots are part of the shared scenario (known to all devices ahead of time); the coordinator only references ids in `plan_request`. Devices never propose slots in v1.
6. **`agreed_by` semantics** — participation, not an explicit accept vote: `agreed_by` = every device that sent an `availability` message for that session. No additional accept round after `consensus` is broadcast.
7. **Scope** — time-only per Nishi's fixture; venue/cuisine deferred to Phase 2 (pending PM's decision in CONTRACTS.md).

