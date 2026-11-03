"""Maintenance commands. Run inside the backend container (settings come from the environment):

    docker compose exec backend python -m scripts.manage add-user me@gmail.com --role superadmin
    docker compose exec backend python -m scripts.manage purge-orphans

`purge-orphans` removes uploads nothing has linked to for a day; schedule it daily (cron) live.
"""

import argparse
import sys

from app.container import build_container
from app.core.config import load_settings
from app.core.errors import AppError
from app.service.users import UserInput


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add-user", help="allow a Google address into the panel")
    add.add_argument("email")
    add.add_argument("--role", choices=["superadmin", "admin", "editor"], default="editor")
    commands.add_parser("purge-orphans", help="delete files nothing links to (older than a day)")
    args = parser.parse_args(argv)

    container = build_container(load_settings())
    try:
        with container.scope() as services:
            if args.command == "add-user":
                user = services.users.create(UserInput(email=args.email, role=args.role))
                print(f"added {user.email} ({user.role})")
            else:
                print(f"removed {services.files.purge_orphans()} orphaned files")
    except AppError as exc:
        print(f"refused: {exc.code}", file=sys.stderr)
        return 1
    finally:
        container.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
