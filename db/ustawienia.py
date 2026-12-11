"""Ustawienia globalne i per-pojazd: motyw, waluta, jednostki, progi."""

import json
from datetime import date
from typing import Any

from .stale import DNI_PRZYPOMNIENIA_O_ODCZYCIE, DNI_PRZYPOMNIENIA_O_ODCZYCIE_OPCJE, JEDNOSTKI_DYSTANSU, JEDNOSTKI_SPALANIA, JEDNOSTKI_ZUZYCIA_EV, KLUCZE_TERMINOW, KOLEJNOSC_TRYBOW_MOTYWU, KOLORY_MOTYWU, PROG_DNI_POWIADOMIEN, PROG_KM_POWIADOMIEN, TRYBY_EWIDENCJI, TRYB_EWIDENCJI_DOMYSLNY, WALUTY
from .polaczenie import polacz_baze


def pobierz_ustawienie(klucz, domyslna=None):
    with polacz_baze() as conn:
        c = conn.cursor()
        c.execute("SELECT wartosc FROM ustawienia WHERE klucz=?", (klucz,))
        w = c.fetchone()
        return w[0] if w else domyslna


# Klucze samego STANU INTERFEJSU (pozycja, układ kafelków, ostatnie wyszukiwania): ich
# zapis nie unieważnia pamięci metryk (db/pamiec.py) — router zapisuje pozycję przy
# każdym przejściu.
USTAWIENIA_INTERFEJSU = frozenset({
    "ostatni_pojazd",
    "ostatnia_zakladka",
    "ostatnia_podzakladka_kosztow",
    "ostatnie_wyszukiwania",        # db.KLUCZ_HISTORII_WYSZUKIWAN
    "okno_przyszlosci",             # db.KLUCZ_OKNA_PRZYSZLOSCI
    "kalendarz_eksport",            # db.KLUCZ_EKSPORTU_KALENDARZA
    "premium_kupione",              # db.KLUCZ_PREMIUM
    "szuflada_zwiniete",
    "co_dalej_pojazd",              # db.KLUCZ_CO_DALEJ
    "powiadomienia_telefonu_kotwice",   # db.KLUCZ_KOTWIC_POWIADOMIEN
    "powiadomienia_telefonu_podpis",    # db.KLUCZ_PODPISU_POWIADOMIEN
    "powiadomienia_telefonu_zapytano",  # db.KLUCZ_ZGODY_POWIADOMIEN
})

# Układ kokpitu: wspólny „kokpit_widgety” i per pojazd „kokpit_widgety_<id>”.
# Metryki liczą się dla kafelka, nie dla jego miejsca w siatce, a kafelek
# dołożony w trybie układania dolicza tylko własne (patrz db.metryki_kokpitu).
PRZEDROSTKI_USTAWIEN_INTERFEJSU = ("kokpit_widgety",)


def ustawienie_interfejsu(klucz) -> bool:
    """Czy zapis tego klucza to tylko pamięć interfejsu (patrz wyżej)."""
    klucz = str(klucz)
    return klucz in USTAWIENIA_INTERFEJSU or klucz.startswith(PRZEDROSTKI_USTAWIEN_INTERFEJSU)


def zapisz_ustawienie(klucz, wartosc):
    # WHERE przy DO UPDATE: zapis tej samej wartości (Ustawienia → „Zapisz”
    # bez żadnej zmiany) nie zmienia wiersza, więc nie unieważnia pamięci metryk.
    with polacz_baze(zmienia_dane=not ustawienie_interfejsu(klucz)) as conn:
        conn.execute(
            "INSERT INTO ustawienia (klucz, wartosc) VALUES (?, ?) "
            "ON CONFLICT(klucz) DO UPDATE SET wartosc=excluded.wartosc "
            "WHERE wartosc IS NOT excluded.wartosc",
            (klucz, wartosc)
        )


def usun_ustawienie(klucz):
    """Kasuje klucz, przez co ustawienie wraca do wartości domyślnej. Używane
    tam, gdzie „brak wpisu” znaczy coś innego niż pusty string — np. próg dni
    dla konkretnego terminu (wtedy obowiązuje globalny) albo układ kokpitu
    pojazdu (wtedy dziedziczy wspólny)."""
    with polacz_baze(zmienia_dane=not ustawienie_interfejsu(klucz)) as conn:
        conn.execute("DELETE FROM ustawienia WHERE klucz=?", (klucz,))


def pobierz_tryb_motywu():
    """Zwraca 'jasny' / 'ciemny' / 'system'. Jeśli nowy klucz nie był jeszcze
    zapisany, migruje w locie ze starego booleanowego 'tryb_ciemny'."""
    w = pobierz_ustawienie("tryb_motywu")
    if w in KOLEJNOSC_TRYBOW_MOTYWU:
        return w
    return "ciemny" if pobierz_ustawienie("tryb_ciemny", "0") == "1" else "jasny"


def zapisz_tryb_motywu(tryb):
    if tryb in KOLEJNOSC_TRYBOW_MOTYWU:
        zapisz_ustawienie("tryb_motywu", tryb)


def pobierz_czysta_czern():
    """Czysta czerń (#000000) w trybie ciemnym — osobne ustawienie, nie czwarty tryb
    motywu, więc działa też z trybem „system”."""
    return pobierz_ustawienie("czysta_czern", "0") == "1"


def zapisz_czysta_czern(wlaczona):
    zapisz_ustawienie("czysta_czern", "1" if wlaczona else "0")


def czy_animacje_interfejsu():
    """Ruch interfejsu (liczby na kokpicie, przejścia zakładek) — JEDNO ustawienie na
    całość, domyślnie włączone. Stary klucz `animacje_kokpitu` czytamy, dopóki nikt nie
    ruszy przełącznika."""
    w = pobierz_ustawienie("animacje_interfejsu")
    if w is None:
        w = pobierz_ustawienie("animacje_kokpitu", "1")
    return (w or "1") == "1"


def zapisz_animacje_interfejsu(wlaczone):
    zapisz_ustawienie("animacje_interfejsu", "1" if wlaczone else "0")


