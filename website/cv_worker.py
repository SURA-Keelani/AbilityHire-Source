"""One-shot PDF parser. Launched directly, never through the Flask package.

The parent applies a Windows Job Object before sending stdin. Linux applies
rlimits before reading stdin. The protocol carries bytes in and only catalog
skill labels/error codes out. This is not an OS permission/network sandbox.
"""
import contextlib
import json
import logging
import os
from pathlib import Path
import sys

MEMORY_BYTES = 256 * 1024 * 1024
CPU_SECONDS = 6
MAX_INPUT = 2 * 1024 * 1024


def apply_limits():
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    elif os.name != "nt":
        raise RuntimeError("Unsupported resource-limit platform")


def main():
    try:
        apply_limits()
    except Exception:
        print(json.dumps({"ok": False, "code": "worker_unavailable"}), flush=True)
        return
    # Parent does not send bytes until Windows job assignment has succeeded.
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    # Trusted installed-package paths supplied by the parent, not the upload.
    # -S suppresses site initialization / arbitrary .pth hooks.
    sys.path.extend(sys.argv[1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cv_skills import CVError, _extract_cv_skills_local
    logging.disable(logging.CRITICAL)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            result = _extract_cv_skills_local(data)
            reply = {"ok": True, "skills": list(result.skills), "truncated": result.truncated}
        except CVError as exc:
            reply = {"ok": False, "code": str(exc)}
        except Exception:
            reply = {"ok": False, "code": "worker_failed"}
    print(json.dumps(reply, ensure_ascii=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
