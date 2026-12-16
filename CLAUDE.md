# Claude Instructions

**[docs/process.md](docs/process.md) is the source of truth for how we build this system.** The
apps and open questions: [docs/apps.md](docs/apps.md). Architecture follows `objectgeneration/crm`. Class diagram: [docs/class-diagram.md](docs/class-diagram.md).

## Skills

- **object-cases-example** (`.claude/skills/object-cases-example/SKILL.md`) — write one example.
- **object-cases-behaviour-change** (`.claude/skills/object-cases-behaviour-change/SKILL.md`) — the loop a behaviour change goes through.

## Hard rules

### Answer concisely
Give the conclusion, not the reasoning. Tables/lists over prose.

### Never write code from assumptions
Only implement what a spec describes: the domain program (`domain/<package>/models.py` +
`examples.py`) and `docs/*.md` for what it doesn't hold (apps, screens, hardware). If no spec
describes a feature, field or behaviour, do not add it — surface the gap (add it to the open
questions in docs/apps.md). When in doubt, ask.

### The spec's examples are code, and only code
`domain/<package>/examples.py` holds every Given/When/Then example, written with `object_cases/`
in the vocabulary of `domain/`: a given stores what is persisted (never a `@derive` or lifecycle
value), a when is what a `User` or `Device` does, a then states facts read off the real classes;
each runs as a test (`tests/test_object_cases_examples.py`). A new behaviour starts as a new
example that fails. No markdown page copies an example.

### Object-oriented domain logic
A rule about an entity is a method, `@derive` or precondition on that entity or its aggregate
root, not a free function. Free functions only for cross-cutting utilities (`pins()`) and actions
declared on another package's class (`@action(on=Lane)`).

### Domain / app separation
Domain classes hold no HTTP, framework or device-protocol code. The apps call domain actions and
show their refusals.

### TDD loop
1. Write a failing example; run it — it must fail.
2. Implement in the domain until it passes.
3. Run the full suite (`python -m pytest`) and `python -m object_cases check` on changed models.
4. In the cloud: commit and push. Locally: leave it to the user.

### Version control
In the cloud: commit and push without asking, then ask the user whether to create a PR. Locally: never commit or push; the user does it. Commit in small, green increments; messages state the behaviour
or fix, not the mechanics.

## Ambiguous words
- **game** — one bowler's ten frames, or the whole party's round (`Game` is the latter: all bowlers).
- **roll / ball** — one delivery (`Roll`).
- **frame** — up to two balls (three in the tenth).
