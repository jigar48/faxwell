"""Admin commands.

    python -m app.cli create-user EMAIL NAME ROLE    (reads the password from stdin)
    python -m app.cli seed-demo                      (needs DEMO_MODE=true)
    python -m app.cli write-samples FOLDER
"""
import getpass
import os
import sys
from pathlib import Path

from sqlalchemy import func, select

from .config import get_settings
from .db import session_factory
from .models import Document, User
from .samples import bad_npi_sample, generate
from .samples_hard import generate_hard
from .security import audit, hash_password
from .service import create_document

ROLES = ("admin", "reviewer", "viewer")


def create_user(db, email, name, role, password):
    if role not in ROLES:
        sys.exit(f"Role must be one of: {', '.join(ROLES)}")
    if len(password) < 12:
        sys.exit("Use a password of at least 12 characters.")
    db.add(User(email=email.strip().lower(), name=name, role=role, password_hash=hash_password(password)))
    audit(db, "cli", "user.created", email=email.strip().lower(), role=role)
    db.commit()


def seed_demo():
    if not get_settings().demo_mode:
        sys.exit("Set DEMO_MODE=true to seed demo data.")
    password = os.environ.get("DEMO_PASSWORD") or sys.exit("Set DEMO_PASSWORD.")
    with session_factory()() as db:
        for role in ROLES:
            email = f"{role}@example.com"
            if not db.scalar(select(User).where(User.email == email)):
                create_user(db, email, f"Demo {role}", role, password)
        if not db.scalar(select(func.count()).select_from(Document)):
            # Difficult faxes only make sense when the AI is on; the label matcher leaves them blank.
            batch = [*generate_hard(), *generate(2)] if get_settings().extractor == "claude" else generate(9)
            for s in [*batch, bad_npi_sample()]:
                create_document(db, filename=s.filename, data=s.data, source="sample", actor="cli")
    print("Demo data is ready.")


def main():
    match sys.argv[1:]:
        case ["create-user", email, name, role]:
            password = getpass.getpass() if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
            with session_factory()() as db:
                create_user(db, email, name, role, password)
        case ["seed-demo"]:
            seed_demo()
        case ["write-samples", folder]:
            Path(folder).mkdir(parents=True, exist_ok=True)
            for s in [*generate(9), bad_npi_sample(), *generate_hard()]:
                (Path(folder) / s.filename).write_bytes(s.data)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