def czy_wibracje():
    """Krótkie wibracje przy zapisie, usuwaniu i przełączaniu — domyślnie włączone."""
    return (pobierz_ustawienie("wibracje", "1") or "1") == "1"


def zapisz_wibracje(wlaczone):
    zapisz_ustawienie("wibracje", "1" if wlaczone else "0")


# Skala tekstu (W-10): mnożnik KAŻDEGO rozmiaru napisu (utils.typografia, motyw).
SKALE_TEKSTU = {"mniejszy": 0.9, "normalny": 1.0, "wiekszy": 1.15}

# Gęstość list (W-10): odstęp między kartami i wypełnienie karty (utils.wyglad).
GESTOSCI_LIST = ("przestronne", "zwarte")


def pobierz_skale_tekstu():
    skala = pobierz_ustawienie("skala_tekstu", "normalny")
    return skala if skala in SKALE_TEKSTU else "normalny"


def zapisz_skale_tekstu(skala):
    if skala in SKALE_TEKSTU:
        zapisz_ustawienie("skala_tekstu", skala)


def pobierz_gestosc_list():
    gestosc = pobierz_ustawienie("gestosc_list", GESTOSCI_LIST[0])
    return gestosc if gestosc in GESTOSCI_LIST else GESTOSCI_LIST[0]


def zapisz_gestosc_list(gestosc):
    if gestosc in GESTOSCI_LIST:
        zapisz_ustawienie("gestosc_list", gestosc)


def czy_chowac_puste_kafelki():
    """Czy kafelek bez treści (budżet bez limitu, zasięg EV w spalinowym, brak
    checklisty, pusty magazyn) ma zniknąć zamiast myślnika. JEDNO ustawienie na
    aplikację — `USTAWIENIA_PER_POJAZD` ma zostać krótka (kosz zapisuje ją po NAZWIE
    funkcji). Domyślnie włączone."""
    return (pobierz_ustawienie("chowaj_puste_kafelki", "1") or "1") == "1"


def zapisz_chowanie_pustych_kafelkow(wlaczone):
    zapisz_ustawienie("chowaj_puste_kafelki", "1" if wlaczone else "0")


def czy_zapamietywac_wyszukiwania():
    """Czy wyszukiwarka ma prowadzić listę ostatnio szukanych fraz. Domyślnie tak.

    Samą listę trzyma `db/wyszukiwanie.py` — tutaj jest tylko przełącznik, bo
    to zwykłe ustawienie interfejsu, a moduł ustawień stoi przed wyszukiwaniem
    w kolejności importów."""
    return (pobierz_ustawienie("historia_wyszukiwan", "1") or "1") == "1"


def zapisz_zapamietywanie_wyszukiwan(wlaczone):
    zapisz_ustawienie("historia_wyszukiwan", "1" if wlaczone else "0")


# ---- „Co nowego” (wydania i logika w db/nowosci.py) ----
# Oba klucze należą do URZĄDZENIA: wczytanie kopii odkłada je i przywraca po przedrostku
# (db/kopie.py).
PRZEDROSTEK_USTAWIEN_NOWOSCI = "nowosci_"
KLUCZ_NOWOSCI_WIDZIANE = "nowosci_widziane"
KLUCZ_NOWOSCI_PO_AKTUALIZACJI = "nowosci_po_aktualizacji"


def pobierz_widziana_wersje():
    """Najnowsze wydanie, które ten telefon już pokazał (np. „2026.10.5”), albo
    None, gdy klucza jeszcze nie ma — telefon nie przeszedł startu z ekranem
    „Co nowego” (start ustawia go zawsze: db.przygotuj_nowosci_po_starcie)."""
    wersja = str(pobierz_ustawienie(KLUCZ_NOWOSCI_WIDZIANE, "") or "").strip()
    return wersja or None


def zapisz_widziana_wersje(wersja):
    zapisz_ustawienie(KLUCZ_NOWOSCI_WIDZIANE, str(wersja))


def czy_pokazywac_nowosci_po_aktualizacji():
    """Czy „Co nowego” ma się otworzyć samo przy pierwszym starcie nowej wersji.
    Domyślnie tak — po to ekran powstał. Wyłączony zostawia odznakę przy
    „Co nowego” w szufladzie."""
    return (pobierz_ustawienie(KLUCZ_NOWOSCI_PO_AKTUALIZACJI, "1") or "1") == "1"


def zapisz_pokazywanie_nowosci_po_aktualizacji(wlaczone):
    zapisz_ustawienie(KLUCZ_NOWOSCI_PO_AKTUALIZACJI, "1" if wlaczone else "0")


def czy_skumulowany_z_cena_zakupu():
    """Czy krzywa kosztu skumulowanego startuje od ceny zakupu, czy od zera — JEDNO
    ustawienie na aplikację, domyślnie włączone. Bez daty lub ceny zakupu krzywa i tak
    rusza od zera."""
    return (pobierz_ustawienie("skumulowany_z_cena_zakupu", "1") or "1") == "1"


def zapisz_skumulowany_z_cena_zakupu(wlaczone):
    zapisz_ustawienie("skumulowany_z_cena_zakupu", "1" if wlaczone else "0")


def pobierz_walute():
    w = pobierz_ustawienie("waluta", "PLN")
    return w if w in WALUTY else "PLN"


def pobierz_jednostke_spalania():
    w = pobierz_ustawienie("jednostka_spalania", "l/100km")
    return w if w in JEDNOSTKI_SPALANIA else "l/100km"


def pobierz_jednostke_zuzycia_ev():
    w = pobierz_ustawienie("jednostka_zuzycia_ev", "kWh/100km")
    return w if w in JEDNOSTKI_ZUZYCIA_EV else "kWh/100km"


def pobierz_jednostke_dystansu():
    """„km” albo „mi”. Globalna dla urządzenia i NIE jedzie do chmury — dane są
    zawsze w km, więc współdzielone auto każdy widzi we własnej jednostce."""
    w = pobierz_ustawienie("jednostka_dystansu", "km")
    return w if w in JEDNOSTKI_DYSTANSU else "km"


def zapisz_jednostke_dystansu(jednostka):
    zapisz_ustawienie("jednostka_dystansu", jednostka if jednostka in JEDNOSTKI_DYSTANSU else "km")


