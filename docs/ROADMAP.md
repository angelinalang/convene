# Convene — Hackathon Roadmap

**Event:** Qualcomm Snapdragon Multiverse Hackathon
**Build window:** Jul 21 → Aug 5, 2026 (~2 weeks)
**Team:** 3 software eng, 1 data eng, 1 PM (contributes code)

---

## One-line pitch

Convene is a network of collaborating AI agents — each running **on its owner's own Snapdragon device** — that autonomously negotiate group plans on their behalf. Sensitive calendar data never leaves the device; agents exchange only proposals and constraints.

## Winning lever (decided)

Anchor on **real on-device inference (NPU via QNN/ONNX) + true peer-to-peer multi-device negotiation**, delivered through a **rehearsed live demo**.

This trifecta is the one thing generic scheduling apps can't do, and it simultaneously satisfies the Qualcomm hardware judges, gives technical novelty (the negotiation protocol), and *is* the privacy/usefulness pitch. Finetuning is high-effort / low-marginal-return → parked as a stretch.

---

## Definition of Demo (north star)

Everything gets cut against this. On stage, in ≤3 minutes:

1. Organizer opens the dashboard on the **Copilot+ PC**. Two participants: one agent on the PC, one on a **real mobile Snapdragon device**.
2. Organizer: "find us dinner this week." Agents exchange **constraints only** (never raw calendars) — visible in the dashboard.
3. On-device LLM (running on the **NPU**, provably — telemetry readout) proposes times/venues weighing each person's preferences.
4. Agents negotiate, converge, dashboard shows consensus.
5. Calendar event created; reservation draft pops for **human approval**.
6. Punchline: "No calendar data ever left either device."

If a task isn't in service of this, it's a stretch goal.

---

## Team & workstreams

| Owner        | Workstream                                                                                                                                      | Why them                                                         | **Assignment Primary** | **Assignment Secondary** |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | ---------------------- | ------------------------ |
| **SWE-1**    | On-device inference: LLM on NPU via QNN / ONNX Runtime                                                                                          | Highest technical risk = strongest/most patient systems engineer | Samhitha               |                          |
| **SWE-2**    | Agent runtime + negotiation protocol + consensus logic                                                                                          | The "brain" — well-scoped, self-contained                        | Sanket                 | Angelina                 |
| **SWE-3**    | Dashboard (PC control surface) + mobile participant app + P2P transport<br><br>End-user experience                                              | The "skin" the judges actually see                               | M.                     | Angelina                 |
| **Data eng** | Preference modeling, eval harness, synthetic negotiation dataset, calendar/reservation connectors (mocked); *stretch: finetune on AI Cloud 100* | Data-shaped work + the one component safe to fake                | Nishi                  |                          |
| **PM **      | Demo script, canonical scenario/personas, integration glue, risk tracking, floating code help                                                   | Keeps the seams from becoming the failure point                  | Angelina               |                          |

---

## Phased roadmap

### Phase 0 — De-risk & prove the hard parts (Jul 21–24)
Goal is *not* features. It's killing the two things that can sink you.

- [ ] **SWE-1:** NPU "hello world" — any quantized LLM generating tokens on the X Elite NPU via ONNX Runtime QNN EP.
- [ ] **SWE-3:** P2P transport "hello world" — PC and mobile exchange a JSON message (local WebSocket / mDNS discovery). No agents yet.
- [ ] **SWE-2:** Negotiation protocol spec (1 page) — messages agents exchange (availability windows, weighted preferences, proposals, votes) + consensus rule. Model-agnostic.
- [ ] **Data eng:** Canonical demo scenario as fixtures — 2–3 personas with calendars + preferences that *deterministically* converge. Doubles as the test harness.
- [ ] **PM:** Lock demo script v1 + exact happy path. Freeze scope.

> **HARD GATE (Jul 23):** If the NPU path isn't working, choose the fallback (CPU/GPU on-device still preserves the privacy story; NPU becomes stretch). Do not discover this in week 2.
>
> **Milestone (Jul 23): both hardest risks proven or fallback chosen.**

### Phase 1 — Vertical slice (Jul 24–27)
Thinnest possible end-to-end: two agents, two devices, one real negotiation.
Deciding between NFC communication or app 

- [ ] On-device model answers a structured negotiation prompt (SWE-1 + SWE-2).
- [ ] Two agents exchange constraints over the transport and converge on a **time** (SWE-2 + SWE-3).
- [ ] Dashboard renders the negotiation live, even if ugly (SWE-3).
- [ ] Deterministic scenario runs end-to-end (Data eng + PM).

> **Milestone (Jul 27): a plan is reached across two real devices, on-device inference in the loop.** This is your fallback demo — from here, everything is upside.

### Phase 2 — Make it the real product (Jul 28–31)

- [ ] Preference weighting (budget/location/timing), not just time (SWE-2 + Data eng).
- [ ] **Activity/venue** proposal, not just a time slot.
- [ ] Real calendar event creation + reservation *draft with approval UI* (Data eng — mock the booking backend).
- [ ] Dashboard polish: negotiation looks alive and legible (SWE-3).
- [ ] NPU telemetry readout so you can *point at* the NPU doing work (SWE-1).
- [ ] **Stretch kickoff:** finetune on AI Cloud 100 *only if* base model negotiation quality is measurably weak per eval harness. Otherwise stays parked.

> **Milestone (Jul 31): full happy path works. Feature freeze.**

### Phase 3 — Harden & rehearse (Aug 1–3)

- [ ] No new features. Bug-fix + handle demo failure modes (network hiccup, model stall).
- [ ] **"Demo safe mode":** canned-but-real replay path if live inference misbehaves on stage. Non-negotiable insurance.
- [ ] Full dry runs, timed, on the actual devices, on a venue-like network.
- [ ] 60-second pitch + "data never left the device" money line.

### Phase 4 — Freeze & submit (Aug 4–5)

- [ ] Code freeze morning of Aug 4. Only demo-breaking fixes after.
- [ ] Record backup video of a clean run.
- [ ] Final rehearsal, submission materials, sleep before presenting.

---

## Scope cuts, decided in advance

- **Reservations/ticketing:** mocked backend + real approval UI. Never build real OpenTable/Ticketmaster integration.
- **Participants:** exactly **2 devices** for the live demo. Protocol designed for N, demoed with 2. A third can be a simulated agent on the PC to *show* scale.
- **Auth/accounts/onboarding:** hardcode personas. Zero login flow.
- **Finetuning:** stretch only, gated on eval evidence. Ships as "here's how it gets smarter" narrative even if not live.

## Top risks

1. **NPU inference is fiddly** → Phase 0 gate + CPU/GPU fallback that keeps the privacy story intact.
2. **Multi-device networking on venue WiFi** → test on hotspot/isolated network early; have wired/local fallback.
3. **Integration seams** (PM-owned) → vertical slice by Jul 27 forces integration early, not on Aug 4.
4. **Live-inference stage fright** → "demo safe mode" + backup video.

---

## Architecture (reference)

- **Copilot+ PC (Snapdragon X Elite)** — control surface & orchestration hub: coordinator agent, consensus logic, organizer dashboard. Local LLM inference on the NPU via QNN / ONNX Runtime.
- **Mobile device (Snapdragon)** — participant agent; proves true peer-to-peer negotiation between two independent Snapdragon devices resolving to a shared outcome.
- **AI Cloud 100** — finetuning (stretch).
