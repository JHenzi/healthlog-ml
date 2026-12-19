"""The ``companion`` operator CLI.

companion check-upstream                 # verify the HealthLog read contract (exit 1 on problems)
companion migrate                        # alembic upgrade head (schema companion)
companion set-password                   # set the operator password (prompted, or --stdin)
companion token create NAME --scope all|read|log:<tracker_key>
companion token list
companion token revoke ID
companion refresh                        # seed metric settings, sync mood, rebuild daily features
companion import-days [--apply]          # bring in another app's history: JSON on stdin (dry run without --apply)
companion purge-tracker KEY [--yes]      # delete a tracker and its entries for good (dry run without --yes)
companion purge-tag TAG [--yes]          # delete a day tag and every pick of it for good
companion purge-diary DAY [--yes]        # delete a day's diary (every version) for good
companion push keys                      # print a new VAPID key pair for .env (reminders)
companion web                            # migrate, then serve on :8000
companion jobs                           # run the nightly job scheduler
"""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import sys
from pathlib import Path

import sqlalchemy as sa

from . import auth, upstream
from .db import session_scope
from .models import ApiToken

ROOT = Path(__file__).resolve().parents[1]


def _check_upstream(_args: argparse.Namespace) -> int:
    with session_scope() as db:
        problems = upstream.check_upstream(db)
    for problem in problems:
        print(f"PROBLEM  {problem}")
    if problems:
        return 1
    print(f"ok: {len(upstream.CONTRACT)} HealthLog tables match the read contract")
    return 0


def _migrate(_args: argparse.Namespace | None = None) -> int:
    from alembic import command
    from alembic.config import Config

    from .config import get_settings

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = get_settings().database_url
    command.upgrade(cfg, "head")
    return 0


def _set_password(args: argparse.Namespace) -> int:
    if args.stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("New password: ")
        if getpass.getpass("Repeat: ") != password:
            print("Passwords don't match.", file=sys.stderr)
            return 1
    try:
        with session_scope() as db:
            auth.set_password(db, password)
    except ValueError as exc:
        print(f"Not set: {exc}", file=sys.stderr)
        return 1
    print("Password set. Existing sessions were signed out.")
    return 0


def _token_create(args: argparse.Namespace) -> int:
    try:
        with session_scope() as db:
            raw, row = auth.create_token(db, args.name, args.scope)
            token_id = row.id
    except ValueError as exc:
        print(f"Not created: {exc}", file=sys.stderr)
        return 1
    print(f"Token #{token_id} ({args.scope}). Shown once, store it now:\n{raw}")
    return 0


def _token_list(_args: argparse.Namespace) -> int:
    with session_scope() as db:
        rows = db.execute(sa.select(ApiToken).order_by(ApiToken.id)).scalars().all()
        for r in rows:
            state = f"revoked {r.revoked_at:%Y-%m-%d}" if r.revoked_at else "active"
            used = f"last used {r.last_used_at:%Y-%m-%d %H:%M}" if r.last_used_at else "never used"
            print(f"#{r.id}  {r.name}  scope={r.scope}  {state}  {used}")
    return 0


def _token_revoke(args: argparse.Namespace) -> int:
    with session_scope() as db:
        ok = auth.revoke_token(db, args.id)
    print("Revoked." if ok else "No active token with that id.")
    return 0 if ok else 1


def _import_days(args: argparse.Namespace) -> int:
    from . import importer
    from .config import get_settings
    from .trackers import TrackerInputError

    settings = get_settings()
    with session_scope() as db:
        try:
            counts = importer.run(db, json.load(sys.stdin), settings.zone, settings.day_boundary)
        except TrackerInputError as exc:
            db.rollback()
            print(f"nothing imported: {exc}", file=sys.stderr)
            return 1
        if not args.apply:
            db.rollback()
    print(("imported: " if args.apply else "dry run, nothing saved: ") + str(dict(sorted(counts.items()))))
    return 0


def _refresh(_args: argparse.Namespace) -> int:
    from . import jobs

    with session_scope() as db:
        result = jobs.refresh(db)
    f = result.features
    print(
        f"metric settings: +{result.seeded.added} new, {result.seeded.refreshed} refreshed; "
        f"mood: {result.mood.entries} entries; "
        f"weather: {result.weather.status} ({result.weather.hours} hours); "
        f"features: {f.features} ({f.rows} day values, {f.first_day} to {f.last_day}); "
        f"insights: {result.insights.insights}"
    )
    return 0


