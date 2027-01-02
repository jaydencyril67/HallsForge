"""Entrypoint executed only inside the restricted generation worker container."""
from __future__ import annotations

import resource
import runpy
import signal
import sys
from pathlib import Path

from hallsforge import validate_glb

MAX_ASSET_BYTES = 50 * 1024 * 1024


def main() -> int:
    if len(sys.argv) != 2:
        print("Worker expects one script path.", file=sys.stderr)
        return 2
    script = Path(sys.argv[1]).resolve()
    work = Path("/work").resolve()
    if script.parent != work or not script.is_file():
        print("Invalid generation script path.", file=sys.stderr)
        return 2

    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_ASSET_BYTES, MAX_ASSET_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (180, 185))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    def timed_out(_signum, _frame):
        raise TimeoutError("Generation exceeded the four-minute execution limit.")

    signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(240)
    print("HALLSFORGE_STAGE: script_running", flush=True)
    try:
        runpy.run_path(str(script), run_name="__main__")
        output = work / "output.glb"
        if not output.is_file() or output.is_symlink():
            raise RuntimeError('Your script must export the final model as "output.glb".')
        if output.stat().st_size > MAX_ASSET_BYTES:
            raise RuntimeError("Generated GLB exceeds the 50 MB limit.")
        print("HALLSFORGE_STAGE: exporting", flush=True)
        validate_glb(output)
        print(f"HALLSFORGE_OUTPUT_BYTES: {output.stat().st_size}", flush=True)
        return 0
    except Exception as exc:
        import traceback

        print(f"GENERATION_ERROR: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        print("GENERATION_TRACEBACK_BEGIN", file=sys.stderr, flush=True)
        traceback.print_exc(file=sys.stderr)
        print("GENERATION_TRACEBACK_END", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
