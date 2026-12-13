"""HttpGoogleCalendarClient against a mocked transport: the requests it sends and how it sorts Google's answers."""

from __future__ import annotations

import json

import httpx
import pytest

from app.google_calendar import (
    CalendarListEntry,
    GoogleAccessError,
    GoogleCalendarRefused,
    GoogleError,
    HttpGoogleCalendarClient,
)

TOKEN = "ya29.member-token"
EVENT = {"summary": "🐷 Fläskfilé", "start": {"date": "2026-12-14"}, "end": {"date": "2026-12-15"}, "colorId": "6"}


def _client(handler) -> tuple[HttpGoogleCalendarClient, list[httpx.Request]]:
    sent: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return handler(request)

    client = HttpGoogleCalendarClient(base_url="https://google.test/calendar/v3/")
    client.transport = httpx.MockTransport(record)
    return client, sent


def _error(status: int, reason: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": status, "errors": [{"reason": reason, "message": TOKEN}]}})


def _item(calendar_id: str, role: str = "writer", **extra) -> dict:
    return {"id": calendar_id, "summary": f"Summary {calendar_id}", "accessRole": role, **extra}


# ── calendar list ───────────────────────────────────────


async def test_list_asks_for_writable_calendars_with_the_members_token_and_follows_pages():
    pages = {
        None: {
            "items": [_item("a", summaryOverride="Mine", primary=True, backgroundColor="#9FE1E7")],
            "nextPageToken": "p2",
        },
        "p2": {"items": [_item("b", role="owner")]},
    }

    def handler(request):
        return httpx.Response(200, json=pages[request.url.params.get("pageToken")])

    client, sent = _client(handler)

    calendars = await client.list_writable_calendars(TOKEN)

    assert calendars == [
        CalendarListEntry(id="a", name="Mine", primary=True, background_color="#9fe1e7", access_role="writer"),
        CalendarListEntry(id="b", name="Summary b", primary=False, background_color="#9fc6e7", access_role="owner"),
    ]
    assert sent[0].url.path == "/calendar/v3/users/me/calendarList"
    assert sent[0].url.params["minAccessRole"] == "writer"
    assert sent[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert len(sent) == 2


async def test_list_leaves_out_calendars_the_member_can_only_read_even_if_google_sends_them():
    client, _ = _client(lambda r: httpx.Response(200, json={"items": [_item("a", role="reader"), _item("b")]}))

    assert [c.id for c in await client.list_writable_calendars(TOKEN)] == ["b"]


async def test_get_calendar_quotes_the_id_and_reads_the_entry():
    client, sent = _client(lambda r: httpx.Response(200, json=_item("family#x@group.calendar.google.com")))

    entry = await client.get_calendar(TOKEN, "family#x@group.calendar.google.com")

    assert entry.writable
    assert sent[0].url.raw_path == b"/calendar/v3/users/me/calendarList/family%23x%40group.calendar.google.com"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_error(401, "authError"), GoogleAccessError),
        (_error(403, "insufficientPermissions"), GoogleAccessError),
        (_error(404, "notFound"), GoogleCalendarRefused),
        (_error(403, "forbidden"), GoogleCalendarRefused),
        (_error(403, "rateLimitExceeded"), GoogleError),
        (_error(429, "rateLimitExceeded"), GoogleError),
        (_error(503, "backendError"), GoogleError),
    ],
)
async def test_get_calendar_sorts_googles_refusals(response, error):
    client, _ = _client(lambda r: response)

    with pytest.raises(error) as raised:
        await client.get_calendar(TOKEN, "a")
    if error is GoogleError:
        assert type(raised.value) is GoogleError


async def test_a_404_on_the_list_isnt_about_a_calendar():
    client, _ = _client(lambda r: _error(404, "notFound"))

    with pytest.raises(GoogleError) as raised:
        await client.list_writable_calendars(TOKEN)
    assert type(raised.value) is GoogleError


async def test_no_answer_is_a_google_error_and_the_token_is_never_logged(caplog):
    def handler(request):
        raise httpx.ConnectTimeout("timed out", request=request)

    client, _ = _client(handler)

    with pytest.raises(GoogleError):
        await client.list_writable_calendars(TOKEN)
    client2, _ = _client(lambda r: _error(401, "authError"))
    with pytest.raises(GoogleAccessError):
        await client2.get_calendar(TOKEN, "a")
    assert TOKEN not in caplog.text


# ── events ──────────────────────────────────────────────


async def test_put_event_replaces_an_existing_event_with_our_id():
    client, sent = _client(lambda r: httpx.Response(200, json={}))

    await client.put_event(TOKEN, "cal@group.calendar.google.com", "abc123", EVENT)

    assert len(sent) == 1
    assert sent[0].method == "PUT"
    assert sent[0].url.raw_path == b"/calendar/v3/calendars/cal%40group.calendar.google.com/events/abc123"
    assert json.loads(sent[0].content) == {**EVENT, "id": "abc123"}


async def test_put_event_creates_the_event_when_google_has_none_with_that_id():
    answers = [_error(404, "notFound"), httpx.Response(200, json={})]
    client, sent = _client(lambda r: answers.pop(0))

    await client.put_event(TOKEN, "cal", "abc123", EVENT)

    assert [r.method for r in sent] == ["PUT", "POST"]
    assert sent[1].url.path == "/calendar/v3/calendars/cal/events"
    assert json.loads(sent[1].content)["id"] == "abc123"


async def test_put_event_takes_a_409_on_create_as_written():
    # Another write created it between the two calls.
    answers = [_error(404, "notFound"), _error(409, "duplicate")]
    client, _ = _client(lambda r: answers.pop(0))

    await client.put_event(TOKEN, "cal", "abc123", EVENT)


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_error(401, "authError"), GoogleAccessError),
        (_error(403, "forbidden"), GoogleCalendarRefused),
        (_error(500, "backendError"), GoogleError),
    ],
)
async def test_put_event_sorts_googles_refusals(response, error):
    client, _ = _client(lambda r: response)

    with pytest.raises(error):
        await client.put_event(TOKEN, "cal", "abc123", EVENT)


async def test_put_event_into_a_calendar_that_is_gone_is_refused():
    client, _ = _client(lambda r: _error(404, "notFound"))

    with pytest.raises(GoogleCalendarRefused):
        await client.put_event(TOKEN, "cal", "abc123", EVENT)


@pytest.mark.parametrize("status", [200, 204, 404, 410])
async def test_delete_event_that_is_gone_counts_as_deleted(status):
    client, sent = _client(lambda r: httpx.Response(status))

    await client.delete_event(TOKEN, "cal", "abc123")

    assert sent[0].method == "DELETE"
    assert sent[0].url.path == "/calendar/v3/calendars/cal/events/abc123"


async def test_delete_event_without_access_is_refused():
    client, _ = _client(lambda r: _error(403, "forbidden"))

    with pytest.raises(GoogleCalendarRefused):
        await client.delete_event(TOKEN, "cal", "abc123")
