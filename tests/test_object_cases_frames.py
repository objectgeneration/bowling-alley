"""The drawing of the examples a branch changed (object_cases/frames.py): which examples it
picks, and what it marks in a frame."""
import importlib
from types import SimpleNamespace

from domain.alley.models import Alley, Lane, User
from domain.visits.models import Party
from object_cases.examples import example, examples_of, given, run, then, when
from object_cases.frames import Changes, behaviour_changes, compare, frames_of, page

visits = importlib.import_module("domain.visits.examples")
OLD = '''
@example
def kept(w):
    pass


@example
def edited(w):
    pass


@example
def gone(w):
    pass


def helper():
    pass
'''


def test_an_example_is_added_edited_or_removed_by_its_source_on_the_base():
    def Ex(name):
        return SimpleNamespace(fn=SimpleNamespace(__name__=name))
    now = OLD.replace("def edited(w):\n    pass", "def edited(w):\n    return 1").replace("def gone", "def new")
    changes = Changes()
    compare(changes, [Ex("kept"), Ex("edited"), Ex("new")], now, OLD)
    assert ([e.fn.__name__ for e in changes.added], [e.fn.__name__ for e in changes.edited], changes.removed) == \
        (["new"], ["edited"], ["Gone"])


@example
def a_red_example(w):
    given(Alley(1, price_per_hour=40000)[Lane(1, number=1), User(1, name="Ola"),
                                         Party(1, name="Hansen", lane=Lane(1), starts_at="2026-12-18T17:00",
                                               ends_at="2026-12-18T18:00")])
    when(User(1).end(Party(1), ended_at="2026-12-18T18:00"))
    then(Party(1, status="finished", amount_due=1))
    when(User(1).pay(Party(1), paid_at="2026-12-18T18:05"))


def test_a_red_example_is_drawn_to_its_failing_step_with_the_stated_value_over_todays():
    ex = next(e for e in examples_of(importlib.import_module(__name__)) if e.title == "A red example")
    result = run(ex)
    frames = frames_of(result)
    assert [f.kind for f in frames] == ["given", "when"], "stops at the failing when"
    html = page(Changes(added=[ex]), {ex.title: result}, "t")
    assert "<td>1<del>40000</del></td>" in html and "class='tag red'" in html
    text = behaviour_changes(Changes(added=[ex]), {ex.title: result}, None, markdown=True)
    assert "**Red:** then(Party(1, status=\"finished\", amount_due=1)): amount_due is 40000, not 1" in text


def test_each_when_is_a_diff_of_only_what_it_changed():
    ex = next(e for e in examples_of(visits) if e.title == "The party pays for its booked half hours and its shoes")
    result = run(ex)
    text = behaviour_changes(Changes(edited=[ex]), {ex.title: result}, "https://example.invalid/a", markdown=True)
    assert "Drawing: https://example.invalid/a" in text
    assert "- Party 1  status=finished\n+ Party 1  status=paid\n" in text
    assert "+ Payment 1  amount=69000  method=cash  paid_at=2026-12-18T18:10:00" in text
