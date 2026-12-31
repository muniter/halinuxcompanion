import asyncio
from collections import OrderedDict
from unittest.mock import AsyncMock
from types import SimpleNamespace

from dbus_next.errors import DBusError
import pytest

from halinuxcompanion.notifier import Notifier


class RequestStub:
    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload


def make_notifier():
    notifier = Notifier()
    notifier.push_token = "synthetic-test-token"
    notifier.commands = {}
    notifier.history = OrderedDict((x, {}) for x in range(-1, -21, -1))
    notifier.tagtoid = {}
    notifier.interface = SimpleNamespace(
        call_notify=AsyncMock(side_effect=[42, 43, 44]),
        call_close_notification=AsyncMock(),
    )
    notifier.ha_event_trigger = AsyncMock()
    return notifier


async def receive(notifier, message, data=None, token="synthetic-test-token"):
    payload = {"push_token": token, "message": message}
    if data is not None:
        payload["data"] = data
    result = await notifier.on_ha_notification(RequestStub(payload))
    # Let the scheduled coroutine run; the mock D-Bus calls complete without I/O.
    await asyncio.sleep(0)
    return result


@pytest.mark.asyncio
async def test_clear_notification_closes_only_matching_tag_without_notifying():
    notifier = make_notifier()
    assert (await receive(notifier, "First synthetic notification", {"tag": "first"})).status == 201
    assert (await receive(notifier, "Second synthetic notification", {"tag": "second"})).status == 201
    result = await receive(notifier, "clear_notification", {"tag": "first"})

    assert result.status == 201
    notifier.interface.call_close_notification.assert_awaited_once_with(42)
    assert notifier.interface.call_notify.await_count == 2
    assert notifier.tagtoid == {"second": 43}

    # The normal NotificationClosed signal still reports the original message.
    await notifier.on_close(42, 3)
    await asyncio.sleep(0)
    original = notifier.ha_event_trigger.await_args.kwargs["notification"]
    assert original["message"] == "First synthetic notification"


@pytest.mark.asyncio
async def test_clear_notification_unknown_missing_and_repeated_tags_are_noops():
    notifier = make_notifier()
    await receive(notifier, "Synthetic notification", {"tag": "first"})

    for data in ({"tag": "unknown"}, {}, None, {"tag": ""}, {"tag": []}):
        assert (await receive(notifier, "clear_notification", data)).status == 201
    notifier.interface.call_close_notification.assert_not_awaited()
    assert notifier.interface.call_notify.await_count == 1

    await receive(notifier, "clear_notification", {"tag": "first"})
    await receive(notifier, "clear_notification", {"tag": "first"})
    notifier.interface.call_close_notification.assert_awaited_once_with(42)
    assert notifier.interface.call_notify.await_count == 1


@pytest.mark.asyncio
async def test_expired_notification_tag_does_not_close_again():
    notifier = make_notifier()
    await receive(notifier, "Synthetic notification", {"tag": "first"})
    await notifier.on_close(42, 1)
    await asyncio.sleep(0)

    assert (await receive(notifier, "clear_notification", {"tag": "first"})).status == 201
    notifier.interface.call_close_notification.assert_not_awaited()
    assert notifier.interface.call_notify.await_count == 1


@pytest.mark.asyncio
async def test_close_error_never_displays_clear_notification_or_discards_other_tag():
    notifier = make_notifier()
    await receive(notifier, "Synthetic notification", {"tag": "first"})
    await receive(notifier, "Other synthetic notification", {"tag": "second"})
    notifier.interface.call_close_notification.side_effect = DBusError(
        "org.freedesktop.Notifications.Error.Failed", "synthetic close failure"
    )

    assert (await receive(notifier, "clear_notification", {"tag": "first"})).status == 201
    notifier.interface.call_close_notification.assert_awaited_once_with(42)
    assert notifier.interface.call_notify.await_count == 2
    assert notifier.tagtoid["second"] == 43


@pytest.mark.asyncio
async def test_bad_token_cannot_clear_notification():
    notifier = make_notifier()
    await receive(notifier, "Synthetic notification", {"tag": "first"})
    result = await receive(notifier, "clear_notification", {"tag": "first"}, token="invalid")
    assert result.status == 400
    notifier.interface.call_close_notification.assert_not_awaited()
    assert notifier.interface.call_notify.await_count == 1
