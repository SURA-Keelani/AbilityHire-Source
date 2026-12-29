"""Fail-closed settings for the single-process deployment rehearsal."""
import re
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlsplit


def deployment_settings(env, require_credentials=False):
    mode = env.get("ABILITYHIRE_ENV", "local").strip().lower()
    if mode not in ("local", "production"):
        raise ValueError("ABILITYHIRE_ENV must be local or production")
    profile = env.get("ABILITYHIRE_PROFILE", "development").strip().lower()
    if profile not in ("development", "release"):
        raise ValueError("ABILITYHIRE_PROFILE must be development or release")
    if mode == "production":
        profile = "release"
    if require_credentials or mode == "production":
        secret = env.get("SECRET_KEY", "")
        if len(secret.strip()) < 32 or len(set(secret)) < 12:
            raise ValueError("Set a strong, unique SECRET_KEY in the private environment")
        user = env.get("MYSQL_USER", "abilityhire").strip()
        if not user or user.lower() == "root":
            raise ValueError("Use a dedicated non-root MySQL runtime account")
        if not env.get("MYSQL_PASSWORD", "").strip():
            raise ValueError("Set MYSQL_PASSWORD in the private environment")
    settings = {"ABILITYHIRE_ENV": mode, "ABILITYHIRE_PROFILE": profile,
                "VECTOR_MATCHING_ENABLED": profile == "development"}
    if mode == "production":
        raw = env.get("PUBLIC_BASE_URL", "")
        try:
            parsed = urlsplit(raw)
            host = parsed.hostname or ""
            port = parsed.port
            # DNS host and standard HTTPS port; no credentials, path, query or fragment.
            valid = (raw == raw.strip() and parsed.scheme == "https"
                     and not parsed.username and not parsed.password and bool(host)
                     and re.fullmatch(r"[a-z0-9.-]+", host)
                     and "." in host and not host.startswith(".") and not host.endswith(".")
                     and port in (None, 443) and parsed.path in ("", "/")
                     and not parsed.query and not parsed.fragment
                     and parsed.netloc.lower() in (host, host + ":443"))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("PUBLIC_BASE_URL must be the canonical HTTPS origin")
        settings.update(SESSION_COOKIE_SECURE=True,
                        PUBLIC_BASE_URL="https://" + host,
                        TRUSTED_HOSTS=[host])
    return settings


# Release hold: the 2026-12-28 audit found unresolved advisories for
# both packages. Do not lift this until fixed versions are verified.
RELEASE_BLOCKLIST = ("chromadb", "orjson")


def validate_release_dependencies(settings):
    if settings["ABILITYHIRE_PROFILE"] != "release":
        return
    installed = []
    for package in RELEASE_BLOCKLIST:
        try:
            version(package)
        except PackageNotFoundError:
            continue
        installed.append(package)
    if installed:
        raise ValueError("Release profile blocks installed packages: "
                         + ", ".join(installed)
                         + ". Use a clean release environment.")
