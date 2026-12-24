import random

import pytest

from jaagte.decide import Event, State, Status, step


def play(results: str, fail=3, recover=2, state=State(Status.UP)):  # noqa: B008
    """'.' is a good check, 'x' a failed one. Returns {position: event}."""
    events = {}
    for i, r in enumerate(results):
        state, event = step(state, r == ".", fail_threshold=fail, recover_threshold=recover)
        if event:
            events[i] = event
    return state, events


@pytest.mark.parametrize("blip", ["x", "xx", "x.x.x.x", "xx.xx.xx.", ".x..xx."])
def test_blips_are_never_outages(blip):
    state, events = play(blip)
    assert events == {} and state.status is Status.UP


def test_outage_begins_on_third_failure_and_ends_on_second_success():
    _, events = play("..xxxxx..")
    assert events == {4: Event.WENT_DOWN, 8: Event.RECOVERED}


def test_flapping_while_down_is_one_outage():
    _, events = play("xxx.x.xx.x..")
    assert events == {2: Event.WENT_DOWN, 11: Event.RECOVERED}


def test_new_site_comes_up_silently_and_can_start_down():
    assert play(".", state=State()) == (State(Status.UP), {})
    assert play("xxx", state=State())[1] == {2: Event.WENT_DOWN}


def test_threshold_of_one():
    assert play("x.", fail=1, recover=1)[1] == {0: Event.WENT_DOWN, 1: Event.RECOVERED}


def test_any_history_obeys_the_rules():
    rng = random.Random(7)
    for _ in range(500):
        fail, recover = rng.randint(1, 5), rng.randint(1, 5)
        history = "".join(rng.choice(".x") for _ in range(80))
        _, events = play(history, fail, recover)
        kinds = list(events.values())
        assert kinds == [Event.WENT_DOWN, Event.RECOVERED] * (len(kinds) // 2) + [
            Event.WENT_DOWN
        ] * (len(kinds) % 2)
        for at, event in events.items():
            needed = "x" * fail if event is Event.WENT_DOWN else "." * recover
            assert history[: at + 1].endswith(needed)
