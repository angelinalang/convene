#!/usr/bin/env python3
"""
Evaluation script for Multiverse Minions demo scenarios.

Usage (from repo root):
    python evals/run_scenario.py
    python evals/run_scenario.py --fixture data/fixtures/scenario_team_dinner.json
    python evals/run_scenario.py --verbose
"""

import json
import sys
import argparse
from datetime import datetime
from pathlib import Path


def time_to_minutes(t: str) -> int:
    h, m = map(int, t.split(":"))
    return h * 60 + m


def is_available(participant: dict, candidate: dict) -> bool:
    # Strict overlap: busy_start < cand_end AND busy_end > cand_start
    # Boundary touches (busy_end == cand_start) are not conflicts.
    candidate_day = datetime.strptime(candidate["date"], "%Y-%m-%d").strftime("%A").lower()
    cand_start = time_to_minutes(candidate["start_time"])
    cand_end   = time_to_minutes(candidate["end_time"])

    for block in participant["calendar"]["busy_blocks"]:
        if block["day"].lower() != candidate_day:
            continue
        if time_to_minutes(block["start"]) < cand_end and time_to_minutes(block["end"]) > cand_start:
            return False

    return True


def score_candidate(candidate: dict, participants: list, weights: dict) -> dict:
    # availability_score = (available / total) * 10
    # preference_score   = mean time_score of available participants
    # final_score        = w_avail * availability_score + w_pref * preference_score
    total     = len(participants)
    available = [p for p in participants if is_available(p, candidate)]
    avail_n   = len(available)

    availability_score = (avail_n / total) * 10.0
    preference_score   = (
        sum(p["preferences"]["time_scores"][candidate["id"]] for p in available) / avail_n
        if avail_n > 0 else 0.0
    )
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


def run_scenario(fixture_path: str, verbose: bool = False) -> bool:
    with open(fixture_path, "r", encoding="utf-8") as f:
        fixture = json.load(f)

    scenario     = fixture["scenario"]
    participants = fixture["participants"]
    candidates   = fixture["candidates"]
    weights      = fixture["scoring_weights"]
    expected     = fixture["expected_winner"]
    n            = len(participants)

    print()
    print("=" * 62)
    print(f"  Scenario : {scenario['name']}")
    print(f"  Team     : {scenario['team']}")
    print(f"  Request  : \"{scenario['request']}\"")
    print("=" * 62)

    print(f"\nParticipants ({n}):")
    for p in participants:
        print(f"  - {p['name']:<18} {p['role']:<22} device={p['device_id']}")

    if verbose:
        print("\nFriday busy blocks:")
        for p in participants:
            blocks = [b for b in p["calendar"]["busy_blocks"] if b["day"].lower() == "friday"]
            print(f"  {p['name']:<18} " + ", ".join(f"{b['start']}-{b['end']} ({b['label']})" for b in blocks))

    print(
        f"\nScoring (weights: availability={weights['availability']}, "
        f"time_preference={weights['time_preference']}):\n"
    )
    print(f"  {'Slot':<22} {'Avail':>6}  {'Avail Score':>11}  {'Pref Score':>10}  {'Final':>7}")
    print("  " + "-" * 58)

    results = [score_candidate(c, participants, weights) for c in candidates]
    results_sorted = sorted(results, key=lambda r: r["final_score"], reverse=True)
    winner = results_sorted[0]

    for r in results_sorted:
        marker = "  <- WINNER" if r["candidate_id"] == winner["candidate_id"] else ""
        print(
            f"  {r['label']:<22} {r['availability_count']}/{n:>3}  "
            f"{r['availability_score']:>11.2f}  "
            f"{r['preference_score']:>10.2f}  "
            f"{r['final_score']:>7.2f}"
            f"{marker}"
        )

    if verbose:
        print("\nAvailability detail:")
        for r in results:
            avail_names   = [p["name"] for p in participants if p["id"] in r["available_participants"]]
            unavail_names = [p["name"] for p in participants if p["id"] not in r["available_participants"]]
            print(f"  {r['label']:<22} available: {', '.join(avail_names) or 'none'}")
            if unavail_names:
                print(f"  {'':22} unavailable: {', '.join(unavail_names)}")

    print()
    print(f"  Computed winner : {winner['label']}  (score {winner['final_score']})")
    print(f"  Expected winner : {expected['label']}  (score {expected['final_score']})")
    print()

    passed = winner["candidate_id"] == expected["candidate_id"]

    print("=" * 62)
    if passed:
        print(f"  PASS -- Convergence verified: {winner['label']}")
        print(f"  {expected['reason']}")
    else:
        print(f"  FAIL")
        print(f"  Expected : {expected['candidate_id']}")
        print(f"  Got      : {winner['candidate_id']}")
    print("=" * 62)
    print()

    return passed


def main():
    parser = argparse.ArgumentParser(description="Run a Multiverse Minions scenario evaluation.")
    parser.add_argument(
        "--fixture",
        default="data/fixtures/scenario_team_dinner.json",
        help="Path to fixture JSON (default: data/fixtures/scenario_team_dinner.json)",
    )
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Print calendar details and per-slot availability breakdown")
    args = parser.parse_args()

    fixture_path = Path(args.fixture)
    if not fixture_path.exists():
        print(f"Error: fixture not found: {fixture_path}", file=sys.stderr)
        sys.exit(1)

    sys.exit(0 if run_scenario(str(fixture_path), verbose=args.verbose) else 1)


if __name__ == "__main__":
    main()