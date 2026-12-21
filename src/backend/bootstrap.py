"""Explicit, interactive fixture provisioning. No password files or command-line credentials."""

import os
import sys
from getpass import getpass

from sqlalchemy import select

from src.core.exceptions import BusinessError
from src.database.engine import check_database, default_engine, transaction
from src.database.models import User
from src.services.security import ROLES, provision


def main():
    engine = default_engine()
    if (
        os.getenv("RESOLVE_ENV") != "local"
        or os.getenv("RESOLVE_ALLOW_BOOTSTRAP") != "1"
        or not sys.stdin.isatty()
        or (
            engine.dialect.name == "postgresql"
            and engine.url.host not in {"127.0.0.1", "localhost", "::1"}
        )
    ):
        raise SystemExit("Requires explicit local setup, a terminal and a local database.")
    check_database(engine)
    seen = set()
    try:
        with transaction(engine, write=True) as db:
            for role in ROLES:
                email = f"{role}@resolve.test"
                if db.scalar(select(User.id).filter_by(email=email)):
                    print(f"Existing account left unchanged: {email}")
                    continue
                password = getpass(f"Choose a unique 15+ character passphrase for {email}: ")
                if password != getpass("Repeat passphrase: ") or password in seen:
                    raise SystemExit("Distinct matching passphrases required. No changes saved.")
                seen.add(password)
                provision(db, email, password, 1, role, 1 if role == "customer" else None)
    except BusinessError as exc:
        raise SystemExit(str(exc)) from None
    print("Local account setup complete.")


if __name__ == "__main__":
    main()
