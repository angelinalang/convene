# Convene — Shared Contracts

**Owner:** Angelina (PM) · **Purpose:** the single source of truth all three engineers build against, so Phase 1 is *assembly, not renegotiation*.

If Sanket (protocol), M. (transport), and Nishi (fixtures) all conform to this file, their pieces snap together on Jul 24. Any change here must be agreed by all three + PM before editing.

---

## The three seams this protects

```
Nishi's fixtures ──load──> Sanket's agent ──messages──> M.'s transport ──render──> M.'s dashboard
        │                        │                            │
   (fixture shape)         (message shapes)            (envelope shape)
        └──────────── all defined below; verified compatible before Phase 1 ─────────┘
```

---

## 1. Message envelope (M.'s transport carries these)

Every message on the wire is JSON with this outer shape:

```json
{
  "type": "plan_request | constraints | proposal | vote | consensus",
  "from": "alice | bob",
  "session_id": "string",
  "payload": { ... }
}
```

Transport only needs to deliver the envelope intact + preserve `from`/`session_id`. It does **not** inspect `payload`.

---

## 2. Message payloads (Sanket's protocol defines these)

**plan_request** — coordinator → all agents
```json
{ "activity": "dinner", "window": "this_week", "requested_by": "alice" }
```

**constraints** — each agent → coordinator (calendars NEVER included)
```json
{
  "free_slots": ["Thu-19:00", "Fri-19:00"],
  "preferences": {
    "budget": "mid",
    "cuisine": ["italian", "japanese"],
    "location": "downtown",
    "earliest": "18:30"
  }
}
```

**proposal** — model output (generated on-device / NPU)
```json
{ "time": "Thu-19:00", "venue_type": "italian", "budget": "mid", "location": "downtown" }
```

**vote** — agent → coordinator, scoring a proposal
```json
{ "proposal_ref": "Thu-19:00/italian", "score": 0.0, "accept": true }
```

**consensus** — coordinator → all, once the rule below fires
```json
{ "time": "Thu-19:00", "venue_type": "italian", "location": "downtown", "agreed_by": ["alice", "bob"] }
```

---

## 3. Consensus rule (Sanket implements)

> A proposal reaches consensus when **every** participating agent returns `accept: true`
> **OR** its summed score is the highest after a capped number of rounds (default 3).
> In the demo scenario, both agents accept the Thursday/Italian proposal on round 1 → clean convergence.

---

## 4. Fixture shape (Nishi produces; must match constraints above)

Each persona fixture is exactly the input an agent loads locally:

```json
{
  "name": "bob",
  "device": "mobile",
  "calendar": [ { "day": "Wed", "busy": ["12:00-13:00"] }, ... ],
  "preferences": {
    "budget": "mid",
    "cuisine": ["italian", "mexican"],
    "location": "downtown",
    "earliest": "18:30"
  }
}
```

Rule: the agent derives `free_slots` from `calendar` locally, then only ever emits the `constraints` payload — `calendar` stays on-device. This is the privacy guarantee, enforced by the data shape itself.

---

## PM compatibility checklist (Angelina signs off before Phase 1)

- [ ] Sanket's `constraints`/`proposal` fields == the `preferences` keys in Nishi's fixtures (budget, cuisine, location, earliest).
- [ ] M.'s envelope preserves `type`, `from`, `session_id` unmodified.
- [ ] Nishi's fixtures for Alice + Bob deterministically yield **Thu 19:00 / italian / downtown** (matches `DEMO.md`).
- [ ] `calendar` never appears in any on-the-wire payload — only `free_slots` does.
- [ ] All three engineers have read this file and agree.
