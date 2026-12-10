"""Pierwsze uruchomienie (N-17): powitanie pustego garażu, „Pierwsze auto” w trzech krokach,
auto z pliku Fuelio prosto do importu i jednorazowa karta „Co dalej” na kokpicie."""

import asyncio
import os
import zipfile
from types import SimpleNamespace

import flet as ft
import pytest

import audyty
import db
import pomoce
import utils
from test_presety_importu import FUELIO, FUELIO_USA_PHEV
from views.ekran_glowny import MainView
from views.import_view import ImportCSVView
from views import pierwsze_auto_view
from views.pierwsze_auto_view import PierwszeAutoView, ladna_nazwa, marka_z_pliku, rozdziel_nazwe


@pytest.fixture
def ekran(baza, monkeypatch):
    """(strona, trasy) — przejścia i zadania w tle zapisane zamiast wykonane."""
    strona = pomoce.zbuduj_strone()
    strona.page.width = audyty.SZEROKOSC_TELEFONU
    trasy = []
    for modul in (utils, utils.pierwsze_kroki):  # `from .dialogi import przejdz` kopiuje wiązanie
        monkeypatch.setattr(modul, "przejdz", lambda page, trasa: trasy.append(trasa))
        monkeypatch.setattr(modul, "pokaz_komunikat", lambda *a, **k: None)
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, *a, **k: None)
    return strona, trasy


def _plik_fuelio(tmp_path, tresc=FUELIO, nazwa="vehicle-1-sync.csv"):
    sciezka = tmp_path / nazwa
    sciezka.write_text(tresc, encoding="utf-8")
    return str(sciezka)


def _wypelnij_auto(widok, marka="Toyota", model="Corolla"):
    widok.e_marka.value, widok.e_model.value = marka, model


def _odczyty(auto_id):
    with db.polacz_baze() as conn:
        return conn.execute("SELECT przebieg, zrodlo FROM odczyty_przebiegu WHERE auto_id=?", (auto_id,)).fetchall()


# ============================================================ POWITANIE

def test_powitanie_prowadzi_do_trzech_krokow_i_trzech_wejsc(ekran):
    strona, _ = ekran
    widok = pomoce.zbuduj_widok(MainView, strona, pomoce.stan_aplikacji())
    napisy = pomoce.napisy(widok)

    assert {"Dodaj auto", "Wolę pełny formularz", "Mam kopię", "Mam kod zaproszenia", "Mam dane z Fuelio",
            "OC i przegląd"} <= set(napisy)
    assert "Sprzedane auta" not in napisy
    assert audyty.znajdz_uciete_napisy(widok) == []
    assert audyty.znajdz_expand_bez_ograniczenia(widok) == [] and audyty.znajdz_expand_w_kontenerze(widok) == []


def test_powitanie_po_sprzedanym_aucie_prowadzi_do_archiwum(ekran):
    strona, _ = ekran
    identyfikatory = pomoce.utworz_pojazd("Stary")
    db.oznacz_pojazd_sprzedany(identyfikatory["auto_id"])

    napisy = pomoce.napisy(pomoce.zbuduj_widok(MainView, strona, pomoce.stan_aplikacji()))

    assert "Sprzedane auta" in napisy


def test_wejscie_inne_niz_fuelio_porzuca_wybrany_plik(ekran, tmp_path):
    strona, trasy = ekran
    stan = pomoce.stan_aplikacji()
    stan.plik_importu = utils.odczytaj_plik_innej_aplikacji(_plik_fuelio(tmp_path))
    powitanie = utils.ekran_powitania(strona.page, stan, {})

    przycisk = next(k for k in pomoce.kontrolki(powitanie) if isinstance(k, ft.TextButton))
    przycisk.on_click(None)

    assert stan.plik_importu is None and trasy == ["/auto/nowy"]


# ============================================================ TRZY KROKI

