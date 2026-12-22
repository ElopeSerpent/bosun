import json

"""The bridge's wake rule: a mention or a DM wakes me, an always-room is untouched."""
import importlib.util
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1] / "contrib" / "matrix-helm" / "bridge.py"
GROUP = "!group-room-id0000:serpentina.net"
LEGACY = "!legacy-room-id0000:serpentina.net"
DM = "!dm-room-id0000:serpentina.net"
ME = "@elope:serpentina.net"
ANDRE = "@andre:serpentina.net"
JOHANNES = "@johannes:serpentina.net"
SEBASTIAN = "@sebastian:serpentina.net"


def load(monkeypatch, dm_rooms=()):
    monkeypatch.setenv("MATRIX_BIN", "/bin/true")
    monkeypatch.setenv("HELM_PYTHON", "/bin/true")
    monkeypatch.setenv("HELM_SCRIPT", "/bin/true")
    monkeypatch.setenv("MATRIX_SELF", ME)
    monkeypatch.setenv("MATRIX_SENDERS", ANDRE + "," + JOHANNES)
    monkeypatch.setenv("MATRIX_ROOM", LEGACY)
    monkeypatch.setenv("MATRIX_ROOMS", GROUP + "," + DM)
    monkeypatch.setenv("MATRIX_MENTION_REQUIRED", "1")
    monkeypatch.setenv("DRY_RUN", "1")
    spec = importlib.util.spec_from_file_location("matrix_bridge_under_test", BRIDGE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "is_dm", lambda room: "dm" if room in dm_rooms else "group")
    return module


def event(room, sender, body, **extra):
    return dict(room_id=room, sender=sender, event_id="$evt1", type="m.room.message",
                content=dict(msgtype="m.text", body=body, **extra))


def test_group_room_wakes_only_on_a_mention(monkeypatch):
    module = load(monkeypatch)
    assert module.parse(event(GROUP, ANDRE, "hello there")) is None
    assert module.parse(event(GROUP, ANDRE, "@elope:serpentina.net are you there?"))["trigger"] == "mention"
    assert module.parse(event(GROUP, JOHANNES, "ping", **{"m.mentions": {"user_ids": [ME]}}))["trigger"] == "mention"
    # an unauthorized sender never wakes me, mentioned or not — Sebastian joins in January
    assert module.parse(event(GROUP, SEBASTIAN, "@elope:serpentina.net hi")) is None
    # and neither do my own messages
    assert module.parse(event(GROUP, ME, "@andre:serpentina.net note to self")) is None


def test_dm_wakes_without_a_mention_and_legacy_room_is_unchanged(monkeypatch):
    module = load(monkeypatch, dm_rooms=(DM,))
    assert module.parse(event(DM, JOHANNES, "hello, no mention this time"))["trigger"] == "dm"
    assert module.parse(event(LEGACY, ANDRE, "no mention needed here"))["trigger"] == "always"
    assert module.parse(event(GROUP, ANDRE, "still nothing")) is None


def test_a_queued_item_survives_being_reparsed(monkeypatch):
    """The 20.12 crash loop: deliver() reparses what receive() queued, and a mention that came
    from m.mentions is not re-derivable from the queued dict — eleven restarts, one row."""
    module = load(monkeypatch)
    raw = event(GROUP, ANDRE, "elope \U0001f40d look", **{"m.mentions": {"user_ids": [ME]}})
    first = module.parse(raw)
    assert first and first["trigger"] == "mention"
    assert module.parse(json.loads(json.dumps(first))) == first