def pobierz_kolor_motywu():
    w = pobierz_ustawienie("kolor_motywu", "Indygo")
    return w if w in KOLORY_MOTYWU else "Indygo"


def pobierz_kolor_auta(auto_id):
    """Zwraca kolor motywu przypisany do KONKRETNEGO pojazdu. Jeśli auto nie ma
    ustawionego własnego koloru (albo żadne auto nie jest aktualnie wybrane),
    zwraca globalny kolor domyślny z Ustawień."""
    if auto_id:
        with polacz_baze() as conn:
            c = conn.cursor()
            c.execute("SELECT kolor_motywu FROM samochody WHERE id=?", (auto_id,))
            w = c.fetchone()
            if w and w[0] in KOLORY_MOTYWU:
                return w[0]
    return pobierz_kolor_motywu()


def _dodatni_int(tekst, domyslna):
    """Liczba > 0 z zapisanego ustawienia albo `domyslna`. Śmieć w bazie (ręczna
    edycja, kopia ze starszej wersji) nie może wywracać każdego ekranu, który
    liczy powiadomienia — a gołe int() rzucało wtedy ValueError."""
    try:
        wartosc = int(float(str(tekst).strip()))
    except (TypeError, ValueError):
        return domyslna
    return wartosc if wartosc > 0 else domyslna


def pobierz_prog_km():
    return _dodatni_int(pobierz_ustawienie("prog_km_powiadomien"), PROG_KM_POWIADOMIEN)


def pobierz_prog_dni():
    return _dodatni_int(pobierz_ustawienie("prog_dni_powiadomien"), PROG_DNI_POWIADOMIEN)


def pobierz_dni_przypomnienia_o_odczycie():
    """Po ilu dniach bez wpisu z przebiegiem przypomnieć o stanie licznika.
    0 = wyłączone. Wartość spoza listy opcji (ręcznie zmieniona baza, stara
    wersja) wraca do domyślnych 30 dni, zamiast wyłączać przypomnienie po cichu."""
    zapisane = pobierz_ustawienie("dni_przypomnienia_o_odczycie")
    try:
        wartosc = int(zapisane)
    except (TypeError, ValueError):
        return DNI_PRZYPOMNIENIA_O_ODCZYCIE
    return wartosc if wartosc in DNI_PRZYPOMNIENIA_O_ODCZYCIE_OPCJE else DNI_PRZYPOMNIENIA_O_ODCZYCIE


def zapisz_dni_przypomnienia_o_odczycie(dni):
    try:
        wartosc = int(dni)
    except (TypeError, ValueError):
        wartosc = DNI_PRZYPOMNIENIA_O_ODCZYCIE
    if wartosc not in DNI_PRZYPOMNIENIA_O_ODCZYCIE_OPCJE:
        wartosc = DNI_PRZYPOMNIENIA_O_ODCZYCIE
    zapisz_ustawienie("dni_przypomnienia_o_odczycie", str(wartosc))


def pobierz_prog_dni_dokumentu(klucz):
    """Próg powiadomień (w dniach) dla KONKRETNEGO terminu — OC, przeglądu,
    apteczki itd. Brak własnego ustawienia oznacza „jak domyślny” i zwraca
    wspólny prog_dni_powiadomien, więc nieruszane terminy zachowują się jak
    przed rozbiciem progów."""
    if klucz not in KLUCZE_TERMINOW:
        return pobierz_prog_dni()
    zapisane = pobierz_ustawienie(f"prog_dni_{klucz}")
    if zapisane in (None, ""):
        return pobierz_prog_dni()
    try:
        wartosc = int(zapisane)
    except (TypeError, ValueError):
        return pobierz_prog_dni()
    return wartosc if wartosc > 0 else pobierz_prog_dni()


def zapisz_prog_dni_dokumentu(klucz, wartosc):
    """Pusta wartość KASUJE własny próg — termin wraca pod wspólny domyślny."""
    if klucz not in KLUCZE_TERMINOW:
        return
    tekst = str(wartosc or "").strip()
    if not tekst:
        usun_ustawienie(f"prog_dni_{klucz}")
        return
    zapisz_ustawienie(f"prog_dni_{klucz}", tekst)


def pobierz_wlasny_prog_dni_dokumentu(klucz):
    """Surowa wartość do formularza Ustawień: "" gdy termin idzie za domyślnym."""
    zapisane = pobierz_ustawienie(f"prog_dni_{klucz}")
    return str(zapisane) if zapisane not in (None, "") else ""


def pobierz_moje_imie():
    """Lokalna nazwa/imię tego użytkownika/urządzenia — dopisywana jako
    'dodane_przez' przy nowych wpisach kosztowych, żeby przy współdzielonym
    pojeździe było widać, kto co dodał. Domyślnie 'Kierowca', dopóki nie
    zostanie ustawiona w Ustawieniach."""
    return pobierz_ustawienie("moje_imie", "Kierowca") or "Kierowca"


def zapisz_moje_imie(imie):
    zapisz_ustawienie("moje_imie", (imie or "").strip() or "Kierowca")


# Zwinięte sekcje szuflady — lista identyfikatorów grup po przecinku. Trzymamy
# ZWINIĘTE, a nie rozwinięte, bo domyślnie wszystko jest otwarte: nowa grupa
# dołożona do rejestru ekranów ma być widoczna od razu, a nie ukryta dlatego, że
# nie było jej na starej liście.
def pobierz_zwiniete_grupy_szuflady() -> list[str] | None:
    """None = układu jeszcze nikt nie ruszał (szuflada startuje zwinięta)."""
    zapisane = pobierz_ustawienie("szuflada_zwiniete")
    if zapisane is None:
        return None
    return [g.strip() for g in zapisane.split(",") if g.strip()]


def zapisz_zwiniete_grupy_szuflady(grupy):
    zapisz_ustawienie("szuflada_zwiniete", ",".join(dict.fromkeys(g for g in grupy if g)))


