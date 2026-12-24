"""The blip-or-outage decision. Pure code: no clock, no database, no network.

`streak` counts consecutive results that disagree with the current status. One
result that agrees resets it, so scattered failures never add up to an outage.
"""

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    UNKNOWN = "unknown"  # never had a good check, not yet declared down
    UP = "up"
    DOWN = "down"


class Event(StrEnum):
    WENT_DOWN = "down"
    RECOVERED = "up"


@dataclass(frozen=True)
class State:
    status: Status = Status.UNKNOWN
    streak: int = 0


def step(
    state: State, ok: bool, *, fail_threshold: int, recover_threshold: int
) -> tuple[State, Event | None]:
    if state.status is Status.DOWN:
        if not ok:
            return State(Status.DOWN), None
        if state.streak + 1 >= recover_threshold:
            return State(Status.UP), Event.RECOVERED
        return State(Status.DOWN, state.streak + 1), None

    if ok:
        return State(Status.UP), None
    if state.streak + 1 >= fail_threshold:
        return State(Status.DOWN), Event.WENT_DOWN
    return State(state.status, state.streak + 1), None
