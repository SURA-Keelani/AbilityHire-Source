"""Fail-closed CI gates for test discovery and Bandit reports."""
import argparse
from collections import Counter
import json
from pathlib import Path
import unittest

# Real Chroma deliberately not installed while on security hold. Stub vector
# behavior is still exercised in the complete test discovery run.
EXPECTED_SKIPS = frozenset((
    "test_vector_matching.VectorMatchingTests.test_real_chroma_ephemeral_retrieval",
))


def unexpected_skips(skipped):
    return [test.id() for test, _reason in skipped if test.id() not in EXPECTED_SKIPS]


def run_tests():
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unexpected = unexpected_skips(result.skipped)
    for test_id in unexpected:
        print("FAIL | Unexpected skipped test: " + test_id)
    if result.testsRun == 0:
        print("FAIL | No tests discovered")
    return result.wasSuccessful() and result.testsRun > 0 and not unexpected


def bandit_gate(report):
    if not isinstance(report, dict) or not isinstance(report.get("errors"), list) or not isinstance(report.get("results"), list):
        raise ValueError("Invalid Bandit report")
    metrics = report.get("metrics", {})
    totals = metrics.get("_totals", {})
    if not isinstance(totals.get("loc"), int) or totals["loc"] <= 0:
        raise ValueError("Bandit did not scan any source lines")
    counts = Counter({"LOW": 0, "MEDIUM": 0, "HIGH": 0})
    for finding in report["results"]:
        severity = finding.get("issue_severity")
        if severity not in counts:
            raise ValueError("Unknown finding severity")
        counts[severity] += 1
        # Never print source excerpts or exception data from scanner reports.
        print(f"{'FAIL' if severity == 'HIGH' else 'REVIEW'} | {severity} {finding.get('test_id', '')} "
              f"{finding.get('filename', '')}:{finding.get('line_number', '')}")
    print(f"Bandit summary: {counts['HIGH']} HIGH, {counts['MEDIUM']} MEDIUM, "
          f"{counts['LOW']} LOW, {len(report['errors'])} scan errors")
    return counts["HIGH"] == 0 and not report["errors"]


def audit_inventory(installed):
    """Audit every installed distribution; map only official CPU torch to PyPI."""
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    pins = {}
    for name, raw_version in installed:
        normalized = canonicalize_name(name, validate=True)
        version = Version(raw_version)
        if normalized in pins:
            raise ValueError("Duplicate installed distribution")
        if normalized == "torch" and version.local == "cpu":
            version = Version(version.public)
        elif version.local is not None:
            raise ValueError("Unexpected local-version distribution")
        pins[normalized] = str(version)
    if not pins or "torch" not in pins:
        raise ValueError("Installed release inventory is incomplete")
    return "".join(f"{name}=={version}\n" for name, version in sorted(pins.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tests", "bandit", "audit-inventory"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.mode == "tests":
        return 0 if run_tests() else 1
    if args.mode == "audit-inventory":
        from importlib.metadata import distributions
        if args.report is None:
            parser.error("--report required for audit-inventory")
        try:
            pins = audit_inventory((dist.metadata["Name"], dist.version) for dist in distributions())
            args.report.write_text(pins, encoding="utf-8")
            print(f"PASS | Audit inventory: {len(pins.splitlines())} installed distributions")
            return 0
        except (OSError, ValueError, TypeError, AttributeError):
            print("FAIL | Could not construct complete installed audit inventory")
            return 1
    if args.report is None:
        parser.error("--report required for bandit")
    try:
        return 0 if bandit_gate(json.loads(args.report.read_text(encoding="utf-8"))) else 1
    except (OSError, ValueError, TypeError, AttributeError):
        print("FAIL | Bandit report is unavailable, empty or invalid")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
