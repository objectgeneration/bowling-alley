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
            Party(2, name="Berg", lane=Lane(2), ended_at=datetime(2026, 12, 18, 18), **BOOKED)])
    then(Lane(1, is_free=False), Lane(2, is_free=True))


@example
def a_manager_changes_the_prices(w):
    """The new prices hold for every bill worked out from here on."""
    given(Alley(1, name="Strike AS", price_per_hour=40000, shoe_price=3000)[boss := User(2, name="Mona", role="manager")])
    when(boss.edit(Alley(1, price_per_hour=45000, shoe_price=3500)))
    then(Alley(1, price_per_hour=45000, shoe_price=3500))


@example
def the_desk_does_not_change_the_prices(w):
    given(Alley(1, name="Strike AS", price_per_hour=40000)[ola := User(1, name="Ola")])
    when(ola.edit(Alley(1, price_per_hour=1)))
    then(ola.output("Only a manager changes the prices"))
    then(Alley(1, price_per_hour=40000))


@example
def a_manager_adds_a_lane_with_its_screen_and_pinsetter(w):
    """The new lane takes the next number and comes with the two devices that act on it."""
    given(Alley(1, name="Strike AS")[Lane(1, number=1), Lane(2, number=2), boss := User(2, name="Mona", role="manager")])
    when(boss.add_lane(Alley(1)))
    then(Alley(1)[Lane(3, number=3, is_free=True),
                  Device(1, kind="scoring", lane=Lane(3)),
                  Device(2, kind="pinsetter", lane=Lane(3))])


@example
def the_desk_does_not_add_lanes(w):
    given(Alley(1, name="Strike AS")[Lane(1, number=1), ola := User(1, name="Ola")])
    when(ola.add_lane(Alley(1)))
    then(ola.output("Only a manager adds a lane"))


@example
def a_pinsetter_must_stand_at_a_lane(w):
    """A scoring screen or a pinsetter acts only on its own lane, so it cannot be set up
    without one; the registration tablet belongs to no lane."""
    given(Alley(1, name="Strike AS")[ola := User(1, name="Ola")])
    when(ola.create(Device(3, alley=Alley(1), kind="pinsetter")))
    then(ola.output("A scoring screen or pinsetter stands at a lane"))
