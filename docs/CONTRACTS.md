# Convene — Shared Contracts

**Owner:** Angelina (PM) · **Purpose:** the single source of truth all engineers build against, so integration is *assembly, not renegotiation*.

**v2 (Jul 27):** Aligned to Nishi's shipped fixture + eval harness (`data/fixtures/scenario_team_dinner.json`, `evals/run_scenario.py`), which are real, tested, and deterministic. Sanket builds the agent/protocol against **this** shape. Any change must be agreed by all engineers + PM before editing.

---

## The seams this protects

```
Nishi's fixture ──load──> Sanket's agent ──messages──> M.'s transport ──render──> M.'s dashboard
   (per-device            (derives availability,      (envelope shape)      (shows scoring
    fixture shape)         emits on-wire payloads)                            + winner)
```

**Privacy boundary (non-negotiable — this is the whole pitch):** a participant's raw `calendar.busy_blocks` **never leave the device**. Each device loads its own fixture locally, computes its availability against the shared candidate slots, and emits only *derived* data (per-slot availability + `time_scores`). The coordinator scores on those — it never sees a busy block.

> Note: Nishi's `run_scenario.py` reads all participants' calendars from one file — correct for an offline *eval/test*, but the live system must keep raw calendars on-device per the boundary above.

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

`calendar.busy_blocks` is **device-local only**. `preferences` (incl. `time_scores`) is what the device is willing to share.

---

## 2. Shared candidate slots (part of the scenario; known to all)

```json
{ "id": "friday_1830", "date": "2026-08-07", "start_time": "18:30", "end_time": "19:30", "duration_minutes": 60, "label": "Friday 6:30 PM" }
```

---

## 3. Message envelope (M.'s transport carries these)

```json
{ "type": "plan_request | availability | consensus", "from": "device_002", "session_id": "string", "payload": { ... } }
```

Transport delivers the envelope intact and preserves `from` / `session_id`. It does not inspect `payload`.

---

## 4. Message payloads (Sanket's protocol)

**plan_request** — coordinator → all devices (announces the shared candidate slots)
```json
{ "event_type": "dinner", "request": "Plan a team dinner this Friday evening.", "candidates": ["friday_1800", "friday_1830", "friday_1900", "friday_1930"] }
```

**availability** — each device → coordinator (derived locally; NO busy_blocks)
```json
{
  "device_id": "device_002",
  "available": { "friday_1800": false, "friday_1830": true, "friday_1900": true, "friday_1930": true },
  "time_scores": { "friday_1800": 4, "friday_1830": 10, "friday_1900": 9, "friday_1930": 8 }
}
```

**consensus** — coordinator → all, once scoring completes
```json
{ "winner": "friday_1830", "label": "Friday 6:30 PM", "date": "2026-08-07", "start_time": "18:30",
  "final_score": 9.87, "availability_count": 3, "agreed_by": ["device_001", "device_002", "device_003"] }
```

---

## 5. Consensus rule (Sanket implements — matches `run_scenario.py` exactly)

For each candidate slot, across all participants:
- `availability_score = (available_count / total) * 10`
- `preference_score   = mean(time_scores of available participants)`
- `final_score = 0.6 * availability_score + 0.4 * preference_score`  *(weights = `scoring_weights` in fixture)*

**Winner = highest `final_score`.** Availability overlap is a strict overlap test; a busy block ending exactly when a slot starts is **not** a conflict.

> Demo scenario converges deterministically on **`friday_1830`** (only 3/3-available slot, final_score 9.87). Sanket's agent must reproduce the `expected_scores` in the fixture — that's the pass condition.

---

## PM compatibility checklist (sign off before wiring the loop)

- [ ] Sanket's scoring reproduces `expected_scores` in `scenario_team_dinner.json` (winner `friday_1830`).
- [ ] Devices emit **`availability` + `time_scores` only** — `busy_blocks` never appear in any on-the-wire payload.
- [ ] M.'s envelope preserves `type`, `from`, `session_id` unmodified; dashboard renders per-slot scores + winner.
- [ ] Field names match the fixture exactly (`time_scores`, `preferred_start_window`, `candidates`, `scoring_weights`).
- [ ] All engineers have read this file and agree.

---

## ⚠️ Open decision — demo narrative (PM to resolve)

Nishi's fixture is **3 participants, Friday dinner, time-only** (no cuisine/venue). `DEMO.md` still describes **2 participants (Alice/Bob), "dinner this week" → Thursday Italian downtown**. These must be reconciled:
- **Adopt Nishi's** (3 people, Friday, time-only) → simplest, matches working code; update `DEMO.md`. Note: roadmap says demo on **2 devices** — the 3rd can be a simulated agent on the PC.
- **Keep venue/cuisine** → someone must extend the fixture + scoring to include it (added scope).

Recommendation: adopt Nishi's shape as-is for the vertical slice; treat venue/cuisine as Phase 2 upside.
