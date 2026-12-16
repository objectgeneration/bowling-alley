"""The bowling alley itself: its lanes, the staff who run the desk, and the devices that act
on their own — the registration tablet at the entrance, a scoring screen at each lane and the
pinsetter behind it. Every action in the domain is done by a User or a Device, and every
precondition reads which one it is and, for a lane's devices, which lane it stands at.

See: docs/apps.md"""
from __future__ import annotations

import enum

from object_cases import Entity, Part, Ref, World, action, derive, field, guard, invariant, parent, part, ref, requires


class DeviceKind(str, enum.Enum):
    """What a device is, which decides what it may do."""
    registration = "registration"  # the tablet at the entrance where a party checks in
    scoring = "scoring"            # the screen at a lane where bowlers type their names and see the scores
    pinsetter = "pinsetter"        # the machine behind a lane that reports which pins are standing


class StaffRole(str, enum.Enum):
    """What a member of staff may do."""
    desk = "desk"        # books lanes, ends visits, takes payment
    manager = "manager"  # all the desk does, and sets the prices and the lanes


def is_manager(user) -> bool:
    return isinstance(user, User) and user.role is StaffRole.manager


class Alley(Entity):
    """The bowling alley: one business, its lanes and its prices."""
    name: str | None = None
    price_per_hour: int = field(0, doc="What a lane costs for an hour, in øre; charged per started half hour.")
    shoe_price: int = field(0, doc="What one pair of rental shoes costs for a visit, in øre.")
    lanes: Part[Lane] = part(by="alley")

    @derive
    def payments(self) -> list[Payment]:
        """Every payment taken at the alley: those of every party ever on its lanes."""
        return [pay for lane in self.lanes for party in lane.parties for pay in party.payments]

    @derive
    def earnings_by_day(self) -> dict[str, int]:
        """What was paid on each day, by the day it was paid ("2026-12-18"), in øre."""
        return self._earnings("%Y-%m-%d")

    @derive
    def earnings_by_month(self) -> dict[str, int]:
        """What was paid in each month, by the month it was paid ("2026-12"), in øre."""
        return self._earnings("%Y-%m")

    def _earnings(self, period: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for pay in sorted(self.payments, key=lambda p: p.paid_at):
            key = pay.paid_at.strftime(period)
            totals[key] = totals.get(key, 0) + pay.amount
        return totals

    edit = guard((lambda a, user: is_manager(user), "Only a manager changes the prices"))

    @action
    @requires(lambda a, user: is_manager(user), "Only a manager adds a lane")
    def add_lane(self, world: World, user: User) -> None:
        """A new lane, numbered after the highest, with a scoring screen and a pinsetter at it."""
        lane = world.add(Lane(alley=self, number=max((l.number or 0 for l in self.lanes), default=0) + 1))
        world.add(Device(alley=self, kind=DeviceKind.scoring, lane=lane))
        world.add(Device(alley=self, kind=DeviceKind.pinsetter, lane=lane))


class Lane(Entity):
    """A lane, known by its number. The desk books it to a party for a period; the party
    bowls on it until the desk ends its visit; one party at a time."""
    alley: Ref[Alley] = parent()
    number: int | None = None
    parties: Part[Party] = part(by="lane", doc="Every party ever assigned to the lane; the one bowling now is `party`.")

    @derive
    def party(self) -> Party | None:
        """The party bowling on the lane now, if any."""
        return next((p for p in self.parties if p.is_bowling), None)

    @derive
    def is_free(self) -> bool:
        """Whether the desk may assign a party to the lane."""
        return self.party is None

    @derive
    def game(self) -> Game | None:
        """The game being bowled on the lane now: the bowling party's latest game, until it is over."""
        party = self.party
        game = party.games[-1] if party is not None and party.games else None
        return game if game is not None and not game.is_over else None


class User(Entity):
    """A member of staff: at the desk, or a manager."""
    alley: Ref[Alley] = parent()
    name: str | None = None
    role: StaffRole = StaffRole.desk


class Device(Entity):
    """A tablet or machine that acts on its own. A scoring screen and a pinsetter belong to a
    lane and act only on that lane."""
    alley: Ref[Alley] = parent()
    kind: DeviceKind = DeviceKind.registration
    lane: Ref[Lane] | None = ref(doc="The lane a scoring screen or pinsetter stands at.")

    @invariant("A scoring screen or pinsetter stands at a lane", unless=lambda d: d.kind is DeviceKind.registration)
    def has_lane(self) -> bool:
        return self.lane is not None

    @derive
    def standing(self) -> str | None:
        """What a pinsetter shows: the pins up for the next ball of the game on its lane, by
        number; none when no game is being bowled there."""
        game = self.lane.game if self.lane is not None else None
        return game.standing if game is not None else None

    @derive
    def ball(self) -> int | None:
        """Which ball of the frame comes next on the device's lane: 1, 2, or 3 in a tenth frame."""
        game = self.lane.game if self.lane is not None else None
        return game.ball if game is not None else None


import domain.visits.models  # noqa: E402,F401  Party (and through it Game), resolved by name when wired
