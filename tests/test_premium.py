"""Premium i reklamy (08.12.2026): wersja sklepowa po katalogu danych, kłódki (drugie własne auto,
zakładanie współdzielenia, plik pojazdu), zdarzenia zakupu i sprawdzenie przy starcie, baner pod
listami i statystykami, ekran Premium oraz spójność konfiguracji (pyproject, requirements, Dart, AdMob)."""
import asyncio
import json
import pathlib
import re
import tomllib
from types import SimpleNamespace

import flet as ft
import pytest

import audyty
import db
import pomoce
import utils
import zbuduj_do_sklepu as sklep

KORZEN = pathlib.Path(__file__).resolve().parent.parent
ROZSZERZENIE = KORZEN / "rozszerzenia" / "flet_platnosci" / "src"
DART = ROZSZERZENIE / "flutter" / "flet_platnosci"
KATALOG_SKLEPU = f"/data/user/0/{db.PAKIET_SKLEPU}/files/data"


@pytest.fixture
def wersja_ze_sklepu(baza, monkeypatch):
    """Instalacja ze Sklepu Play bez Premium: katalog danych Androida w folderze pakietu sklepu."""
    monkeypatch.setattr(db.premium, "STORAGE_PATH", KATALOG_SKLEPU)
    return baza


@pytest.fixture
def telefon_z_reklamami(wersja_ze_sklepu, monkeypatch):
    """Android ze zgodą na reklamy; baner to zwykły kontener (Dart reklam działa tylko na telefonie)."""
    monkeypatch.setattr(utils.reklamy, "_android", lambda page: True)
    monkeypatch.setattr(utils.reklamy, "fta", SimpleNamespace(
        BannerAd=lambda **kw: ft.Container(data="baner", width=kw["width"], height=kw["height"])))

    def zgoda(page):
        utils.reklamy._stan_reklam(page).update(gotowe=True, mozna=True)
    return zgoda


def _pojazd(nazwa, **pola):
    return pomoce.wstaw("samochody", nazwa=nazwa, **pola)


def _pyproject():
    return tomllib.loads((KORZEN / "pyproject.toml").read_text(encoding="utf-8"))


def _uruchom_aplikacje(monkeypatch):
    monkeypatch.setattr(ft, "run", lambda *args, **kwargs: None)
    import log
    import main

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    db.zapisz_widziana_wersje(db.WERSJA_APLIKACJI)
    strona = pomoce.zbuduj_strone()
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, *args, **kwargs: None)
    main.main(strona.page)
    return strona, main


def _baner_widoku(widok):
    """Kontener banera z dolnego paska widoku albo None."""
    pasek = widok.bottom_appbar
    if pasek is None:
        return None
    kontener = pasek.content
    return kontener if getattr(kontener.content, "data", None) == "baner" else None


# --- wersja, zakup i kłódki w danych ---

def test_wersja_sklepowa_tylko_w_folderze_pakietu_sklepu(baza, monkeypatch):
    assert not db.wersja_sklepowa() and db.czy_odblokowane() and not db.czy_pokazywac_reklamy()
    for katalog, sklepowa in ((KATALOG_SKLEPU, True), (f"/data/data/{db.PAKIET_SKLEPU}/files/data", True),
                              ("/data/user/0/com.flet.cars_app/files/data", False),
                              ("/tmp/pl.leemac.app.kopia/data", False), ("", False)):
        monkeypatch.setattr(db.premium, "STORAGE_PATH", katalog)
        assert db.wersja_sklepowa() is sklepowa, katalog
    assert db.PAKIET_SKLEPU == _pyproject()["tool"]["sklep_play"]["bundle_id"]


