"""Reisekosten: automatische Reisekostenabrechnung als PDF."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .core.foreign import parse_countries
from .core.wizard import Pending, parse_km, parse_lodging, parse_meals
from .manager import ReisekostenManager

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor", "binary_sensor", "select", "text", "number", "switch", "button"]
SERVICE_ADD_TRIP = "add_trip"
SERVICE_ANSWER = "answer"
SERVICE_DISCARD = "discard"
SERVICE_DELETE = "delete_trip"
SERVICE_REGENERATE = "regenerate"
SERVICE_LIST = "list_trips"
SERVICE_EXPORT = "export_summary"
SERVICE_IMPORT_STAYS = "import_stays"
ALL_SERVICES = (SERVICE_ADD_TRIP, SERVICE_ANSWER, SERVICE_DISCARD, SERVICE_DELETE,
                SERVICE_REGENERATE, SERVICE_LIST, SERVICE_EXPORT, SERVICE_IMPORT_STAYS)

ADD_TRIP_SCHEMA = vol.Schema({
    vol.Required("start"): cv.datetime,
    vol.Required("end"): cv.datetime,
    vol.Optional("name"): cv.string,
    vol.Optional("purpose"): cv.string,
    vol.Optional("overnight"): cv.boolean,
    vol.Optional("km_car"): vol.Coerce(float),
    vol.Optional("lodging"): cv.string,
    vol.Optional("countries"): cv.string,
    vol.Optional("meals"): cv.string,
})

ANSWER_SCHEMA = vol.Schema({
    vol.Required("trip_id"): cv.string,
    vol.Required("step"): vol.In(["name", "country", "purpose", "km", "overnight", "lodging", "frist", "meals"]),
    vol.Required("text"): cv.string,
})

IMPORT_STAYS_SCHEMA = vol.Schema({vol.Optional("months", default=12): vol.All(vol.Coerce(int), vol.Range(min=1, max=36))})
DISCARD_SCHEMA = vol.Schema({vol.Required("trip_id"): cv.string})
DELETE_SCHEMA = vol.Schema({vol.Required("number"): cv.string})
REGENERATE_SCHEMA = vol.Schema({
    vol.Required("number"): cv.string,
    vol.Optional("name"): cv.string,
    vol.Optional("purpose"): cv.string,
    vol.Optional("overnight"): cv.boolean,
    vol.Optional("km_car"): vol.Coerce(float),
    vol.Optional("lodging"): cv.string,
    vol.Optional("countries"): cv.string,
    vol.Optional("meals"): cv.string,
    vol.Optional("three_month_rule"): vol.In(["apply", "skip"]),
})
EXPORT_SCHEMA = vol.Schema({
    vol.Optional("year"): vol.All(vol.Coerce(int), vol.Range(min=2000, max=2100)),
    vol.Optional("month"): vol.All(vol.Coerce(int), vol.Range(min=1, max=12)),
    vol.Optional("format", default="both"): vol.In(["both", "pdf", "csv"]),
})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    manager = ReisekostenManager(hass, entry)
    await manager.async_start()
    if not hass.data.setdefault(f"{DOMAIN}_view", False):       # nur einmal registrieren
        from .pdf_view import ReisekostenExportView, ReisekostenPdfView, ReisekostenProofView

        hass.http.register_view(ReisekostenPdfView(hass))
        hass.http.register_view(ReisekostenProofView(hass))
        hass.http.register_view(ReisekostenExportView(hass))
        hass.data[f"{DOMAIN}_view"] = True
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = manager

    async def add_trip(call: ServiceCall) -> None:
        start = dt_util.as_local(call.data["start"])
        end = dt_util.as_local(call.data["end"])
        if end <= start:
            raise vol.Invalid("Ende muss nach dem Start liegen")
        d = call.data
        # Nicht angegebene Felder bleiben leer und werden per Rückfrage auf dem Handy erfragt.
        p = Pending(
            id=start.strftime("%Y%m%d%H%M"), start=start, end=end,
            name=d.get("name"), purpose=d.get("purpose"), activity=manager.default_activity(),
            km_car=(parse_km(str(d["km_car"])) if "km_car" in d else None)
            if manager.rules(start.year).km_enabled else parse_km("0"),
            overnight=d.get("overnight"),
            lodging=parse_lodging(d["lodging"])[0] if "lodging" in d else None,
            lodging_note=parse_lodging(d["lodging"])[1] if "lodging" in d else "",
            meals=parse_meals(d["meals"], start, end) if "meals" in d else None,
            countries=parse_countries(d["countries"], start, end, end.year) if "countries" in d else None)
        await manager.async_add_trip(p)

    async def answer(call: ServiceCall) -> None:
        await manager.async_answer(call.data["trip_id"], call.data["step"], call.data["text"])

    async def discard(call: ServiceCall) -> None:
        await manager.async_discard(call.data["trip_id"])

    async def delete_trip(call: ServiceCall) -> None:
        await manager.async_delete_trip(call.data["number"])

    async def regenerate(call: ServiceCall) -> None:
        await manager.async_regenerate(call.data["number"], {k: v for k, v in call.data.items() if k != "number"})

    async def list_trips(call: ServiceCall) -> dict:
        return {"trips": manager.list_trips()}

    async def export_summary(call: ServiceCall) -> dict:
        d = call.data
        year = d.get("year") or dt_util.now().year          # ohne Monat: ganzes Jahr
        formats = ("pdf", "csv") if d["format"] == "both" else (d["format"],)
        return await manager.async_export(year, d.get("month"), formats)

    async def import_stays(call: ServiceCall) -> dict:
        return await manager.async_import_stays(call.data["months"])

    hass.services.async_register(DOMAIN, SERVICE_IMPORT_STAYS, import_stays, schema=IMPORT_STAYS_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_ADD_TRIP, add_trip, schema=ADD_TRIP_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_ANSWER, answer, schema=ANSWER_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_DISCARD, discard, schema=DISCARD_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_DELETE, delete_trip, schema=DELETE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REGENERATE, regenerate, schema=REGENERATE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_LIST, list_trips, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, SERVICE_EXPORT, export_summary, schema=EXPORT_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    manager: ReisekostenManager = hass.data[DOMAIN].pop(entry.entry_id)
    manager.async_stop()
    if not hass.data[DOMAIN]:
        for service in ALL_SERVICES:
            hass.services.async_remove(DOMAIN, service)
    return True
