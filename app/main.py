"""The REST API the four apps call. Every write names its actor (``X-Actor: Device 20`` or
``X-Actor: User 1``) and runs one domain action; a refusal is a 409 carrying the domain's
message. Reads are the views in app/views.py. See docs/apps.md.

Run: ``uvicorn app.main:create_app --factory --timeout-graceful-shutdown 3`` (the open
event streams would otherwise hold a shutdown forever)."""
from __future__ import annotations

import asyncio
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import views
from app.store import Store
from domain.alley.models import Alley, Device, Lane, User
from domain.visits.models import Party, PaymentMethod
from object_cases import ObjectCasesError, Refused, World

ROOT = Path(__file__).resolve().parent.parent
ACTORS = {"Device": Device, "User": User}


# ---------------------------------------------------------------------- schemas
class CheckIn(BaseModel):
    name: str = Field(min_length=1)
    phone: str | None = None
    size: int = 1
    shoes: int = 0

class Booking(BaseModel):
    lane: int
    starts_at: datetime
    ends_at: datetime

class End(BaseModel):
    ended_at: datetime


class Prices(BaseModel):
    price_per_hour: int = Field(ge=0)
    shoe_price: int = Field(ge=0)


class Payment(BaseModel):
    method: PaymentMethod = PaymentMethod.card
    paid_at: datetime

class Names(BaseModel):
    names: list[str]

class Ball(BaseModel):
    standing: list[int]


def create_app(log_path: Path | None = None, config_path: Path | None = None) -> FastAPI:
    store = Store(log_path or Path(os.environ.get("BOWLING_LOG", ROOT / "data" / "log.jsonl")),
                  config_path or Path(os.environ.get("BOWLING_CONFIG", ROOT / "config" / "alley.json")))
    api = FastAPI(title="Bowling alley")

    def actor(world: World, header: str | None):
        kind, _, id_ = (header or "").partition(" ")
        if kind not in ACTORS or not id_.isdigit() or not world.has(ACTORS[kind], int(id_)):
            raise HTTPException(401, "X-Actor names no device or staff member: 'Device <id>' or 'User <id>'")
        return world.get(ACTORS[kind], int(id_))

    def find(world: World, cls: type, id_: int):
        if not world.has(cls, id_):
            raise HTTPException(404, f"No {cls.__name__} {id_}")
        return world.get(cls, id_)

    def lane_numbered(world: World, number: int) -> Lane:
        lane = next((l for l in world.all(Lane) if l.number == number), None)
        if lane is None:
            raise HTTPException(404, f"No lane {number}")
        return lane

    def act(header: str | None, change):
        def run(world: World):
            who = actor(world, header)
            try:
                return change(world, who)
            except Refused as refusal:
                raise HTTPException(409, str(refusal)) from None
            except ObjectCasesError as error:
                raise HTTPException(422, str(error)) from None
        return store.act(run)

    # ------------------------------------------------------------------ reads
    @api.get("/api/alley")
    def alley():
        return store.read(lambda w: {**views.alley(w), "devices": views.devices(w),
                                     "staff": [{"id": u.id, "name": u.name, "role": u.role.value} for u in w.all(User)]})

    @api.get("/api/alley/earnings")
    def earnings():
        return store.read(views.earnings)

    @api.get("/api/desk")
    def desk():
        return store.read(views.desk)

    @api.get("/api/lanes/{number}")
    def lane(number: int):
        return store.read(lambda w: views.lane(lane_numbered(w, number)))

    @api.get("/api/parties/{party_id}/quote")
    def quote(party_id: int, starts_at: datetime, ends_at: datetime):
        """What the party would owe for this booking: the domain's own charge, on a copy."""
        def view(w: World):
            p = find(w, Party, party_id)
            draft = Party(alley=w.all(Alley)[0], size=p.size, shoes=p.shoes, starts_at=starts_at, ends_at=ends_at)
            return {"half_hours": draft.half_hours, "lane_charge": draft.lane_charge,
                    "shoe_charge": draft.shoe_charge, "amount_due": draft.amount_due}
        return store.read(view)

    @api.get("/api/events")
    async def events():
        """Server-sent events: the store's version now, then again after every input that changed
        it, so a screen refetches what it shows; a comment every 15 s keeps the line open."""
        loop = asyncio.get_running_loop()
        changed = asyncio.Event()
        def wake():
            loop.call_soon_threadsafe(changed.set)

        async def stream():
            store.listeners.add(wake)
            try:
                yield f"data: {store.version}\n\n"
                while True:
                    try:
                        await asyncio.wait_for(changed.wait(), 15)
                    except asyncio.TimeoutError:
                        yield ": still here\n\n"
                        continue
                    changed.clear()
                    yield f"data: {store.version}\n\n"
            finally:
                store.listeners.discard(wake)
        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------------ writes
    @api.post("/api/parties", status_code=201)
    def check_in(body: CheckIn, x_actor: str | None = Header(None)):
        return act(x_actor, lambda w, who: views.party(w.create(who, Party(alley=w.all(Alley)[0], **body.model_dump()))))

    @api.post("/api/parties/{party_id}/assign")
    def assign(party_id: int, body: Booking, x_actor: str | None = Header(None)):
        def change(w, who):
            p = find(w, Party, party_id)
            Party.assign(p, w, who, lane=lane_numbered(w, body.lane), starts_at=body.starts_at, ends_at=body.ends_at)
            return views.party(p)
        return act(x_actor, change)

    @api.post("/api/parties/{party_id}/end")
    def end(party_id: int, body: End, x_actor: str | None = Header(None)):
        def change(w, who):
            p = find(w, Party, party_id)
            Party.end(p, w, who, ended_at=body.ended_at)
            return views.party(p)
        return act(x_actor, change)

    @api.post("/api/parties/{party_id}/pay")
    def pay(party_id: int, body: Payment, x_actor: str | None = Header(None)):
        def change(w, who):
            p = find(w, Party, party_id)
            Party.pay(p, w, who, method=body.method, paid_at=body.paid_at)
            return views.party(p)
        return act(x_actor, change)

    @api.post("/api/alley/prices")
    def prices(body: Prices, x_actor: str | None = Header(None)):
        def change(w, who):
            w.edit(who, w.all(Alley)[0], **body.model_dump())
            return views.alley(w)
        return act(x_actor, change)

    @api.post("/api/alley/lanes", status_code=201)
    def add_lane(x_actor: str | None = Header(None)):
        def change(w, who):
            a = w.all(Alley)[0]
            Alley.add_lane(a, w, who)
            return views.lane(max(a.lanes, key=lambda l: l.number))
        return act(x_actor, change)

    @api.post("/api/lanes/{number}/game")
    def start_game(number: int, body: Names, x_actor: str | None = Header(None)):
        def change(w, who):
            l = lane_numbered(w, number)
            if l.party is None:
                raise HTTPException(409, f"No party is on lane {number}")
            Party.start_game(l.party, w, who, names=", ".join(n.replace(",", " ") for n in body.names))
            return views.lane(l)
        return act(x_actor, change)

    @api.post("/api/lanes/{number}/bowl")
    def bowl(number: int, body: Ball, x_actor: str | None = Header(None)):
        def change(w, who):
            l = lane_numbered(w, number)
            Lane.bowl(l, w, who, standing=" ".join(str(n) for n in body.standing))
            return views.lane(l)
        return act(x_actor, change)

    # ------------------------------------------------------------------ the apps
    dist = ROOT / "gui" / "dist"
    if dist.exists():
        api.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @api.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            return FileResponse(dist / "index.html")

    return api