def test_zakup_odblokowuje_i_zostaje_przy_urzadzeniu(wersja_ze_sklepu):
    assert db.czy_pokazywac_reklamy() and not db.czy_odblokowane()
    assert db.zapisz_premium(True) is True and db.zapisz_premium(True) is False
    assert db.czy_odblokowane() and not db.czy_pokazywac_reklamy()
    assert db.KLUCZ_PREMIUM.startswith(db.PRZEDROSTKI_USTAWIEN_URZADZENIA), "kopia z innego telefonu go nie nadpisze"
    assert db.ustawienia_kopii_urzadzenia().get(db.KLUCZ_PREMIUM) == "1"
    assert db.ustawienie_interfejsu(db.KLUCZ_PREMIUM), "zapis zakupu nie unieważnia metryk"
    assert db.zapisz_premium(False) is True and db.czy_pokazywac_reklamy()


def test_drugie_wlasne_auto_wymaga_premium(wersja_ze_sklepu):
    assert db.liczba_wlasnych_pojazdow() == 0 and db.wolno_dodac_pojazd(), "pierwsze auto zawsze"
    _pojazd("Astra")
    assert not db.wolno_dodac_pojazd() and not db.wolno_udostepnic_pojazd()
    _pojazd("Sprzedane", status=db.STATUS_POJAZDU_SPRZEDANY)
    _pojazd("Udostępnione przeze mnie", rola_wspoldzielenia=db.ROLA_WLASCICIEL)
    for rola in (db.ROLA_PELNA, db.ROLA_WSPOLAUTOR, db.ROLA_PODGLAD):
        _pojazd(f"Dołączone {rola}", rola_wspoldzielenia=rola)
    assert db.liczba_wlasnych_pojazdow() == 2, "sprzedane i dołączone kodem się nie liczą"
    db.zapisz_premium(True)
    assert db.wolno_dodac_pojazd() and db.wolno_udostepnic_pojazd()


def test_poza_sklepem_bez_klodek(baza):
    _pojazd("A")
    _pojazd("B")
    assert db.wolno_dodac_pojazd() and db.wolno_udostepnic_pojazd() and not db.czy_pokazywac_reklamy()


# --- kłódki w interfejsie ---

def test_router_zamienia_drugie_auto_na_ekran_premium(wersja_ze_sklepu, monkeypatch):
    _pojazd("Astra")
    strona, main = _uruchom_aplikacje(monkeypatch)
    page = strona.page
    utils.przejdz(page, "/auto/nowy")
    widok = page.views[-1]
    assert type(widok).__name__ == "PremiumView" and widok.route == "/premium/pojazd"
    assert db.POWODY_PREMIUM["pojazd"] in pomoce.napisy(widok)
    assert main._cel_trasy(["premium"])[0] is False

    db.zapisz_premium(True)
    utils.przejdz(page, "/auto/nowy")
    assert type(page.views[-1]).__name__ == "FormularzAutoView"


def test_zakladanie_wspoldzielenia_za_klodka(wersja_ze_sklepu, monkeypatch):
    from views.wspoldzielenie_view import WspoldzielenieView

    auto_id = _pojazd("Astra")
    strona = pomoce.zbuduj_strone()
    zadania, przejscia = [], []
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, f, *a, **k: zadania.append(f.__name__))
    monkeypatch.setattr(utils.premium, "przejdz", lambda page, trasa: przejscia.append(trasa))
    widok = pomoce.zbuduj_widok(WspoldzielenieView, strona, pomoce.stan_aplikacji(auto_id, "Astra"))
    napisy = " ".join(pomoce.napisy(widok))
    assert "Zakładanie współdzielenia jest w Premium" in napisy and "Dołącz" in napisy

    widok._udostepnij(None)
    assert przejscia == ["/premium/wspoldzielenie"] and zadania == []
    db.zapisz_premium(True)
    widok._udostepnij(None)
    assert przejscia == ["/premium/wspoldzielenie"] and zadania == ["_zrob"]


@pytest.mark.parametrize("sprzedany, zastap, kloda", [(False, False, True), (True, False, False),
                                                       (False, True, False)])