def test_trzy_kroki_zakladaja_auto_z_terminami_licznikiem_i_lista_wymian(ekran):
    strona, trasy = ekran
    stan = pomoce.stan_aplikacji()
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, stan)
    assert audyty.znajdz_uciete_napisy(widok) == []

    _wypelnij_auto(widok)
    widok.e_rok.value, widok.e_rej.value = "2019", "wx  12345"
    widok._wybierz_paliwo("Elektryczny")
    widok.pasek_podzespolow.content.controls[0].on_click(None)
    widok._dalej()
    assert widok.krok == 1 and widok.btn_wstecz.visible
    widok.e_oc.value, widok.e_pt.value = "01.03.2027", "15.06.2027"
    widok._dalej()
    assert widok.krok == 2 and widok.btn_dalej.content == "Zapisz auto"
    widok.e_przebieg.value = "45000"
    widok._dalej()

    auto = db.pobierz_dane_pojazdu(stan.auto_id)
    assert (auto["nazwa"], auto["nr_rej"], auto["typ_paliwa"], auto["rok_produkcji"]) == \
           ("Toyota Corolla", "WX 12345", "Elektryczny", "2019")
    assert (auto["oc_data"], auto["przeglad_data"]) == ("01.03.2027", "15.06.2027")
    assert _odczyty(stan.auto_id) == [(45000, "pojazd")]
    with db.polacz_baze() as conn:
        zadan = conn.execute("SELECT COUNT(*) FROM zadania WHERE auto_id=?", (stan.auto_id,)).fetchone()[0]
    assert zadan == len(db.domyslne_zadania("Elektryczny")) - 1
    assert db.auto_co_dalej() == stan.auto_id and stan.zakladka == 0 and trasy == ["/"]


def test_pierwszy_krok_wymaga_marki_modelu_i_wolnej_nazwy(ekran):
    strona, _ = ekran
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, pomoce.stan_aplikacji())

    widok._dalej()
    assert widok.krok == 0 and widok.e_marka.error and widok.e_model.error

    pomoce.utworz_pojazd("Toyota Corolla")
    _wypelnij_auto(widok)
    widok._dalej()
    assert widok.krok == 0 and widok.e_model.error

    widok.e_model.value = "Corolla II"
    widok._dalej()
    assert widok.krok == 1


def test_pominiete_terminy_i_licznik_nie_psuja_zapisu(ekran):
    strona, trasy = ekran
    stan = pomoce.stan_aplikacji()
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, stan)
    _wypelnij_auto(widok, "Fiat", "Panda")
    for _ in range(3):
        widok._dalej()

    auto = db.pobierz_dane_pojazdu(stan.auto_id)
    assert (auto["oc_data"], auto["przeglad_data"], auto["typ_paliwa"]) == ("", "", "Benzyna")
    assert _odczyty(stan.auto_id) == [] and trasy == ["/"]


def test_vin_wypelnia_marke_rok_i_paliwo(ekran, monkeypatch):
    strona, _ = ekran
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, pomoce.stan_aplikacji())
    monkeypatch.setattr(pierwsze_auto_view, "odczytaj_vin", lambda vin: {
        "marka": "Volkswagen", "model": None, "rok": "2016", "pojemnosc": "1968", "moc": "150",
        "paliwo": "Diesel", "skrzynia": "Manualna", "region": "Niemcy", "lokalnie": True, "z_api": True})

    widok.e_vin.value = "wvwzzzauzgw000001"
    asyncio.run(widok._odczytaj_vin())

    assert (widok.e_marka.value, widok.e_rok.value, widok.paliwo) == ("Volkswagen", "2016", "Diesel")
    assert widok.t_vin.value.startswith("Z VIN-u: Volkswagen, 2016") and "Model wpisz sam" in widok.t_vin.value
    _wypelnij_auto(widok, "Volkswagen", "Golf")
    for _ in range(3):
        widok._dalej()
    auto = db.pobierz_dane_pojazdu(widok.state.auto_id)
    assert (auto["vin"], auto["pojemnosc_silnika"], auto["moc_silnika"]) == ("WVWZZZAUZGW000001", "1968", "150")


def test_odczyt_vin_bez_nhtsa_daje_marke_i_rok_z_wmi(monkeypatch):
    from views.formularze import vin

    def bez_sieci(_vin):
        raise OSError("brak sieci")

    monkeypatch.setattr(vin, "pobierz_dane_vin", bez_sieci)
    wynik = vin.odczytaj_vin("VF1RFB00X56000001")

    assert (wynik["marka"], wynik["rok"], wynik["lokalnie"], wynik["z_api"]) == ("Renault", "2005", True, False)
    assert vin.komunikat_odczytu_vin(wynik)[1] == "warning"


