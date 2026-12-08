"""Płatności Google Play jako usługa Fleta: produkty z ceną, zakup jednorazowy i odczyt
posiadanych zakupów. Strona Dart: flutter/flet_platnosci (biblioteka in_app_purchase)."""
import json
from typing import Optional

import flet as ft

__all__ = ["PlatnosciPlay", "STANY_ZAKUPU"]

# Stany w zdarzeniu `on_zakup` (pole `stan` w JSON-ie z `e.data`).
STANY_ZAKUPU = ("kupione", "przywrocone", "oczekuje", "anulowane", "blad")


def _slownik(wynik) -> dict:
    """Dart oddaje JSON jako tekst; pusty wynik to pusty słownik."""
    if isinstance(wynik, str):
        return json.loads(wynik) if wynik else {}
    return dict(wynik or {})


@ft.control("PlatnosciPlay")
class PlatnosciPlay(ft.Service):
    """Wynik zakupu przychodzi zdarzeniem `on_zakup`: `e.data` to JSON z polami `produkt`,
    `stan` (STANY_ZAKUPU) i `komunikat`. Tylko Android z aplikacją ze Sklepu Play."""

    on_zakup: Optional[ft.ControlEventHandler["PlatnosciPlay"]] = None

    async def dostepne(self) -> bool:
        return bool(await self._invoke_method("dostepne", timeout=15))

    async def produkty(self, identyfikatory) -> dict:
        """{"produkty": [{id, tytul, opis, cena, waluta}], "brak": [...], "blad": "..."}."""
        return _slownik(await self._invoke_method("produkty", {"id": list(identyfikatory)}, timeout=30))

    async def kup(self, identyfikator: str) -> bool:
        """Otwiera okno zakupu Sklepu Play; wynik przyjdzie zdarzeniem `on_zakup`."""
        return bool(await self._invoke_method("kup", {"id": identyfikator}, timeout=30))

    async def posiadane(self) -> dict:
        """{"ok": bool, "produkty": [...], "oczekujace": [...], "blad": "..."} — zakupy, które Sklep
        Play przypisuje temu kontu; niepotwierdzone potwierdza po drodze."""
        return _slownik(await self._invoke_method("posiadane", timeout=30))

    async def przywroc(self):
        """Ponowne wysłanie posiadanych zakupów zdarzeniem `on_zakup` (stan „przywrocone”)."""
        await self._invoke_method("przywroc", timeout=30)
