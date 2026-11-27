"""Write settings into the repository's .env. Standard library only.

Run from the repository root (any Python 3.9+):

    python scripts/set_env.py --security     # JWT_SECRET, SITE_API_KEY, ADMIN_SECRET_KEY, VIEW_SALT
    python3 scripts/set_env.py --server      # DB_PASSWORD, STORAGE_ACCESS_KEY, STORAGE_SECRET_KEY
    python scripts/set_env.py --google       # ADMIN_GOOGLE_CLIENT_ID/SECRET, ADMIN_PUBLIC_URL (asked)
    python scripts/set_env.py --turnstile    # TURNSTILE_SITE_KEY + TURNSTILE_SECRET_KEY (asked)
    python scripts/set_env.py --cloudflare   # Cloudflare Web Analytics token, account id, site tag
    python scripts/set_env.py KEY=value KEY2 # any key; a key without a value is asked

A line for the key is replaced, or added at the end; every other line stays as it was. Generated
and secret values (SECRET, PASSWORD, KEY, SALT in the name) are never printed. Running --security
again rotates the secrets: restart the services afterwards (signed-in users sign in again).
"""

from __future__ import annotations

import argparse
import getpass
import re
import secrets
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
SECRET_WORDS = ("SECRET", "PASSWORD", "KEY", "SALT", "TOKEN")

GENERATED = {
    "security": ["JWT_SECRET", "SITE_API_KEY", "ADMIN_SECRET_KEY", "VIEW_SALT"],
    "server": ["DB_PASSWORD", "STORAGE_ACCESS_KEY", "STORAGE_SECRET_KEY"],
}
ASKED = {
    "google": ["ADMIN_GOOGLE_CLIENT_ID", "ADMIN_GOOGLE_CLIENT_SECRET", "ADMIN_PUBLIC_URL"],
    "turnstile": ["TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY"],
    # Token: "Account > Account Analytics > Read" (never shown); the ids are 32 hex characters.
    "cloudflare": [
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_WEB_ANALYTICS_SITE_TAG",
    ],
}


def is_secret(key: str) -> bool:
    return any(word in key for word in SECRET_WORDS) and not key.endswith("_SITE_KEY")


def ask(key: str) -> str:
    prompt = f"{key}: "
    value = getpass.getpass(prompt) if is_secret(key) else input(prompt)
    value = value.strip()
    if "\n" in value or "\r" in value:
        raise SystemExit(f"{key}: a value cannot contain line breaks")
    return value


def write(values: dict[str, str]) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    remaining = dict(values)
    out: list[str] = []
    for line in lines:
        name = line.split("=", 1)[0].lstrip("# ").strip()
        if name in remaining and ("=" in line):
            out.append(f"{name}={remaining.pop(name)}")
        else:
            out.append(line)
    out.extend(f"{name}={value}" for name, value in remaining.items())
    # LF line endings: a CR would end up inside the last character of a secret.
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    try:
        ENV_FILE.chmod(0o600)
    except OSError:
        pass
    for name in values:
        print(f"set    {name}" + ("" if is_secret(name) else f"={values[name]}"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for preset in (*GENERATED, *ASKED):
        parser.add_argument(f"--{preset}", action="store_true")
    parser.add_argument("pairs", nargs="*", help="KEY=value or KEY (asked)")
    args = parser.parse_args()

    values: dict[str, str] = {}
    for preset, keys in GENERATED.items():
        if getattr(args, preset):
            # URL-safe: DB_PASSWORD goes inside DATABASE_URL.
            values.update({key: secrets.token_urlsafe(48) for key in keys})
    for preset, keys in ASKED.items():
        if getattr(args, preset):
            values.update({key: ask(key) for key in keys})
    for pair in args.pairs:
        key, sep, value = pair.partition("=")
        if not KEY.fullmatch(key):
            raise SystemExit(f"not a setting name: {key}")
        values[key] = value if sep else ask(key)
    if not values:
        parser.print_help()
        return
    write(values)
    print("Restart the services that read these keys: docker compose up -d --force-recreate")


if __name__ == "__main__":
    main()
