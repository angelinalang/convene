# Evals — Scenario Runner

This directory contains the evaluation harness for the Multiverse Minions demo scenarios.

## What it does

`run_scenario.py` loads a fixture file, runs the consensus scoring algorithm, and asserts that the computed winner matches the declared `expected_winner`. It exits with code `0` on pass and `1` on fail.

---

## Quick start

Run from the **repo root** (no dependencies beyond the Python standard library):

```bash
# Default fixture
python evals/run_scenario.py

# Explicit fixture path
python evals/run_scenario.py --fixture data/fixtures/scenario_team_dinner.json

# Verbose: shows Friday calendar blocks + per-slot availability breakdown
python evals/run_scenario.py --verbose
```

Expected output (default):

```
==============================================================
  Scenario : Team Dinner Planning
  Team     : Qualcomm Hackathon Team
  Request  : "Plan a team dinner this Friday evening."
==============================================================

Participants (3):
  • Alex Chen           Team Lead              device=device_001
  • Jordan Rivera       Software Engineer      device=device_002
  • Sam Patel           Product Designer       device=device_003

Scoring (weights: availability=0.6, time_preference=0.4):

  Slot                   Avail  Avail Score  Pref Score    Final
  ----------------------------------------------------------
  Friday 6:30 PM           3/3        10.00        9.67     9.87  ← WINNER
  Friday 6:00 PM           2/3         6.67        9.50     7.80
  Friday 7:00 PM           1/3         3.33        9.00     5.60
  Friday 7:30 PM           1/3         3.33        8.00     5.20

  Computed winner : Friday 6:30 PM  (score 9.87)
  Expected winner : Friday 6:30 PM  (score 9.87)

==============================================================
  ✅  PASS — Convergence verified: Friday 6:30 PM
      Only slot with 3/3 participant availability; highest combined preference score (9.87/10)
==============================================================
```

---

## Scoring algorithm

| Component | Formula |
|---|---|
| **Availability score** | `(available_count / total_participants) × 10` |
| **Preference score** | Mean of `time_scores[candidate_id]` for available participants |
| **Final score** | `0.6 × availability_score + 0.4 × preference_score` |

Boundary touches are **not** conflicts: if a busy block ends at `18:30` and a candidate starts at `18:30`, the participant is considered available.

---

## Fixture format

Fixtures live in `data/fixtures/`. Each fixture is a self-contained JSON file with:

| Key | Description |
|---|---|
| `scenario` | Metadata: name, team, natural-language request, reference date |
| `participants` | Array of participant objects, each with `calendar.busy_blocks` and `preferences.time_scores` |
| `candidates` | Array of candidate time slots (date, start_time, end_time) |
| `scoring_weights` | `availability` and `time_preference` weights (must sum to 1.0) |
| `expected_scores` | Pre-computed scores for each candidate (for documentation/verification) |
| `expected_winner` | The declared correct answer the eval asserts against |

See [`data/fixtures/scenario_team_dinner.json`](../data/fixtures/scenario_team_dinner.json) for a fully annotated example.

---

## Adding a new scenario

1. Copy `data/fixtures/scenario_team_dinner.json` as a starting point.
2. Edit participants, busy blocks, preferences, and candidates.
3. Set `expected_winner` to the slot you intend to win.
4. Run `python evals/run_scenario.py --fixture data/fixtures/your_new_scenario.json` to verify.