#!/usr/bin/env python3
"""Write audit events at the same time and count forks: two events linked to the same parent make verify report tampering.

Needs a migrated, disposable PostgreSQL, with the variables of backend/tests/stack_helpers.py set. From the repository root:

  PYTHONPATH=backend/src python eval/audit/concurrent_writes.py --writers 20 --trials 10
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from db import User
from services.audit_chain import verify_chain
from services.audit_log import log_audit
from services.rls import use_org_of_user


async def trial(owner, app, writers: int) -> dict:
    org, user_id = uuid.uuid4(), uuid.uuid4()
    async with owner.begin() as conn:
        await conn.execute(text("INSERT INTO organizations (id, name, slug) VALUES (:o, 'audit', :s)"),
                           {"o": org, "s": org.hex})
        await conn.execute(text("INSERT INTO users (id, email, password_hash, role, org_id) VALUES (:u, :e, 'x', 'owner', :o)"),
                           {"u": user_id, "e": f"{user_id.hex}@example.com", "o": org})

    async def write(i: int) -> None:
        async with app() as db:
            await use_org_of_user(db, user_id)
            await log_audit(db, await db.get(User, user_id), f"a{i}", "test")
            await asyncio.sleep(0.01)  # a request does other work between writing the event and committing
            await db.commit()

    await asyncio.gather(*(write(i) for i in range(writers)))
    async with app() as db:
        await use_org_of_user(db, user_id)
        valid = (await verify_chain(db, org_id=org))["valid"]
    async with owner.connect() as conn:
        forks = (await conn.execute(
            text("SELECT count(*) - count(DISTINCT prev_hash) FROM audit_events WHERE org_id = :o"), {"o": org}
        )).scalar_one()
    return {"forked_events": forks, "verify_valid": valid}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--writers", type=int, default=20)
    parser.add_argument("--trials", type=int, default=10)
    args = parser.parse_args()
    owner = create_async_engine(os.environ["INGEST_TEST_OWNER_DATABASE_URL"], poolclass=NullPool)
    engine = create_async_engine(os.environ["INGEST_TEST_DATABASE_URL"], poolclass=NullPool)
    app = async_sessionmaker(engine, expire_on_commit=False)
    trials = [await trial(owner, app, args.writers) for _ in range(args.trials)]
    print(json.dumps({
        "writers": args.writers,
        "trials": trials,
        "events": args.writers * args.trials,
        "forked_events": sum(t["forked_events"] for t in trials),
        "trials_reported_tampered": sum(not t["verify_valid"] for t in trials),
    }, indent=1))
    await owner.dispose()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
