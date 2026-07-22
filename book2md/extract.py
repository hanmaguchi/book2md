"""Wrapper around marker-pdf's `marker_single` CLI.

Uses the CLI (subprocess) rather than marker's Python API: marker's internal module layout has
moved before (VikParuchuri/marker -> datalab-to/marker) and isn't pinned by our dependency
constraint, so the CLI entry point is the more stable integration surface.
"""

import os
import shutil
import subprocess
from pathlib import Path

# local_agent's llama.cpp build (CUDA-enabled) - reused here only to run surya's OCR
# recognition model without Docker. Not a book2md dependency; just an external binary path.
_LOCAL_AGENT_LLAMA_SERVER = Path(
    "/home/hanma/AI-workspace/local_agent/llama.cpp/build/bin/llama-server"
)


class MarkerNotFoundError(RuntimeError):
    pass


class MarkerExtractionError(RuntimeError):
    pass


def _surya_env() -> dict[str, str]:
    """Route surya's VLM-backed models (layout/OCR) through a local llama.cpp server instead of
    its default Docker+vLLM backend.

    marker's default on a GPU host (`--mode balanced`, and even `--mode fast` for any page that
    actually needs OCR) spawns Surya's inference backend in a Docker container requiring the
    NVIDIA container runtime. That isn't set up on this machine (verified: `docker info` shows no
    nvidia runtime; the vllm backend fails with "unknown or invalid runtime name: nvidia").

    Surya also supports a native `llamacpp` backend (`surya/inference/backends/llamacpp.py`) that
    just spawns a local `llama-server` binary - no Docker involved. `local_agent`
    (/home/hanma/AI-workspace/local_agent) already has one built with CUDA support, so we point
    surya at it via `LLAMA_CPP_BINARY`. Confirmed working in local testing: GPU-accelerated OCR
    (~2500-3900 tokens/sec prompt eval, consistent with GPU not CPU) with no Docker setup needed.

    If that binary is missing, we leave the env untouched - marker will still try its Docker
    default and fail loudly with the original error, which is more informative than masking it.
    """
    env = os.environ.copy()
    if _LOCAL_AGENT_LLAMA_SERVER.exists():
        env["SURYA_INFERENCE_BACKEND"] = "llamacpp"
        env["LLAMA_CPP_BINARY"] = str(_LOCAL_AGENT_LLAMA_SERVER)
    return env


def extract_pdf(
    pdf_path: Path,
    marker_out_dir: Path,
    lang: str | None = None,
    page_range: str | None = None,
) -> Path:
    """Run marker_single on `pdf_path`, writing into `marker_out_dir`.

    `lang` is currently unused by marker itself: as of marker-pdf 1.10.1, `marker_single --help`
    exposes no `--languages`/`--langs` flag - Surya OCR auto-detects language with no hint needed.
    Kept as a parameter so callers (e.g. the CLI's --tts default) can still key off it.

    `page_range` is passed straight through to marker's own `--page_range` (0-indexed, e.g.
    "0,5-10,20") - useful to convert just a chapter or a few pages instead of a whole book.

    Uses `--mode fast` (lightweight CPU layout/table detection, OCR only pages with garbled/empty
    text) combined with the llama.cpp OCR backend (see `_surya_env`) for when OCR is actually
    needed. This avoids both Docker and the slower full-page-OCR-on-every-page cost of
    `--mode balanced`, while still getting real GPU OCR for scanned/image pages.

    Returns the path to the produced .md file.
    """
    if shutil.which("marker_single") is None:
        raise MarkerNotFoundError(
            "marker_single not found on PATH. Run `uv sync` and use `uv run book2md ...`."
        )

    marker_out_dir.mkdir(parents=True, exist_ok=True)

    cmd = ["marker_single", str(pdf_path), "--output_dir", str(marker_out_dir), "--mode", "fast"]
    if page_range:
        cmd += ["--page_range", page_range]

    result = subprocess.run(cmd, capture_output=True, text=True, env=_surya_env())
    if result.returncode != 0:
        raise MarkerExtractionError(
            f"marker_single failed (exit {result.returncode}):\n{result.stderr}"
        )

    stem = pdf_path.stem
    md_path = marker_out_dir / stem / f"{stem}.md"
    if not md_path.exists():
        raise MarkerExtractionError(
            f"Expected marker output at {md_path} but it was not created.\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return md_path
