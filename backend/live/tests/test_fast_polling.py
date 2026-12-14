"""Fast polling: while a card is under way one Scheduler minute polls every 10 s.

No database: poll_minute gets a fake poll, clock and sleep.
"""

import pytest

from live import poller
from live.reconcile import BoutState


class FakeClock:
    def __init__(self, poll_seconds=1.0):
        self.t = 0.0
        self.poll_seconds = poll_seconds
        self.started_at = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        assert s >= 0
        self.t += s

    def poll(self, under_way=True, fail_on=None):
        def run():
            self.started_at.append(self.t)
            self.t += self.poll_seconds
            if fail_on is not None and len(self.started_at) == fail_on:
                raise poller.PollFailed("UFC.com feed unavailable")
            return {"events": ["Card"], "errors": [], "under_way": under_way}
        return run


def _minute(clock, **kw):
    return poller.poll_minute(poll=clock.poll(**kw), sleep=clock.sleep, clock=clock, interval=10)


def test_an_under_way_card_is_polled_every_10_seconds_within_the_minute():
    clock = FakeClock()
    summary = _minute(clock)
    assert clock.started_at == [0, 10, 20, 30, 40, 50]
    assert summary["polls"] == 6
    assert clock.t < 55          # done before the next Scheduler minute


def test_a_slow_poll_does_not_push_the_schedule_back():
    clock = FakeClock(poll_seconds=2.0)
    _minute(clock)
    assert clock.started_at == [0, 10, 20, 30, 40, 50]


def test_no_card_under_way_means_one_poll_a_minute():
    clock = FakeClock()
    assert _minute(clock, under_way=False)["polls"] == 1
    assert clock.started_at == [0]


def test_a_failed_poll_ends_the_minute_and_fails_the_run():
    clock = FakeClock()
    with pytest.raises(poller.PollFailed):
        _minute(clock, fail_on=2)
    assert clock.started_at == [0, 10]


def test_interval_zero_switches_fast_polling_off():
    clock = FakeClock()
    s = poller.poll_minute(poll=clock.poll(), sleep=clock.sleep, clock=clock, interval=0)
    assert s["polls"] == 1


def _bouts(*statuses):
    return [BoutState(f"F{i}", i, "A", "B", st) for i, st in enumerate(statuses)]


@pytest.mark.parametrize("statuses, expected", [
    (("scheduled", "scheduled"), False),            # before the first bout: once a minute
    (("in_progress", "scheduled"), True),           # a bout is on
    (("final", "scheduled"), True),                 # between bouts
    (("final", "final"), False),                    # card settled
    (("cancelled", "scheduled"), False),            # a pre-card cancellation is not a start
    (("final", "cancelled"), False),
])
def test_under_way(statuses, expected):
    assert poller.under_way(_bouts(*statuses)) is expected
