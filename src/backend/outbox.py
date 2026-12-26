"""Interactive dev mail reader. Never use as an HTTP handler."""

import hmac
import sys

from sqlalchemy import select

from src.database.engine import default_engine, transaction
from src.database.models import LocalMail, now
from src.local_accounts import code, digest, tenant
from src.services.security import normalize


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Use a private interactive terminal.")
    tid = tenant()
    email = normalize(input("Demo email: "))
    with transaction(default_engine()) as db:
        messages = db.scalars(
            select(LocalMail)
            .filter_by(tenant_id=tid, email=email, used_at=None)
            .where(LocalMail.expires_at > now())
        )
        for mail in messages:
            token = code(mail.nonce)
            if hmac.compare_digest(digest(token), mail.digest):
                print(mail.purpose, "expires", mail.expires_at.isoformat(), token)


if __name__ == "__main__":
    main()