def test_plik_pojazdu_drugie_auto_za_klodka(wersja_ze_sklepu, monkeypatch, sprzedany, zastap, kloda):
    auto_id = _pojazd("Astra")
    okna, zadania, przejscia = [], [], []
    monkeypatch.setattr(utils.plik_pojazdu, "otworz_dialog", lambda page, dlg: okna.append(dlg))
    monkeypatch.setattr(utils.plik_pojazdu, "zamknij_dialog", lambda page, dlg: None)
    monkeypatch.setattr(utils.premium, "przejdz", lambda page, trasa: przejscia.append(trasa))
    strona = pomoce.zbuduj_strone()
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, f, *a, **k: zadania.append(f.__name__))
    podglad = {"plik": "auto.zip", "opis_auta": "Opel Astra", "nr_rej": "", "vin": "", "nazwa": "Astra 2",
               "utworzono": "", "aplikacja": "", "sekcje": [], "pliki": 0, "rozmiar": 0, "sprzedany": sprzedany,
               "uwagi": [], "ten_sam": {"id": auto_id, "nazwa": "Astra", "po_czym": "VIN", "wspolny": False}
               if zastap else None}
    utils.pokaz_podglad_pojazdu(strona.page, pomoce.stan_aplikacji(auto_id, "Astra"), "auto.zip", podglad)
    przyciski = {pomoce.napisy(b)[0]: b for b in okna[0].actions}
    przyciski["Zastąp" if zastap else "Wczytaj"].on_click(None)
    assert przejscia == (["/premium/pojazd"] if kloda else [])
    assert zadania == ([] if kloda else ["_wczytaj"])


# --- zakup i sprawdzenie w Sklepie Play ---

def test_zdarzenie_zakupu_wlacza_premium_raz(wersja_ze_sklepu, monkeypatch):
    komunikaty, odswiezenia = [], []
    monkeypatch.setattr(utils.premium, "pokaz_komunikat", lambda page, tekst, *a: komunikaty.append(tekst))
    monkeypatch.setattr(utils.premium, "odswiez_ekran", lambda page: odswiezenia.append(1))
    strona = pomoce.zbuduj_strone()
    page = strona.page

    def zdarzenie(produkt, stan):
        utils.obsluz_zakup(page, json.dumps({"produkt": produkt, "stan": stan, "komunikat": ""}))

    zdarzenie("inny_produkt", "kupione")
    zdarzenie(db.PRODUKT_PREMIUM, "anulowane")
    utils.obsluz_zakup(page, "to nie JSON")
    assert not db.czy_premium_kupione() and komunikaty == []
    zdarzenie(db.PRODUKT_PREMIUM, "oczekuje")
    assert not db.czy_premium_kupione(), "płatność oczekująca jeszcze nie odblokowuje"
    zdarzenie(db.PRODUKT_PREMIUM, "kupione")
    zdarzenie(db.PRODUKT_PREMIUM, "przywrocone")
    assert db.czy_premium_kupione() and odswiezenia == [1]
    assert len(komunikaty) == 2 and "czeka" in komunikaty[0] and "Dziękuję" in komunikaty[1]
    zdarzenie(db.PRODUKT_PREMIUM, "blad")
    assert db.czy_premium_kupione() and "nie udał" in komunikaty[-1]


class _SklepPlay:
    """Usługa płatności w miniaturze: `posiadane()` oddaje wynik albo rzuca błąd."""

    def __init__(self, wynik=None, blad=None, produkty=None):
        self.wynik, self.blad, self.produkty_sklepu = wynik, blad, produkty or {}

    async def posiadane(self):
        if self.blad:
            raise self.blad
        return self.wynik

    async def produkty(self, identyfikatory):
        return {"produkty": [p for p in self.produkty_sklepu if p["id"] in identyfikatory], "brak": [], "blad": ""}


