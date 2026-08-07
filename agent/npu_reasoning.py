"""
NPU bridge for the participant agent.

**v5 (this edit):** PROTOCOL.md section 8.9 / decisions log item 9 previously
locked the agree/disagree decision to a hard local availability cutoff,
deliberately excluding any model from deciding, "to keep the demo
deterministic against the fixture's numbers." A first attempt at this edit
made decide_vote() the sole decision-maker, grounded in this device's own
real calendar data. Measured result: on the qwen2.5-1.5b-instruct-onnx-qnn
model, it answered DISAGREE for every candidate in a live run regardless of
actual availability, collapsing every round to zero agreement -- an
observed reliability failure, not a hypothetical one. decide_vote() is now
a verification gate instead: protocol.vote_for()'s deterministic check
remains authoritative on the wire; the model independently reasons over
the same data and must reach the same conclusion, with any mismatch logged
rather than changing the outcome. A missing/unparseable model degrades to
"unverified," never to blocking the negotiation. See
CONTRACTS.md/PROTOCOL.md's matching v5 note for the full rationale.

DEMO.md's "on-device inference" beat also wants the audience to see real
generated text coming off the NPU during negotiation -- explain_vote() /
explain_venue_vote() below remain the narrate-only path for that (venue
preference scores, and optional additional narration), unaffected by this
change: they never compute a vote, only explain one already decided.

Loads npu-inference/generate.py dynamically (that directory isn't an
importable package name). Any failure to load or generate degrades to "no
decision, no explanation" rather than raising, so a missing model/venv
never blocks the negotiation -- callers fall back to the deterministic
check instead.
"""

import importlib.util
import logging
import threading
from datetime import datetime
from pathlib import Path

from agent import protocol

log = logging.getLogger("npu_reasoning")

_GENERATE_PATH = Path(__file__).resolve().parent.parent / "npu-inference" / "generate.py"

# Two capability step-ups from generate.py's default 1.5B model were tried
# for decide_vote() specifically, hoping for more reliable interval-overlap
# reasoning (the 1.5B model measured ~37% accuracy, effectively always
# guessing DISAGREE regardless of the actual calendar math):
#   - llama-3.2-3b-onnx-qnn: worse -- ignored the "one word only"
#     instruction and rambled instead of answering at all.
#   - qwen2.5-7b-instruct-onnx-qnn (this one): same model family as the
#     1.5B build that at least got the output format right, on the bet
#     that scaling up within the family keeps that trait while improving
#     reasoning. CPU fallback model is unaffected -- it's a last resort if
#     the NPU path itself fails to load, unrelated to which NPU model is
#     in use for votes.
_VOTE_NPU_MODEL_DIR = Path(__file__).resolve().parent.parent / "npu-inference" / "models" / "qwen2.5-7b-instruct-onnx-qnn"

_lock = threading.Lock()
_state = {"attempted": False, "unavailable": False, "model": None, "tokenizer": None, "backend": None, "mod": None}


