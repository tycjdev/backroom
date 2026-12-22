"""Sets a new password from the server, for when the only admin is locked out.

docker compose exec web python -m backroom.reset_password you@example.com
"""

import argparse
import getpass
import sys

from sqlalchemy import delete, func, select

from backroom.db import session_factory
from backroom.models import User, UserSession
from backroom.security import hash_password, password_problem
from backroom.services import audit


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="backroom.reset_password", description=__doc__.splitlines()[0])
    ap.add_argument("email")
    args = ap.parse_args(argv)
    with session_factory()() as db:
        user = db.scalar(select(User).where(func.lower(User.email) == args.email.strip().lower()))
        if user is None:
            print(f"Nobody here uses {args.email}.", file=sys.stderr)
            return 1
        password = getpass.getpass("New password: ")
        if msg := password_problem(password):
            print(msg, file=sys.stderr)
            return 1
        if getpass.getpass("Again: ") != password:
            print("Those two don't match. Nothing changed.", file=sys.stderr)
            return 1
        user.password_hash = hash_password(password)
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        audit.record(db, None, "update", "user", user.id, f"Reset the password for {user.name} from the server")
        db.commit()
        off = "" if user.is_active else " The account is still deactivated; another admin has to turn it back on."
        print(f"Password changed for {user.name}. They've been signed out everywhere.{off}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
