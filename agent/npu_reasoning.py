"""
Explain-only NPU bridge for the participant agent.

DEMO.md's "on-device inference" beat wants the audience to see real generated
text coming off the NPU during negotiation. PROTOCOL.md section 8.9 is
explicit that the agree/disagree decision is a hard local availability
cutoff, not something a model decides -- and CONTRACTS.md's vote payload is
locked to exactly {device_id, candidate_id, round, decision, time_score}
(agent/test_negotiation.py asserts this on the wire). So this module never
computes a vote and never touches what goes on the wire: it only takes a
vote already decided by protocol.vote_for() and asks the on-device model to
narrate, in one sentence, why -- for local telemetry/log display.

Loads npu-inference/generate.py dynamically (that directory isn't an
importable package name, and its heavy deps -- onnxruntime-genai,
onnxruntime-qnn -- only exist in the ARM64 NPU venv, not the lightweight one
agent/ and server.py run in). Any failure to load or generate degrades to
"no explanation" rather than raising, so a missing model/venv never affects
the negotiation itself.
"""

import importlib.util
import logging
import threading
from pathlib import Path

log = logging.getLogger("npu_reasoning")

_GENERATE_PATH = Path(__file__).resolve().parent.parent / "npu-inference" / "generate.py"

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
                str(mod.DEFAULT_NPU_MODEL_DIR), str(mod.DEFAULT_CPU_MODEL_DIR), force_cpu=force_cpu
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
