"""The API end to end, as the four apps drive it: a visit from check-in to payment, a game
bowled by the pinsetter, refusals as 409s with the domain's message, and the state rebuilt
from the log on a restart."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import Store
from domain.alley.models import Alley, User

CONFIG = Path(__file__).resolve().parent.parent / "config" / "alley.json"


@pytest.fixture
def log(tmp_path):
    return tmp_path / "log.jsonl"


def client(log):
    return TestClient(create_app(log, CONFIG))


def devices(api):
    found = api.get("/api/alley").json()
    by = {(d["kind"], d["lane"]): d["id"] for d in found["devices"]}
    return by, next(s["id"] for s in found["staff"] if s["role"] == "desk")


def as_(kind, id_):
    return {"X-Actor": f"{kind} {id_}"}


def test_a_visit_from_check_in_to_payment_survives_a_restart(log):
    api = client(log)
    dev, staff = devices(api)
    desk, tablet = as_("User", staff), as_("Device", dev[("registration", None)])
    score, pinsetter = as_("Device", dev[("scoring", 3)]), as_("Device", dev[("pinsetter", 3)])

    party = api.post("/api/parties", json={"name": "Hansen", "phone": "98765432", "size": 1, "shoes": 1}, headers=tablet).json()
    assert party["status"] == "waiting"
    assert [p["name"] for p in api.get("/api/desk").json()["waiting"]] == ["Hansen"]

    quote = api.get(f"/api/parties/{party['id']}/quote", params={"starts_at": "2026-12-18T17:00", "ends_at": "2026-12-18T18:10"}).json()
    assert quote == {"half_hours": 3, "lane_charge": 60000, "shoe_charge": 3000, "amount_due": 63000}

    r = api.post(f"/api/parties/{party['id']}/assign", json={"lane": 3, "starts_at": "2026-12-18T17:00", "ends_at": "2026-12-18T18:10"}, headers=desk)
    assert r.json()["status"] == "bowling"

    lane = api.post("/api/lanes/3/game", json={"names": ["Kari"]}, headers=score).json()
    assert lane["game"]["standing"] == list(range(1, 11)) and lane["game"]["ball"] == 1

    lane = api.post("/api/lanes/3/bowl", json={"standing": [7, 10]}, headers=pinsetter).json()
    assert lane["game"]["standing"] == [7, 10] and lane["game"]["ball"] == 2

    r = api.post(f"/api/parties/{party['id']}/end", json={"ended_at": "2026-12-18T17:30"}, headers=desk)
    assert (r.status_code, r.json()["detail"]) == (409, "A game is still being bowled on the lane")

    for _ in range(11):   # an open 8 in frames 1 to 6
        lane = api.post("/api/lanes/3/bowl", json={"standing": [7, 10]}, headers=pinsetter).json()
    for _ in range(6):   # frames 7 to 9 and three in the tenth
        lane = api.post("/api/lanes/3/bowl", json={"standing": []}, headers=pinsetter).json()
    assert lane["game"] is None and lane["last_game"]["is_over"]
    assert lane["last_game"]["bowlers"][0]["score"] == 168
    assert lane["last_game"]["bowlers"][0]["totals"] == [8, 16, 24, 32, 40, 48, 78, 108, 138, 168]

    assert api.post(f"/api/parties/{party['id']}/end", json={"ended_at": "2026-12-18T18:05"}, headers=desk).json()["status"] == "finished"
    paid = api.post(f"/api/parties/{party['id']}/pay", json={"method": "cash", "paid_at": "2026-12-18T18:10"}, headers=desk).json()
    assert paid["status"] == "paid" and paid["paid"] == [{"amount": 63000, "method": "cash", "paid_at": "2026-12-18T18:10:00"}]
    assert api.get("/api/alley/earnings").json() == {"by_day": {"2026-12-18": 63000}, "by_month": {"2026-12": 63000}}

    restarted = client(log)
    assert restarted.get("/api/desk").json() == api.get("/api/desk").json()
    assert restarted.get("/api/alley/earnings").json() == api.get("/api/alley/earnings").json()
    assert restarted.get("/api/lanes/3").json()["is_free"] is True


def test_a_device_may_act_only_as_the_domain_allows(log):
    api = client(log)
    dev, staff = devices(api)
    tablet = as_("Device", dev[("registration", None)])
    party = api.post("/api/parties", json={"name": "Berg"}, headers=tablet).json()
    r = api.post(f"/api/parties/{party['id']}/assign", json={"lane": 1, "starts_at": "2026-12-18T17:00", "ends_at": "2026-12-18T18:00"}, headers=tablet)
    assert (r.status_code, r.json()["detail"]) == (409, "Only the desk assigns a lane")
    r = api.post("/api/lanes/1/bowl", json={"standing": []}, headers=as_("Device", dev[("pinsetter", 2)]))
    assert (r.status_code, r.json()["detail"]) == (409, "Only the lane's own pinsetter reports its pins")
    assert api.post("/api/parties", json={"name": "X"}).status_code == 401
    assert client(log).get("/api/desk").json() == api.get("/api/desk").json(), "refusals replay as refusals"


def test_the_manager_sets_prices_and_adds_lanes_and_the_desk_may_not(log):
    api = client(log)
    staff = api.get("/api/alley").json()["staff"]
    desk, boss = (as_("User", next(s["id"] for s in staff if s["role"] == r)) for r in ("desk", "manager"))
    r = api.post("/api/alley/prices", json={"price_per_hour": 1, "shoe_price": 1}, headers=desk)
    assert (r.status_code, r.json()["detail"]) == (409, "Only a manager changes the prices")
    assert api.post("/api/alley/prices", json={"price_per_hour": 45000, "shoe_price": 3500}, headers=boss).json()["price_per_hour"] == 45000
    assert api.post("/api/alley/lanes", headers=desk).status_code == 409
    assert api.post("/api/alley/lanes", headers=boss).json()["number"] == 9
    found = client(log).get("/api/alley").json()
    assert (found["price_per_hour"], {d["lane"] for d in found["devices"] if d["kind"] == "pinsetter"}) == (45000, set(range(1, 10)))


def test_a_write_wakes_the_listening_screens_and_a_read_does_not(log):
    store = Store(log, CONFIG)
    heard = []
    store.listeners.add(lambda: heard.append(store.version))
    before = store.version
    store.read(lambda w: None)
    assert heard == []
    store.act(lambda w: w.edit(next(u for u in w.all(User) if u.role.value == "manager"), w.all(Alley)[0], shoe_price=40))
    assert heard == [store.version] and store.version > before
