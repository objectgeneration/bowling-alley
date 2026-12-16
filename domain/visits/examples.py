"""A visit from check-in to payment: the registration tablet, then the desk. The lane is booked
for a period agreed at the desk and charged per started half hour; rental shoes per pair."""
from datetime import datetime

from object_cases import example, given, then, when

from domain.alley.models import Alley, Device, Lane, User
from domain.scoring.models import Bowler, Game, Roll
from .models import *


def at(hh, mm=0):
    return datetime(2026, 12, 18, hh, mm)


BOOKED = dict(starts_at=at(17), ends_at=at(18))


def alley(*more):
    """Lanes at 400 kr an hour, shoes at 30 kr a pair."""
    return Alley(1, name="Strike AS", price_per_hour=40000, shoe_price=3000)[
        Lane(1, number=1), Lane(2, number=2),
        Device(10, kind="registration"),
        User(1, name="Ola"),
        *more]


@example
def a_party_checks_in_at_the_tablet_and_waits_for_a_lane(w):
    """The tablet records who came, how many will bowl and how many need shoes; the party waits
    until the desk books it a lane."""
    given(alley())
    tablet = Device(10)
    when(tablet.create(Party(1, alley=Alley(1), name="Hansen", phone="98765432", size=4, shoes=3)))
    then(Party(1, name="Hansen", size=4, shoes=3, status="waiting", lane=None))


@example
def a_party_of_nobody_is_refused(w):
    given(alley())
    when(Device(10).create(Party(1, alley=Alley(1), name="Hansen", size=0)))
    then(Device(10).output("A party has at least one bowler"))


@example
def the_desk_books_a_free_lane_for_the_agreed_period(w):
    given(alley(Party(1, name="Hansen", size=4)))
    when(User(1).assign(Party(1), lane=Lane(2), starts_at=at(17), ends_at=at(18, 30)))
    then(Party(1, status="bowling", lane=Lane(2), half_hours=3), Lane(2, is_free=False))


@example
def a_booking_must_end_after_it_starts(w):
    given(alley(Party(1, name="Hansen")))
    when(User(1).assign(Party(1), lane=Lane(2), starts_at=at(18), ends_at=at(17)))
    then(User(1).output("The booking ends after it starts"))
    then(Party(1, status="waiting"))


@example
def a_lane_that_is_taken_cannot_be_booked(w):
    """One party at a time on a lane."""
    given(alley(Party(1, name="Hansen", lane=Lane(2), **BOOKED), Party(2, name="Berg")))
    when(User(1).assign(Party(2), lane=Lane(2), **BOOKED))
    then(User(1).output("Lane 2 is taken"))
    then(Party(2, status="waiting"))


@example
def only_the_desk_books_lanes(w):
    given(alley(Party(1, name="Hansen")))
    when(Device(10).assign(Party(1), lane=Lane(1), **BOOKED))
    then(Device(10).output("Only the desk assigns a lane"))


@example
def the_party_pays_for_its_booked_half_hours_and_its_shoes(w):
    """Booked 17:00 to 18:10: the started half hour after 18:00 counts whole, so three half
    hours at 200 kr, and three pairs of shoes at 30 kr. Ending the visit frees the lane."""
    given(alley(Party(1, name="Hansen", size=4, shoes=3, lane=Lane(1), starts_at=at(17), ends_at=at(18, 10))))
    when(User(1).end(Party(1), ended_at=at(18, 5)))
    then(Party(1, status="finished", half_hours=3, lane_charge=60000, shoe_charge=9000, amount_due=69000),
         Lane(1, is_free=True))
    when(User(1).pay(Party(1), method="cash", paid_at=at(18, 10)))
    then(Party(1, status="paid")[Payment(1, amount=69000, method="cash", paid_at=at(18, 10))])


@example
def a_visit_ended_early_still_pays_the_booked_period(w):
    """The charge is the period agreed when booking, not the time used."""
    given(alley(Party(1, name="Hansen", lane=Lane(1), starts_at=at(17), ends_at=at(19))))
    when(User(1).end(Party(1), ended_at=at(18, 15)))
    then(Party(1, half_hours=4, amount_due=80000))


@example
def a_party_that_stays_past_its_booking_pays_the_extra_started_half_hours(w):
    """Booked 17:00 to 18:00 and ended at 18:20: the half hour from 18:00 is started, so it is
    charged whole. Three half hours, not the two booked."""
    given(alley(Party(1, name="Hansen", lane=Lane(1), **BOOKED)))
    when(User(1).end(Party(1), ended_at=at(18, 20)))
    then(Party(1, status="finished", half_hours=3, lane_charge=60000, amount_due=60000))


@example
def a_party_can_leave_in_the_middle_of_a_game(w):
    """The party finishes when it wants: the game stops unfinished and the lane is free."""
    given(alley(Party(1, name="Hansen", lane=Lane(1), **BOOKED)[
        Game(1)[Bowler(1, name="Kari")[Roll(1, standing="7 10")]]]))
    when(User(1).end(Party(1), ended_at=at(17, 50)))
    then(Party(1, status="finished", amount_due=40000)[Game(1, is_over=False)], Lane(1, is_free=True, game=None))


@example
def a_party_still_on_its_lane_cannot_pay(w):
    """The desk ends the visit first, so nothing is bowled after the bill is settled."""
    given(alley(Party(1, name="Hansen", lane=Lane(1), **BOOKED)))
    when(User(1).pay(Party(1)))
    then(User(1).output("A party pays once its visit has ended"))


@example
def the_manager_sees_what_was_paid_each_day_and_each_month(w):
    """A payment counts on the day it was paid, card and cash together."""
    given(alley(
        Party(1, name="Hansen", lane=Lane(1), starts_at=datetime(2026, 11, 30, 17), ends_at=datetime(2026, 11, 30, 18),
              ended_at=datetime(2026, 11, 30, 18))[Payment(1, amount=40000, paid_at=datetime(2026, 11, 30, 18, 5))],
        Party(2, name="Berg", lane=Lane(1), starts_at=at(15), ends_at=at(16), ended_at=at(16))[
            Payment(2, amount=40000, method="cash", paid_at=at(16, 5))],
        Party(3, name="Lie", lane=Lane(2), shoes=1, **BOOKED, ended_at=at(18))))
    when(User(1).pay(Party(3), paid_at=at(18, 5)))
    then(Alley(1, earnings_by_day={"2026-11-30": 40000, "2026-12-18": 83000},
               earnings_by_month={"2026-11": 40000, "2026-12": 83000}))