@pytest.mark.parametrize("wynik, przed, po", [
    ({"ok": True, "produkty": [db.PRODUKT_PREMIUM]}, False, True),
    ({"ok": True, "produkty": []}, True, False),
    ({"ok": False, "produkty": [], "blad": "SERVICE_UNAVAILABLE"}, True, True),
    (None, True, True),
], ids=["nowy telefon", "zwrot pieniedzy", "sklep nie odpowiada", "bez sieci"])
def test_start_pyta_sklep_play_o_zakup(wersja_ze_sklepu, monkeypatch, wynik, przed, po):
    db.zapisz_premium(przed)
    usluga = _SklepPlay(wynik, None if wynik else RuntimeError("brak sieci"))
    monkeypatch.setattr(utils.premium, "_usluga_platnosci", lambda page: usluga)
    odswiezenia = []
    monkeypatch.setattr(utils.premium, "odswiez_ekran", lambda page: odswiezenia.append(1))
    strona = pomoce.zbuduj_strone()
    asyncio.run(utils.sprawdz_premium_po_starcie(strona.page))
    assert db.czy_premium_kupione() is po and len(odswiezenia) == int(przed != po)


def test_cena_tylko_produktu_premium(wersja_ze_sklepu, monkeypatch):
    strona = pomoce.zbuduj_strone()
    page = strona.page
    assert asyncio.run(utils.cena_premium(page)) == "", "poza telefonem ze sklepu bez ceny"
    usluga = _SklepPlay(produkty=[{"id": "inne", "cena": "1,00 zł"}, {"id": db.PRODUKT_PREMIUM, "cena": "24,99 zł"}])
    monkeypatch.setattr(utils.premium, "_usluga_platnosci", lambda page: usluga)
    assert asyncio.run(utils.cena_premium(page)) == "24,99 zł"


# --- baner reklamy ---

def test_baner_pod_lista_nie_w_formularzu_i_dopiero_po_zgodzie(telefon_z_reklamami):
    from views.formularze import FormularzAutoView
    from views.warsztaty_view import WarsztatyView

    auto_id = _pojazd("Astra")
    strona = pomoce.zbuduj_strone()
    stan = pomoce.stan_aplikacji(auto_id, "Astra")
    lista = pomoce.zbuduj_widok(WarsztatyView, strona, stan)
    utils.dolacz_baner(strona.page, lista)
    assert _baner_widoku(lista) is None, "bez zebranej zgody nie ma banera"

    telefon_z_reklamami(strona.page)
    utils.dolacz_baner(strona.page, lista)
    baner = _baner_widoku(lista)
    assert baner is not None and baner.height == utils.WYSOKOSC_BANERU + 2 * utils.ODSTEP_BANERU
    assert isinstance(lista.bottom_appbar, ft.SafeArea), "baner w dolnym pasku — przycisk „+” stoi nad nim"

    formularz = pomoce.zbuduj_widok(FormularzAutoView, strona, stan)
    utils.dolacz_baner(strona.page, formularz)
    assert formularz.bottom_appbar is None

    db.zapisz_premium(True)
    druga = pomoce.zbuduj_widok(WarsztatyView, strona, stan)
    utils.dolacz_baner(strona.page, druga)
    assert _baner_widoku(druga) is None, "Premium bez reklam"


def test_baner_ekranu_glownego_tylko_na_listach_i_analizie(telefon_z_reklamami):
    from views.ekran_glowny import MainView

    auto_id = _pojazd("Astra")
    strona = pomoce.zbuduj_strone()
    telefon_z_reklamami(strona.page)
    stan = pomoce.stan_aplikacji(auto_id, "Astra")
    for zakladka, z_banerem in ((0, False), (1, True), (2, True), (3, True)):
        stan.zakladka = zakladka
        widok = pomoce.zbuduj_widok(MainView, strona, stan)
        utils.dolacz_baner(strona.page, widok)
        miejsce = widok.miejsce_na_reklame
        assert miejsce.visible is z_banerem, zakladka
        assert (getattr(miejsce.content, "data", None) == "baner") is z_banerem, zakladka
        assert widok.navigation_bar.content.controls[-1] is widok.pasek_zakladek, "baner NAD zakładkami"

    db.zapisz_premium(True)
    widok = pomoce.zbuduj_widok(MainView, strona, stan)
    assert widok.miejsce_na_reklame is None and widok.navigation_bar.content is widok.pasek_zakladek


