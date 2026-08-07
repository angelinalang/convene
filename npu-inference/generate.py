"""
NPU "hello world" — on-device LLM text generation via ONNX Runtime QNN EP.

Loads a quantized ONNX LLM and runs autoregressive generation using
onnxruntime-genai.

Execution provider selection / NPU-vs-CPU decision:
  1. By default, try to run on the Qualcomm NPU (QNN EP / Hexagon HTP) using
     an NPU-precompiled model build (llmware/qwen2.5-1.5b-instruct-onnx-qnn).
     These "-onnx-qnn" builds ship precompiled Hexagon context binaries
     (*_ctx_qnn.bin) and are NPU-only by construction -- they cannot run on
     CPUExecutionProvider.
  2. If the NPU path fails for any reason (no NPU driver, wrong SoC, missing
     QNN libs, unsupported build, etc.), fall back to a separate, ordinary
     ONNX GenAI model build (llmware/tiny-llama-chat-onnx) that runs on
     CPUExecutionProvider. This is the "NPU-vs-CPU fallback" decision:
     because QNN-compiled graphs are hardware-locked, the CPU fallback is a
     different (CPU-native) model file, not the same file re-targeted to a
     different EP.

Usage:
    python generate.py "Your prompt here"
    python generate.py "Your prompt here" --max-new-tokens 200
    python generate.py "Your prompt here" --force-cpu   # skip NPU attempt
"""

import argparse
import json
import sys
import time
from pathlib import Path

DEFAULT_NPU_MODEL_DIR = Path(__file__).parent / "models" / "qwen2.5-1.5b-instruct-onnx-qnn"
DEFAULT_CPU_MODEL_DIR = Path(__file__).parent / "models" / "tiny-llama-chat-onnx"

# onnxruntime-genai raises if the same EP library is registered twice in one
# process ("QNNExecutionProvider" already registered) -- guard so callers that
# build more than one model per process (e.g. re-using this module across
# several generate() calls) don't crash on the second call.
_qnn_ep_registered = False


def _register_qnn_ep(og):
    global _qnn_ep_registered
    if _qnn_ep_registered:
        return
    import onnxruntime_qnn as qnn

    og.register_execution_provider_library("QNNExecutionProvider", qnn.get_library_path())
    _qnn_ep_registered = True


def build_model(npu_model_dir: str, cpu_model_dir: str, force_cpu: bool = False):
    """
    Build an onnxruntime_genai.Model, trying QNN (NPU) first and falling back
    to a CPU-native model build on any failure. Returns (model, backend_name, model_dir_used).
    """
    import onnxruntime_genai as og

    if not force_cpu:
        try:
            _register_qnn_ep(og)
            cfg = og.Config(npu_model_dir)
            cfg.append_provider("QNNExecutionProvider")
            # QnnHtp.dll = Hexagon Tensor Processor backend -> the actual NPU.
            cfg.set_provider_option("QNNExecutionProvider", "backend_path", "QnnHtp.dll")
            model = og.Model(cfg)
            return model, "NPU (QNNExecutionProvider / Hexagon HTP)", npu_model_dir
        except Exception as e:
            print(f"[warn] QNN/NPU execution provider unavailable, falling back to CPU: {e}",
                  file=sys.stderr)

    # CPU fallback: separate CPU-native model build -> CPUExecutionProvider.
    model = og.Model(cpu_model_dir)
    return model, "CPU (CPUExecutionProvider)", cpu_model_dir


def load_model(npu_model_dir: str, cpu_model_dir: str, force_cpu: bool = False):
    """
    Build the model + tokenizer once. Callers that need more than one
    generation (e.g. a caller re-using this module across many prompts in the
    same process) should hold onto the returned (model, tokenizer) and pass
    them to generate_with_model() instead of calling build_model() again --
    that avoids both the reload cost (multi-second weight load) and the QNN
    re-registration issue build_model() already guards against.
    Returns (model, tokenizer, backend_name, model_dir_used).
    """
    import onnxruntime_genai as og

    model, backend, model_dir = build_model(npu_model_dir, cpu_model_dir, force_cpu=force_cpu)
    tokenizer = og.Tokenizer(model)
    return model, tokenizer, backend, model_dir