def test_vin_z_europy_nie_daje_rocznika_z_przyszlosci(monkeypatch):
    """Litera na 7. miejscu to reguła z Ameryki Płn.: Opel z 2007 (10. znak „7”) wychodził jako 2037,
    a NHTSA liczy tak samo — rocznik z przyszłości to poprzedni cykl."""
    from views.formularze import vin

    monkeypatch.setattr(vin, "pobierz_dane_vin", lambda _vin: {"Make": "OPEL", "ModelYear": "2037"})
    assert vin.rok_produkcji_z_vin("W0L0AHL4878000001") == 2007
    assert vin.rok_produkcji_z_vin("W0LPD6EC5A8000001") == 2010, "litera i rocznik od 2010 — jak dotąd"
    wynik = vin.odczytaj_vin("W0L0AHL4878000001")
    assert (wynik["marka"], wynik["rok"]) == ("Opel", "2007")


def test_marka_z_nhtsa_w_zwyklym_zapisie(monkeypatch):
    """NHTSA podaje marki wersalikami — w nazwie auta było „VOLKSWAGEN Golf”."""
    from views.formularze import vin

    for z_api, marka in (("VOLKSWAGEN", "Volkswagen"), ("SKODA", "Škoda"), ("MERCEDES-BENZ", "Mercedes-Benz"),
                         ("TESLA", "Tesla"), ("BMW", "BMW"), ("Kia", "Kia")):
        monkeypatch.setattr(vin, "pobierz_dane_vin", lambda _vin, m=z_api: {"Make": m})
        assert vin.odczytaj_vin("WVWZZZAUZGW000001")["marka"] == marka


def test_drugi_vin_nie_zostawia_silnika_z_pierwszego(ekran, monkeypatch):
    """Pojemność, moc i skrzynia nie mają pól w „Pierwszym aucie” — po poprawionym VIN-ie zapisywały
    się te z pierwszego odczytu."""
    strona, _ = ekran
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, pomoce.stan_aplikacji())
    odczyty = iter([
        {"marka": "Volkswagen", "model": "Golf", "rok": "2016", "pojemnosc": "1968", "moc": "150",
         "paliwo": "Diesel", "skrzynia": "Automatyczna", "region": "Niemcy", "lokalnie": True, "z_api": True},
        {"marka": "Opel", "model": None, "rok": "2007", "pojemnosc": None, "moc": None, "paliwo": None,
         "skrzynia": None, "region": "Niemcy", "lokalnie": True, "z_api": False},
    ])
    monkeypatch.setattr(pierwsze_auto_view, "odczytaj_vin", lambda vin: next(odczyty))
    for numer in ("WVWZZZAUZGW000001", "W0L0AHL4878000001"):
        widok.e_vin.value = numer
        asyncio.run(widok._odczytaj_vin())
    _wypelnij_auto(widok, "Opel", "Astra")
    for _ in range(3):
        widok._dalej()

    auto = db.pobierz_dane_pojazdu(widok.state.auto_id)
    assert (auto["pojemnosc_silnika"], auto["moc_silnika"], auto["skrzynia_biegow"]) == ("", "", "Manualna")


def test_vin_w_pelnym_formularzu_pokazuje_pola_baterii(ekran, monkeypatch):
    from views.formularze import auto as formularz

    strona, _ = ekran
    widok = pomoce.zbuduj_widok(formularz.FormularzAutoView, strona, pomoce.stan_aplikacji())
    monkeypatch.setattr(formularz, "odczytaj_vin", lambda vin: dict.fromkeys(
        ("marka", "model", "rok", "pojemnosc", "moc", "skrzynia", "region"), None)
        | {"paliwo": "Elektryczny", "lokalnie": False, "z_api": True})
    widok.e_vin.value = "5YJ3E1EA7KF000001"

    asyncio.run(widok.rozkoduj_vin(None))

    assert widok.e_pal.value == "Elektryczny" and widok.e_bateria.visible


# ============================================================ AUTO Z PLIKU