def test_router_dokleja_baner_ekranowi_na_wierzchu(telefon_z_reklamami, monkeypatch):
    _pojazd("Astra")
    strona, _ = _uruchom_aplikacje(monkeypatch)
    page = strona.page
    telefon_z_reklamami(page)
    utils.przejdz(page, "/warsztaty")
    assert type(page.views[-1]).__name__ == "WarsztatyView" and _baner_widoku(page.views[-1]) is not None
    utils.przejdz(page, "/ustawienia")
    assert page.views[-1].bottom_appbar is None


class _ZgodaGoogle:
    """ConsentManager w miniaturze: `blad` — UMP nie odpowiada (np. testowe ID aplikacji)."""

    def __init__(self, blad=None, mozna=True):
        self.blad, self.mozna, self.wywolania = blad, mozna, []

    async def _krok(self, nazwa, wynik=None):
        self.wywolania.append(nazwa)
        if self.blad:
            raise self.blad
        return wynik

    async def request_consent_info_update(self):
        return await self._krok("aktualizacja")

    async def load_and_show_consent_form_if_required(self):
        return await self._krok("okno")

    async def can_request_ads(self):
        return await self._krok("mozna", self.mozna)

    async def get_privacy_options_requirement_status(self):
        return await self._krok("opcje", "required")


@pytest.mark.parametrize("testowe_id, blad, mozna", [
    (True, RuntimeError("Publisher misconfiguration"), True),
    (False, RuntimeError("brak sieci"), False),
    (False, None, True),
], ids=["testowe ID bez UMP", "prawdziwe ID bez zgody", "prawdziwe ID ze zgoda"])
def test_zgoda_na_reklamy_przy_starcie(wersja_ze_sklepu, monkeypatch, testowe_id, blad, mozna):
    if not testowe_id:
        monkeypatch.setattr(db, "ADMOB_ID_APLIKACJI", "ca-app-pub-1234567890123456~1234567890")
    zgoda = _ZgodaGoogle(blad)
    monkeypatch.setattr(utils.reklamy, "_android", lambda page: True)
    monkeypatch.setattr(utils.reklamy, "fta", SimpleNamespace(
        PrivacyOptionsRequirementStatus=SimpleNamespace(REQUIRED="required")))
    monkeypatch.setattr(utils.reklamy, "_menedzer_zgody", lambda page: zgoda)
    strona = pomoce.zbuduj_strone()
    asyncio.run(utils.przygotuj_reklamy(strona.page))
    stan = utils.reklamy._stan_reklam(strona.page)
    assert stan["gotowe"] and stan["mozna"] is mozna
    assert utils.wymaga_opcji_prywatnosci_reklam(strona.page) is (blad is None)
    assert zgoda.wywolania[:2] == ["aktualizacja", "okno"], "okno zgody zawsze po aktualizacji informacji"

    db.zapisz_premium(True)
    druga = pomoce.zbuduj_strone()
    zgoda.wywolania.clear()
    asyncio.run(utils.przygotuj_reklamy(druga.page))
    assert zgoda.wywolania == [] and not utils.reklamy._stan_reklam(druga.page)["gotowe"], "z Premium bez okna zgody"


def test_lista_ekranow_z_banerem_to_listy_i_statystyki():
    klasy = pomoce.klasy_widokow()
    assert utils.WIDOKI_Z_BANEREM <= set(klasy), utils.WIDOKI_Z_BANEREM - set(klasy)
    assert not any(n.startswith("Formularz") for n in utils.WIDOKI_Z_BANEREM)
    bez_reklam = {"PremiumView", "UstawieniaView", "PolitykaView", "WspoldzielenieView", "PojazdView",
                  "EksportView", "ImportCSVView", "KoszView", "SzukajView", "CoNowegoView", "MainView"}
    assert not (utils.WIDOKI_Z_BANEREM & bez_reklam)
    assert utils.ZAKLADKI_Z_BANEREM == {1, 2, 3}, "Kokpit (0) bez reklamy"


