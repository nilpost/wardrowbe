"""Homes and calendar events together: the current home decides the clothes, the weather and the
clock that events are read by."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

from sqlalchemy import select

from app.models.home import Home
from app.models.item import ClothingItem, ItemStatus
from app.services import calendar_service
from app.services.ai_service import AIService
from app.services.weather_service import WeatherData, WeatherService
from app.utils.safe_fetch import Fetched


async def test_switching_home_moves_the_event_the_weather_and_the_clothes(
    client, auth_headers, db_session, test_user, monkeypatch
):
    service = calendar_service.CalendarService
    monkeypatch.setattr(service, "_cache_get", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "_cache_set", AsyncMock())
    start = datetime.now(UTC) + timedelta(minutes=1)
    feed = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:test",
            "BEGIN:VEVENT",
            "UID:1",
            f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
            f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%SZ}",
            "SUMMARY:Wedding",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    ).encode()
    monkeypatch.setattr(
        calendar_service, "safe_fetch", AsyncMock(return_value=Fetched("", feed, "", None))
    )
    prompts = []

    async def generate(self, prompt, *args, **kwargs):
        prompts.append(prompt)
        raise RuntimeError("the prompt is all this test needs")

    monkeypatch.setattr(AIService, "generate_text", generate)

    async def weather(self, lat, lon):
        temperature = float(lat)
        return WeatherData(
            temperature=temperature,
            feels_like=temperature,
            humidity=50,
            precipitation_chance=0,
            precipitation_mm=0,
            wind_speed=0,
            condition="clear",
            condition_code=0,
            is_day=True,
            uv_index=0,
            timestamp=start,
        )

    for method in ("get_current_weather", "get_tomorrow_weather"):
        monkeypatch.setattr(WeatherService, method, weather)

    async def request(method, path, **kwargs):
        response = await client.request(method, f"/api/v1{path}", headers=auth_headers, **kwargs)
        assert response.status_code < 300, response.text
        return response.json()

    await request("POST", "/calendar", json={"url": "https://calendar.example/x.ics"})
    (first,) = await request("POST", "/homes", json={"name": "City"})
    homes = await request(
        "POST",
        "/homes",
        json={
            "name": "Seaside",
            "timezone": "Pacific/Auckland",
            "location_name": "Seaside",
            "location_lat": 21,
            "location_lon": 5,
        },
    )
    second = next(home for home in homes if home["name"] == "Seaside")
    for home, color in ((first, "red"), (second, "green")):
        db_session.add_all(
            ClothingItem(
                user_id=test_user.id,
                home_id=home["id"],
                type=kind,
                image_path=f"{kind}.jpg",
                status=ItemStatus.ready,
                primary_color=color,
                tags={},
            )
            for kind in ("shirt", "pants", "shoes")
        )
    await db_session.commit()

    await request("POST", f"/homes/{second['id']}/select")
    (event,) = (await request("GET", "/calendar"))["events"]
    assert event["starts_at"].endswith(("+13:00", "+12:00"))
    await client.post(
        "/api/v1/outfits/suggest", json={"calendar_event_id": event["id"]}, headers=auth_headers
    )
    assert "- Occasion: wedding" in prompts[0]
    assert "- Weather: 21" in prompts[0]
    offered = prompts[0].split("AVAILABLE ITEMS")[1].split("RULES")[0]
    assert "green" in offered and "red" not in offered
    assert await db_session.scalar(select(Home.location_lat).where(Home.id == second["id"])) == (
        Decimal(21)
    )
