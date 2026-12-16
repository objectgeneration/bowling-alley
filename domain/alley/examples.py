"""The alley's lanes and devices: which lane is free, and what a lane's devices stand at."""
from datetime import datetime

from object_cases import example, given, then, when

from domain.visits.models import Party
from .models import *


BOOKED = dict(starts_at=datetime(2026, 12, 18, 17), ends_at=datetime(2026, 12, 18, 18))


@example
def a_lane_is_free_until_a_party_bowls_on_it(w):
    """A lane with no party bowling on it may be assigned; a party that has ended its visit
    no longer holds it."""
    given(
        Alley(1, name="Strike AS")[
            Lane(1, number=1), Lane(2, number=2),
            Party(1, name="Hansen", lane=Lane(1), **BOOKED),
            Party(2, name="Berg", lane=Lane(2), is_ended=True, **BOOKED)])
    then(Lane(1, is_free=False), Lane(2, is_free=True))


@example
def a_pinsetter_must_stand_at_a_lane(w):
    """A scoring screen or a pinsetter acts only on its own lane, so it cannot be set up
    without one; the registration tablet belongs to no lane."""
    given(Alley(1, name="Strike AS")[ola := User(1, name="Ola")])
    when(ola.create(Device(3, alley=Alley(1), kind="pinsetter")))
    then(ola.output("A scoring screen or pinsetter stands at a lane"))