def generate_with_model(model, tokenizer, prompt: str, max_new_tokens: int = 200):
    """Run one generation against an already-built model/tokenizer (no reload)."""
    import onnxruntime_genai as og

    messages = json.dumps([{"role": "user", "content": prompt}])
    chat_prompt = tokenizer.apply_chat_template(messages=messages, add_generation_prompt=True)

    input_ids = tokenizer.encode(chat_prompt)

    # QNN-precompiled builds run on a fixed-size internal buffer regardless
    # of the actual prompt length -- a max_length computed from a short
    # prompt (e.g. len(input_ids)+max_new_tokens ~= 100) can come out
    # smaller than that buffer, which fails at the first generated token
    # ("sequence length already at max_length") rather than degrading
    # gracefully. The floor below has margin over every bucket size
    # observed in practice (~117-197 tokens across two different models) --
    # it doesn't force more tokens to actually be generated, just gives the
    # generator enough room that it can stop on EOS normally instead of
    # hitting this ceiling first.
    max_length = max(len(input_ids) + max_new_tokens, 256)
    params = og.GeneratorParams(model)
    params.set_search_options(max_length=max_length, temperature=0.7, top_p=0.9)

    generator = og.Generator(model, params)
    generator.append_tokens(input_ids)

    t0 = time.time()
    out_tokens = []
    while not generator.is_done():
        generator.generate_next_token()
        out_tokens.append(generator.get_next_tokens()[0])
    gen_s = time.time() - t0

    text = tokenizer.decode(out_tokens)
    n = len(out_tokens)
    return text, gen_s, n


def generate(prompt: str, npu_model_dir: str, cpu_model_dir: str,
             max_new_tokens: int = 200, force_cpu: bool = False):
    t0 = time.time()
    model, tokenizer, backend, model_dir = load_model(npu_model_dir, cpu_model_dir, force_cpu=force_cpu)
    load_s = time.time() - t0
    print(f"[info] backend: {backend}")
    print(f"[info] model dir: {model_dir}")
    print(f"[info] model load time: {load_s:.2f}s")

    text, gen_s, n = generate_with_model(model, tokenizer, prompt, max_new_tokens=max_new_tokens)
    print(f"[info] generated {n} tokens in {gen_s:.2f}s ({n / gen_s if gen_s > 0 else 0:.1f} tok/s)")
    return text, backend


def main():
    parser = argparse.ArgumentParser(description="NPU hello-world: run a prompt through a quantized LLM via ONNX Runtime QNN EP, with CPU fallback.")
    parser.add_argument("prompt", type=str, help="Text prompt to send to the model.")
    parser.add_argument("--npu-model-dir", type=str, default=str(DEFAULT_NPU_MODEL_DIR),
                         help="Path to the QNN-precompiled ONNX GenAI model directory (NPU path).")
    parser.add_argument("--cpu-model-dir", type=str, default=str(DEFAULT_CPU_MODEL_DIR),
                         help="Path to a CPU-native ONNX GenAI model directory (fallback path).")
    parser.add_argument("--max-new-tokens", type=int, default=200)
    parser.add_argument("--force-cpu", action="store_true",
                         help="Skip the NPU attempt and run on CPU directly.")
    args = parser.parse_args()

    active_dir = args.cpu_model_dir if args.force_cpu else args.npu_model_dir
    if not Path(active_dir).exists():
        print(f"[error] model dir not found: {active_dir}\n"
              f"Download it first, e.g.:\n"
              f"  python -c \"from huggingface_hub import snapshot_download; "
              f"snapshot_download('llmware/qwen2.5-1.5b-instruct-onnx-qnn', local_dir='{active_dir}')\"",
              file=sys.stderr)
        sys.exit(1)

    text, backend = generate(args.prompt, args.npu_model_dir, args.cpu_model_dir,
                              args.max_new_tokens, args.force_cpu)
    print("\n=== Generated text ===")
    print(text)
    print(f"\n(ran on: {backend})")


if __name__ == "__main__":
    main()