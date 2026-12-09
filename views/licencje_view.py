import functools
import json
import pkgutil

import flet as ft

import log
import utils

# Spis z tests/test_licencje.py --zapisz; `docs/` jedzie do paczki (pyproject.toml, exclude).
PLIK_LICENCJI = "docs/licencje.json"
GRUPY = [
    ("reczne", ft.Icons.CATEGORY, "Ikony i Python"),
    ("aplikacja", ft.Icons.EXTENSION, "Biblioteki aplikacji"),
    ("zaleznosci", ft.Icons.ACCOUNT_TREE, "Zależności bibliotek"),
]


@functools.lru_cache(maxsize=1)
def spis_licencji() -> dict:
    """Ikony i biblioteki z tekstami licencji. Czyta przez loader modułu `log`, jak polityka
    prywatności: na Androidzie kod leży w zipie."""
    try:
        return json.loads(pkgutil.get_data("log", PLIK_LICENCJI))
    except (OSError, TypeError, ValueError):
        log.polkniety("odczyt spisu licencji z paczki aplikacji")
        return {"pozycje": [], "teksty": {}}


class LicencjeView(ft.View):
    """Licencje (/licencje): spis; /licencje/<id>: pełny tekst jednej pozycji — router kładzie go
    na spisie, więc „wstecz” wraca do spisu. Wejście tylko z Ustawień › O aplikacji."""

    def __init__(self, page: ft.Page, state, pozycja=None):
        self._page = page
        self.state = state
        spis = spis_licencji()
        if pozycja is None:
            trasa, tytul, powrot, tresc = "/licencje", "Licencje", "/ustawienia", self._spis(spis)
        else:
            wpis = next((p for p in spis["pozycje"] if p["id"] == pozycja), None)
            trasa, tytul, powrot = f"/licencje/{pozycja}", wpis["nazwa"] if wpis else "Licencje", "/licencje"
            tresc = self._tekst(wpis, spis["teksty"])

        super().__init__(
            route=trasa, padding=15, spacing=12, scroll=ft.ScrollMode.AUTO,
            appbar=utils.zbuduj_pasek_z_powrotem(page, tytul, powrot, ikona=ft.Icons.COPYRIGHT),
            controls=[*tresc, utils.dol_bezpieczny(10)],
        )

    def _spis(self, spis):
        if not spis["pozycje"]:
            return [utils.podpis("Spis licencji nie wczytał się.")]
        kontrolki = [utils.podpis("Aplikacja korzysta z ikon i bibliotek open source. "
                                  "Dotknij pozycji, żeby przeczytać pełny tekst jej licencji.")]
        for grupa, ikona, naglowek in GRUPY:
            pozycje = [p for p in spis["pozycje"] if p["grupa"] == grupa]
            if pozycje:
                lista = utils.lista_kart()
                lista.controls = [self._karta(p) for p in pozycje]
                kontrolki += [ft.Row(utils.tytul_sekcji(ikona, naglowek, rozmiar=18)), lista]
        kontrolki.append(utils.podpis(
            "Silnik Fluttera i jego wtyczki (aparat, reklamy, płatności) mają własne licencje open source, "
            "które Flutter dołącza do pakietu aplikacji."))
        return kontrolki

    def _karta(self, pozycja):
        wiersze = [ft.Row([utils.wartosc(pozycja["nazwa"], expand=True), utils.etykieta(pozycja["licencja"])],
                          spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER)]
        if pozycja.get("opis"):
            wiersze.append(utils.podpis(pozycja["opis"]))
        if pozycja["prawa"]:
            wiersze.append(utils.podpis(pozycja["prawa"][0]))
        karta, kontener = utils.karta_listy(ft.Column(wiersze, spacing=utils.SPACING["xs"]), page=self._page)
        kontener.on_click = utils.z_efektem_nacisniecia(
            kontener, lambda e: utils.przejdz(self._page, f"/licencje/{pozycja['id']}"))
        return karta

    def _tekst(self, wpis, teksty):
        if wpis is None:
            return [utils.podpis("Nie ma takiej pozycji w spisie licencji.")]
        kontrolki = [utils.pole("Licencja", wpis["licencja"])]
        kontrolki += [utils.podpis(linia, selectable=True) for linia in wpis["prawa"]]
        for tytul, tid in wpis["teksty"]:
            if len(wpis["teksty"]) > 1:
                kontrolki.append(utils.wartosc(tytul))
            kontrolki.append(utils.podpis(teksty.get(tid, ""), selectable=True))
        return kontrolki
