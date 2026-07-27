# Convene — Demo Script v1

**Owner:** Angelina (PM) · **Status:** locked for Phase 0 · **Runtime target:** ≤3 min
Companion to `ROADMAP.md` ("Definition of Demo") and `CONTRACTS.md` (data shapes).

---

## Canonical scenario

**Prompt:** "Find us dinner this week."
**Participants:** 2 people, 2 devices.
- **Alice** — organizer, agent on the **Copilot+ PC** (also runs the dashboard).
- **Bob** — participant, agent on the **mobile Snapdragon device**.

**The deterministic answer the system must reach:** **Thursday, 7:00 PM, mid-priced Italian, downtown.**
Personas are hand-tuned (see `CONTRACTS.md` fixtures) so this is the *only* outcome that satisfies both — the negotiation is real, but the destination is fixed. That's what makes it demo-safe.

---

## Personas (why it converges on Thu 7pm)

| | Alice (PC) | Bob (mobile) |
|---|---|---|
| **Free this week (dinner slots)** | Tue, Thu, Fri eve | Wed, Thu eve |
| **Only overlap** | → **Thursday** | → **Thursday** |
| **Budget** | mid | mid / low |
| **Cuisine** | Italian, Japanese | Italian, Mexican |
| **Location** | downtown | ≤15 min from downtown |
| **Timing** | 7pm ideal | after 6:30pm |

Only Thursday overlaps → time is forced. Only Italian is shared → cuisine is forced. Both accept mid + downtown + 7pm → venue/time land cleanly. **No ties, no ambiguity.**

---

## Stage beats (what the audience sees + what you say)

1. **Setup (say):** "Two people, two Snapdragon devices. Each has its own agent holding *its owner's* calendar and preferences — locally. Nothing shared yet."
2. **Trigger (do):** On the PC dashboard, Alice types **"Find us dinner this week."** → *(stretch: Bob taps his phone to join instead of a button.)*
3. **Constraints exchange (point at dashboard):** "Watch — the agents trade *constraints*, never raw calendars. Bob's agent says 'free Wed/Thu, mid-budget, Italian or Mexican' — but his actual calendar never left his phone."
4. **On-device inference (point at telemetry):** "The proposals are being generated *right here on the NPU* — see the readout. No cloud."
5. **Negotiation → consensus (watch it converge):** Dashboard shows proposals/counters resolving to **Thursday 7pm, Italian, downtown**.
6. **Action + approval (do):** Calendar event is created; a reservation draft pops up. Alice clicks **Approve**.
7. **Punchline (say):** "A full group plan — negotiated, booked, agreed — and **no calendar data ever left either device.**"

---

## Happy path (the exact sequence that must work)

```
1. Both agents running, discovered each other (pre-stage).
2. Organizer prompt entered on PC dashboard.
3. Coordinator broadcasts request  →  CONTRACTS.md: plan_request
4. Each agent replies              →  CONTRACTS.md: constraints
5. Model proposes (on NPU)         →  CONTRACTS.md: proposal
6. Counter/vote until converged    →  CONTRACTS.md: vote  + consensus rule
7. Consensus reached               →  CONTRACTS.md: consensus
8. Calendar event created + reservation draft
9. Human approves  →  DONE
```

Any step failing on stage → fall to **demo safe mode** (Phase 3): replay a recorded-but-real prior run from this same script.

---

## What we deliberately DON'T show

- No login / onboarding (personas hardcoded).
- No real reservation backend (draft + approval UI only).
- No 3rd participant live (a simulated agent on the PC can be *mentioned* to show N-scale, not demoed).
