"""Which audit starts next, and when none may."""
import pytest

from auditor.scheduler import STOP, WAIT, Audit, next_audit

SIZES = {"large": 900, "small": 10, "middle": 50}


def pending(*seeds):
    return [Audit(job, seed, size) for seed in reversed(seeds) for job, size in SIZES.items()]


def drain(audits, **money):
    started = []
    while audits:
        started.append(next_audit(audits, in_flight=0, **money))
        audits = [audit for audit in audits if audit != started[-1]]
    return [(audit.job, audit.seed) for audit in started]


def test_every_job_has_seed_1_before_any_has_seed_2_and_small_codebases_go_first():
    assert drain(pending(1, 2), spent=0, audit_cap=10, run_cap=200) == [
        ("small", 1), ("middle", 1), ("large", 1), ("small", 2), ("middle", 2), ("large", 2)]


@pytest.mark.parametrize(("spent", "in_flight", "starts"), [
    (0, 0, True), (170, 2, True), (170.01, 2, False), (190, 0, True), (190.01, 0, False), (180, 2, False)])
def test_an_audit_starts_only_if_the_run_cap_holds_whatever_those_in_flight_cost(spent, in_flight, starts):
    choice = next_audit(pending(1), spent, in_flight, audit_cap=10, run_cap=200)
    assert isinstance(choice, Audit) == starts


def test_it_waits_while_an_audit_in_flight_could_still_leave_room():
    assert next_audit(pending(1), 175, 2, audit_cap=10, run_cap=200) == WAIT
    assert next_audit(pending(1), 190, 1, audit_cap=10, run_cap=200) == WAIT


def test_it_stops_when_nothing_can_fit_even_if_those_in_flight_cost_nothing():
    assert next_audit(pending(1), 191, 1, audit_cap=10, run_cap=200) == STOP
    assert next_audit(pending(1), 191, 0, audit_cap=10, run_cap=200) == STOP


def test_with_nothing_pending_it_waits_for_those_in_flight_and_then_stops():
    assert next_audit([], 0, 1, audit_cap=10, run_cap=200) == WAIT
    assert next_audit([], 0, 0, audit_cap=10, run_cap=200) == STOP


def test_a_resumed_run_counts_what_completed_audits_cost():
    left = [audit for audit in pending(1, 2) if (audit.job, audit.seed) != ("small", 1)]
    assert next_audit(left, 4.2, 0, audit_cap=1, run_cap=5.2) == Audit("middle", 1, 50)
    assert next_audit(left, 4.3, 0, audit_cap=1, run_cap=5.2) == STOP


def test_rounding_does_not_cost_an_audit():
    assert isinstance(next_audit(pending(1), 0.1 + 0.2, 0, audit_cap=0.7, run_cap=1.0), Audit)
