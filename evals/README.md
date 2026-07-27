# Evals

Evaluation harness for Multiverse Minions demo scenarios.

## Usage

Run from the repo root (no dependencies beyond the Python standard library):

```bash
python evals/run_scenario.py
python evals/run_scenario.py --fixture data/fixtures/scenario_team_dinner.json
python evals/run_scenario.py --verbose
```

Exits `0` on pass, `1` on fail.

## Scoring

| Component | Formula |
|---|---|
| availability_score | `(available_count / total_participants) * 10` |
| preference_score | mean of `time_scores[candidate_id]` for available participants |
| final_score | `0.6 * availability_score + 0.4 * preference_score` |

Boundary touches (busy block ends exactly when candidate starts) are not conflicts.

## Fixture format

Fixtures live in `data/fixtures/`. Each fixture is a JSON file with:

- `scenario` — metadata: name, team, request, reference date
- `participants` — each with `calendar.busy_blocks` and `preferences.time_scores`
- `candidates` — time slots to evaluate (date, start_time, end_time)
- `scoring_weights` — `availability` and `time_preference` (must sum to 1.0)
- `expected_scores` — pre-computed scores per candidate for reference
- `expected_winner` — the correct answer the eval asserts against

## Adding a new scenario

1. Copy `data/fixtures/scenario_team_dinner.json`.
2. Edit participants, busy blocks, preferences, and candidates.
3. Set `expected_winner` to the intended winning slot.
4. Run `python evals/run_scenario.py --fixture data/fixtures/<new_file>.json` to verify.