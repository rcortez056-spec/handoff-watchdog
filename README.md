# handoff-watchdog

[![CI](https://github.com/rcortez056-spec/handoff-watchdog/actions/workflows/ci.yml/badge.svg)](https://github.com/rcortez056-spec/handoff-watchdog/actions/workflows/ci.yml)

Find handoff loops, repeated messages and deadlocks in a multi-agent trace.

Multi-agent systems fail in a quiet way: the planner hands work to the coder, the coder to the reviewer, the reviewer back to the coder, and round it goes, or two agents each wait for the other. Nothing crashes, the run just never ends. `handoff-watchdog` reads the handoffs and waits your agents log, and tells you the moment a run starts going in circles.

## 30-second quickstart

```bash
git clone https://github.com/rcortez056-spec/handoff-watchdog.git
cd handoff-watchdog
python3 -m handoff_watchdog examples/ping_pong.jsonl
python3 -m handoff_watchdog examples/deadlock.jsonl
```

Python 3.11 or newer, standard library only. `pip install .` adds the `handoff-watchdog` command.

```
handoff-watchdog
  events: 8   findings: 2
  LOOP      event 7    [t-200] coder -> reviewer -> coder repeated 3 times with nothing else in between
  REPEAT    event 7    [t-200] reviewer sent coder the same message 3 times, so nothing new was added
```

```
handoff-watchdog
  events: 5   findings: 1
  DEADLOCK  event 4    [t-300] writer -> researcher -> writer: each one is waiting on the next, so none of them can continue
```

A healthy trace (`examples/clean.jsonl`) prints `no loops or deadlocks found`. The command exits 0 when nothing is found, 1 when something is, and 2 for bad input, so it works as a check in CI for your own agent tests.

## What it looks for

1. **Handoff loops.** The same route repeated several times in a row for one task, such as `coder -> reviewer -> coder` three times, or a three-agent ring. A route of up to `--max-cycle` handoffs (default 6) that repeats `--repeats` times (default 3) with nothing else in between is reported once, and reported again only if the run breaks out of it and then loops again.
2. **Repeated messages.** The same message, ignoring spacing and capital letters, sent along the same route `--same-message` times (default 3). This catches a loop that is not an exact cycle, where the agents keep saying the same thing.
3. **Deadlocks.** Agents that wait on each other in a ring, including an agent waiting on itself. This uses a wait-for graph, so it finds rings of any length and ignores chains that will clear.

## Trace format

JSON lines (one event per line) or one JSON array. Three event types:

```json
{"type": "handoff", "task": "t-1", "from": "planner", "to": "coder", "message": "Write the parser."}
{"type": "wait", "agent": "coder", "on": "reviewer"}
{"type": "release", "agent": "coder"}
```

`type` can be left out of a handoff. `task` and `message` are optional. Handoffs with different `task` values are tracked separately. A `wait` means the agent cannot go on until the other one acts, and `release` means it is no longer waiting.

## Use it as a library

```python
from handoff_watchdog import Watchdog

dog = Watchdog(min_repeats=3)
for event in your_agent_events():           # dicts in the shape above
    for finding in dog.observe(event):      # findings come back as soon as a pattern is complete
        print(finding.kind, finding.index, finding.detail)
```

`observe` returns a list of `Finding` objects (`kind`, `index`, `agents`, `detail`, `task`). `scan(events)` does the same for a whole list.

## Honest limits

- **It only sees what you log.** It does not hook into any agent framework. You have to write the handoff, wait and release events yourself, and a wait that is never logged cannot be found.
- **A legitimate retry can look like a loop.** An agent that is meant to try the same route five times will be flagged at three. Raise `--repeats` for that kind of workflow.
- **Loops are exact repeats only.** A loop whose route keeps changing slightly, or whose agents wander through many different steps, is not detected. Repeated messages are matched by exact text after spacing and case are normalised, not by meaning.
- **A silent agent is not a deadlock.** An agent that simply never answers, with no wait logged, is not found. There are no timeouts.
- **Memory grows with a run.** The repeated-message check keeps one small fingerprint per distinct message for the length of the run.
- **Tested on made-up traces.** The tests use hand-written examples and randomized synthetic traces (the deadlock check is compared against a brute-force check on random wait sequences). It has not been tried on traces from a real agent framework.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

## License

MIT, copyright 2026 Ramon Cortez.
