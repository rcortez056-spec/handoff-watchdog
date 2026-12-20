"""Find handoff loops and wait-for deadlocks in a multi-agent trace."""

from .core import Finding, TraceError, Watchdog, load_events, parse_event, scan

__version__ = "0.1.0"

__all__ = [
    "Finding",
    "TraceError",
    "Watchdog",
    "__version__",
    "load_events",
    "parse_event",
    "scan",
]
