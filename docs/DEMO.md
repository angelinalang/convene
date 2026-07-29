# Convene — Demo Script v2

**Owner:** Angelina (PM) · **Status:** reconciled to signed `CONTRACTS.md` v2 + fixture · **Runtime target:** ≤3 min
Companion to `ROADMAP.md` ("Definition of Demo"), `CONTRACTS.md` (data shapes), and `PROTOCOL.md`.

> **v2 (Jul 27):** Rewritten to match the signed contract and Nishi's shipped fixture (`data/fixtures/scenario_team_dinner.json`): **3 participants, team dinner this Friday, time-only** (venue/cuisine deferred to Phase 2). Converges deterministically on **Friday 6:30 PM**.

---

## Canonical scenario

**Prompt:** "Plan a team dinner this Friday evening."
**Participants:** 3 agents. **2 on real devices** (two Snapdragon laptops), **1 simulated agent on the PC** — proves the protocol is N-party while we demo on two real machines (per ROADMAP scope).
- **Alex Chen** (device_001) — Team Lead. Prefers to wrap by 7:30 PM (client call).
- **Jordan Rivera** (device_002) — Software Engineer. Gym until 6:30 PM Friday; free after.
- **Sam Patel** (device_003) — Product Designer. Prefers to start early; family call at 7:30 PM.

**The deterministic answer the system must reach:** **Friday, 6:30 PM.**
Personas are hand-tuned in the fixture so this is the *only* slot where all three are free — the negotiation is real, but the destination is fixed. That's what makes it demo-safe.

---

## Candidate slots & why it converges on Friday 6:30 (fixture-accurate)

| Slot | Who's free | Avail score | Pref score | **Final** |
|---|---|:---:|:---:|:---:|
| Fri 6:00 PM | Alex, Sam (Jordan at gym) | 6.67 | 9.50 | 7.80 |
| **Fri 6:30 PM** | **Alex, Jordan, Sam** | **10.00** | **9.67** | **9.87** ← winner |
| Fri 7:00 PM | Jordan only (Alex/Sam calls at 7:30) | 3.33 | 9.00 | 5.60 |
| Fri 7:30 PM | Jordan only | 3.33 | 8.00 | 5.20 |

`final_score = 0.6 × availability + 0.4 × time-preference` (from `scoring_weights`). **6:30 PM is the only 3/3-available slot** and has the top score. No ties, no ambiguity — matches the fixture's `expected_scores` exactly.

---

## Stage beats (what the audience sees + what you say)

1. **Setup (say):** "Three teammates, each with an agent on their own Snapdragon device holding *their* calendar and preferences — locally. Nothing shared yet."
2. **Trigger (do):** On the PC dashboard, type **"Plan a team dinner this Friday evening."**
3. **Availability exchange (point at dashboard):** "Watch — each agent shares only its *availability and time scores*, never raw calendars. Jordan's agent says 'free at 6:30 and later' — but his actual calendar, including the gym block, never left his device."
4. **On-device inference (point at telemetry):** "The reasoning runs *right here on the NPU* — see the readout. No cloud."
5. **Negotiation → consensus (watch it converge):** Dashboard scores all four slots live and resolves to **Friday 6:30 PM** (the only slot that works for all three).
6. **Action + approval (do):** Calendar event is created; a reservation draft pops up. Organizer clicks **Approve**.
7. **Punchline (say):** "A full group plan — negotiated, agreed, booked — and **no calendar data ever left any device.**"

---

## Happy path (the exact sequence that must work)

```
1. All agents running, discovered each other (pre-stage).
2. Organizer prompt entered on PC dashboard.
3. Coordinator broadcasts request         →  PROTOCOL.md: plan_request (candidate slot ids)
4. Each device derives availability LOCALLY,
   replies with derived data only          →  CONTRACTS.md: availability (available + time_scores)
5. Coordinator scores all slots (on NPU)   →  consensus rule (0.6 avail / 0.4 pref)
6. Highest final_score wins                →  friday_1830 (9.87)
7. Consensus broadcast                     →  CONTRACTS.md: consensus
8. Calendar event created + reservation draft
9. Human approves  →  DONE
```

Any step failing on stage → fall to **demo safe mode** (Phase 3): replay a recorded-but-real prior run from this same script.

---

## What we deliberately DON'T show

- No login / onboarding (personas hardcoded from the fixture).
- No real reservation backend (draft + approval UI only).
- **Time-only** — no venue/cuisine/budget proposal (deferred to Phase 2; the fixture scores on availability + time preference).
- 2 real devices; the 3rd agent is simulated on the PC to show N-party scale.
