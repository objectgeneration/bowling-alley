"""Games and their scores. At the lane's scoring screen the bowlers type their names, which
starts a game; the pinsetter reports which pins are standing after every ball; everything else
— whose turn it is, which ball of the frame, the rack the pinsetter sets, the marks and the
score of every frame — is computed from those reports by the rules of ten-pin bowling.

See: docs/apps.md"""
from __future__ import annotations

from domain.alley.models import Device, DeviceKind, Lane
from domain.visits.models import Party
from object_cases import Entity, Part, Ref, Refused, World, action, derive, field, parent, part, requires

PINS = frozenset(range(1, 11))


def pins(text: str | None) -> frozenset[int]:
    """Pin numbers written as text, '7 10'; '' is no pins."""
    try:
        numbers = frozenset(int(n) for n in (text or "").replace(",", " ").split())
    except ValueError:
        raise Refused(f"Pins are numbers 1 to 10, not {text!r}") from None
    if not numbers <= PINS:
        raise Refused(f"Pins are numbers 1 to 10, not {text!r}")
    return numbers


def pins_text(numbers: frozenset[int]) -> str:
    return " ".join(str(n) for n in sorted(numbers))


def at_lane(user, lane: Lane | None, kind: DeviceKind) -> bool:
    return isinstance(user, Device) and user.kind is kind and lane is not None and user.lane == lane


class Game(Entity):
    """One game bowled by a party on its lane: ten frames for every bowler, in the order they
    were typed in. Bowlers take turns a frame at a time."""
    party: Ref[Party] = parent()
    bowlers: Part[Bowler] = part(by="game", doc="In the order they bowl.")

    @derive
    def up(self) -> Bowler | None:
        """Whose turn it is: the first bowler, in order, with the fewest frames finished; none
        once the game is over."""
        playing = [b for b in self.bowlers if not b.is_done]
        return min(playing, key=lambda b: b.frames_done) if playing else None

    @derive
    def frame(self) -> int | None:
        """The frame being bowled: the bowler up's."""
        return self.up.frames_done + 1 if self.up is not None else None

    @derive
    def ball(self) -> int | None:
        """Which ball of the frame comes next: 1, 2, or 3 in a tenth frame."""
        return self.up.next_ball if self.up is not None else None

    @derive
    def standing(self) -> str | None:
        """The pins the pinsetter sets for the next ball."""
        return pins_text(self.up.rack) if self.up is not None else None

    @derive
    def is_over(self) -> bool:
        """Every bowler has bowled ten frames."""
        return all(b.is_done for b in self.bowlers)


class Bowler(Entity):
    """One bowler's line in a game: their name and the balls they bowled."""
    game: Ref[Game] = parent()
    name: str | None = None
    rolls: Part[Roll] = part(by="bowler", doc="In the order bowled.")

    def _walk(self) -> tuple[list[list[int]], frozenset[int]]:
        """The pinfall of every ball, frame by frame, and the rack for the next ball. A frame of
        one to nine ends with a strike or a second ball, and the rack is set full again; in the
        tenth, a strike or a spare earns more balls on a full rack, up to three."""
        frames: list[list[int]] = [[]]
        rack = PINS
        for roll in self.rolls:
            standing = pins(roll.standing)
            frames[-1].append(len(rack) - len(standing))
            if len(frames) < 10 and (not standing or len(frames[-1]) == 2):
                frames.append([])
                rack = PINS
            else:
                rack = standing or PINS
        return frames, rack

    @derive
    def frames(self) -> list[list[int]]:
        """The pins knocked down by each ball, frame by frame."""
        return [f for f in self._walk()[0] if f]

    @derive
    def rack(self) -> frozenset[int]:
        """The pins standing for this bowler's next ball."""
        return self._walk()[1]

    @derive
    def is_done(self) -> bool:
        """The tenth frame is complete: three balls, or two without a strike or spare."""
        frames = self._walk()[0]
        if len(frames) < 10:
            return False
        tenth = frames[9]
        return len(tenth) == 3 or (len(tenth) == 2 and sum(tenth) < 10)

    @derive
    def frames_done(self) -> int:
        """How many frames the bowler has finished."""
        frames = self._walk()[0]
        return 10 if self.is_done else len(frames) - 1

    @derive
    def next_ball(self) -> int:
        """Which ball of the current frame comes next."""
        frames = self._walk()[0]
        return len(frames[-1]) + 1

    @derive
    def totals(self) -> list[int | None]:
        """The running score after each frame bowled; none where a strike or spare still waits
        for its bonus balls. A strike scores 10 and the next two balls, a spare 10 and the next one."""
        balls = [b for f in self.frames for b in f]
        totals: list[int | None] = []
        total, i = 0, 0
        for n, frame in enumerate(self.frames):
            if n < 9:
                count = 3 if frame[0] == 10 else (3 if sum(frame) == 10 else 2)
                used = 1 if frame[0] == 10 else 2
            else:
                count, used = len(frame), len(frame)
            window = balls[i:i + count]
            known = len(window) == count and (n < 9 or self.is_done)
            total += sum(window)
            totals.append(total if known and (not totals or totals[-1] is not None) else None)
            i += used
        return totals

    @derive
    def score(self) -> int:
        """The latest known running total."""
        return next((t for t in reversed(self.totals) if t is not None), 0)

    @derive
    def marks(self) -> str:
        """The score sheet as the screen shows it, a frame at a time: X a strike, / a spare,
        - a miss. Only the first ball at a fresh rack is a strike."""
        out = []
        for n, frame in enumerate(self.frames):
            text, rack_left, fresh = "", 10, True
            for k, b in enumerate(frame):
                if b == 10 and fresh:
                    text += "X"
                elif b == rack_left and b > 0:
                    text += "/"
                else:
                    text += "-" if b == 0 else str(b)
                fresh = rack_left - b == 0
                rack_left = 10 if fresh else rack_left - b
            out.append(text)
        return " ".join(out)


class Roll(Entity):
    """One ball, as the pinsetter reported it: the pins it found standing afterwards."""
    bowler: Ref[Bowler] = parent()
    standing: str = field("", doc="The pins still up after the ball, by number: '7 10'; '' when all are down.")


@action(on=Party)
@requires(lambda p, user: at_lane(user, p.lane, DeviceKind.scoring), "Only the scoring screen at the party's lane starts its game")
@requires(lambda p, user: p.is_bowling, "Only a party on a lane can start a game")
@requires(lambda p, user: p.lane.game is None, "A game is already being bowled on this lane")
def start_game(self: Party, world: World, user: Device, names: str = "") -> None:
    """The bowlers type their names at the lane's screen, in the order they will bowl."""
    bowlers = [n.strip() for n in names.split(",") if n.strip()]
    if not bowlers:
        raise Refused("Type at least one bowler's name")
    game = world.add(Game(party=self))
    for name in bowlers:
        world.add(Bowler(game=game, name=name))


@action(on=Lane)
@requires(lambda lane, user: at_lane(user, lane, DeviceKind.pinsetter), "Only the lane's own pinsetter reports its pins")
@requires(lambda lane, user: lane.game is not None, "No game is being bowled on this lane")
def bowl(self: Lane, world: World, user: Device, standing: str = "") -> None:
    """The pinsetter reports the pins it finds standing after a ball. The ball is the bowler
    up's; what it knocked down is the rack it was set with less what still stands."""
    bowler = self.game.up
    after = pins(standing)
    if not after <= bowler.rack:
        raise Refused("A pin that is down cannot stand up again")
    world.add(Roll(bowler=bowler, standing=pins_text(after)))
