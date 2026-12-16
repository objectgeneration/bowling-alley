# Bowling alley

Software for a bowling alley: four apps over one domain.

1. **Registration** — tablet where a party checks in (name, phone, how many bowl, pairs of shoes).
2. **Desk** — staff book lanes for a period and take payment at the end (per started half hour + shoes).
3. **Pinsetter** — reports which pins are standing after each ball; is told the next rack and ball.
4. **Scoring** — at each lane: bowlers type their names, see whose turn it is and the scores.

The domain is an [Object Cases](object_cases/README.md) program, on the architecture of
`objectgeneration/crm`: `domain/<package>/models.py` + `examples.py` are the spec, the tests and
the implementation. Start with [docs/apps.md](docs/apps.md) (the apps, the flow, open questions)
and [docs/process.md](docs/process.md).

```bash
pip install -r requirements.txt
```

```bash
python -m pytest
```