def przelacz_grupe_szuflady(grupa_id):
    """Zwija albo rozwija jedną sekcję. Zwraca stan PO zmianie (True = zwinięta)."""
    grupy = pobierz_zwiniete_grupy_szuflady() or []
    if grupa_id in grupy:
        grupy = [g for g in grupy if g != grupa_id]
        zwinieta = False
    else:
        grupy.append(grupa_id)
        zwinieta = True
    zapisz_zwiniete_grupy_szuflady(grupy)
    return zwinieta


# Same podpisy — ikony dobiera warstwa UI (utils.IKONY_KOKPITU), bo db.py
# celowo nie zna Fleta (korzysta z niego też eksport PDF i synchronizacja).
KOKPIT_WIDGETY = {
    "koszt_miesiac": "Koszt w tym miesiącu",
    "termin": "Najbliższy termin",
    "ile_zostalo": "Ile zostało do…",
    "przede_mna": "Co przede mną (30 dni)",
    "wykres": "Wykres wydatków (6 mies.)",
    "skumulowany": "Koszt skumulowany",
    "koszt_1000km": "Koszt na 1000 km (okno)",
    "koszt_km": "Koszt eksploatacji / km",
    "spalanie": "Średnie spalanie",
    "przebieg_dzienny": "Średni przebieg dzienny",
    "ostatnia_aktywnosc": "Ostatnia aktywność",
    "kondycja": "Kondycja pojazdu",
    "zasieg_ev": "Realny zasięg na prądzie",
    "obserwacja": "Obserwacja dnia",
    "budzet": "Budżet",
    "zasieg_bak": "Zasięg na baku",
    "prognoza_rok": "Prognoza roczna",
    "opony": "Opony na aucie",
    "checklist": "Checklista przed trasą",
    "oplaty_drogowe": "Opłaty drogowe i mandaty",
    "awarie": "Awarie: udział w koszcie serwisu",
    "do_splaty": "Leasing i kredyt: do spłaty",
    "do_zrobienia": "Do zrobienia",
    "magazyn": "Magazyn — niski stan",
    "ewidencja": "Ewidencja przebiegu: służbowe km",
    "zuzycie_oleju": "Zużycie oleju",
    "zdrowie_danych": "Zdrowie danych",
    "tagi": "Tagi w tym miesiącu",
    "flota": "Flota: wszystkie auta",
    # Kafelki AKCJI: zamiast liczby mają czynność. Te same wpisy, co pod FAB-em
    # w rogu ekranu, plus stan licznika, którego FAB nie ma. Kokpit odpowiadał
    # dotąd wyłącznie na pytanie „co się dzieje”, nigdy „zrób”.
    "akcja_tankowanie": "Akcja: dodaj tankowanie",
    "akcja_paragon": "Akcja: paragon na później",
    "akcja_licznik": "Akcja: zapisz stan licznika",
    "akcja_inny_koszt": "Akcja: dodaj inny koszt",
    "akcja_wizyta": "Akcja: wizyta w warsztacie",
    "akcja_podzespol": "Akcja: dodaj podzespół",
    "akcja_do_zrobienia": "Akcja: dodaj zadanie",
    "akcja_dolewka": "Akcja: dodaj dolewkę",
}

# Kafelki akcji wchodzą tylko do układu DOMYŚLNEGO — pojazd z własnym układem
# (albo ze wspólnym, który ktoś już ułożył) nie zmienia się sam po aktualizacji.
KOKPIT_WIDGETY_DOMYSLNE = ["akcja_tankowanie", "akcja_licznik", "akcja_paragon", "koszt_miesiac", "termin", "wykres"]


# Kokpit per pojazd: klucz „kokpit_widgety_<id>”; bez niego pojazd DZIEDZICZY wspólny
# układ „kokpit_widgety”.
def _klucz_kokpitu(auto_id=None):
    return f"kokpit_widgety_{int(auto_id)}" if auto_id else "kokpit_widgety"


def czy_kokpit_wlasny(auto_id):
    """Czy pojazd ma WŁASNY układ kokpitu, czy dziedziczy wspólny."""
    return bool(auto_id) and pobierz_ustawienie(_klucz_kokpitu(auto_id)) is not None


def przywroc_kokpit_wspolny(auto_id):
    """Odpina pojazd od własnego układu — od tej chwili znowu dziedziczy wspólny."""
    if auto_id:
        usun_ustawienie(_klucz_kokpitu(auto_id))


def _odczytaj_kolejnosc_kokpitu(zapisane):
    kolejnosc, widziane = [], set()
    for w in zapisane.split(","):
        w = w.strip()
        if w in KOKPIT_WIDGETY and w not in widziane:
            widziane.add(w)
            kolejnosc.append(w)
    return kolejnosc


def pobierz_widgety_kokpitu(auto_id=None) -> list[str]:
    """ID kafelków kokpitu W ZAPISANEJ KOLEJNOŚCI (ustawianej przeciąganiem): układ
    własny pojazdu, potem wspólny, na końcu trzy podstawowe."""
    zapisane = pobierz_ustawienie(_klucz_kokpitu(auto_id)) if auto_id else None
    if zapisane is None:
        zapisane = pobierz_ustawienie("kokpit_widgety")
    if zapisane is None:
        return list(KOKPIT_WIDGETY_DOMYSLNE)
    return _odczytaj_kolejnosc_kokpitu(zapisane)


def zapisz_widgety_kokpitu(lista_id, auto_id=None):
    """Zapisuje ZESTAW i KOLEJNOŚĆ kafelków (duplikaty i nieznane ID odpadają). Z
    auto_id odpina pojazd od wspólnego układu; bez — zmienia wspólny (i dziedziczące
    auta)."""
    poprawne, widziane = [], set()
    for w in lista_id:
        if w in KOKPIT_WIDGETY and w not in widziane:
            widziane.add(w)
            poprawne.append(w)
    zapisz_ustawienie(_klucz_kokpitu(auto_id), ",".join(poprawne))


# Które powiadomienia użytkownik już widział i w jakim stanie (patrz
# db.powiadomienia — „widziane” per powiadomienie). Klucz per auto, bo klucze
# samych powiadomień („dokument:oc”) powtarzają się między pojazdami.
def _klucz_widzianych_powiadomien(auto_id):
    return f"powiadomienia_widziane_{int(auto_id)}"


