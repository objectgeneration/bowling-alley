"""Starting a game at the lane's screen, the pinsetter's reports, and the scores computed
from them."""
from datetime import datetime

from object_cases import example, given, then, when

from domain.alley.models import Alley, Device, Lane
from domain.visits.models import Party
from .models import *


def lane_1(*games, **party):
    """Lane 1 with its scoring screen (20) and pinsetter (21), and the Hansens bowling on it."""
    return Alley(1, name="Strike AS")[
        Lane(1, number=1), Lane(2, number=2),
        Device(20, kind="scoring", lane=Lane(1)),
        Device(21, kind="pinsetter", lane=Lane(1)),
        Device(22, kind="pinsetter", lane=Lane(2)),
        Party(1, name="Hansen", size=2, lane=Lane(1), **BOOKED, **party)[*games]]


BOOKED = dict(starts_at=datetime(2026, 12, 18, 17), ends_at=datetime(2026, 12, 18, 18))


def rolls(*standing):
    """A bowler's balls, as the pinsetter reported each: the pins left standing."""
    return [Roll(n, standing=s) for n, s in enumerate(standing, 1)]


@example
def the_bowlers_type_their_names_and_the_first_is_up(w):
    """The order typed is the order they bowl. The pinsetter sets a full rack for the first ball."""
    given(lane_1())
    when(Device(20).start_game(Party(1), names="Kari, Per"))
    then(Party(1)[Game(1, up=Bowler(1), frame=1, ball=1, standing="1 2 3 4 5 6 7 8 9 10", is_over=False)[
        Bowler(1, name="Kari"), Bowler(2, name="Per")]])
    then(Device(21, standing="1 2 3 4 5 6 7 8 9 10", ball=1))


@example
def a_screen_starts_games_only_for_its_own_lane(w):
    given(lane_1(), Party(2, alley=Alley(1), name="Berg", lane=Lane(2), **BOOKED))
    when(Device(20).start_game(Party(2), names="Anne"))
    then(Device(20).output("Only the scoring screen at the party's lane starts its game"))


@example
def the_pinsetter_reports_what_is_standing_and_the_second_ball_gets_what_is_left(w):
    """Kari leaves the 7 and 10: the pinsetter sets just those for her second ball. She makes
    neither, so the frame is an open 8 and Per is up on a full rack."""
    given(lane_1(Game(1)[Bowler(1, name="Kari"), Bowler(2, name="Per")]))
    when(Device(21).bowl(Lane(1), standing="7 10"))
    then(Game(1, frame=1, ball=2, standing="7 10"), Device(21, ball=2, standing="7 10"))
    when(Device(21).bowl(Lane(1), standing="7 10"))
    then(Bowler(1, frames=[[8, 0]], totals=[8], marks="8-", frames_done=1))
    then(Game(1, up=Bowler(2), frame=1, ball=1, standing="1 2 3 4 5 6 7 8 9 10"))


@example
def a_pin_that_is_down_cannot_stand_up_again(w):
    """A report that contradicts the rack is refused and recorded nowhere."""
    given(lane_1(Game(1)[Bowler(1, name="Kari")[*rolls("7 10")]]))
    when(Device(21).bowl(Lane(1), standing="6 7 10"))
    then(Device(21).output("A pin that is down cannot stand up again"))
    then(Bowler(1, frames=[[8]]))


@example
def only_the_lanes_own_pinsetter_reports_its_pins(w):
    given(lane_1(Game(1)[Bowler(1, name="Kari")]))
    when(Device(22).bowl(Lane(1), standing=""))
    then(Device(22).output("Only the lane's own pinsetter reports its pins"))


@example
def a_strike_waits_for_the_next_two_balls(w):
    """A strike ends the frame at once and scores 10 plus the next two balls, so its total is
    unknown until they are bowled. A spare scores 10 plus the next ball."""
    given(lane_1(Game(1)[Bowler(1, name="Kari")]))
    when(Device(21).bowl(Lane(1), standing=""))
    then(Bowler(1, marks="X", totals=[None], score=0))
    when(Device(21).bowl(Lane(1), standing="10"))
    when(Device(21).bowl(Lane(1), standing=""))
    then(Bowler(1, marks="X 9/", totals=[20, None], score=20))
    when(Device(21).bowl(Lane(1), standing="1 2 3 4 5 6 7"))
    then(Bowler(1, marks="X 9/ 3", totals=[20, 33, None], score=33))


@example
def all_ten_on_the_second_ball_is_a_spare(w):
    """Only the first ball at a full rack is a strike; after a gutter ball, knocking down all ten
    is a spare."""
    given(lane_1(Game(1)[Bowler(1, name="Kari")]))
    when(Device(21).bowl(Lane(1), standing="1 2 3 4 5 6 7 8 9 10"))
    when(Device(21).bowl(Lane(1), standing=""))
    then(Bowler(1, marks="-/", totals=[None]))


@example
def a_perfect_game_is_300(w):
    """Twelve strikes: one in each of the first nine frames and three in the tenth, where a
    strike earns a full rack for each extra ball."""
    given(lane_1(Game(1)[Bowler(1, name="Kari")[*rolls(*[""] * 11)]]))
    then(Game(1, frame=10, ball=3, standing="1 2 3 4 5 6 7 8 9 10"))
    when(Device(21).bowl(Lane(1), standing=""))
    then(Bowler(1, score=300, is_done=True, marks="X X X X X X X X X XXX"), Game(1, is_over=True))
    then(Lane(1, game=None))
    when(Device(21).bowl(Lane(1), standing=""))
    then(Device(21).output("No game is being bowled on this lane"))


@example
def an_open_tenth_frame_ends_the_game_after_two_balls(w):
    """Without a strike or spare in the tenth there is no third ball."""
    given(lane_1(Game(1)[Bowler(1, name="Kari")[*rolls(*["7 10", "7 10"] * 9, "7 10")]]))
    when(Device(21).bowl(Lane(1), standing="10"))
    then(Bowler(1, is_done=True, score=81, marks="8- 8- 8- 8- 8- 8- 8- 8- 8- 81", totals=[8, 16, 24, 32, 40, 48, 56, 64, 72, 81]))
