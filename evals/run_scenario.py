#!/usr/bin/env python3
"""
Evaluation script for the Multiverse Minions demo scenarios.

Loads a fixture file, runs the consensus scoring algorithm, and verifies
that the computed winner matches the declared expected_winner.

Usage:
    # From the repo root:
    python evals/run_scenario.py
    python evals/run_scenario.py --fixture data/fixtures/scenario_team_dinner.json
    python evals/run_scenario.py --verbose
"""

import json
import sys
import argparse
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def time_to_minutes(t: str) -> int:
    """Convert 'HH:MM' string to minutes since midnight."""
    h, m = map(int, t.split(":"))
    return h * 60 + m


def is_available(participant: dict, candidate: dict) -> bool:
    """
    Return True if the participant has no busy block that overlaps the candidate slot.

    Overlap rule (strict inequalities):
        busy_start < candidate_end  AND  busy_end > candidate_start

    Boundary touches are NOT conflicts:
        e.g. busy ends at 18:30 and candidate starts at 18:30 → available.
    """
    candidate_date = datetime.strptime(candidate["date"], "%Y-%m-%d")
    candidate_day = candidate_date.strftime("%A").lower()   # e.g. "friday"

    cand_start = time_to_minutes(candidate["start_time"])
    cand_end   = time_to_minutes(candidate["end_time"])

    for block in participant["calendar"]["busy_blocks"]:
        if block["day"].lower() != candidate_day:
            continue
        block_start = time_to_minutes(block["start"])
        block_end   = time_to_minutes(block["end"])

        if block_start < cand_end and block_end > cand_start:
            return False   # overlap found

    return True


def score_candidate(candidate: dict, participants: list, weights: dict) -> dict:
    """
    Score a single candidate time slot.

    Scoring formula:
        availability_score  = (available_count / total_participants) * 10
        preference_score    = mean of time_scores[candidate_id] for available participants
        final_score         = weights['availability'] * availability_score
                            + weights['time_preference'] * preference_score

    Returns a result dict with all intermediate values.
    """
    total     = len(participants)
    available = [p for p in participants if is_available(p, candidate)]
    avail_n   = len(available)

    availability_score = (avail_n / total) * 10.0

    if avail_n == 0:
        preference_score = 0.0
    else:
        raw_scores = [
            p["preferences"]["time_scores"][candidate["id"]]
            for p in available
        ]
        preference_score = sum(raw_scores) / len(raw_scores)

    final_score = (
        weights["availability"]    * availability_score
        + weights["time_preference"] * preference_score
    )

    return {
        "candidate_id":           candidate["id"],
        "label":                  candidate["label"],
        "available_participants": [p["id"] for p in available],
        "availability_count":     avail_n,
        "availability_score":     round(availability_score, 2),
        "preference_score":       round(preference_score, 2),
        "final_score":            round(final_score, 2),
    }


# ---------------------------------------------------------------------------
# Main evaluation
# ---------------------------------------------------------------------------

def run_scenario(fixture_path: str, verbose: bool = False) -> bool:
    """
    Load fixture, run consensus scoring, verify convergence.

    Returns True if the computed winner matches expected_winner.
    """
    with open(fixture_path, "r", encoding="utf-8") as f:
        fixture = json.load(f)

    scenario     = fixture["scenario"]
    participants = fixture["participants"]
    candidates   = fixture["candidates"]
    weights      = fixture["scoring_weights"]
    expected     = fixture["expected_winner"]

    n = len(participants)

    # ------------------------------------------------------------------
    # Header
    # ------------------------------------------------------------------
    print()
    print("=" * 62)
    print(f"  Scenario : {scenario['name']}")
    print(f"  Team     : {scenario['team']}")
    print(f"  Request  : \"{scenario['request']}\"")
    print("=" * 62)

    print(f"\nParticipants ({n}):")
    for p in participants:
        print(f"  • {p['name']:<18} {p['role']:<22} device={p['device_id']}")

    if verbose:
        print("\nCalendar summary (Friday busy blocks only):")
        for p in participants:
            friday_blocks = [
                b for b in p["calendar"]["busy_blocks"]
                if b["day"].lower() == "friday"
            ]
            blocks_str = ", ".join(
                f"{b['start']}–{b['end']} ({b['label']})" for b in friday_blocks
            )
            print(f"  {p['name']:<18} {blocks_str}")

    # ------------------------------------------------------------------
    # Score each candidate
    # ------------------------------------------------------------------
    print(
        f"\nScoring (weights: availability={weights['availability']}, "
        f"time_preference={weights['time_preference']}):\n"
    )
    print(
        f"  {'Slot':<22} {'Avail':>6}  {'Avail Score':>11}  "
        f"{'Pref Score':>10}  {'Final':>7}"
    )
    print("  " + "-" * 58)

    results = []
    for candidate in candidates:
        result = score_candidate(candidate, participants, weights)
        results.append(result)

    results_sorted = sorted(results, key=lambda r: r["final_score"], reverse=True)
    winner = results_sorted[0]

    for r in results_sorted:
        avail_str = f"{r['availability_count']}/{n}"
        marker    = "  ← WINNER" if r["candidate_id"] == winner["candidate_id"] else ""
        print(
            f"  {r['label']:<22} {avail_str:>6}  "
            f"{r['availability_score']:>11.2f}  "
            f"{r['preference_score']:>10.2f}  "
            f"{r['final_score']:>7.2f}"
            f"{marker}"
        )

    if verbose:
        print("\nAvailability detail:")
        for r in results:
            names = [
                next(p["name"] for p in participants if p["id"] == pid)
                for pid in r["available_participants"]
            ]
            unavail = [
                p["name"] for p in participants
                if p["id"] not in r["available_participants"]
            ]
            print(f"  {r['label']:<22} ✅ {', '.join(names) or '—'}")
            if unavail:
                print(f"  {'':22} ❌ {', '.join(unavail)}")

    # ------------------------------------------------------------------
    # Verify convergence
    # ------------------------------------------------------------------
    print()
    print(f"  Computed winner : {winner['label']}  (score {winner['final_score']})")
    print(f"  Expected winner : {expected['label']}  (score {expected['final_score']})")
    print()

    passed = winner["candidate_id"] == expected["candidate_id"]

    print("=" * 62)
    if passed:
        print(f"  ✅  PASS — Convergence verified: {winner['label']}")
        print(f"      {expected['reason']}")
    else:
        print(f"  ❌  FAIL")
        print(f"      Expected : {expected['candidate_id']}")
        print(f"      Got      : {winner['candidate_id']}")
    print("=" * 62)
    print()

    return passed


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Run a Multiverse Minions scenario evaluation."
    )
    parser.add_argument(
        "--fixture",
        default="data/fixtures/scenario_team_dinner.json",
        help="Path to the fixture JSON file (default: data/fixtures/scenario_team_dinner.json)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print calendar details and per-slot availability breakdown",
    )
    args = parser.parse_args()

    fixture_path = Path(args.fixture)
    if not fixture_path.exists():
        print(f"Error: fixture not found: {fixture_path}", file=sys.stderr)
        sys.exit(1)

    passed = run_scenario(str(fixture_path), verbose=args.verbose)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()