# --------------------- ZAKRES CZASU WYKRESÓW ---------------------
# Zakresy wszystkich wykresów JEDNEGO pojazdu w jednym kluczu — żeby nie dokładać
# funkcji do USTAWIENIA_PER_POJAZD (kosz zapisuje je po NAZWIE).
ZAKRES_WYKRESU_DOMYSLNY = 12
ZAKRESY_WYKRESU = (3, 6, 12, 0)  # miesiące wstecz; 0 = cała historia
# Wykresy rzadkich zdarzeń domyślnie na całej historii — awaria zdarza się raz na kilka miesięcy.
ZAKRESY_DOMYSLNE_WYKRESOW = {"awarie": 0}

# Okno kroczące wykresu „koszt na 1000 km” — długość okna jednego punktu, nie zakres
# widoku (własne wartości i domyślny rok). W tym samym wierszu co zakresy wykresów.
OKNA_1000KM = (6, 12, 24)
OKNO_1000KM_DOMYSLNE = 12
KLUCZ_OKNA_1000KM = "okno1000"


def _klucz_zakresow_wykresow(auto_id):
    return f"zakresy_wykresow_{int(auto_id)}"


def _odczytaj_zakresy_wykresow(auto_id):
    """{"wydatki": 6, "spalanie": 0, ...} z jednego zapisanego wiersza
    "wydatki=6,spalanie=0". Nieznane liczby i śmieci po ręcznej edycji bazy
    wypadają po cichu — wykres wraca wtedy do wartości domyślnej."""
    zapisane = pobierz_ustawienie(_klucz_zakresow_wykresow(auto_id)) if auto_id else None
    zakresy = {}
    for kawalek in (zapisane or "").split(","):
        nazwa, _, wartosc = kawalek.partition("=")
        nazwa, wartosc = nazwa.strip(), wartosc.strip()
        if not nazwa or not wartosc.isdigit():
            continue
        miesiace = int(wartosc)
        if miesiace in ZAKRESY_WYKRESU or miesiace in OKNA_1000KM:
            zakresy[nazwa] = miesiace
    return zakresy


def pobierz_zakres_wykresu(auto_id, klucz) -> int:
    """Ile miesięcy wstecz pokazuje wykres `klucz` dla tego pojazdu; 0 = cała
    historia. Domyślnie ROK: sześć miesięcy zaszyte wcześniej w wykresie
    wydatków gubiło poprzedni sezon, a cała historia przy kilku latach danych
    zlewała ostatnie miesiące w jedną kreskę przy krawędzi."""
    # Liczba spoza zakresów wykresu (np. 24 — okno koszt/1000 km — wpisane
    # pod kluczem wykresu) wraca do domyślnego, jak każdy inny śmieć.
    domyslny = ZAKRESY_DOMYSLNE_WYKRESOW.get(klucz, ZAKRES_WYKRESU_DOMYSLNY)
    zakres = _odczytaj_zakresy_wykresow(auto_id).get(klucz, domyslny)
    return zakres if zakres in ZAKRESY_WYKRESU else domyslny


def pobierz_okno_kroczace(auto_id) -> int:
    """Ile miesięcy obejmuje okno kroczące wykresu kosztu na 1000 km."""
    okno = _odczytaj_zakresy_wykresow(auto_id).get(KLUCZ_OKNA_1000KM, OKNO_1000KM_DOMYSLNE)
    return okno if okno in OKNA_1000KM else OKNO_1000KM_DOMYSLNE


def zapisz_okno_kroczace(auto_id, miesiace):
    """Zapamiętuje okno wybrane chipami — per pojazd, w tym samym wierszu, co
    zakresy wykresów."""
    if not auto_id:
        return
    if miesiace not in OKNA_1000KM:
        miesiace = OKNO_1000KM_DOMYSLNE
    zakresy = _odczytaj_zakresy_wykresow(auto_id)
    zakresy[KLUCZ_OKNA_1000KM] = miesiace
    zapisz_ustawienie(
        _klucz_zakresow_wykresow(auto_id),
        ",".join(f"{n}={w}" for n, w in sorted(zakresy.items())),
    )


def zapisz_zakres_wykresu(auto_id, klucz, miesiace):
    """Zapamiętuje zakres wybrany chipami — osobno dla każdego wykresu."""
    if not auto_id or not klucz:
        return
    if miesiace not in ZAKRESY_WYKRESU:
        miesiace = ZAKRES_WYKRESU_DOMYSLNY
    zakresy = _odczytaj_zakresy_wykresow(auto_id)
    zakresy[klucz] = miesiace
    zapisz_ustawienie(
        _klucz_zakresow_wykresow(auto_id),
        ",".join(f"{k}={v}" for k, v in sorted(zakresy.items())),
    )


# „Co przede mną”: ile dni do przodu pokazuje oś — jedno okno na aplikację; pamięć
# interfejsu (USTAWIENIA_INTERFEJSU), zapis nie unieważnia metryk.
OKNA_PRZYSZLOSCI = (30, 90, 365)
OKNO_PRZYSZLOSCI_DOMYSLNE = 90
KLUCZ_OKNA_PRZYSZLOSCI = "okno_przyszlosci"


def pobierz_okno_przyszlosci() -> int:
    """Okno osi przyszłości w dniach — jedno z OKNA_PRZYSZLOSCI; śmieci po
    ręcznej edycji bazy wracają do domyślnego."""
    zapisane = str(pobierz_ustawienie(KLUCZ_OKNA_PRZYSZLOSCI, "") or "").strip()
    dni = int(zapisane) if zapisane.isdigit() else OKNO_PRZYSZLOSCI_DOMYSLNE
    return dni if dni in OKNA_PRZYSZLOSCI else OKNO_PRZYSZLOSCI_DOMYSLNE


def zapisz_okno_przyszlosci(dni):
    if dni not in OKNA_PRZYSZLOSCI:
        dni = OKNO_PRZYSZLOSCI_DOMYSLNE
    zapisz_ustawienie(KLUCZ_OKNA_PRZYSZLOSCI, str(dni))


