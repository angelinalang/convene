# Convene — Status Snapshot

**As of:** Aug 6, 2026 · **Owner:** Angelina (PM) · Updated each standup.
Companion to `ROADMAP.md`. This is the "where we actually are" doc; the roadmap is the plan.

---

## TL;DR

**⏰ Submission: Friday Aug 7, 12:00pm.** ~1 working day left.

**Reality check (verified against the git tree Aug 6, live test run):** the **negotiation agent exists and works.** `agent/coordinator.py` + `agent/participant.py` load the fixture, vote per round over the real `server.py` WebSocket transport, and reach consensus — `agent/test_negotiation.py` runs this end-to-end (spins up `server.py` for real, not the offline scorer) and passes: unanimous consensus on `friday_1830`, and the privacy boundary holds (only `{device_id, candidate_id, round, decision, time_score}` ever crosses the wire).

Today's push also fixed a real crash bug: `coordinator.py`/`participant.py` assumed every envelope carries a `"type"` key, but `server.py`'s presence (`participant_joined`/`left`) and error frames don't — so any run where a second peer joined after the first was already connected would `KeyError`. That's the normal multi-device path, not an edge case. Also added: room-scoped routing (`--room`, matching `server.py`'s `/ws/{room_id}/{client_id}`), two dict-mutation-during-iteration race fixes in `server.py` for concurrent connect/disconnect, and `agent/npu_reasoning.py` — wires Samhitha's NPU `generate.py` into `participant.py` behind `--with-npu-reasoning`, narrating each vote on-device. Telemetry only: never influences the vote or touches the wire payload (enforced by the same privacy-boundary assertion above), and degrades silently if the NPU venv/model isn't present.

Non-negotiable core, target met: **two peers, on-device inference, converge on a plan, live.** Remaining work is dashboard wiring, mobile swap (stretch), and calendar export — no longer "build the thing that converges."

**Later Aug 6 — Phase 2 backend push.** Implemented and live-tested (`agent/test_negotiation.py`,
same real-`server.py` harness as above, now asserting both phases): a real second negotiation
round for **venue** (not just time — `PROTOCOL.md`/`CONTRACTS.md` v4 §§6/9, budget/location
preference weighting via `venue_scores`, converges on `trattoria_milano`), and a **booking
pipeline** (`agent/booking.py`: reservation draft → approve → a real `.ics` file written to
disk). NPU telemetry got richer too — `--with-npu-reasoning` now logs a `[NPU telemetry]`
line per vote with backend/tokens/latency, not just a narration sentence.

**What this is not:** dashboard work. `convene-dashboard/` is untouched — it still renders
`tools/fixture_conversation.py`'s scripted mock chat, not this. So "reservation draft with
approval UI" only has the draft/approve *pipeline*, not a UI — approval is a CLI flag
(`coordinator.py --auto-approve`) or a direct function call. Same for the NPU readout: it's
console output, nothing on stage to point at yet. **Also not yet reviewed:** this is a
protocol/contract change (`PROTOCOL.md`/`CONTRACTS.md` both bumped to v4), which the team's
own process requires all-engineer sign-off on before it merges past this branch — flagged in
both docs, not yet actioned.

---

## Where each workstream stands

> **Verified against the git tree on Aug 6** — not self-reported. "In repo" means the code is on a branch I inspected; "spec only" means a design doc exists but no implementation.

| Owner | Workstream | Status | Next checkpoint |
| --- | --- | --- | --- |
| **Samhitha** (SWE-1) | On-device inference on X Elite NPU | **Done, merged to main Aug 4** ✅ — `npu-inference/` (`download_models.py`, `generate.py`) on main; now also wired into the live agent via `agent/npu_reasoning.py` (`--with-npu-reasoning`) | Run inference on the mobile device |
| **Sanket** (SWE-2) | Protocol + negotiation agent | **Time phase done, live-tested Aug 6** ✅ — `agent/coordinator.py` + `agent/participant.py` reach unanimous consensus on `friday_1830` over the real `server.py` transport (`agent/test_negotiation.py` passes). **Phase 2 backend also done, same day, unreviewed** — venue negotiation + booking pipeline, `PROTOCOL.md`/`CONTRACTS.md` v4, needs all-engineer sign-off. | Wire dashboard to live round-by-round votes (both phases) |
| **Mohammad** (SWE-3) | Transport + dashboard + app | **Transport hardened Aug 6** — room-scoped routing, presence/error frame handling fixed, concurrent-mutation races fixed in `server.py`. Dashboard (React/Vite) on main, still not wired to real negotiation messages | Render round-by-round votes + `consensus_type`; preference tab |
| **Nishi** (Data) | Fixtures + eval harness | **Done (verified in repo)** ✅ — fixture + `run_scenario.py` (offline scorer, not the live agent) | Demo-safe replay; calendar invite export; eval passes on mobile |
| **Angelina** (PM) | Script, contracts, seams | **`CONTRACTS.md`/`PROTOCOL.md` v3 (Sanket) + meeting notes on main** ✅ | Reconcile `DEMO.md`/`STATUS.md` to v3; chase hardware eligibility |

---

## Revised deadlines (Aug 3 → Aug 7, 12pm submission)

| Date | Must be true | Owner |
| --- | --- | --- |
| **Mon Aug 4** | **Negotiation agent exists**: two peers (laptops OK) reach unanimous consensus on `friday_1830` over `server.py`. NPU branch merged to main. | Sanket (critical path) / Samhitha |
| **Tue Aug 5** | Dashboard renders live round-by-round votes + consensus. On-device inference in the loop. Mobile device swapped in as 2nd peer (stretch — laptop-to-laptop is the baseline). | Mohammad + Sanket + Samhitha |
| **Wed Aug 6** | Full happy path clean: consensus → calendar invite export. Demo-safe replay works. **Thursday-EOD "everything works" gate** — beyond here, freeze. | Nishi + all |
| **Thu Aug 6 EOD** | Feature freeze. Timed dry runs on real devices. Backup video recorded. | All |
| **Fri Aug 7 AM** | Final rehearsal, submission materials, **submit before 12:00pm.** No debugging — freeze holds. | All |

---

## Decisions locked this week

- **Build laptop-to-laptop**, device-agnostic, everything behind the `CONTRACTS.md` `proposal` interface so NPU-vs-CPU is a backend swap.
- **NPU checkpoint Jul 29** — start on **Qualcomm AI Hub** (pre-optimized models) before hand-converting anything. CPU fallback is a legitimate result.
- **Aug 3 = swap-and-confirm**, CPU/NPU-on-laptop is the baseline demo; mobile device is upside.
- **NFC tap: cut.** Button/QR trigger only.
- **Finetuning: parked.** Nishi is on fixtures + end-to-end run.

## Open items

- [x] **`CONTRACTS.md` v2 signed off by the team** ✅ — everyone builds to this shape; changes go through the contract, not private code.
- [ ] **Reconcile `DEMO.md` to the signed contract:** fixture is 3-participant / Friday / time-only, but `DEMO.md` still says 2-participant / "dinner this week" / Thursday-Italian. Pick one (recommend adopting Nishi's shape, treat venue/cuisine as Phase 2) and update `DEMO.md`.
- [ ] **Verify actual status of each workstream directly with the owner** — this board reflects assignments, not all confirmed progress.
- [x] Mohammad: transport + dashboard pushed to the repo ✅ (`server.py` WebSocket relay + `convene-dashboard/`).
- [x] Samhitha: license-checked + picked models — both `llmware/qwen2.5-1.5b-instruct-onnx-qnn` (NPU, QNN-precompiled) and `llmware/tiny-llama-chat-onnx` (CPU fallback) are Apache-2.0. NPU hello-world confirmed on the X Elite Hexagon HTP via `npu-inference/generate.py`; see `npu-inference/README.md` for the NPU-vs-CPU fallback decision and setup steps.
- [ ] **Hardware eligibility:** confirm with organizers whether Qualcomm-issued X Elite laptops are allowed (no Qualcomm IT devices / internal tooling rule).
- [ ] Verify venue network assumptions for the multi-device transport.
