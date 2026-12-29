import json
import urllib.error
import urllib.request

import pytest

from proving_ground.hub import KEY, Hub


@pytest.fixture
def hub(tmp_path):
    (tmp_path / "house.toml").write_text(
        '[[device]]\nid = "desk"\nkind = "light"\n[[device]]\nid = "ac"\nkind = "ac"\n'
    )
    hub = Hub(tmp_path / "house.toml")
    yield hub
    hub.close()


def ask(hub, path, body=None, key=KEY):
    content = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{hub.port}{path}", content, {"Authorization": f"Bearer {key}"}
    )
    with urllib.request.urlopen(request, timeout=5) as answer:
        return json.load(answer)


def test_a_lamp_obeys_once(hub):
    order = {"entity_id": ["light.desk"]}
    assert [each["state"] for each in ask(hub, "/api/services/light/turn_off", order)] == ["off"]
    assert ask(hub, "/api/services/light/turn_off", order) == []
    assert {each["entity_id"]: each["state"] for each in ask(hub, "/api/states")} == {
        "light.desk": "off",
        "climate.ac": "on",
    }
    assert len(hub.orders) == 2


def test_a_deaf_home_takes_the_order_and_nothing_changes(hub):
    hub.is_deaf = True
    assert ask(hub, "/api/services/light/turn_off", {"entity_id": "light.desk"}) == []
    assert (hub.states["light.desk"], len(hub.orders)) == ("on", 1)


def test_without_the_key_nothing_is_told(hub):
    with pytest.raises(urllib.error.HTTPError):
        ask(hub, "/api/states", key="wrong")