# Terminy w kalendarzu telefonu (db/kalendarz.py). To, co TEN telefon wysłał do kalendarza,
# należy do urządzenia (przedrostek odkładany przy wczytaniu kopii, db/kopie.py); znacznik
# bazy w UID jedzie z kopią — nowy telefon z tą samą kopią podmieni te same wpisy.
PRZEDROSTEK_USTAWIEN_KALENDARZA = "kalendarz_"
KLUCZ_EKSPORTU_KALENDARZA = "kalendarz_eksport"
KLUCZ_ZNACZNIKA_KALENDARZA = "znacznik_kalendarza"


def pobierz_eksport_kalendarza() -> dict[str, Any]:
    """{"numer": ostatni numer wysyłki, "pojazdy": {"<auto_id>": {"dzien", "do", "grupy"}}};
    nieczytelny zapis = nic nie wysłano."""
    try:
        stan = json.loads(pobierz_ustawienie(KLUCZ_EKSPORTU_KALENDARZA, "") or "{}")
        numer = int(stan.get("numer") or 0)
        pojazdy = stan.get("pojazdy")
    except (TypeError, ValueError, AttributeError):
        return {"numer": 0, "pojazdy": {}}
    return {"numer": max(0, numer), "pojazdy": pojazdy if isinstance(pojazdy, dict) else {}}


def zapisz_eksport_kalendarza(stan):
    zapisz_ustawienie(KLUCZ_EKSPORTU_KALENDARZA, json.dumps(stan, ensure_ascii=False, sort_keys=True))


# Powiadomienia na telefonie (db/plan_powiadomien.py) — ustawienia URZĄDZENIA: kopia z innego
# telefonu ich nie nadpisze (przedrostek odkładany w db/kopie.py).
PRZEDROSTEK_USTAWIEN_POWIADOMIEN = "powiadomienia_telefonu_"
KLUCZ_POWIADOMIEN_TELEFONU = "powiadomienia_telefonu_wlaczone"
KLUCZ_GODZINY_POWIADOMIEN = "powiadomienia_telefonu_godzina"
KLUCZ_RODZAJOW_POWIADOMIEN = "powiadomienia_telefonu_rodzaje"
GODZINY_POWIADOMIEN = tuple(range(6, 23))
GODZINA_POWIADOMIEN_DOMYSLNA = 9
# (klucz, etykieta, co obejmuje) — kolejność jak w Ustawieniach.
RODZAJE_POWIADOMIEN_TELEFONU = (
    ("dokumenty", "Dokumenty i gwarancje", "OC, przegląd, AC, inne dokumenty, gwarancje"),
    ("serwis", "Serwis i opony", "wymiany wg przebiegu i czasu, zmiana opon, bieżnik, magazyn"),
    ("platnosci", "Płatności i zadania", "wpisy cykliczne, raty, „Do zrobienia” z terminem"),
    ("dane", "Przypomnienia o danych", "stan licznika, kopia zapasowa, paragony do wpisania"),
)


def czy_powiadomienia_telefonu() -> bool:
    return (pobierz_ustawienie(KLUCZ_POWIADOMIEN_TELEFONU, "1") or "1") == "1"


def zapisz_powiadomienia_telefonu(wlaczone):
    zapisz_ustawienie(KLUCZ_POWIADOMIEN_TELEFONU, "1" if wlaczone else "0")


def pobierz_godzine_powiadomien() -> int:
    zapisane = str(pobierz_ustawienie(KLUCZ_GODZINY_POWIADOMIEN, "") or "").strip()
    godzina = int(zapisane) if zapisane.isdigit() else GODZINA_POWIADOMIEN_DOMYSLNA
    return godzina if godzina in GODZINY_POWIADOMIEN else GODZINA_POWIADOMIEN_DOMYSLNA


def zapisz_godzine_powiadomien(godzina):
    try:
        godzina = int(godzina)
    except (TypeError, ValueError):
        godzina = GODZINA_POWIADOMIEN_DOMYSLNA
    zapisz_ustawienie(KLUCZ_GODZINY_POWIADOMIEN, str(godzina if godzina in GODZINY_POWIADOMIEN
                                                     else GODZINA_POWIADOMIEN_DOMYSLNA))


def pobierz_rodzaje_powiadomien() -> set[str]:
    """Włączone rodzaje (klucze z RODZAJE_POWIADOMIEN_TELEFONU); nieruszone — wszystkie."""
    znane = [k for k, _, _ in RODZAJE_POWIADOMIEN_TELEFONU]
    zapisane = pobierz_ustawienie(KLUCZ_RODZAJOW_POWIADOMIEN)
    if zapisane is None:
        return set(znane)
    return {k for k in str(zapisane).split(",") if k in znane}


def zapisz_rodzaje_powiadomien(rodzaje):
    zapisz_ustawienie(KLUCZ_RODZAJOW_POWIADOMIEN,
                      ",".join(k for k, _, _ in RODZAJE_POWIADOMIEN_TELEFONU if k in set(rodzaje or ())))


# ============================================================================
# EWIDENCJA PRZEBIEGU — tryb, stawka kilometrówki, dane do raportu
# ============================================================================
# Tryb i stawka należą do pojazdu na TYM telefonie, w jednym wierszu
# („tryb=kilometrowka;stawka=1.15”) — jedna funkcja klucza w USTAWIENIA_PER_POJAZD.
# Imię, adres i pracodawca to dane OSOBY, wspólne dla pojazdów.

def _klucz_ewidencji(auto_id):
    return f"ewidencja_{int(auto_id)}"


def pobierz_ustawienia_ewidencji(auto_id) -> dict[str, Any]:
    """{"tryb": klucz z TRYBY_EWIDENCJI, "stawka": stawka kilometrówki za
    jednostkę dystansu albo None (nieustawiona)}. Śmieci po ręcznej edycji
    bazy wracają do wartości domyślnych."""
    wynik = {"tryb": TRYB_EWIDENCJI_DOMYSLNY, "stawka": None}
    if not auto_id:
        return wynik
    for kawalek in str(pobierz_ustawienie(_klucz_ewidencji(auto_id), "") or "").split(";"):
        klucz, _, wartosc = kawalek.partition("=")
        klucz, wartosc = klucz.strip(), wartosc.strip()
        if klucz == "tryb" and wartosc in TRYBY_EWIDENCJI:
            wynik["tryb"] = wartosc
        elif klucz == "stawka":
            try:
                stawka = float(wartosc)
            except ValueError:
                continue
            if stawka > 0:
                wynik["stawka"] = stawka
    return wynik


