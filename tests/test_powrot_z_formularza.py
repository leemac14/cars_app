"""Powrót z formularza na ekran, z którego go otwarto (odłożony 16.11): router zapamiętuje ekran z
wierzchu stosu (`main._ekran_powrotu`), formularz bierze go przez `utils.powrot_formularza` — zapis,
„Anuluj”, strzałka i gest (idzie drogą strzałki). Z własnej sekcji, z innego formularza i ze szkicu —
powrót jak dotąd."""

from types import SimpleNamespace

import flet as ft
import pytest

import db
import pomoce
import utils
from state import AppState


@pytest.fixture
def router(baza, monkeypatch):
    """Cały router (main.main) na stronie testowej, pojazd z `pomoce.utworz_pojazd`; okna zbierane."""
    monkeypatch.setattr(ft, "run", lambda *a, **k: None)
    import log
    import main

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    monkeypatch.setattr(utils, "pokaz_komunikat", lambda page, tekst, *a, **k: None)
    monkeypatch.setattr(utils, "wypchnij_w_tle", lambda *a, **k: None)
    okna = []
    monkeypatch.setattr(ft.Page, "show_dialog", lambda self, okno: okna.append(okno))
    ids = pomoce.utworz_pojazd()
    db.zapisz_widziana_wersje(db.WERSJA_APLIKACJI)
    strona = pomoce.zbuduj_strone()
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, *a, **k: None)
    main.main(strona.page)
    return SimpleNamespace(strona=strona, page=strona.page, ids=ids, okna=okna)


def _stos(page):
    return [type(w).__name__ for w in page.views]


def _anuluj(widok):
    return next(b for b in pomoce.kontrolki(widok, ft.OutlinedButton) if b.content == "Anuluj")


def _strzalka(widok):
    return widok.appbar.leading


def test_tankowanie_z_roku_wraca_do_roku_po_zapisie(router):
    page = router.page
    utils.przejdz(page, "/rok")
    zrodlo, stos = page.views[-1].route, _stos(page)
    utils.przejdz(page, "/tankowanie/nowe")
    formularz = page.views[-1]
    assert formularz.powrot == zrodlo
    formularz.e_dys.value, formularz.e_l.value, formularz.e_k.value = "500", "40", "260"

    formularz.zapisz(None)

    assert not router.okna and page.route == zrodlo and _stos(page) == stos
    with db.polacz_baze() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tankowania WHERE kwota=260").fetchone()[0] == 1


def test_koszt_z_miesiaca_w_roku_wraca_na_miesiac(router):
    page = router.page
    utils.przejdz(page, "/rok")
    utils.przejdz(page, f"/rok/{page.views[-1].rok}/2")
    zrodlo, stos = page.views[-1].route, _stos(page)
    assert stos[-2:] == ["RokWPigulceView", "MiesiacWPigulceView"]
    utils.przejdz(page, "/inne/nowy")
    formularz = page.views[-1]
    formularz.e_o.value, formularz.e_kw.value = "Myjnia", "40"

    formularz.zapisz(None)

    assert page.route == zrodlo and _stos(page) == stos


def test_koszt_z_wynikow_wyszukiwarki_wraca_do_tych_samych_wynikow(router):
    page = router.page
    utils.przejdz(page, "/szukaj")
    szukaj = page.views[-1]
    szukaj.pole_wyszukiwarki.value = "Winieta"
    szukaj._wyszukaj(None, odswiez=False)
    karta = next(k for k in szukaj.lista_wynikow.controls if "Winieta" in pomoce.napisy(k))
    karta.content.on_click(None)
    assert _stos(page) == ["MainView", "FormularzInneView"] and page.views[-1].powrot == "/szukaj/wyniki"

    page.views[-1].zapisz(None)

    szukaj = page.views[-1]
    assert page.route == "/szukaj/wyniki" and type(szukaj).__name__ == "SzukajView"
    assert szukaj.pole_wyszukiwarki.value == "Winieta" and szukaj.lista_wynikow.controls


def test_swieza_wyszukiwarka_nie_bierze_frazy_powrotu(router):
    page = router.page
    utils.przejdz(page, "/szukaj")
    szukaj = page.views[-1]
    szukaj.pole_wyszukiwarki.value = "Winieta"
    szukaj._wyszukaj(None, odswiez=False)
    utils.przejdz(page, "/")
    utils.przejdz(page, "/szukaj")
    assert page.views[-1].pole_wyszukiwarki.value == "" and page.views[-1].route == "/szukaj"

    szukaj = page.views[-1]
    szukaj.pole_wyszukiwarki.value = "Winieta"
    szukaj._wyszukaj(None, odswiez=False)
    szukaj.pole_wyszukiwarki.value = ""
    szukaj._wyszukaj(None, odswiez=False)
    assert szukaj.route == "/szukaj" and szukaj.state.fraza_powrotu is None


