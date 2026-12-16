# Process

Taken from crm (`docs/process.md` there). **The user** owns specification, design decisions and
manual/visual verification. **Claude** turns specs into examples, tests and code, and keeps the
suite green.

```
Build:  Objects ─▶ Behaviour ─▶ UX ─▶ Design ─▶ Tests ─▶ Implementation ─▶ Manual testing
Ship:   PR ─▶ Merge ─▶ Deploy
```

**Where the spec lives.** The domain is an Object Cases program ([object_cases/README.md](../object_cases/README.md)):
`domain/<package>/models.py` (objects, fields, relations, lifecycles, who may do what, every rule
and its refusal) and `domain/<package>/examples.py` (given/when/then examples, each a test). It is
the spec, the tests and the implementation in one. Prose in `docs/` keeps only what code cannot
say: purpose, the apps and their screens, processes outside the system, open questions.

| Package | Objects | App(s) |
|---|---|---|
| `domain/alley` | Alley, Lane, User (staff), Device | all: who acts |
| `domain/visits` | Party, Payment | Registration, Desk |
| `domain/scoring` | Game, Bowler, Roll | Scoring, Pinsetter |

## Objects
Each object is defined once, as an `Entity` class. Decide every relation deliberately:
containment (`parent()` / `Part[...]`) or reference (`ref()`).

## Behaviour
A behaviour change starts as a new or edited `@example` that fails, before the implementation.
Examples state what the actor does and what results — never HTTP. Every value in a then traces
back to a given or a when.

## Tests
`tests/test_object_cases_examples.py` runs every example of every package in `domain.PACKAGES`.
Other tests pin only what the domain does not hold: `tests/test_api.py` (routes, refusals as 409s,
the log replayed on restart) and `gui/src/**/*.test.ts(x)` (components).

```bash
python -m pytest
```

```bash
python -m object_cases check domain/scoring/models.py
```

```bash
python -m object_cases frames domain/*/examples.py --base origin/main
```

That draws the examples the branch added or edited, step by step, into `frames/`: `index.html`
for the reader (published as a private artifact; `--artifact <url>` links it) and
`behaviour-changes.md` / `.txt` for the PR and the commit message.

## Version control
Commit in small green increments; messages state the behaviour, not the mechanics.
