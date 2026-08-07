# Convene — Hackathon Roadmap

**Event:** Qualcomm Snapdragon Multiverse Hackathon
**Build window:** Jul 21 → Aug 5, 2026 (~2 weeks)
**Team:** 3 software eng, 1 data eng, 1 PM (contributes code)

> **Status as of Jul 27:** Phase 0 ran ~4 days long — we are in recovery, compressing Phase 0 + the Phase 1 slice into one push. See `STATUS.md` for the current snapshot and revised dates. Key updates baked into this doc: we already have **Snapdragon X Elite laptops** (NPU work is unblocked and starts now), the **Aug 3 equipment handout** provides the *mobile* device (a swap, not a dependency), so we build **laptop-to-laptop**. NFC tap is cut; finetuning stays parked.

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

### Phase 0 — De-risk & prove the hard parts (Jul 21–27, ran long)
Goal is *not* features. It's killing the two things that can sink you. **Ran ~4 days over; folded into the compressed push below.**

- [x] **SWE-1:** NPU "hello world" — any quantized LLM generating tokens on the X Elite NPU via ONNX Runtime QNN EP. ✅ *(Done Jul 30, merged to main Aug 4 — `npu-inference/generate.py`; Qwen2.5-1.5B-Instruct QNN build generating real tokens via `QNNExecutionProvider` on Hexagon HTP, confirmed against `onnxruntime.get_ep_devices()`. CPU fallback (separate tiny-llama-chat-onnx build) behind the same script/interface, also confirmed working.)*
- [x] **SWE-3:** P2P transport "hello world" — two machines exchange a JSON message (local WebSocket / mDNS discovery). No agents yet. ✅ *(Mohammad pushed WebSocket relay `server.py` + `convene-dashboard/`)*
- [x] **SWE-2:** Negotiation protocol spec (1 page) — messages agents exchange (availability windows, weighted preferences, proposals, votes) + consensus rule. Model-agnostic. ✅ *(`PROTOCOL.md` reached v3 — peer consensus, all open questions resolved, decision log — and v4 for Phase 2's venue negotiation; this checkbox was stale)*
- [x] **Data eng:** Canonical demo scenario as fixtures — personas with calendars + preferences that *deterministically* converge. Doubles as the test harness. ✅ *(Nishi pushed `data/fixtures/scenario_team_dinner.json` + `evals/run_scenario.py`)*
- [x] **PM:** Lock demo script v1 + exact happy path (`DEMO.md`). ✅ Freeze scope. ✅ *(both done)*
- [x] **PM:** Get `CONTRACTS.md` signed off by all three engineers. ✅ *(signed — everyone builds to v2; changes go through the contract)*

> **GATE reframed (Jul 27):** The NPU blocker was *logistics, not difficulty* — the X Elite laptops (with NPU) have been on our desks all along. So NPU work starts now. Real gate: **NPU hello-world by Jul 29, on evidence, or call the CPU fallback.** Either keeps the privacy story intact.
>
> **Milestone: hardest risks proven or fallback chosen by Jul 29.**

### Phase 1 — Vertical slice (compressed, Jul 27 – Aug 1)
Thinnest possible end-to-end: two agents, two machines, one real negotiation. **Built laptop-to-laptop** (the Aug 3 mobile device swaps in later as the second peer).

- [ ] On-device model answers a structured negotiation prompt (SWE-1 + SWE-2). *(target Jul 29 — partially true: `agent/npu_reasoning.py` runs a real on-device generation per vote, but only to narrate a decision already made by rule-based logic (`protocol.vote_for`/`vote_for_venue`); the model doesn't decide anything. Telemetry, not decision-making.)*
- [x] Two agents exchange constraints over the transport and converge on a **time** (SWE-2 + SWE-3). ✅ *(target Aug 1 — live-verified: `python -m agent.test_negotiation` spins up real `server.py` + coordinator + 3 participants, converges unanimously on `friday_1830`)*
- [ ] Dashboard renders the negotiation live, even if ugly (SWE-3). *(still false — `convene-dashboard/src/shared/protocol.ts` renders `tools/fixture_conversation.py`'s scripted mock chat, not `agent/coordinator.py`/`agent/participant.py`'s real envelopes. Out of scope for the Aug 6 backend push below; needs a dashboard rewiring pass.)*
- [x] Deterministic scenario runs end-to-end (Data eng + PM). ✅ *(`evals/run_scenario.py` offline, and now `agent/test_negotiation.py` live, both reproduce the fixture's `expected_scores`)*

> **Milestone (Aug 1): a plan is reached across two machines, on-device inference in the loop.** This is your fallback demo — from here, everything is upside.

### Phase 2 — Make it the real product (compressed, Aug 1–2)

- [x] Preference weighting (budget/location/timing), not just time (SWE-2 + Data eng). ✅ *(backend, Aug 6, unreviewed — `agent/protocol.py` `vote_for_venue`/`score_venue_round`; fixture gets `venue_scores` per participant. Time-phase weighting unchanged.)*
- [x] **Activity/venue** proposal, not just a time slot. ✅ *(backend, Aug 6, unreviewed — a real second negotiation round: `PROTOCOL.md` §9, `agent/coordinator.py`'s `_run_venue_phase`. Converges on `trattoria_milano`, live-tested.)*
- [x] Real calendar event creation + reservation *draft with approval UI* — **partial.** ✅ real event/draft/approve pipeline (`agent/booking.py`: draft → approve → real `.ics` file on disk, live-tested). ❌ **not** a UI — no dashboard button exists; `--auto-approve` on the coordinator CLI or a direct call to `booking.approve_reservation()` stands in for the click.
- [ ] Dashboard polish: negotiation looks alive and legible (SWE-3). *(untouched — out of scope for the Aug 6 backend push, see the Phase 1 dashboard note above)*
- [x] NPU telemetry readout so you can *point at* the NPU doing work (SWE-1) — **partial.** ✅ CLI readout: `--with-npu-reasoning` now logs a `[NPU telemetry]` line per vote (backend, tokens, latency, tok/s), not just a narration sentence. ❌ still doesn't reach the dashboard (nothing to point at *on stage* yet — console only).
- [ ] **Stretch kickoff:** finetune on AI Cloud 100 *only if* base model negotiation quality is measurably weak per eval harness. Otherwise stays parked. *(still parked, untouched)*

> **Aug 6 backend push:** items above marked done are implemented and live-tested (`agent/test_negotiation.py` asserts time consensus, venue consensus, the privacy boundary across both phases, and the booking/`.ics` pipeline) but are **backend-only and not yet through the PM + all-engineer sign-off** `CONTRACTS.md`/`PROTOCOL.md` require for protocol changes — see the v4 notes at the top of both docs. Route through the team before merging past this branch.

> **Milestone (Aug 2): full happy path works. Feature freeze.**

### Phase 3 — Harden & rehearse (Aug 2–4, incl. Aug 3 device swap)

- [ ] **Aug 3:** Equipment handout arrives — swap the **mobile Snapdragon** in as the second peer and confirm; if it's not clean, demo laptop-to-laptop. Swap-and-confirm only, not new build.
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
- **Participants:** exactly **2 devices** for the live demo. Protocol designed for N, demoed with 2. Built **laptop-to-laptop**; the Aug 3 mobile device swaps in as the second peer for visual effect. A third can be a simulated agent on the PC to *show* scale.
- **Auth/accounts/onboarding:** hardcode personas. Zero login flow.
- **NFC "tap to initiate":** **cut.** Needs the mobile device we don't have until Aug 3 — no time to build + rehearse. Trigger is a button/QR on the dashboard. (Was NameDrop-style Phase 2 stretch.)
- **Finetuning:** stretch only, gated on eval evidence. Ships as "here's how it gets smarter" narrative even if not live.

## Top risks

1. **Schedule compression** → Phase 0 ran ~4 days long. Recovery plan in `STATUS.md`; protect Aug 2–4 rehearsal time — do not spend it on features.
2. **NPU toolchain is fiddly** (not a hardware blocker — X Elite laptops are in hand) → Jul 29 hello-world checkpoint on Qualcomm AI Hub first; CPU fallback behind the same `CONTRACTS.md` interface keeps the privacy story intact.
3. **Second physical device (mobile) only arrives Aug 3** → build laptop-to-laptop so the mobile unit is a swap, not a dependency. Demo works even if it never shows.
4. **Multi-device networking on venue WiFi** → test on hotspot/isolated network early; have wired/local fallback.
5. **Integration seams** (PM-owned) → `CONTRACTS.md` signed off by all engineers; vertical slice forces integration early.
6. **Live-inference stage fright** → "demo safe mode" + backup video.

---

## Architecture (reference)

- **Copilot+ PC (Snapdragon X Elite)** — control surface & orchestration hub: coordinator agent, consensus logic, organizer dashboard. Local LLM inference on the NPU via QNN / ONNX Runtime.
- **Mobile device (Snapdragon)** — participant agent; proves true peer-to-peer negotiation between two independent Snapdragon devices resolving to a shared outcome.
- **AI Cloud 100** — finetuning (stretch).