# (trasa formularza, klucz identyfikatora z pomoce.utworz_pojazd)
FORMULARZE = [
    ("/tankowanie/edytuj/{}", "tankowanie"), ("/inne/edytuj/{}", "inny_koszt"), ("/auto/edytuj/{}", "auto_id"),
    ("/wizyty/edytuj/{}", "wizyta"), ("/wpis/edytuj/{}", "historia"), ("/dolewki/edytuj/{}", "dolewka"),
    ("/karoseria/edytuj/{}", "karoseria"), ("/do-zrobienia/edytuj/{}", "do_zrobienia"),
    ("/ewidencja/edytuj/{}", "przejazd"), ("/dokumenty/edytuj/{}", "dokument"), ("/raty/edytuj/{}", "cykliczny"),
    ("/magazyn/czesci/edytuj/{}", "magazyn"), ("/magazyn/opony/edytuj/{}", "opony"),
    ("/magazyn/opony/pomiar/edytuj/{}", "pomiar"),
]


@pytest.mark.parametrize("wzor, klucz", FORMULARZE)
def test_formularz_z_obcego_ekranu_wraca_na_niego(router, wzor, klucz):
    """„Anuluj” i strzałka wracają na Zdrowie danych, a nie na listę formularza ani Kokpit."""
    page = router.page
    for przycisk in (_anuluj, _strzalka):
        utils.przejdz(page, "/zdrowie-danych")
        utils.przejdz(page, wzor.format(router.ids[klucz]))
        assert utils.jest_formularzem(page.views[-1]), _stos(page)
        przycisk(page.views[-1]).on_click(None)
        assert not router.okna and page.route == "/zdrowie-danych"


def test_z_kokpitu_na_kokpit_z_listy_na_liste_nowe_auto_na_start(router):
    page = router.page
    utils.przejdz(page, "/")
    utils.przejdz(page, "/wizyty/nowa")
    assert page.views[-1].powrot == "/"
    utils.przejdz(page, "/wizyty")
    utils.przejdz(page, "/wizyty/nowa")
    assert page.views[-1].powrot == "/wizyty"
    utils.przejdz(page, "/pojazd")
    utils.przejdz(page, f"/auto/edytuj/{router.ids['auto_id']}")
    assert page.views[-1].powrot == "/pojazd"
    utils.przejdz(page, "/pojazd")
    utils.przejdz(page, "/auto/nowy")
    assert page.views[-1].powrot == "/"


def test_przebudowa_zostawia_ekran_inny_formularz_i_szkic_wracaja_jak_dotad(router):
    page = router.page
    utils.przejdz(page, "/timeline")
    utils.przejdz(page, f"/inne/edytuj/{router.ids['inny_koszt']}")
    utils.przejdz(page, page.route)  # przebudowa tego samego formularza
    assert page.views[-1].powrot == "/timeline"

    utils.przejdz(page, f"/dolewki/edytuj/{router.ids['dolewka']}")  # „Otwórz” z paska dolewki w koszcie
    assert page.views[-1].skad_otwarto is None
    _strzalka(page.views[-1]).on_click(None)
    assert page.route == f"/dolewki/{db.PLYN_OLEJ}"

    utils.przejdz(page, "/timeline")
    utils.przejdz(page, f"/tankowanie/nowe/szkic/{router.ids['szkic']}")
    assert page.views[-1].powrot == "/do-wpisania"


def test_z_wlasnej_sekcji_zapis_jak_dotad(router):
    """Miesiąc ewidencji: wstecz na miesiąc wpisu, zapis — na miesiąc zapisanej daty."""
    page = router.page
    utils.przejdz(page, f"/ewidencja/edytuj/{router.ids['przejazd']}")
    miesiac = page.views[-2].route
    utils.przejdz(page, miesiac)
    utils.przejdz(page, f"/ewidencja/edytuj/{router.ids['przejazd']}")
    formularz = page.views[-1]
    assert formularz.skad_otwarto is None and formularz.powrot_do == miesiac


@pytest.mark.parametrize("zrodlo, wynik", [
    (None, "dom"), ("/dolewki", "dom"), ("/dolewki/olej", "dom"),
    ("/dolewkiX", "/dolewkiX"), ("/szukaj/wyniki", "/szukaj/wyniki"), ("/", "/"),
])
def test_powrot_formularza_wlasna_sekcja(zrodlo, wynik):
    stan = AppState()
    stan.powrot_formularza = zrodlo
    assert utils.powrot_formularza(stan, "dom", "/dolewki") == wynik
    assert utils.powrot_formularza(object(), "dom") == "dom"