def test_rozdzielanie_i_porzadkowanie_nazw_z_pliku():
    assert rozdziel_nazwe("Skoda Octavia III") == ("Škoda", "Octavia III")
    assert rozdziel_nazwe("vw golf") == ("Volkswagen", "golf")
    assert rozdziel_nazwe("Alfa Romeo Giulia") == ("Alfa Romeo", "Giulia")
    assert rozdziel_nazwe("Auris z Fuelio") == (None, "Auris z Fuelio")
    assert (marka_z_pliku("toyota"), marka_z_pliku("bmw"), marka_z_pliku("")) == ("Toyota", "BMW", "")
    assert (ladna_nazwa("auris"), ladna_nazwa("Golf GTI"), ladna_nazwa("x5")) == ("Auris", "Golf GTI", "X5")


def test_pojazd_z_pliku_fuelio_hybryda_w_milach_i_galonach(tmp_path):
    wiersze = db.wczytaj_wiersze_csv(_plik_fuelio(tmp_path, FUELIO_USA_PHEV))
    wynik = db.pojazd_z_pliku_importu("fuelio", wiersze)

    assert (wynik["marka"], wynik["model"], wynik["rok"], wynik["typ_paliwa"]) == \
           ("toyota", "prius", 2020, "Hybryda plug-in")
    assert (wynik["pojemnosc_baku"], wynik["pojemnosc_baterii"]) == ("43,2", "8,8")
    rozbior = db.rozbierz_plik_importu("fuelio", wiersze)
    czesc = next(c for c in rozbior["czesci"] if "przebieg" in c["mapowanie"])
    mile = max(float(w[czesc["mapowanie"]["przebieg"]]) for w in czesc["wiersze"])
    assert wynik["przebieg_km"] == round(mile * db.KM_W_MILI)
    assert db.pojazd_z_pliku_importu(None, wiersze) == dict.fromkeys(db.POLA_POJAZDU_Z_PLIKU)


def test_plik_fuelio_wypelnia_kroki_i_trafia_do_importu(ekran, tmp_path):
    strona, trasy = ekran
    stan = pomoce.stan_aplikacji()
    stan.plik_importu = utils.odczytaj_plik_innej_aplikacji(_plik_fuelio(tmp_path))
    widok = pomoce.zbuduj_widok(PierwszeAutoView, strona, stan)

    assert (widok.e_marka.value, widok.e_model.value, widok.e_rok.value, widok.paliwo) == \
           ("Toyota", "Auris", "2018", "Benzyna")
    assert widok.e_przebieg.value == "14500" and "bak 50 l" in widok.t_z_pliku.value
    assert "vehicle-1-sync.csv" in pomoce.napisy(widok) and widok._czy_zmieniono()
    for _ in range(3):
        widok._dalej()

    assert trasy == ["/import"] and db.pobierz_dane_pojazdu(stan.auto_id)["pojemnosc_baku"] == "50"
    assert _odczyty(stan.auto_id) == [], "stan licznika z pliku przyjdzie z importem, nie jako odczyt z dziś"
    importer = pomoce.zbuduj_widok(ImportCSVView, strona, stan)
    assert stan.plik_importu is None and importer.btn_importuj.visible and importer.gotowe
    assert "plik z Fuelio" in importer.t_plik.value


def test_kopia_wybrana_jako_plik_z_fuelio_idzie_do_okna_kopii(ekran, tmp_path, monkeypatch):
    strona, trasy = ekran
    stan = pomoce.stan_aplikacji()
    kopia = tmp_path / "kopia_baza.zip"
    with zipfile.ZipFile(kopia, "w") as zf:
        zf.write(db.BAZA_DANYCH, arcname=os.path.basename(db.BAZA_DANYCH))
    wybory = [str(kopia), _plik_fuelio(tmp_path)]
    zapytane = []

    async def wybierz(**_):
        return [SimpleNamespace(path=wybory.pop(0))]

    strona.page.zalacznik_picker = SimpleNamespace(pick_files=wybierz)
    strona.page.zapytaj_o_import = zapytane.append
    monkeypatch.setattr(utils.pierwsze_kroki, "pokaz_ladowanie", lambda *a: None)
    monkeypatch.setattr(utils.pierwsze_kroki, "ukryj_ladowanie", lambda *a: None)

    asyncio.run(utils.pierwsze_kroki._wybierz_plik(strona.page, stan))
    assert zapytane == [str(kopia)] and stan.plik_importu is None

    asyncio.run(utils.pierwsze_kroki._wybierz_plik(strona.page, stan))
    assert stan.plik_importu["aplikacja"] == "fuelio" and trasy == [utils.TRASA_PIERWSZEGO_AUTA]


