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

## Run

```bash
./start.sh
```

It creates `.venv` (Python 3.12+) and builds the GUI if they are missing, then starts the server;
`PORT=9000 ./start.sh` picks another port, and extra arguments go to uvicorn (`./start.sh --reload`).
After changing the GUI, rebuild it with `cd gui && npm run build`.

By hand:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd gui && npm install && npm run build && cd ..
.venv/bin/uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

Then open http://localhost:8000/ — it links the four apps. State is kept in `data/log.jsonl`
(delete it to start over); the alley's lanes and prices are in `config/alley.json`.

For GUI work, `cd gui && npm run dev` serves the apps on :8080 with `/api` proxied to :8000.

## Test

```bash
.venv/bin/pytest
```

```bash
cd gui && npm test && npm run typecheck
```
