# Convene — Status Snapshot

**As of:** Jul 27, 2026 · **Owner:** Angelina (PM) · Updated each standup.
Companion to `ROADMAP.md`. This is the "where we actually are" doc; the roadmap is the plan.

---

## TL;DR

Phase 0 ran ~4 days long — **we are in recovery.** We're folding the rest of Phase 0 and the Phase 1 vertical slice into one compressed push. Two reframes turned the biggest scare into a non-issue:

- **NPU was never a hardware blocker.** We have **Snapdragon X Elite laptops** on our desks — the NPU is here now. The confusion was logistics ("we don't have the devices"), but the important device was already in hand. **NPU work starts now.**
- **Aug 3 equipment handout = the *mobile* device only.** We build **laptop-to-laptop**, so the mobile unit is a swap-in for the second peer at the end — not a dependency. The demo works even if it never arrives.

Non-negotiable core still on track: **two devices, on-device inference, converge on a plan, live.**

---

## Where each workstream stands

> **Verified vs. unconfirmed:** Only the PM docs (`DEMO.md`, `CONTRACTS.md`) are confirmed done — we wrote them. Everything else below reflects *assignments and drafts*, not confirmed engineering progress. Statuses marked **Unconfirmed / Draft only** need verifying directly with the owner (see open items). Pending team standup updates.

| Owner | Workstream | Status | Next checkpoint |
| --- | --- | --- | --- |
| **Samhitha** (SWE-1) | On-device inference on X Elite NPU | **Unconfirmed** — hardware confusion cleared, but progress not verified | NPU hello-world **Jul 29** (or CPU fallback, on evidence) |
| **Sanket** (SWE-2) | Protocol + negotiation loop | **Draft only** — spec codified in `CONTRACTS.md` by PM; Sanket to confirm + build | Model answers structured prompt **Jul 29** |
| **M.** (SWE-3) | Transport + dashboard + app | **Unconfirmed** — transport hello-world status not yet verified with M. | Confirm transport works laptop↔laptop; live negotiation render **Aug 1** |
| **Nishi** (Data) | Fixtures + eval harness | **Done (verified in repo)** ✅ — `data/fixtures/scenario_team_dinner.json` + `evals/run_scenario.py` pushed | Reconcile fixture schema with `CONTRACTS.md` (see note) |
| **Angelina** (PM) | Script, contracts, seams | **`DEMO.md` + `CONTRACTS.md` written & pushed** ✅ (verified) | Contracts signed off by all 3 engineers **today** |

---

## Revised deadlines (compressed)

| Date | Must be true | Owner |
| --- | --- | --- |
| **Today Jul 27** | `CONTRACTS.md` signed off by Sanket, M., Nishi. Samhitha starts NPU work on her X Elite. | You + all |
| **Tue Jul 29** | **NPU hello-world** (tokens on the X Elite NPU) — or CPU fallback called, on evidence. Protocol locked, transport confirmed working, fixtures load. | Samhitha / Sanket / M. / Nishi |
| **Thu Jul 31** | Model answers a structured negotiation prompt on NPU, behind the interface. | Samhitha + Sanket |
| **Fri–Sat Aug 1–2** | **Two agents (two laptops) converge on a time, end-to-end, live.** Then feature freeze. | Sanket + M. |
| **Sat Aug 2** | Deterministic scenario runs clean; dashboard legible. | Nishi + you |
| **Aug 3** | Equipment handout — swap mobile Snapdragon in as second peer + confirm; else demo laptop-to-laptop. | Samhitha + M. |
| **Aug 3–4** | Rehearse (protect this), backup video, demo-safe mode. | All |
| **Aug 4–5** | Code freeze, final rehearsal, submit. | All |

---

## Decisions locked this week

- **Build laptop-to-laptop**, device-agnostic, everything behind the `CONTRACTS.md` `proposal` interface so NPU-vs-CPU is a backend swap.
- **NPU checkpoint Jul 29** — start on **Qualcomm AI Hub** (pre-optimized models) before hand-converting anything. CPU fallback is a legitimate result.
- **Aug 3 = swap-and-confirm**, CPU/NPU-on-laptop is the baseline demo; mobile device is upside.
- **NFC tap: cut.** Button/QR trigger only.
- **Finetuning: parked.** Nishi is on fixtures + end-to-end run.

## Open items

- [ ] Confirm `CONTRACTS.md` sign-off from all three engineers (today).
- [ ] **Reconcile Nishi's fixture schema with `CONTRACTS.md`.** Her scenario (`scenario_team_dinner.json`) is built and deterministic (converges on Friday 18:30, 3 participants) — but it uses a different shape/naming than the `CONTRACTS.md` draft (e.g. `time_scores`/named slots vs. `free_slots`/`preferences`, Friday-dinner vs. the "dinner this week" demo scenario). Pick ONE canonical schema so Sanket builds the agent against the same shape Nishi's data provides. This is exactly the kind of seam the contract exists to prevent — resolve it before Sanket wires up the loop.
- [ ] **Verify actual status of each workstream directly with the owner** — this board reflects assignments, not all confirmed progress. Anything not personally confirmed is "unconfirmed," not done.
- [ ] M.: confirm whether transport hello-world (laptop↔laptop message pass) is actually working or still in progress.
- [ ] Samhitha: which small LLM from AI Hub runs on the X Elite? (verify against current docs)
- [ ] Verify venue network assumptions for the multi-device transport.
