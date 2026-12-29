"""Offline release-candidate preflight; never deploys, tags, reads .env or connects to MySQL."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys

from deployment_config import deployment_settings, validate_release_dependencies

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = frozenset({
    "requirements-release.txt", "requirements-deploy.txt", "requirements.txt",
    "requirements-semantic.txt", "requirements-cv.txt",
})
INPUTS = REQUIREMENTS | {
    "Database/schema.sql",
    "Database/migrations/001_job_accommodations.sql",
    "Database/migrations/002_application_tracking.sql",
    "Database/migrations/003_admin_dashboard.sql",
    "Database/migrations/004_security.sql",
    ".github/workflows/quality-gates.yml", "deploy/staging/Caddyfile",
    "docs/PRODUCTION_RELEASE.md",
}
PENDING = (
    "Exact candidate CI and owner evidence review",
    "Target host, private staging, domain, valid TLS and least-privilege service",
    "Target OS dependency lock, clean rebuild, advisory scan and model cache",
    "Production secret store, rotation and restricted database identities",
    "Prior-version migration, encrypted off-host restore and measured rollback",
    "Target authenticated smoke tests, load, monitoring and external alerts",
    "Security findings, accessibility, privacy and release-hold review",
    "Explicit owner approval of private pilot; separate public-launch approval",
)


def command(args, root):
    result = subprocess.run(args, cwd=root, capture_output=True, timeout=60, check=True)
    return result.stdout


def git(root, *args):
    return command(["git", *args], root)


def valid_candidate(value):
    return bool(re.fullmatch(r"v?(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)-rc\.[1-9][0-9]*", value))


def tracked_inputs(root):
    if Path(git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve() != root.resolve():
        raise ValueError("Run from the project checkout")
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Commit or review local changes before candidate checks")
    commit = git(root, "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise ValueError("Invalid commit identity")
    tracked = set(git(root, "ls-files", "-z").decode().split("\0"))
    if not INPUTS <= tracked:
        raise ValueError("Required release inputs missing")
    if any(Path(p).name.startswith(".env") and p != ".env.example" for p in tracked):
        raise ValueError("Unexpected tracked environment file")
    git(root, "check-ignore", ".env")
    # Fingerprint committed bytes, independent of Windows CRLF conversion.
    return commit, {p: git(root, "show", f"HEAD:{p}") for p in sorted(INPUTS)}


def release_packages(files, installed=version):
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    seen, packages = set(), {}

    def visit(path):
        if path not in REQUIREMENTS or path in seen:
            raise ValueError("Unexpected or repeated release requirement include")
        seen.add(path)
        for row in files[path].decode("utf-8").splitlines():
            line = row.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("-r "):
                visit(line[3:].strip())
                continue
            req = Requirement(line)
            if req.url or req.marker or req.extras or not req.specifier:
                raise ValueError("Unsupported release requirement")
            name = canonicalize_name(req.name, validate=True)
            actual = installed(name)
            if name in packages or not req.specifier.contains(actual):
                raise ValueError("Release package requirement mismatch")
            packages[name] = actual

    visit("requirements-release.txt")
    if seen != REQUIREMENTS or not packages:
        raise ValueError("Incomplete release requirements")
    return dict(sorted(packages.items()))


def candidate_report(candidate, root=ROOT):
    if not valid_candidate(candidate):
        raise ValueError("Expected a release candidate identifier")
    commit, files = tracked_inputs(root)
    packages = release_packages(files)
    command([sys.executable, "-m", "pip", "check"], root)
    # Deliberately independent of local or production credentials.
    env = {"ABILITYHIRE_ENV": "production", "ABILITYHIRE_PROFILE": "development",
           "SECRET_KEY": secrets.token_hex(32), "MYSQL_USER": "qa_preflight",
           "MYSQL_PASSWORD": "synthetic-not-a-real-password",
           "PUBLIC_BASE_URL": "https://abilityhire.test"}
    settings = deployment_settings(env, require_credentials=True)
    validate_release_dependencies(settings)
    if (settings["ABILITYHIRE_PROFILE"] != "release" or
            settings["VECTOR_MATCHING_ENABLED"] or not settings["SESSION_COOKIE_SECURE"]):
        raise ValueError("Production configuration guard mismatch")
    return {
        "candidate": candidate.removeprefix("v"), "commit": commit,
        "status": "local_candidate_checks_passed", "production_approved": False,
        "python": ".".join(map(str, sys.version_info[:3])),
        "direct_release_dependencies": packages,
        "committed_input_sha256": {p: hashlib.sha256(data).hexdigest() for p, data in files.items()},
        "pending_production_gates": list(PENDING),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="provisional identifier, e.g. 0.1.0-rc.1; no tag created")
    parser.add_argument("--json", action="store_true", help="print candidate manifest, not an approval")
    args = parser.parse_args()
    try:
        report = candidate_report(args.version)
    except Exception as exc:
        print("FAIL | Candidate preflight (" + type(exc).__name__ + "). "
              "Check clean Git checkout, committed release inputs and clean release environment.", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("PASS | Clean committed checkout and required input fingerprints")
        print("PASS | Direct release requirements and pip check")
        print("PASS | Synthetic production configuration and release package holds")
        print("Candidate:", report["candidate"])
        print("Commit:", report["commit"])
        for gate in report["pending_production_gates"]:
            print("PENDING | " + gate)
        print("Summary: 3 PASS, 8 PENDING, 0 FAIL (local preflight only)")
        print("Production approval: NO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