# --- ekrany ---

@pytest.mark.parametrize("powod", [None, "pojazd", "wspoldzielenie"])
def test_ekran_premium_w_sklepie(wersja_ze_sklepu, powod):
    from views.premium_view import PremiumView

    strona = pomoce.zbuduj_strone()
    strona.page.width = audyty.SZEROKOSC_TELEFONU
    widok = PremiumView(strona.page, pomoce.stan_aplikacji(), powod)
    napisy = pomoce.napisy(widok)
    assert {"Kup Premium", "Przywróć zakup", "Prywatność reklam"} <= set(napisy)
    assert (db.POWODY_PREMIUM[powod] in napisy) if powod else not set(db.POWODY_PREMIUM.values()) & set(napisy)
    assert audyty.znajdz_uciete_napisy(widok) == []
    assert audyty.znajdz_expand_bez_ograniczenia(widok) == [] and audyty.znajdz_expand_w_kontenerze(widok) == []

    db.zapisz_premium(True)
    po_zakupie = pomoce.napisy(PremiumView(strona.page, pomoce.stan_aplikacji(), powod))
    assert "Kup Premium" not in po_zakupie and "Prywatność reklam" not in po_zakupie
    assert "Premium działa — dziękuję!" in po_zakupie
    if powod:
        assert PremiumView.DALEJ[powod][0] in po_zakupie


def test_ekran_premium_poza_sklepem_i_w_rejestrze(baza):
    from views.premium_view import PremiumView

    strona = pomoce.zbuduj_strone()
    napisy = pomoce.napisy(PremiumView(strona.page, pomoce.stan_aplikacji(), "pojazd"))
    assert "Ta wersja ma wszystko odblokowane" in napisy and "Kup Premium" not in napisy
    assert "Dodaj pojazd" in napisy
    ekran = utils.EKRANY_WG_ID["premium"]
    assert ekran["trasa"] == "/premium" and ekran["wymaga_pojazdu"] is False


def test_ustawienia_maja_premium_i_zgode_na_reklamy_tylko_przy_reklamach(baza, monkeypatch):
    from views.settings_view import UstawieniaView

    def zbuduj():
        strona = pomoce.zbuduj_strone()
        strona.page.width = audyty.SZEROKOSC_TELEFONU
        return pomoce.zbuduj_widok(UstawieniaView, strona, pomoce.stan_aplikacji())

    napisy = pomoce.napisy(zbuduj())
    assert "Premium" in napisy and "Prywatność reklam" not in napisy
    monkeypatch.setattr(db.premium, "STORAGE_PATH", KATALOG_SKLEPU)
    widok = zbuduj()
    assert "Prywatność reklam" in pomoce.napisy(widok)
    assert audyty.znajdz_uciete_napisy(widok) == []


# --- konfiguracja: build, AdMob, rozszerzenie Dart, polityka ---

def test_zaleznosci_buildu_to_requirements_plus_rozszerzenie():
    pyproject = _pyproject()
    wymagania = [linia.strip() for linia in (KORZEN / "requirements.txt").read_text(encoding="utf-8").splitlines()
                 if linia.strip() and not linia.startswith("#")]
    assert set(pyproject["project"]["dependencies"]) == set(wymagania) | {"flet-platnosci"}, \
        "flet build bierze zależności z pyproject.toml — requirements.txt i ta lista muszą się zgadzać"
    assert pyproject["tool"]["flet"]["dev_packages"] == {"flet-platnosci": "rozszerzenia/flet_platnosci"}
    assert (KORZEN / "rozszerzenia" / "flet_platnosci" / "pyproject.toml").is_file()
    assert "rozszerzenia" in pyproject["tool"]["flet"]["app"]["exclude"]
    wersja_fleta = next(w.split("==")[1] for w in wymagania if w.startswith("flet=="))
    assert f"flet-ads=={wersja_fleta}" in wymagania, "rozszerzenia Fleta w tej samej wersji co Flet"
    assert "!rozszerzenia/*/src/flutter/*/lib/" in (KORZEN / ".gitignore").read_text(encoding="utf-8").split(), \
        "wzorzec „lib/” z .gitignore wyciąłby z repo kod Dart rozszerzenia"