def _purge(args: argparse.Namespace) -> int:
    """Shared by the three purge commands: plan, show, and carry out only with --yes (risks.md E5)."""
    import datetime as dt

    from . import capture, purge
    from .models import Tracker

    with session_scope() as db:
        try:
            if args.command == "purge-tracker":
                tracker = db.execute(sa.select(Tracker).where(Tracker.key == args.key)).scalar_one_or_none()
                if tracker is None:
                    print(f"no tracker {args.key!r}", file=sys.stderr)
                    return 1
                plan = purge.plan_tracker(db, tracker)
                what = f"tracker {tracker.key!r} ({len(plan.trackers)} version(s))"
                run = lambda: purge.purge_tracker(db, tracker, source="cli")  # noqa: E731
            elif args.command == "purge-tag":
                tracker = capture.day_tags(db)
                if tracker is None:
                    print("there are no day tags", file=sys.stderr)
                    return 1
                plan = purge.plan_tag(db, tracker, args.tag)
                what = f"day tag {args.tag!r}"
                run = lambda: purge.purge_tag(db, tracker, args.tag, source="cli")  # noqa: E731
            else:
                day = dt.date.fromisoformat(args.day)
                plan = purge.plan_diary_day(db, day)
                what = f"the diary of {day.isoformat()}"
                run = lambda: purge.purge_diary_day(db, day, source="cli")  # noqa: E731
            print(f"{what}: {plan.entries} entries, {len(plan.client_ids)} entry ids in the event log")
            if not args.yes:
                print("dry run, nothing deleted: add --yes to delete it for good")
                return 0
            done = run()
        except (purge.PurgeError, ValueError) as exc:
            db.rollback()
            print(f"nothing deleted: {exc}", file=sys.stderr)
            return 1
    print(
        f"deleted for good: {done.entries} entries, {done.events} events redacted, {done.features} features, "
        f"{done.insights} insights, {done.tokens} tokens. Backups keep it until they age out (14 days)."
    )
    return 0


def _push_keys(_args: argparse.Namespace) -> int:
    from .push import generate_keys

    public, private = generate_keys()
    print("Add these to .env to turn reminders on, then redeploy. The private key is a secret (R11).")
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_PRIVATE_KEY={private}")
    return 0


def _web(args: argparse.Namespace) -> int:
    import uvicorn

    _migrate()
    uvicorn.run("app.main:app", host="0.0.0.0", port=args.port, proxy_headers=False)  # noqa: S104 (inside the container)
    return 0


def _jobs(_args: argparse.Namespace) -> int:
    from . import jobs

    return jobs.run()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="companion", description="HealthLog Companion operator CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check-upstream", help="verify the HealthLog read contract").set_defaults(func=_check_upstream)
    sub.add_parser("migrate", help="apply companion migrations").set_defaults(func=_migrate)

    pw = sub.add_parser("set-password", help="set the operator password")
    pw.add_argument("--stdin", action="store_true", help="read the password from stdin (one line)")
    pw.set_defaults(func=_set_password)

    tok = sub.add_parser("token", help="manage API tokens")
    tok_sub = tok.add_subparsers(dest="token_command", required=True)
    create = tok_sub.add_parser("create", help="create a token (printed once)")
    create.add_argument("name")
    create.add_argument("--scope", default="read", help="all | read | log:<tracker_key> (default: read)")
    create.set_defaults(func=_token_create)
    tok_sub.add_parser("list", help="list tokens").set_defaults(func=_token_list)
    revoke = tok_sub.add_parser("revoke", help="revoke a token")
    revoke.add_argument("id", type=int)
    revoke.set_defaults(func=_token_revoke)

    days = sub.add_parser("import-days", help="import another app's day-by-day history from JSON on stdin")
    days.add_argument("--apply", action="store_true", help="save it (the default is a dry run)")
    days.set_defaults(func=_import_days)

    sub.add_parser("refresh", help="seed metric settings, sync mood, rebuild daily features").set_defaults(
        func=_refresh
    )

    pt = sub.add_parser("purge-tracker", help="delete a tracker and all its entries for good (event log included)")
    pt.add_argument("key")
    pt.add_argument("--yes", action="store_true", help="do it (the default is a dry run)")
    pt.set_defaults(func=_purge)
    pg = sub.add_parser("purge-tag", help="delete a day tag and every pick of it for good (event log included)")
    pg.add_argument("tag")
    pg.add_argument("--yes", action="store_true", help="do it (the default is a dry run)")
    pg.set_defaults(func=_purge)
    pd = sub.add_parser("purge-diary", help="delete a day's diary, every version of it, for good")
    pd.add_argument("day", help="YYYY-MM-DD (the Companion day)")
    pd.add_argument("--yes", action="store_true", help="do it (the default is a dry run)")
    pd.set_defaults(func=_purge)

    push = sub.add_parser("push", help="reminders (web push)")
    push_sub = push.add_subparsers(dest="push_command", required=True)
    push_sub.add_parser("keys", help="print a new VAPID key pair for .env").set_defaults(func=_push_keys)

    web = sub.add_parser("web", help="migrate, then serve the web app")
    web.add_argument("--port", type=int, default=8000)
    web.set_defaults(func=_web)

    sub.add_parser("jobs", help="run the job scheduler").set_defaults(func=_jobs)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
