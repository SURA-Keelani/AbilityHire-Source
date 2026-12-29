"""Bounded parent/child protocol for PDF skill extraction."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import sysconfig
from threading import BoundedSemaphore, Thread

from .cv_skills import CATALOG, CVError, MAX_SKILLS, SkillSuggestions, validate_pdf_bytes

WORKER_PATH = Path(__file__).resolve().with_name("cv_worker.py")
WALL_SECONDS = 12
MAX_REPLY = 8192
# Per WSGI process; one PDF task leaves the other Waitress threads available.
_SLOTS = BoundedSemaphore(1)
_ALLOWED_ERRORS = frozenset(("size", "format", "dependency", "encrypted", "pages",
                             "complex", "no_text", "unreadable", "worker_unavailable",
                             "worker_failed"))
_LABELS = tuple(label for label, _ in CATALOG)


def worker_environment():
    # The user-provided filename, environment credentials, tokens and DB settings
    # are not passed; Windows needs SystemRoot for DLL initialization.
    allowed = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL"}
    return {key: value for key, value in os.environ.items() if key.upper() in allowed}


def worker_command():
    # Windows venv python.exe can be a redirector that creates a second
    # process. Launch the actual base interpreter so the Job Object limits
    # the parser, not a launcher. Skip site/.pth startup hooks and explicitly
    # expose only the active environment's trusted package directories.
    executable = getattr(sys, "_base_executable", None) if os.name == "nt" else sys.executable
    if not executable:
        raise CVError("worker_unavailable")
    paths = sysconfig.get_paths()
    packages = list(dict.fromkeys(paths[name] for name in ("purelib", "platlib")))
    return [executable, "-I", "-B", "-S", "-X", "utf8", str(WORKER_PATH), *packages]


def decode_reply(payload):
    if not payload or len(payload) > MAX_REPLY:
        raise CVError("worker_failed")
    try:
        reply = json.loads(payload)
        if not isinstance(reply, dict):
            raise ValueError()
        if reply.get("ok") is False and set(reply) == {"ok", "code"}:
            code = reply["code"]
            if isinstance(code, str) and code in _ALLOWED_ERRORS:
                raise CVError(code)
        if reply.get("ok") is not True or set(reply) != {"ok", "skills", "truncated"}:
            raise ValueError()
        skills = reply["skills"]
        if (not isinstance(skills, list) or len(skills) > MAX_SKILLS
                or not all(isinstance(skill, str) and skill in _LABELS for skill in skills)
                or skills != [label for label in _LABELS if label in skills]
                or type(reply["truncated"]) is not bool
                or (reply["truncated"] and len(skills) != MAX_SKILLS)):
            raise ValueError()
        return SkillSuggestions(tuple(skills), reply["truncated"])
    except CVError:
        raise
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise CVError("worker_failed") from None


def _terminate(process):
    if os.name == "posix":
        # Worker has its own process group. No shared server process is targeted.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif process.poll() is None:
        process.kill()


def _exchange(process, data, timeout):
    chunks = []
    io_failed = []

    def send():
        try:
            with process.stdin:
                process.stdin.write(data)
        except OSError:
            io_failed.append(True)

    def receive():
        try:
            with process.stdout:
                payload = process.stdout.read(MAX_REPLY + 1)
                chunks.append(payload)
                if len(payload) > MAX_REPLY:
                    _terminate(process)
        except OSError:
            io_failed.append(True)

    writer = Thread(target=send, daemon=True)
    reader = Thread(target=receive, daemon=True)
    writer.start()
    reader.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _terminate(process)
        process.wait(timeout=3)
        raise CVError("timeout") from None
    finally:
        writer.join(timeout=1)
        reader.join(timeout=1)
        if writer.is_alive() or reader.is_alive():
            _terminate(process)
            writer.join(timeout=1)
            reader.join(timeout=1)
    if process.returncode != 0 or io_failed or writer.is_alive() or reader.is_alive() or len(chunks) != 1:
        raise CVError("worker_failed")
    return decode_reply(chunks[0])


def run_pdf_worker(data):
    validate_pdf_bytes(data)
    if not (sys.platform.startswith("linux") or os.name == "nt"):
        raise CVError("worker_unavailable")
    if not _SLOTS.acquire(blocking=False):
        raise CVError("busy")
    process = job = None
    transfer_started = False
    try:
        process = subprocess.Popen(
            worker_command(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=str(WORKER_PATH.parent), env=worker_environment(), close_fds=True,
            start_new_session=(os.name == "posix"),
        )
        if os.name == "nt":
            from .windows_job import WindowsJob
            # Fail closed if a nested job or policy refuses assignment. Do not
            # transfer any document until resource limits are successfully set.
            job = WindowsJob(process.pid)
        transfer_started = True
        return _exchange(process, data, WALL_SECONDS)
    except CVError:
        raise
    except (OSError, subprocess.SubprocessError, ImportError):
        raise CVError("worker_unavailable") from None
    finally:
        try:
            if job is not None:
                job.close()
            if process is not None:
                if process.poll() is None:
                    _terminate(process)
                    process.wait(timeout=3)
                # Threads normally own and close both streams. These also cover
                # the failure path before the transfer started.
                if not transfer_started:
                    for pipe in (process.stdin, process.stdout):
                        if pipe is not None and not pipe.closed:
                            pipe.close()
        finally:
            _SLOTS.release()