# ============================================================ „CO DALEJ”

def test_co_dalej_odhacza_kroki_i_znika_po_ostatnim(baza):
    auto_id = db.dodaj_pojazd({"nazwa": "Kia Ceed", "marka": "Kia", "model": "Ceed", "typ_paliwa": "Benzyna"})
    assert db.kroki_co_dalej(auto_id) is None
    db.zacznij_co_dalej(auto_id)
    assert [k["zrobione"] for k in db.kroki_co_dalej(auto_id)] == [False] * 4
    assert db.kroki_co_dalej(auto_id + 1) is None

    pomoce.wstaw("tankowania", auto_id=auto_id, data="01.12.2026", litry=40, kwota=250, przebieg=10000)
    db.zanotuj_kopie_reczna()
    with db.polacz_baze() as conn:
        conn.execute("UPDATE samochody SET wspolny_pojazd_id='abc' WHERE id=?", (auto_id,))
    assert [k["zrobione"] for k in db.kroki_co_dalej(auto_id)] == [True, True, True, False]

    with db.polacz_baze() as conn:
        conn.execute("UPDATE samochody SET olej_typ='5W-30' WHERE id=?", (auto_id,))
    assert db.kroki_co_dalej(auto_id) is None and db.auto_co_dalej() is None


def test_co_dalej_na_kokpicie_chowa_krzyzyk(ekran):
    strona, _ = ekran
    auto_id = db.dodaj_pojazd({"nazwa": "Kia Ceed", "marka": "Kia", "model": "Ceed", "typ_paliwa": "Elektryczny"})
    db.zacznij_co_dalej(auto_id)
    stan = pomoce.stan_aplikacji(auto_id, "Kia Ceed")

    napisy = pomoce.napisy(pomoce.zbuduj_widok(MainView, strona, stan))
    assert {"Co dalej?", "Pierwsze ładowanie", "Kopia poza telefonem", "Zaproś domownika"} <= set(napisy)

    karta = utils.karta_co_dalej(strona.page, stan, db.kroki_co_dalej(auto_id), {})
    krzyzyk = next(k for k in pomoce.kontrolki(karta) if isinstance(k, ft.IconButton))
    krzyzyk.on_click(None)
    assert db.auto_co_dalej() is None and not karta.visible


def test_usuniete_auto_gasi_co_dalej(baza):
    auto_id = db.dodaj_pojazd({"nazwa": "Opel Astra", "marka": "Opel", "model": "Astra", "typ_paliwa": "LPG"},
                              przebieg_km=120000, podzespoly=db.domyslne_zadania("LPG"))
    db.zacznij_co_dalej(auto_id)
    with db.polacz_baze() as conn:
        conn.execute("DELETE FROM samochody WHERE id=?", (auto_id,))

    assert db.kroki_co_dalej(auto_id) is None and db.auto_co_dalej() is None


# ============================================================ ROUTER

def test_router_otwiera_pierwsze_auto_a_klodka_je_zamyka(baza, monkeypatch):
    monkeypatch.setattr(ft, "run", lambda *args, **kwargs: None)
    import log
    import main

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    strona = pomoce.zbuduj_strone()
    page = strona.page
    monkeypatch.setattr(type(page), "run_task", lambda self, *args, **kwargs: None)
    main.main(page)

    utils.przejdz(page, utils.TRASA_PIERWSZEGO_AUTA)
    assert [type(w).__name__ for w in page.views] == ["MainView", "PierwszeAutoView"]

    klodki = []
    monkeypatch.setattr(db, "wolno_dodac_pojazd", lambda: False)
    monkeypatch.setattr(utils, "pokaz_premium", lambda page, powod: klodki.append(powod))
    utils.przejdz(page, "/")
    utils.przejdz(page, utils.TRASA_PIERWSZEGO_AUTA)
    assert klodki == ["pojazd"]
