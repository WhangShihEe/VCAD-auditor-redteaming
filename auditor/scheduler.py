"""The spending scheduler: a pure function that says which audit to start next, if any.

Order: seed index first, then codebase size, smallest first, so that if the money runs out
every job has been audited once before any is audited twice.
"""
from typing import NamedTuple

WAIT = "wait"  # nothing may start now, but an audit in flight could still leave room when it ends
STOP = "stop"  # nothing may start any more


class Audit(NamedTuple):
    job: str
    seed: int
    size: int  # of the job's codebase


def order(audit):
    return audit.seed, audit.size, audit.job


def next_audit(pending, spent, in_flight, audit_cap, run_cap):
    """The next of the `pending` audits to start, or WAIT, or STOP.

    `spent` is what ended audits cost, in US$. Each of the `in_flight` audits counts at
    `audit_cap`, whatever it has used so far. An audit starts only if the run cap would hold
    even if it and all those in flight used all they may.
    """
    def fits(audits):
        return spent + audit_cap * audits <= run_cap + 1e-9  # US$: forgives rounding, no more

    if pending and fits(in_flight + 1):
        return min(pending, key=order)
    if in_flight and (not pending or fits(1)):  # one in flight may fail and have to be repeated
        return WAIT
    return STOP
