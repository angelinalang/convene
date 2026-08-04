# Convene — Status Snapshot

**As of:** Aug 3, 2026 · **Owner:** Angelina (PM) · Updated each standup.
Companion to `ROADMAP.md`. This is the "where we actually are" doc; the roadmap is the plan.

---

## TL;DR

**⏰ Submission: Friday Aug 7, 12:00pm.** ~4 working days left.

**Reality check (verified against the git tree Aug 3):** the **negotiation agent does not exist yet.** We have specs (`PROTOCOL.md`/`CONTRACTS.md` v3), a transport relay (`server.py`), an offline scorer (`run_scenario.py`), fixtures, and NPU hello-world (on an unmerged branch) — but **no code that loads a fixture, votes per round, and reaches consensus over the wire.** The Aug 1 laptop-to-laptop vertical slice **did not land** — it couldn't have, there's no agent to run it.

Consequence: building the agent is **Phase-1 vertical-slice work, and it is now the critical path.** Everything else (mobile swap, telemetry, polish, calendar export) is downstream of the agent existing and two peers reaching consensus.

Non-negotiable core, still the target: **two peers, on-device inference, converge on a plan, live** — but we must first *build the thing that converges.*

---

## Where each workstream stands

> **Verified against the git tree on Aug 3** — not self-reported. "In repo" means the code is on a branch I inspected; "spec only" means a design doc exists but no implementation.

| Owner | Workstream | Status | Next checkpoint |
| --- | --- | --- | --- |
| **Samhitha** (SWE-1) | On-device inference on X Elite NPU | **Done, merged to main Aug 4** ✅ — `npu-inference/` (`download_models.py`, `generate.py`) now on main, no longer branch-only | Run inference on the mobile device |
| **Sanket** (SWE-2) | Protocol + negotiation agent | **⚠️ SPEC ONLY — no agent code exists.** `PROTOCOL.md`/`CONTRACTS.md` v3 written & owned, but zero implementation in any branch | **Build the agent**: two peers reach unanimous consensus on `friday_1830` over `server.py` |
| **Mohammad** (SWE-3) | Transport + dashboard + app | **Partial in repo** — `server.py` WebSocket relay (dumb broadcast) + React/Vite dashboard scaffold on main. Not yet wired to real negotiation messages | Render round-by-round votes + `consensus_type`; preference tab |
| **Nishi** (Data) | Fixtures + eval harness | **Done (verified in repo)** ✅ — fixture + `run_scenario.py` (offline scorer, not the live agent) | Demo-safe replay; calendar invite export; eval passes on mobile |
| **Angelina** (PM) | Script, contracts, seams | **`CONTRACTS.md`/`PROTOCOL.md` v3 (Sanket) + meeting notes on main** ✅ | Reconcile `DEMO.md`/`STATUS.md` to v3; chase hardware eligibility |
>>>>>>> origin/swe1/npu-hello-world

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
