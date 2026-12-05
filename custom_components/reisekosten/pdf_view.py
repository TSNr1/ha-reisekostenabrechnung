"""Abruf der PDFs über Home Assistant: nur mit Anmeldung oder mit signiertem (befristetem) Link."""
from __future__ import annotations

from pathlib import Path

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import DOMAIN, EXPORT_VIEW_URL, PDF_VIEW_URL, PROOF_VIEW_URL
from .core.summary import FILE_PATTERN


class ReisekostenPdfView(HomeAssistantView):
    url = PDF_VIEW_URL
    name = "api:reisekosten:pdf"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, number: str) -> web.StreamResponse:
        # Es werden nur PDFs ausgeliefert, die in der Liste der Abrechnungen stehen (keine freien Pfade).
        for manager in list(self.hass.data.get(DOMAIN, {}).values()):
            trip = next((t for t in manager.data["trips"] if t["number"] == number), None)
            if trip is None:
                continue
            path = Path(trip.get("path") or manager._output() / trip["file"])
            if await self.hass.async_add_executor_job(path.is_file):
                return web.FileResponse(path, headers={
                    "Content-Type": "application/pdf",
                    "Content-Disposition": f'inline; filename="{path.name}"'})
        raise web.HTTPNotFound()


class ReisekostenProofView(HomeAssistantView):
    """Nachweis zur Dreimonatsfrist, nur für Abrechnungen, die einen haben."""

    url = PROOF_VIEW_URL
    name = "api:reisekosten:proof"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, number: str) -> web.StreamResponse:
        for manager in list(self.hass.data.get(DOMAIN, {}).values()):
            trip = next((t for t in manager.data["trips"] if t["number"] == number and t.get("proof")), None)
            if trip is None:
                continue
            path = Path(trip.get("path") or manager._output() / trip["file"]).parent / trip["proof"]
            if await self.hass.async_add_executor_job(path.is_file):
                return web.FileResponse(path, headers={
                    "Content-Type": "application/pdf",
                    "Content-Disposition": f'inline; filename="{path.name}"'})
        raise web.HTTPNotFound()


class ReisekostenExportView(HomeAssistantView):
    """Monats- und Jahresübersichten (PDF/CSV), ebenfalls nur mit Anmeldung oder signiertem Link."""

    url = EXPORT_VIEW_URL
    name = "api:reisekosten:export"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        if not FILE_PATTERN.match(filename):           # nur Übersichtsdateien, keine freien Pfade
            raise web.HTTPNotFound()
        for manager in list(self.hass.data.get(DOMAIN, {}).values()):
            path = manager._output() / filename
            if await self.hass.async_add_executor_job(path.is_file):
                kind = "application/pdf" if filename.endswith(".pdf") else "text/csv; charset=utf-8"
                disposition = "inline" if filename.endswith(".pdf") else "attachment"
                return web.FileResponse(path, headers={
                    "Content-Type": kind, "Content-Disposition": f'{disposition}; filename="{filename}"'})
        raise web.HTTPNotFound()