def test_identyfikatory_admob_spojne_a_skrypt_ostrzega_o_testowych():
    pyproject = _pyproject()
    meta = pyproject["tool"]["flet"]["android"]["meta_data"]
    assert meta[sklep.KLUCZ_ADMOB] == db.ADMOB_ID_APLIKACJI
    assert re.fullmatch(r"ca-app-pub-\d{16}~\d{10}", db.ADMOB_ID_APLIKACJI)
    assert re.fullmatch(r"ca-app-pub-\d{16}/\d{10}", db.ADMOB_ID_BANERU)
    assert db.ADMOB_ID_BANERU.split("/")[0] == db.ADMOB_ID_APLIKACJI.split("~")[0], "jedno konto AdMob"
    assert sklep.ADMOB_TESTOWY == db.ADMOB_WYDAWCA_TESTOWY

    testowe = db.ADMOB_ID_APLIKACJI.startswith(db.ADMOB_WYDAWCA_TESTOWY)
    assert bool(sklep.ostrzezenia_wydania(pyproject)) is testowe
    meta[sklep.KLUCZ_ADMOB] = "ca-app-pub-1234567890123456~1234567890"
    assert sklep.ostrzezenia_wydania(pyproject) == []
    del meta[sklep.KLUCZ_ADMOB]
    with pytest.raises(sklep.BladWydania):
        sklep.ostrzezenia_wydania(pyproject)


def test_rozszerzenie_platnosci_dart_zgadza_sie_z_pythonem():
    import flet_platnosci

    zrodlo = (ROZSZERZENIE / "flet_platnosci" / "__init__.py").read_text(encoding="utf-8")
    usluga = (DART / "lib" / "src" / "platnosci.dart").read_text(encoding="utf-8")
    metody = set(re.findall(r'_invoke_method\(\s*"(\w+)"', zrodlo))
    assert metody and metody == set(re.findall(r'case "(\w+)":', usluga))
    assert set(re.findall(r'triggerEvent\(\s*"(\w+)"', usluga)) == {"zakup"} and "on_zakup" in zrodlo
    assert set(re.findall(r'return "(\w+)";', usluga)) == set(flet_platnosci.STANY_ZAKUPU)

    typ = re.search(r'@ft\.control\("(\w+)"\)', zrodlo).group(1)
    assert f'case "{typ}":' in (DART / "lib" / "src" / "extension.dart").read_text(encoding="utf-8")
    assert "show Extension" in (DART / "lib" / "flet_platnosci.dart").read_text(encoding="utf-8")
    pubspec = (DART / "pubspec.yaml").read_text(encoding="utf-8")
    assert re.search(r"^name: flet_platnosci$", pubspec, re.M), "nazwa = folder = biblioteka lib/<nazwa>.dart"
    android = re.search(r"^  in_app_purchase_android: \^0\.(\d+)", pubspec, re.M)
    assert android and int(android.group(1)) >= 5, "Sklep Play wymaga Billing Library 8+ (in_app_purchase_android 0.5)"


def test_polityka_opisuje_reklamy_i_platnosci():
    tekst = (KORZEN / db.PLIK_POLITYKI_PRYWATNOSCI).read_text(encoding="utf-8")
    for fraza in ("Google AdMob", "identyfikator reklamowy", "Prywatność reklam", "Premium",
                  "art. 6 ust. 1 lit. a RODO", "aplikacja nie widzi numeru karty"):
        assert fraza in tekst, fraza
    assert "Aplikacja nie wyświetla reklam" not in tekst, "stara obietnica „bez reklam” nie może zostać"
