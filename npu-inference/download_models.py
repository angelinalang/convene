"""
Download the two model builds used by generate.py:

  - NPU build (QNN-precompiled, Hexagon HTP context binaries):
      llmware/qwen2.5-1.5b-instruct-onnx-qnn
  - CPU build (ordinary ONNX GenAI export, runs on CPUExecutionProvider):
      llmware/tiny-llama-chat-onnx

Both are Apache-2.0 licensed on Hugging Face.

Usage:
    python download_models.py
    python download_models.py --dest C:/hackathon-models
    python download_models.py --npu-only
    python download_models.py --cpu-only
"""

import argparse
from pathlib import Path

NPU_REPO = "llmware/qwen2.5-1.5b-instruct-onnx-qnn"
CPU_REPO = "llmware/tiny-llama-chat-onnx"


def download(repo_id: str, local_dir: Path, retries: int = 5):
    import truststore
    truststore.inject_into_ssl()  # trust Windows cert store (corp proxy TLS)
    from huggingface_hub import snapshot_download

    print(f"[download_models] fetching {repo_id} -> {local_dir}")
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            path = snapshot_download(repo_id, local_dir=str(local_dir), max_workers=2)
            print(f"[download_models] done: {path}")
            return
        except Exception as e:
            last_err = e
            print(f"[download_models] attempt {attempt}/{retries} failed ({e}); retrying...")
    raise RuntimeError(f"Failed to download {repo_id} after {retries} attempts") from last_err


def main():
    parser = argparse.ArgumentParser(description="Download NPU + CPU model builds for generate.py")
    parser.add_argument("--dest", type=str, default=str(Path(__file__).parent / "models"),
                         help="Destination directory (default: ./models)")
    parser.add_argument("--npu-only", action="store_true")
    parser.add_argument("--cpu-only", action="store_true")
    args = parser.parse_args()

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    if not args.cpu_only:
        download(NPU_REPO, dest / "qwen2.5-1.5b-instruct-onnx-qnn")
    if not args.npu_only:
        download(CPU_REPO, dest / "tiny-llama-chat-onnx")


if __name__ == "__main__":
    main()