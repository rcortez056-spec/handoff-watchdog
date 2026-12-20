"""Command line: handoff-watchdog TRACE."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .core import DEADLOCK, LOOP, REPEAT, TraceError, Watchdog, load_events

LABELS = {LOOP: "LOOP", REPEAT: "REPEAT", DEADLOCK: "DEADLOCK"}


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="handoff-watchdog",
        description="Find handoff loops, repeated messages and deadlocks in a multi-agent trace.",
        epilog="Exit codes: 0 nothing found, 1 something found, 2 bad input.",
    )
    parser.add_argument("trace", help="trace file (JSON lines or one JSON array), or - for stdin")
    parser.add_argument("--repeats", type=int, default=3, metavar="N",
                        help="a route repeated N times in a row is a loop (default 3)")
    parser.add_argument("--max-cycle", type=int, default=6, metavar="N",
                        help="longest route, in handoffs, to look for (default 6)")
    parser.add_argument("--same-message", type=int, default=3, metavar="N",
                        help="N identical messages on one route count as no progress (default 3)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    try:
        events = load_events(_read(args.trace))
        dog = Watchdog(args.repeats, args.max_cycle, args.same_message)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read {args.trace}: {exc}", file=sys.stderr)
        return 2
    except (TraceError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    findings = []
    for event in events:
        findings.extend(dog.observe(event))

    if args.json:
        print(json.dumps({"events": len(events), "findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        print("handoff-watchdog")
        print(f"  events: {len(events)}   findings: {len(findings)}")
        for f in findings:
            where = f"[{f.task}] " if f.task else ""
            print(f"  {LABELS[f.kind]:<9} event {f.index:<4} {where}{f.detail}")
        if not findings:
            print("  no loops or deadlocks found")
    return 1 if findings else 0