def _load_generate_module():
    spec = importlib.util.spec_from_file_location("npu_inference_generate", _GENERATE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ensure_loaded(force_cpu: bool = False) -> bool:
    """Lazily build the model once per process; safe to call every round.

    A real deployment runs one participant per process, so this never
    contends -- but participant.py offloads explain_vote() to a thread pool
    (asyncio.to_thread), and local multi-participant dry runs (e.g.
    test_negotiation.py-style harnesses) hold several participants in one
    process, so two threads can call this for the first time concurrently.
    The lock makes the check-attempt-set sequence atomic instead of racing
    two threads onto "not yet attempted" and one of them dereferencing a
    still-None model.
    """
    with _lock:
        if _state["attempted"]:
            return not _state["unavailable"]
        _state["attempted"] = True
        try:
            mod = _load_generate_module()
            model, tokenizer, backend, model_dir = mod.load_model(
                str(_VOTE_NPU_MODEL_DIR), str(mod.DEFAULT_CPU_MODEL_DIR), force_cpu=force_cpu
            )
            _state.update(model=model, tokenizer=tokenizer, backend=backend, mod=mod)
            log.info("NPU reasoning ready (backend=%s, model_dir=%s)", backend, model_dir)
            return True
        except Exception as e:
            _state["unavailable"] = True
            log.warning("NPU reasoning unavailable, continuing without it: %s", e)
            return False


def _run_explanation(prompt: str, candidate_id: str, max_new_tokens: int):
    """Shared generate-and-report path for explain_vote()/explain_venue_vote().

    Returns (explanation, backend_name, gen_seconds, token_count), or
    (None, None, None, None) if the NPU bridge isn't available or generation
    fails -- callers must treat all four as optional telemetry, never as
    input to the negotiation. gen_seconds/token_count are exposed (not just
    logged here) so callers can print a real tokens/sec readout -- the
    concrete, on-stage-pointable "NPU doing work" signal, not just prose.
    """
    if not _ensure_loaded():
        return None, None, None, None
    try:
        text, gen_s, n_tokens = _state["mod"].generate_with_model(
            _state["model"], _state["tokenizer"], prompt, max_new_tokens=max_new_tokens
        )
        return text.strip(), _state["backend"], gen_s, n_tokens
    except Exception as e:
        log.warning("NPU reasoning generation failed for %s: %s", candidate_id, e)
        return None, None, None, None


def _parse_decision(text: str) -> str | None:
    """Pull an AGREE/DISAGREE call out of the model's free-text answer.

    Checked in this order because "AGREE" is a literal substring of
    "DISAGREE" -- a naive `"AGREE" in text` would misread every disagree
    answer as an agreement.
    """
    upper = text.upper()
    if "DISAGREE" in upper:
        return protocol.DISAGREE
    if "AGREE" in upper:
        return protocol.AGREE
    return None


def decide_vote(participant: dict, candidate: dict, max_new_tokens: int = 12):
    """Ask the on-device model to decide this device's agree/disagree vote
    for one proposed candidate slot, reasoning over this device's own real
    busy_blocks -- the same data protocol.is_available() checks, kept
    on-device the same way (never transmitted).

    The prompt: (a) pre-filters to only this candidate's day of week -- the
    same filtering protocol.is_available() does -- rather than making the
    model scan the whole week and match days itself; (b) spells out the
    exact overlap rule PROTOCOL.md section 4 uses, since small models
    reason unreliably about interval overlap from raw HH:MM strings alone;
    (c) asks for the one-word verdict ONLY, with a short max_new_tokens, so
    the model can't wander into free-text commentary before answering --
    that reliability matters more here than for explain_vote()'s narration,
    since this output actually is the vote, not just telemetry.

    Returns (decision, raw_text, backend_name, gen_seconds, token_count).
    decision is None (all fields None) if the model is unavailable, fails to
    generate, or its answer can't be parsed into AGREE/DISAGREE -- callers
    must fall back to protocol.is_available() in that case rather than
    stall the negotiation on a bad or missing model.
    """
    candidate_day = datetime.strptime(candidate["date"], "%Y-%m-%d").strftime("%A").lower()
    same_day_blocks = [b for b in participant["calendar"]["busy_blocks"] if b["day"].lower() == candidate_day]
    busy_desc = "; ".join(f"{b['start']}-{b['end']}" for b in same_day_blocks) or "none"
    # Kept deliberately short -- these QNN-precompiled builds have a much
    # smaller real usable context window than genai_config.json's declared
    # context_length suggests (observed: generation failures once the
    # prompt+chat-template overhead pushed total tokens into the ~150-200
    # range on both the 1.5B and 3B models tried here).
    prompt = (
        f"Busy: {busy_desc}. Meeting: {candidate['start_time']}-{candidate['end_time']}. "
        f"Conflict iff busy_start<meet_end AND busy_end>meet_start (touching edges = no conflict). "
        f"One word only: AGREE (no conflict) or DISAGREE (conflict)."
    )
    if not _ensure_loaded():
        return None, None, None, None, None
    try:
        text, gen_s, n_tokens = _state["mod"].generate_with_model(
            _state["model"], _state["tokenizer"], prompt, max_new_tokens=max_new_tokens
        )
        text = text.strip()
        decision = _parse_decision(text)
        if decision is None:
            log.warning("NPU vote decision for %s unparseable, falling back: %r", candidate["id"], text)
            return None, None, None, None, None
        return decision, text, _state["backend"], gen_s, n_tokens
    except Exception as e:
        log.warning("NPU vote decision generation failed for %s: %s", candidate["id"], e)
        return None, None, None, None, None


def explain_vote(participant: dict, candidate: dict, vote: dict, max_new_tokens: int = 40):
    """Generate a one-sentence, on-device explanation of an already-decided
    time-slot vote. Returns (explanation, backend_name, gen_seconds,
    token_count) -- see _run_explanation() for the all-None failure case.

    Uses only this one participant's own data (name + its already-decided
    decision/time_score for this one candidate) -- the same privacy boundary
    protocol.vote_for() observes.
    """
    name = participant.get("name", participant["device_id"])
    prompt = (
        f"You are {name}'s personal scheduling assistant, thinking out loud. "
        f"{name} just voted '{vote['decision']}' on the slot \"{candidate['label']}\" "
        f"(their own preference score for it: {vote['time_score']}/10). "
        f"In one short sentence, explain why, from {name}'s point of view. "
        f"Never mention anyone else's calendar or availability."
    )
    return _run_explanation(prompt, candidate["id"], max_new_tokens)


def explain_venue_vote(participant: dict, venue: dict, vote: dict, max_new_tokens: int = 40):
    """Generate a one-sentence, on-device explanation of a venue preference
    vote. Same shape/guarantees as explain_vote(), but for the venue
    negotiation phase (PROTOCOL.md v4 section 9) -- there's no decision/
    availability here, only a preference_score for this one venue.

    Uses only this one participant's own data (name + its own venue
    preference score for this one venue) -- protocol.vote_for_venue()'s
    privacy boundary: never the participant's whole venue_scores map.
    """
    name = participant.get("name", participant["device_id"])
    prompt = (
        f"You are {name}'s personal scheduling assistant, thinking out loud. "
        f"{name}'s own preference score for the venue \"{venue['label']}\" "
        f"is {vote['preference_score']}/10. "
        f"In one short sentence, explain why, from {name}'s point of view. "
        f"Never mention anyone else's preferences."
    )
    return _run_explanation(prompt, venue["id"], max_new_tokens)