def zapisz_ustawienia_ewidencji(auto_id, tryb, stawka=None):
    """Zapisuje oba naraz — formularz ustawień ewidencji pokazuje oba pola.
    Stawka None albo nie większa od zera = brak stawki."""
    if not auto_id:
        return
    tryb = tryb if tryb in TRYBY_EWIDENCJI else TRYB_EWIDENCJI_DOMYSLNY
    czesci = [f"tryb={tryb}"]
    try:
        stawka = float(stawka) if stawka not in (None, "") else None
    except (TypeError, ValueError):
        stawka = None
    if stawka and stawka > 0:
        czesci.append(f"stawka={round(stawka, 4)}")
    zapisz_ustawienie(_klucz_ewidencji(auto_id), ";".join(czesci))


KLUCZE_DANYCH_OSOBY = {
    "osoba": "ewidencja_osoba",
    "adres": "ewidencja_adres",
    "pracodawca": "ewidencja_pracodawca",
}


def pobierz_dane_osoby_ewidencji() -> dict[str, str]:
    """Imię i nazwisko, adres zamieszkania i pracodawca — nagłówek ewidencji
    kilometrówki. Puste napisy, dopóki ktoś ich nie wpisze."""
    return {pole: str(pobierz_ustawienie(klucz, "") or "").strip() for pole, klucz in KLUCZE_DANYCH_OSOBY.items()}


def zapisz_dane_osoby_ewidencji(osoba="", adres="", pracodawca=""):
    for pole, wartosc in (("osoba", osoba), ("adres", adres), ("pracodawca", pracodawca)):
        zapisz_ustawienie(KLUCZE_DANYCH_OSOBY[pole], " ".join(str(wartosc or "").split()))


# ============================================================================
# ZDROWIE DANYCH (N-08) — „To nie błąd” i ostatni przegląd
# ============================================================================
# Pojazd na TYM telefonie, jeden wiersz JSON. Klucze pozycji niosą treść wpisu (data,
# licznik), więc po przemapowaniu id (kosz, plik pojazdu) nie ukryją cudzego wpisu.

def _klucz_zdrowia_danych(auto_id):
    return f"zdrowie_danych_{int(auto_id)}"


def pobierz_ustawienia_zdrowia(auto_id) -> dict[str, Any]:
    """{"pominiete": [klucz pozycji], "przejrzane": "RRRR-MM-DD" albo None}; śmieci po
    ręcznej edycji bazy dają puste."""
    wynik = {"pominiete": [], "przejrzane": None}
    if not auto_id:
        return wynik
    try:
        dane = json.loads(pobierz_ustawienie(_klucz_zdrowia_danych(auto_id), "") or "{}")
    except (TypeError, ValueError):
        return wynik
    if not isinstance(dane, dict):
        return wynik
    pominiete = dane.get("pominiete")
    if isinstance(pominiete, list):
        wynik["pominiete"] = [k for k in pominiete if isinstance(k, str) and k]
    przejrzane = dane.get("przejrzane")
    try:
        wynik["przejrzane"] = date.fromisoformat(przejrzane).isoformat() if isinstance(przejrzane, str) else None
    except ValueError:
        wynik["przejrzane"] = None
    return wynik


def zapisz_ustawienia_zdrowia(auto_id, pominiete, przejrzane):
    if not auto_id:
        return
    zapisz_ustawienie(_klucz_zdrowia_danych(auto_id), json.dumps(
        {"pominiete": sorted(set(pominiete or ())), "przejrzane": przejrzane}, ensure_ascii=False))


# Ustawienia przywiązane do KONKRETNEGO pojazdu — jadą z nim do kosza i z powrotem (ID
# może się zmienić). Migawka kosza zapisuje je pod NAZWĄ funkcji klucza — nie zmieniać
# nazw.
USTAWIENIA_PER_POJAZD = [_klucz_kokpitu, _klucz_widzianych_powiadomien, _klucz_zakresow_wykresow, _klucz_ewidencji,
                         _klucz_zdrowia_danych]


def _pobierz_ustawienia_pojazdu(auto_id):
    dane = {}
    for buduj_klucz in USTAWIENIA_PER_POJAZD:
        klucz = buduj_klucz(auto_id)
        wartosc = pobierz_ustawienie(klucz)
        if wartosc is not None:
            dane[buduj_klucz.__name__] = wartosc
    return dane


def _usun_ustawienia_pojazdu(auto_id):
    for buduj_klucz in USTAWIENIA_PER_POJAZD:
        usun_ustawienie(buduj_klucz(auto_id))


def _przywroc_ustawienia_pojazdu(auto_id, dane):
    for buduj_klucz in USTAWIENIA_PER_POJAZD:
        wartosc = (dane or {}).get(buduj_klucz.__name__)
        if wartosc is not None:
            zapisz_ustawienie(buduj_klucz(auto_id), wartosc)



# ---------------------- AUTOMATYCZNA SYNCHRONIZACJA ----------------------
# Także bez zapisu — inaczej oglądający (rola „tylko podgląd”) nie widziałby cudzych
# zmian.
INTERWAL_AUTO_SYNC_MINUTY = 15
MIN_INTERWAL_AUTO_SYNC_MINUTY = 5


def czy_auto_synchronizacja():
    return (pobierz_ustawienie("auto_sync", "1") or "1") == "1"


def zapisz_auto_synchronizacje(wlaczona):
    zapisz_ustawienie("auto_sync", "1" if wlaczona else "0")


def interwal_auto_synchronizacji():
    """Co ile minut aplikacja sama sięga do chmury, gdy jest otwarta.
    Wartości poniżej progu podnosimy — sekundowe odpytywanie to tylko
    zjedzona bateria i transfer."""
    try:
        minuty = int(pobierz_ustawienie("auto_sync_minuty", str(INTERWAL_AUTO_SYNC_MINUTY)))
    except (TypeError, ValueError):
        minuty = INTERWAL_AUTO_SYNC_MINUTY
    return max(MIN_INTERWAL_AUTO_SYNC_MINUTY, minuty)


