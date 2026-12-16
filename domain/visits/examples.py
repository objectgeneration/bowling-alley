"""A visit from check-in to payment: the registration tablet, then the desk."""
from object_cases import example, given, then, when

from domain.alley.models import Alley, Device, Lane, User
from domain.scoring.models import Bowler, Game, Roll
from .models import *


def alley(*more):
    return Alley(1, name="Strike AS", price_per_game=9000)[
        Lane(1, number=1), Lane(2, number=2),
        Device(10, kind="registration"),
        User(1, name="Ola"),
        *more]


@example
def a_party_checks_in_at_the_tablet_and_waits_for_a_lane(w):
    """The tablet records who came and how many will bowl; the party waits until the desk
    gives it a lane."""
    given(alley())
    tablet = Device(10)
    when(tablet.create(Party(1, alley=Alley(1), name="Hansen", phone="98765432", size=4)))
    then(Party(1, name="Hansen", size=4, status="waiting", lane=None))


@example
def a_party_of_nobody_is_refused(w):
    given(alley())
    when(Device(10).create(Party(1, alley=Alley(1), name="Hansen", size=0)))
    then(Device(10).output("A party has at least one bowler"))


@example
def the_desk_assigns_a_free_lane(w):
    given(alley(Party(1, name="Hansen", size=4)))
    when(User(1).assign(Party(1), lane=Lane(2)))
    then(Party(1, status="bowling", lane=Lane(2)), Lane(2, is_free=False))


@example
def a_lane_that_is_taken_cannot_be_assigned(w):
    """One party at a time on a lane."""
    given(alley(Party(1, name="Hansen", lane=Lane(2)), Party(2, name="Berg")))
    when(User(1).assign(Party(2), lane=Lane(2)))
    then(User(1).output("Lane 2 is taken"))
    then(Party(2, status="waiting"))


@example
def only_the_desk_assigns_lanes(w):
    given(alley(Party(1, name="Hansen")))
    when(Device(10).assign(Party(1), lane=Lane(1)))
    then(Device(10).output("Only the desk assigns a lane"))


@example
def the_party_pays_for_every_bowler_in_every_game_it_started(w):
    """Two games, the first for three bowlers and the second for two: five bowler-games at
    90 kr. Ending the visit frees the lane for the next party."""
    given(alley(
        Party(1, name="Hansen", size=3, lane=Lane(1))[
            Game(1)[Bowler(1, name="Kari"), Bowler(2, name="Per"), Bowler(3, name="Liv")],
            Game(2)[Bowler(4, name="Kari"), Bowler(5, name="Per")]]))
    when(User(1).end(Party(1)))
    then(Party(1, status="finished", bowler_games=5, amount_due=45000), Lane(1, is_free=True))
    when(User(1).pay(Party(1), method="cash"))
    then(Party(1, status="paid")[Payment(1, amount=45000, method="cash")])


@example
def a_party_still_on_its_lane_cannot_pay(w):
    """The desk ends the visit first, so nothing is bowled after the bill is settled."""
    given(alley(Party(1, name="Hansen", lane=Lane(1))))
    when(User(1).pay(Party(1)))
    then(User(1).output("A party pays once its visit has ended"))