def zapisz_interwal_auto_synchronizacji(minuty):
    try:
        minuty = int(minuty)
    except (TypeError, ValueError):
        minuty = INTERWAL_AUTO_SYNC_MINUTY
    zapisz_ustawienie("auto_sync_minuty", str(max(MIN_INTERWAL_AUTO_SYNC_MINUTY, minuty)))

__all__ = [
    "KOKPIT_WIDGETY",
    "KOKPIT_WIDGETY_DOMYSLNE",
    "USTAWIENIA_PER_POJAZD",
    "USTAWIENIA_INTERFEJSU",
    "PRZEDROSTKI_USTAWIEN_INTERFEJSU",
    "ustawienie_interfejsu",
    "KLUCZ_OKNA_1000KM",
    "OKNA_1000KM",
    "OKNO_1000KM_DOMYSLNE",
    "ZAKRESY_DOMYSLNE_WYKRESOW",
    "ZAKRESY_WYKRESU",
    "ZAKRES_WYKRESU_DOMYSLNY",
    "KLUCZ_OKNA_PRZYSZLOSCI",
    "OKNA_PRZYSZLOSCI",
    "OKNO_PRZYSZLOSCI_DOMYSLNE",
    "pobierz_okno_przyszlosci",
    "zapisz_okno_przyszlosci",
    "PRZEDROSTEK_USTAWIEN_KALENDARZA",
    "KLUCZ_EKSPORTU_KALENDARZA",
    "KLUCZ_ZNACZNIKA_KALENDARZA",
    "pobierz_eksport_kalendarza",
    "zapisz_eksport_kalendarza",
    "PRZEDROSTEK_USTAWIEN_POWIADOMIEN",
    "KLUCZ_POWIADOMIEN_TELEFONU",
    "KLUCZ_GODZINY_POWIADOMIEN",
    "KLUCZ_RODZAJOW_POWIADOMIEN",
    "GODZINY_POWIADOMIEN",
    "GODZINA_POWIADOMIEN_DOMYSLNA",
    "RODZAJE_POWIADOMIEN_TELEFONU",
    "czy_powiadomienia_telefonu",
    "zapisz_powiadomienia_telefonu",
    "pobierz_godzine_powiadomien",
    "zapisz_godzine_powiadomien",
    "pobierz_rodzaje_powiadomien",
    "zapisz_rodzaje_powiadomien",
    "_klucz_kokpitu",
    "_klucz_ewidencji",
    "KLUCZE_DANYCH_OSOBY",
    "pobierz_ustawienia_ewidencji",
    "zapisz_ustawienia_ewidencji",
    "pobierz_dane_osoby_ewidencji",
    "zapisz_dane_osoby_ewidencji",
    "_klucz_zdrowia_danych",
    "pobierz_ustawienia_zdrowia",
    "zapisz_ustawienia_zdrowia",
    "_klucz_widzianych_powiadomien",
    "_klucz_zakresow_wykresow",
    "_odczytaj_zakresy_wykresow",
    "_odczytaj_kolejnosc_kokpitu",
    "_pobierz_ustawienia_pojazdu",
    "_przywroc_ustawienia_pojazdu",
    "_usun_ustawienia_pojazdu",
    "czy_kokpit_wlasny",
    "pobierz_zwiniete_grupy_szuflady",
    "przelacz_grupe_szuflady",
    "zapisz_zwiniete_grupy_szuflady",
    "INTERWAL_AUTO_SYNC_MINUTY",
    "MIN_INTERWAL_AUTO_SYNC_MINUTY",
    "czy_animacje_interfejsu",
    "czy_wibracje",
    "zapisz_wibracje",
    "SKALE_TEKSTU",
    "GESTOSCI_LIST",
    "pobierz_skale_tekstu",
    "zapisz_skale_tekstu",
    "pobierz_gestosc_list",
    "zapisz_gestosc_list",
    "czy_chowac_puste_kafelki",
    "czy_skumulowany_z_cena_zakupu",
    "czy_zapamietywac_wyszukiwania",
    "czy_auto_synchronizacja",
    "interwal_auto_synchronizacji",
    "pobierz_czysta_czern",
    "pobierz_jednostke_spalania",
    "pobierz_jednostke_zuzycia_ev",
    "pobierz_kolor_auta",
    "pobierz_kolor_motywu",
    "pobierz_moje_imie",
    "pobierz_prog_dni",
    "pobierz_dni_przypomnienia_o_odczycie",
    "pobierz_prog_dni_dokumentu",
    "pobierz_prog_km",
    "pobierz_tryb_motywu",
    "pobierz_ustawienie",
    "pobierz_walute",
    "pobierz_okno_kroczace",
    "pobierz_zakres_wykresu",
    "pobierz_widgety_kokpitu",
    "pobierz_wlasny_prog_dni_dokumentu",
    "przywroc_kokpit_wspolny",
    "usun_ustawienie",
    "zapisz_animacje_interfejsu",
    "zapisz_chowanie_pustych_kafelkow",
    "zapisz_skumulowany_z_cena_zakupu",
    "zapisz_zapamietywanie_wyszukiwan",
    "zapisz_auto_synchronizacje",
    "zapisz_czysta_czern",
    "zapisz_interwal_auto_synchronizacji",
    "zapisz_moje_imie",
    "zapisz_dni_przypomnienia_o_odczycie",
    "zapisz_prog_dni_dokumentu",
    "zapisz_tryb_motywu",
    "zapisz_ustawienie",
    "zapisz_okno_kroczace",
    "zapisz_zakres_wykresu",
    "zapisz_widgety_kokpitu",
    "pobierz_jednostke_dystansu",
    "zapisz_jednostke_dystansu",
    "PRZEDROSTEK_USTAWIEN_NOWOSCI",
    "KLUCZ_NOWOSCI_WIDZIANE",
    "KLUCZ_NOWOSCI_PO_AKTUALIZACJI",
    "pobierz_widziana_wersje",
    "zapisz_widziana_wersje",
    "czy_pokazywac_nowosci_po_aktualizacji",
    "zapisz_pokazywanie_nowosci_po_aktualizacji",
]
