"""Wyszukiwanie globalne, w tym zapytania kwotowe."""

import re
import sqlite3
from datetime import date as Data, datetime, timedelta

from date import parsuj_date

from .stale import KATEGORIA_INNE_DOLEWKI, RODZAJE_PLYNOW
from .polaczenie import polacz_baze
from .pomocnicze import formatuj_liczba_eksport
from .jednostki import jednostka_dystansu, tekst_dystansu
from .ustawienia import (czy_zapamietywac_wyszukiwania, pobierz_ustawienie,
                         pobierz_walute, usun_ustawienie, zapisz_ustawienie)
from .raty import czy_rata, etykieta_umowy
from .rejestry import opis_okresu_dni
from .ewidencja import opis_trasy, tekst_km_przejazdu
from .awarie import ETYKIETY_RODZAJU_SERWISU, SERWIS_PLANOWE, rodzaj_serwisu
from .dokumenty import ETYKIETY_DOKUMENTOW
from .dolewki import tekst_litrow


# Zapytanie kwotowe rozpoznajemy WPROST w polu wyszukiwarki — bez dodatkowych
# kontrolek, tak jak „>1000” czy „200-500” pisze się w arkuszu kalkulacyjnym.
# Sam tekst dalej działa jak dotąd; kwota to tylko dodatkowa ścieżka.
_WZORZEC_ZAKRESU = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(?:-|–|—|\.\.|do)\s*(\d+(?:[.,]\d+)?)$")

_WZORZEC_POROWNANIA = re.compile(r"^(>=|<=|>|<|od|do)\s*(\d+(?:[.,]\d+)?)$", re.IGNORECASE)

_WZORZEC_LICZBY = re.compile(r"^(\d+(?:[.,]\d+)?)$")


# Tolerancja dla „szukam kwoty około tyle”: paragon rzadko pamięta się co do
# grosza, więc samo „450” łapie 441–459 zamiast wyłącznie równych 450.
TOLERANCJA_KWOTY = 0.02


def _liczba_z_zapytania(tekst):
    """Liczba z fragmentu zapytania kwotowego. Osobna nazwa, a nie `_na_liczbe`:
    pakiet `db` scala moduły gwiazdkowym importem, więc druga funkcja o tej samej
    nazwie po cichu podmieniała `db._na_liczbe` z `pomocnicze` na tę — węższą,
    nieznającą „45,20 zł”, nan ani inf."""
    try:
        return float(str(tekst).replace("\xa0", "").replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def parsuj_zapytanie_kwotowe(zapytanie) -> tuple[float | None, float | None, str] | None:
    """Rozpoznaje zapytanie o kwotę i zwraca (min, max, opis) albo None.

    Obsługiwane formy: „450” (±2%), „>1000”, „>=1000”, „<50”, „<=50”,
    „200-500” (też z półpauzą, „..” i słowem „do”), „od 200”, „do 500”.
    """
    tekst = " ".join(str(zapytanie or "").split())
    if not tekst:
        return None

    dopasowanie = _WZORZEC_ZAKRESU.match(tekst)
    if dopasowanie:
        a, b = _liczba_z_zapytania(dopasowanie.group(1)), _liczba_z_zapytania(dopasowanie.group(2))
        if a is None or b is None:
            return None
        dolna, gorna = min(a, b), max(a, b)
        return (dolna, gorna, f"kwota od {formatuj_liczba_eksport(dolna, 2)} do {formatuj_liczba_eksport(gorna, 2)}")

    dopasowanie = _WZORZEC_POROWNANIA.match(tekst)
    if dopasowanie:
        operator = dopasowanie.group(1).lower()
        wartosc = _liczba_z_zapytania(dopasowanie.group(2))
        if wartosc is None:
            return None
        if operator in (">", ">=", "od"):
            return (wartosc, None, f"kwota od {formatuj_liczba_eksport(wartosc, 2)}")
        return (None, wartosc, f"kwota do {formatuj_liczba_eksport(wartosc, 2)}")

    dopasowanie = _WZORZEC_LICZBY.match(tekst)
    if dopasowanie:
        wartosc = _liczba_z_zapytania(dopasowanie.group(1))
        if wartosc is None:
            return None
        margines = max(wartosc * TOLERANCJA_KWOTY, 0.5)
        return (wartosc - margines, wartosc + margines,
                f"kwota około {formatuj_liczba_eksport(wartosc, 2)}")

    return None


# ============================================================================
# Zapytania datowe i operatory pól
# ============================================================================
# Wzorce rozpoznawane WPROST w polu tekstowym („marzec 2026”, „ostatni tydzień”,
# „stacja:orlen”, kwoty), a gdy nic nie pasuje — zwykłe szukanie. Rozpoznajemy tylko to,
# co NIE może być zwykłym słowem: zamknięta lista form miesiąca, pole spoza
# POLA_WYSZUKIWANIA to tekst, liczba jest kwotą tylko jako CAŁE zapytanie.

_BEZ_OGONKOW = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")

_NAZWY_MIESIECY = (
    "styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
    "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień",
)

# Mianownik, dopełniacz, miejscownik i skrót — formy, w których miesiąc naprawdę
# bywa wpisywany. Zapis bez ogonków, bo porównujemy po `_uprosc`.
_MIESIACE_FORMY = {
    1: ("styczen", "stycznia", "styczniu", "sty"),
    2: ("luty", "lutego", "lutym", "lut"),
    3: ("marzec", "marca", "marcu", "mar"),
    4: ("kwiecien", "kwietnia", "kwietniu", "kwi"),
    5: ("maj", "maja", "maju"),
    6: ("czerwiec", "czerwca", "czerwcu", "cze"),
    7: ("lipiec", "lipca", "lipcu", "lip"),
    8: ("sierpien", "sierpnia", "sierpniu", "sie"),
    9: ("wrzesien", "wrzesnia", "wrzesniu", "wrz"),
    10: ("pazdziernik", "pazdziernika", "pazdzierniku", "paz"),
    11: ("listopad", "listopada", "listopadzie", "lis"),
    12: ("grudzien", "grudnia", "grudniu", "gru"),
}

_MIESIACE = {forma: numer for numer, formy in _MIESIACE_FORMY.items() for forma in formy}

# Skróty działają tylko z rokiem („lis 2026”). Samo „lis” albo „sie” to za
# często zwykłe słowo, żeby na jego widok przełączać wyszukiwarkę w tryb daty.
_SKROTY_MIESIECY = {"sty", "lut", "mar", "kwi", "cze", "lip", "sie", "wrz", "paz", "lis", "gru"}

# Alias -> pole. Nazwa spoza tej mapy NIE jest operatorem, więc „http://x” albo
# „rozmiar:225” bez obsługi zostaje zwykłym tekstem zamiast szukać pustki.
POLA_WYSZUKIWANIA = {
    "stacja": "stacja", "stacje": "stacja", "stacji": "stacja",
    "sklep": "sklep", "sklepy": "sklep", "sklepu": "sklep",
    "tag": "tag", "tagi": "tag", "tagu": "tag",
    "kategoria": "kategoria", "kategorie": "kategoria", "kategorii": "kategoria", "kat": "kategoria",
    "warsztat": "warsztat", "warsztaty": "warsztat", "wykonawca": "warsztat", "mechanik": "warsztat",
    "notatka": "notatka", "notatki": "notatka", "uwaga": "notatka", "uwagi": "notatka",
    "typ": "typ", "rodzaj": "typ",
    "nazwa": "nazwa", "tytul": "nazwa",
    "opis": "opis",
    "priorytet": "priorytet",
    "sezon": "sezon",
    "jednostka": "jednostka",
}

# Podpowiedzi pod polem wyszukiwarki. Trzymane przy parserze, bo to JEDYNE
# miejsce, które wie, co naprawdę jest rozpoznawane — rozjechana ściągawka
# obiecuje składnię, której nie ma.
PRZYKLADY_SKLADNI = (
    ("marzec 2026", "miesiąc"),
    ("ostatni tydzień", "7 dni"),
    ("stacja:", "stacja"),
    ("tag:", "tag"),
    ("kategoria:", "kategoria"),
    ("typ:", "rodzaj wpisu"),
    (">1000", "kwota"),
)

_WZORZEC_POLA = re.compile(
    r"(?<![^\s])([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{2,}):\s*(\"[^\"]+\"|'[^']+'|\S+)"
)

_WZORZEC_DNIA = re.compile(r"^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})$")
_WZORZEC_DNIA_ODWROTNIE = re.compile(r"^(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})$")
_WZORZEC_MIESIACA = re.compile(r"^(\d{1,2})[.\-/](\d{4})$")
_WZORZEC_MIESIACA_ODWROTNIE = re.compile(r"^(\d{4})[.\-/](\d{1,2})$")
# Rok potrzebuje słowa „rok” — sam „2026” zostaje kwotą, bo w tej aplikacji
# równie dobrze bywa ceną naprawy. Dwukropek („rok:2026”) wolno, żeby zapis
# wyglądał jak pozostałe operatory.
_WZORZEC_ROKU = re.compile(r"^(?:rok|roku|r)\.?\s*:?\s*(\d{4})$|^(\d{4})\s*(?:rok|roku|r)\.?$")
_WZORZEC_OSTATNICH = re.compile(r"^ostatni(?:e|ch|ego|m)?\s+(\d{1,3})\s+([a-z]+)$")
_WZORZEC_OD = re.compile(r"^(?:od|po)\s+(.+)$")
_WZORZEC_DO = re.compile(r"^(?:do|przed)\s+(.+)$")

# Rozdzielacze zakresu dat. „-” jest ostatnie, bo bywa też w samej dacie
# („01-03-2026”) — próbujemy nim dzielić dopiero, gdy nic innego nie pasowało.
_ROZDZIELACZE_ZAKRESU = ("..", "—", "–", " do ", "-")

# Powyżej tylu cyfr sam ciąg liczb przestaje być kwotą: numeru telefonu ani
# numeru DOT nikt nie wpisuje jako ceny, a jako kwota nie znajdowały NICZEGO.
# Zapis z operatorem („>12345678”) to świadoma deklaracja i zostaje kwotą.
MAKS_CYFR_KWOTY = 7

# Ile słów może zająć jedno polecenie: „ostatnie 12 miesięcy” to trzy,
# „01.01.2026 - 31.03.2026” po rozdzieleniu spacjami też.
_MAKS_SLOW_POLECENIA = 4


def _uprosc(tekst):
    """Małe litery bez polskich znaków — „Opłaty” i „oplaty” to jedno słowo."""
    return str(tekst or "").translate(_BEZ_OGONKOW).casefold().strip()


def _dzis():
    return datetime.now().date()


def _tekst_daty(d):
    return d.strftime("%d.%m.%Y")


def _bezpieczna_data(rok, miesiac, dzien):
    """Data albo None — „31.02.2026” ma wrócić do szukania tekstowego."""
    try:
        return Data(rok, miesiac, dzien)
    except ValueError:
        return None


def _koniec_miesiaca(rok, miesiac):
    if miesiac == 12:
        return Data(rok, 12, 31)
    return Data(rok, miesiac + 1, 1) - timedelta(days=1)


def _wczesniej_o_miesiace(d, ile):
    """Ta sama data `ile` miesięcy wcześniej; 31 marca minus miesiąc to 28 lutego."""
    rok, miesiac = d.year, d.month - ile
    while miesiac <= 0:
        miesiac += 12
        rok -= 1
    return Data(rok, miesiac, min(d.day, _koniec_miesiaca(rok, miesiac).day))


def _zakres_miesiaca(rok, miesiac):
    return (Data(rok, miesiac, 1), _koniec_miesiaca(rok, miesiac),
            f"{_NAZWY_MIESIECY[miesiac - 1]} {rok}")


def _zakres_roku(rok):
    return (Data(rok, 1, 1), Data(rok, 12, 31), f"rok {rok}")


def _numer_miesiaca(slowo, dozwolone_skroty):
    numer = _MIESIACE.get(slowo)
    if numer is None:
        return None
    if not dozwolone_skroty and slowo in _SKROTY_MIESIECY:
        return None
    return numer


def _punkt_daty(tekst):
    """Pojedynczy punkt na osi czasu jako (początek, koniec, opis).

    Punktem jest dzień, miesiąc albo rok — „01.03.2026”, „marzec 2026”, „2026”
    z dopiskiem „rok”. Koniec jest ostatnim dniem tego okresu, więc zakres
    „styczeń - marzec” obejmuje cały marzec, a nie tylko pierwszy dzień."""
    tekst = _uprosc(tekst)
    if not tekst:
        return None

    dopasowanie = _WZORZEC_DNIA.match(tekst) or _WZORZEC_DNIA_ODWROTNIE.match(tekst)
    if dopasowanie:
        liczby = [int(x) for x in dopasowanie.groups()]
        rok, miesiac, dzien = (liczby[2], liczby[1], liczby[0]) if len(str(liczby[0])) <= 2 else liczby
        d = _bezpieczna_data(rok, miesiac, dzien)
        return (d, d, _tekst_daty(d)) if d else None

    dopasowanie = _WZORZEC_MIESIACA.match(tekst)
    if dopasowanie:
        miesiac, rok = int(dopasowanie.group(1)), int(dopasowanie.group(2))
        return _zakres_miesiaca(rok, miesiac) if 1 <= miesiac <= 12 else None

    dopasowanie = _WZORZEC_MIESIACA_ODWROTNIE.match(tekst)
    if dopasowanie:
        rok, miesiac = int(dopasowanie.group(1)), int(dopasowanie.group(2))
        return _zakres_miesiaca(rok, miesiac) if 1 <= miesiac <= 12 else None

    dopasowanie = _WZORZEC_ROKU.match(tekst)
    if dopasowanie:
        return _zakres_roku(int(dopasowanie.group(1) or dopasowanie.group(2)))

    slowa = tekst.split()
    if len(slowa) == 2 and slowa[1].isdigit() and len(slowa[1]) == 4:
        numer = _numer_miesiaca(slowa[0], dozwolone_skroty=True)
        if numer:
            return _zakres_miesiaca(int(slowa[1]), numer)
    if len(slowa) == 1:
        numer = _numer_miesiaca(slowa[0], dozwolone_skroty=False)
        if numer:
            # Sam „marzec” to ostatni marzec, który już był: w listopadzie
            # pytanie o marzec dotyczy tego roku, w styczniu — poprzedniego.
            dzis = _dzis()
            return _zakres_miesiaca(dzis.year if numer <= dzis.month else dzis.year - 1, numer)
    return None


def _zakres_wzgledny(tekst):
    """„ostatni tydzień”, „ten miesiąc”, „zeszły rok” — okna liczone od dziś.

    „ostatni X” to okno kończące się DZIŚ (ostatnie 30 dni), „zeszły X” to
    poprzedni pełny okres kalendarzowy. Pasek trybu pokazuje, co wyszło."""
    dzis = _dzis()

    if tekst in ("dzis", "dzisiaj"):
        return (dzis, dzis, "dzisiaj")
    if tekst == "wczoraj":
        d = dzis - timedelta(days=1)
        return (d, d, "wczoraj")
    if tekst == "przedwczoraj":
        d = dzis - timedelta(days=2)
        return (d, d, "przedwczoraj")

    if tekst in ("ten tydzien", "biezacy tydzien", "w tym tygodniu"):
        return (dzis - timedelta(days=dzis.weekday()), dzis, "ten tydzień")
    if tekst in ("ten miesiac", "biezacy miesiac", "w tym miesiacu"):
        return (dzis.replace(day=1), dzis, "ten miesiąc")
    if tekst in ("ten rok", "biezacy rok", "w tym roku"):
        return (Data(dzis.year, 1, 1), dzis, "ten rok")

    if tekst in ("ostatni tydzien", "ostatnim tygodniu", "ostatniego tygodnia"):
        return (dzis - timedelta(days=6), dzis, "ostatnie 7 dni")
    if tekst in ("ostatni miesiac", "ostatnim miesiacu", "ostatniego miesiaca"):
        return (dzis - timedelta(days=29), dzis, "ostatnie 30 dni")
    if tekst in ("ostatni kwartal", "ostatnim kwartale"):
        return (dzis - timedelta(days=89), dzis, "ostatnie 90 dni")
    if tekst in ("ostatni rok", "ostatnim roku", "ostatniego roku"):
        return (_wczesniej_o_miesiace(dzis, 12) + timedelta(days=1), dzis, "ostatnie 12 mies.")

    if tekst in ("zeszly tydzien", "poprzedni tydzien", "ubiegly tydzien"):
        koniec = dzis - timedelta(days=dzis.weekday() + 1)
        return (koniec - timedelta(days=6), koniec, "zeszły tydzień")
    if tekst in ("zeszly miesiac", "poprzedni miesiac", "ubiegly miesiac"):
        koniec = dzis.replace(day=1) - timedelta(days=1)
        return _zakres_miesiaca(koniec.year, koniec.month)
    if tekst in ("zeszly rok", "poprzedni rok", "ubiegly rok"):
        return _zakres_roku(dzis.year - 1)

    dopasowanie = _WZORZEC_OSTATNICH.match(tekst)
    if dopasowanie:
        ile, jednostka = int(dopasowanie.group(1)), dopasowanie.group(2)
        if ile < 1:
            return None
        if jednostka.startswith(("dni", "dzien", "dnia")):
            return (dzis - timedelta(days=ile - 1), dzis, f"ostatnie {ile} dni")
        if jednostka.startswith("tygod"):
            return (dzis - timedelta(days=ile * 7 - 1), dzis, f"ostatnie {ile} tyg.")
        if jednostka.startswith("miesi"):
            return (_wczesniej_o_miesiace(dzis, ile) + timedelta(days=1), dzis,
                    f"ostatnie {ile} mies.")
        if jednostka.startswith(("lat", "lata", "rok")):
            return (_wczesniej_o_miesiace(dzis, ile * 12) + timedelta(days=1), dzis,
                    f"ostatnie {ile * 12} mies.")
    return None


def _zakres_z_dwoch_punktow(tekst):
    """„01.01.2026-31.03.2026”, „styczeń .. marzec 2026”."""
    for rozdzielacz in _ROZDZIELACZE_ZAKRESU:
        if rozdzielacz not in tekst:
            continue
        czesci = tekst.split(rozdzielacz)
        for podzial in range(1, len(czesci)):
            lewy = _punkt_daty(rozdzielacz.join(czesci[:podzial]))
            prawy = _punkt_daty(rozdzielacz.join(czesci[podzial:]))
            if lewy and prawy:
                poczatek, koniec = min(lewy[0], prawy[0]), max(lewy[1], prawy[1])
                return (poczatek, koniec, f"od {_tekst_daty(poczatek)} do {_tekst_daty(koniec)}")
    return None


def parsuj_zapytanie_datowe(zapytanie) -> tuple[Data | None, Data | None, str] | None:
    """Zapytanie o datę → (od, do, opis) albo None. Formy: „marzec 2026”, „marca 2026”,
    „mar 2026”, „marzec”, „03.2026”, „2026-03”, „rok 2026”, „01.03.2026”, „od …”, „do
    …”, „01.01.2026-31.03.2026”, „dziś”, „wczoraj”, „ten/ostatni/zeszły
    tydzień/miesiąc/rok”, „ostatni kwartał”, „ostatnie N dni/tygodni/miesięcy/lat”. Sam
    rok BEZ słowa „rok” zostaje kwotą."""
    tekst = _uprosc(" ".join(str(zapytanie or "").split()))
    if not tekst:
        return None

    wzgledny = _zakres_wzgledny(tekst)
    if wzgledny:
        return wzgledny

    punkt = _punkt_daty(tekst)
    if punkt:
        return punkt

    dopasowanie = _WZORZEC_OD.match(tekst)
    if dopasowanie:
        punkt = _punkt_daty(dopasowanie.group(1))
        if punkt:
            return (punkt[0], None, f"od {_tekst_daty(punkt[0])}")

    dopasowanie = _WZORZEC_DO.match(tekst)
    if dopasowanie:
        punkt = _punkt_daty(dopasowanie.group(1))
        if punkt:
            return (None, punkt[1], f"do {_tekst_daty(punkt[1])}")

    return _zakres_z_dwoch_punktow(tekst)


def _wytnij_pola(tekst):
    """Zwraca (lista (pole, szukana wartość), tekst bez rozpoznanych operatorów)."""
    pola = []

    def zamien(dopasowanie):
        pole = POLA_WYSZUKIWANIA.get(_uprosc(dopasowanie.group(1)))
        wartosc = _uprosc(dopasowanie.group(2).strip("\"'"))
        if not pole or not wartosc:
            return dopasowanie.group(0)
        pola.append((pole, wartosc))
        return " "

    reszta = _WZORZEC_POLA.sub(zamien, tekst)
    return pola, " ".join(reszta.split())


def _wytnij_polecenie(slowa, rozpoznaj):
    """Wycina z zapytania NAJDŁUŻSZY fragment, który `rozpoznaj` umie odczytać.

    Dzięki temu „olej marzec 2026” rozpada się na filtr daty i słowo „olej”,
    a „marzec 2026” nie zatrzymuje się na samym „marzec”."""
    for dlugosc in range(min(_MAKS_SLOW_POLECENIA, len(slowa)), 0, -1):
        for poczatek in range(0, len(slowa) - dlugosc + 1):
            rozpoznane = rozpoznaj(" ".join(slowa[poczatek:poczatek + dlugosc]))
            if rozpoznane:
                return rozpoznane, slowa[:poczatek] + slowa[poczatek + dlugosc:]
    return None, slowa


def _kwota_jawna(fragment):
    """Kwota rozpoznana tylko wtedy, gdy ma operator albo zakres.

    Sama liczba w zapytaniu złożonym zostaje tekstem: „opony 205” to rozmiar,
    a nie 205 zł. Samą liczbą jako kwotą zajmuje się `parsuj_zapytanie`, gdy
    stanowi CAŁE zapytanie."""
    if _WZORZEC_LICZBY.match(fragment.strip()):
        return None
    return parsuj_zapytanie_kwotowe(fragment)


def _opis_filtrow(pola, data, kwota, tekst):
    czesci = []
    if tekst:
        czesci.append(f"„{tekst}”")
    czesci.extend(f"{pole}: {wartosc}" for pole, wartosc in pola)
    if data:
        czesci.append(data[2])
    if kwota:
        czesci.append(kwota[2])
    return " · ".join(czesci)


def parsuj_zapytanie(zapytanie) -> dict | None:
    """Zapytanie → {pola, data, kwota, tekst, opis} albo None („zwykły tekst”). `pola` —
    [(pole, wartość)], `tekst` — reszta. Filtry się SUMUJĄ; kwota ostatnia w opisie
    (pasek dopisuje walutę)."""
    tekst = " ".join(str(zapytanie or "").split())
    if not tekst:
        return None

    pola, reszta = _wytnij_pola(tekst)

    slowa = reszta.split()
    data, slowa = _wytnij_polecenie(slowa, parsuj_zapytanie_datowe)

    # Całe zapytanie jest kwotą — ścieżka sprzed zapytań datowych, nietknięta.
    # Data ma pierwszeństwo, bo „03.2026” to marzec, a nie 3,20 zł; sama liczba
    # („450”, „200-500”) i tak nie przejdzie przez parser dat.
    if not pola and not data and not (reszta.isdigit() and len(reszta) > MAKS_CYFR_KWOTY):
        sama_kwota = parsuj_zapytanie_kwotowe(reszta)
        if sama_kwota:
            return {"pola": [], "data": None, "kwota": sama_kwota, "tekst": "",
                    "opis": _opis_filtrow([], None, sama_kwota, "")}

    kwota, slowa = _wytnij_polecenie(slowa, _kwota_jawna)
    reszta = " ".join(slowa)

    if not pola and not data and not kwota:
        return None
    return {"pola": pola, "data": data, "kwota": kwota, "tekst": reszta,
            "opis": _opis_filtrow(pola, data, kwota, reszta)}


def _w_zakresie(wartosc, dolna, gorna):
    if wartosc is None:
        return False
    try:
        wartosc = float(wartosc)
    except (TypeError, ValueError):
        return False
    if dolna is not None and wartosc < dolna - 1e-9:
        return False
    if gorna is not None and wartosc > gorna + 1e-9:
        return False
    return True


def wyszukiwanie_po_kwocie(auto_id, dolna, gorna):
    """Przeszukuje WSZYSTKIE kwoty pojazdu: tankowania, wpisy serwisowe, wizyty,
    inne koszty, ceny w magazynie i oponach, szacunki z listy Do zrobienia oraz
    wydatki cykliczne. Zwraca ten sam kształt wyników, co globalne_wyszukiwanie."""
    if not auto_id or (dolna is None and gorna is None):
        return []

    waluta = pobierz_walute()
    wyniki = []

    def dodaj(typ, tytul, kwota, opis, data, trasa, **extra):
        if not _w_zakresie(kwota, dolna, gorna):
            return
        pelny_opis = f"{formatuj_liczba_eksport(kwota, 2)} {waluta}"
        if opis:
            pelny_opis += f" • {opis}"
        wpis = {"typ": typ, "tytul": tytul, "opis": pelny_opis, "data": data or "", "trasa": trasa}
        wpis.update(extra)
        wyniki.append(wpis)

    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        c.execute("SELECT id, data, kwota, litry, stacja, tagi FROM tankowania WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = f"{formatuj_liczba_eksport(r['litry'], 1)} L"
            if r["stacja"]:
                opis += f" • {r['stacja']}"
            dodaj("Tankowanie", r["stacja"] or "Tankowanie", r["kwota"], opis,
                  r["data"], f"/tankowanie/edytuj/{r['id']}", tagi=r["tagi"] or "")

        c.execute(
            "SELECT h.id, h.data, h.cena, h.wykonawca, z.nazwa FROM historia h "
            "JOIN zadania z ON h.zadanie_id=z.id WHERE z.auto_id=? AND h.wizyta_id IS NULL",
            (auto_id,)
        )
        for r in c.fetchall():
            dodaj("Serwis", str(r["nazwa"]), r["cena"], r["wykonawca"] or "",
                  r["data"], f"/wpis/edytuj/{r['id']}")

        c.execute(
            "SELECT w.id, w.data, w.koszt_calkowity, w.wykonawca, w.tagi, "
            "GROUP_CONCAT(z.nazwa, ', ') AS czesci FROM wizyty w "
            "LEFT JOIN historia h ON h.wizyta_id=w.id LEFT JOIN zadania z ON h.zadanie_id=z.id "
            "WHERE w.auto_id=? GROUP BY w.id",
            (auto_id,)
        )
        for r in c.fetchall():
            opis = str(r["czesci"] or "Brak podpiętych części")
            if r["wykonawca"]:
                opis += f" • {r['wykonawca']}"
            dodaj("Wizyta zbiorcza", "Wizyta w warsztacie", r["koszt_calkowity"], opis,
                  r["data"], f"/wizyty/edytuj/{r['id']}", tagi=r["tagi"] or "")

        # Tagi nie idą już do opisu zamiast pustej kategorii — karta wyniku
        # pokazuje je osobno, w kolorach, i w opisie stałyby drugi raz.
        c.execute("SELECT id, data, nazwa, kwota, kategoria, tagi FROM inne_koszty WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            dodaj("Inny koszt", str(r["nazwa"] or "Koszt"), r["kwota"],
                  str(r["kategoria"] or ""), r["data"], f"/inne/edytuj/{r['id']}", tagi=r["tagi"] or "")

        c.execute("SELECT id, nazwa, cena, ilosc, jednostka FROM magazyn_czesci WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            dodaj("Magazyn", str(r["nazwa"]), r["cena"],
                  f"{formatuj_liczba_eksport(r['ilosc'], 2)} {r['jednostka'] or 'szt'}", "", "/magazyn/czesci")

        c.execute("SELECT id, sezon, rozmiar, marka_model, cena, data_zakupu FROM zestawy_opon WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = str(r["rozmiar"] or "")
            if r["marka_model"]:
                opis += f" • {r['marka_model']}" if opis else str(r["marka_model"])
            dodaj("Opony", f"Zestaw: {r['sezon']}", r["cena"], opis, r["data_zakupu"], f"/magazyn/opony/{r['id']}")

        c.execute("SELECT id, tytul, szacowany_koszt, termin, priorytet FROM do_zrobienia WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            dodaj("Do zrobienia", str(r["tytul"]), r["szacowany_koszt"],
                  f"szacunek • {r['priorytet'] or 'bez priorytetu'}",
                  r["termin"], f"/do-zrobienia/edytuj/{r['id']}")

        c.execute("SELECT id, nazwa, kwota, okres_dni, nastepna_data, czy_koszt, typ FROM wydatki_cykliczne WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            if not r["czy_koszt"]:
                continue
            # Rata leasingu i kredytu prowadzi do swojego harmonogramu.
            if czy_rata(r["typ"]):
                dodaj("Wydatek cykliczny", str(r["nazwa"]), r["kwota"],
                      f"{etykieta_umowy(r['typ'])} • rata co miesiąc", r["nastepna_data"], "/raty")
                continue
            dodaj("Wydatek cykliczny", str(r["nazwa"]), r["kwota"],
                  opis_okresu_dni(r["okres_dni"]), r["nastepna_data"], "__wydatki_cykliczne__")

    wyniki.sort(key=lambda w: parsuj_date(w["data"]), reverse=True)
    return wyniki


def skrot_notatki(tekst, maks=60):
    """Notatka w jednej linii wyniku wyszukiwania — bez tego długa uwaga
    rozpychałaby kartę wyniku i zasłaniała resztę opisu."""
    tekst = " ".join(str(tekst or "").split())
    if not tekst:
        return ""
    return tekst if len(tekst) <= maks else tekst[:maks - 1].rstrip() + "…"


def _wpis(typ, tytul, podpis, data, trasa, kwota=None, tekst_dodatkowy="", **pola):
    """Rekord do wyszukiwania po filtrach: część jawna + pola do filtrów + tekst.
    `podpis` — widoczny opis (`opis` to nazwa POLA); `tekst_dodatkowy` tylko do szukania
    (pozycje checklisty, DOT opony)."""
    pola = {klucz: str(wartosc or "") for klucz, wartosc in pola.items()}
    pola.setdefault("nazwa", str(tytul or ""))
    pola["typ"] = typ
    # Szukanie tekstowe przegląda DANE, nie napisy, które sami złożyliśmy:
    # gdyby wchodził tu podpis wyniku i etykieta rodzaju, „wizyta” wywalałoby
    # wszystkie wizyty, a „brak” — każdy wpis z „Brak podpiętych części”.
    return {
        "typ": typ, "tytul": str(tytul or ""), "opis": str(podpis or ""),
        "data": data or "", "trasa": trasa,
        "_kwota": kwota, "_pola": pola,
        "_tekst": " ".join(x for x in [str(data or ""), str(tekst_dodatkowy or ""),
                                       *(w for k, w in pola.items() if k != "typ")] if x),
    }


def _rodzaj_do_szukania(wartosc):
    """(etykieta rodzaju naprawy do pola wyszukiwania, dopisek do opisu wyniku) — dopisek tylko
    przy awarii i modernizacji, jak chip na karcie."""
    rodzaj = rodzaj_serwisu(wartosc)
    etykieta = ETYKIETY_RODZAJU_SERWISU.get(rodzaj, "")
    return etykieta, (f" • {etykieta}" if rodzaj and rodzaj != SERWIS_PLANOWE else "")


def _wszystkie_wpisy(auto_id):
    """WSZYSTKIE dane pojazdu jako jednolite rekordy, filtrowane w Pythonie (przy jednym
    aucie tyle samo co SQL, a warunki łączą się dowolnie). Tą samą drogą idzie szukanie
    tekstowe; operator (`stacja:`) tylko ZAWĘŻA wynik."""
    wpisy = []
    j = jednostka_dystansu()  # raz na całe szukanie, nie przy każdym wierszu

    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        c.execute("SELECT id, data, przebieg, kwota, litry, stacja, tagi, notatka "
                  "FROM tankowania WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = tekst_dystansu(r['przebieg'] or 0, 0, j) + (f" • {r['stacja']}" if r["stacja"] else "")
            if r["notatka"]:
                opis += f" • {skrot_notatki(r['notatka'])}"
            wpisy.append(_wpis("Tankowanie", r["stacja"] or "Tankowanie", opis, r["data"],
                               f"/tankowanie/edytuj/{r['id']}", kwota=r["kwota"],
                               stacja=r["stacja"], tag=r["tagi"], notatka=r["notatka"]))

        c.execute("SELECT h.id, h.data, h.przebieg, h.cena, h.wykonawca, h.kategoria, h.notatka, h.rodzaj, "
                  "z.nazwa FROM historia h JOIN zadania z ON h.zadanie_id=z.id "
                  "WHERE z.auto_id=? AND h.wizyta_id IS NULL", (auto_id,))
        for r in c.fetchall():
            rodzaj, dopisek = _rodzaj_do_szukania(r["rodzaj"])
            opis = tekst_dystansu(r['przebieg'] or 0, 0, j) + (f" • {r['wykonawca']}" if r["wykonawca"] else "") + dopisek
            if r["notatka"]:
                opis += f" • {skrot_notatki(r['notatka'])}"
            wpisy.append(_wpis("Serwis", r["nazwa"], opis, r["data"], f"/wpis/edytuj/{r['id']}",
                               kwota=r["cena"], kategoria=r["kategoria"], warsztat=r["wykonawca"],
                               notatka=r["notatka"], naprawa=rodzaj))

        c.execute("SELECT w.id, w.data, w.wykonawca, w.koszt_calkowity, w.notatki, w.tagi, w.rodzaj, "
                  "GROUP_CONCAT(z.nazwa, ', ') AS czesci FROM wizyty w "
                  "LEFT JOIN historia h ON h.wizyta_id=w.id LEFT JOIN zadania z ON h.zadanie_id=z.id "
                  "WHERE w.auto_id=? GROUP BY w.id", (auto_id,))
        for r in c.fetchall():
            rodzaj, dopisek = _rodzaj_do_szukania(r["rodzaj"])
            opis = str(r["czesci"] or "Brak podpiętych części") + (f" • {r['wykonawca']}" if r["wykonawca"] else "") + dopisek
            wpisy.append(_wpis("Wizyta zbiorcza", "Wizyta w warsztacie", opis, r["data"],
                               f"/wizyty/edytuj/{r['id']}", kwota=r["koszt_calkowity"],
                               warsztat=r["wykonawca"], tag=r["tagi"], notatka=r["notatki"],
                               nazwa=r["czesci"], naprawa=rodzaj))

        # Koszt dolewki szuka się razem z dolewką (niżej) — drugi wynik o tym samym byłby szumem.
        c.execute("SELECT id, data, nazwa, kwota, kategoria, tagi, notatka FROM inne_koszty "
                  "WHERE auto_id=? AND id NOT IN (SELECT koszt_id FROM dolewki WHERE koszt_id IS NOT NULL)", (auto_id,))
        for r in c.fetchall():
            opis = str(r["kategoria"] or "Inny koszt")
            if r["notatka"]:
                opis += f" • {skrot_notatki(r['notatka'])}"
            wpisy.append(_wpis("Inny koszt", r["nazwa"] or "Koszt", opis, r["data"],
                               f"/inne/edytuj/{r['id']}", kwota=r["kwota"],
                               kategoria=r["kategoria"], tag=r["tagi"], notatka=r["notatka"]))

        c.execute("SELECT id, tytul, opis, priorytet, szacowany_koszt, termin, wykonane, data_wykonania, "
                  "notatka_wykonania FROM do_zrobienia WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            # Wykonana pozycja leży w historii pod dniem wykonania, z notatką z wykonania.
            wykonana = bool(r["wykonane"])
            podpis = (f"Wykonano {r['data_wykonania']}" if r["data_wykonania"] else "Wykonane") if wykonana else \
                (r["opis"] or r["priorytet"] or "")
            wpisy.append(_wpis("Do zrobienia", r["tytul"], podpis,
                               (r["data_wykonania"] or r["termin"]) if wykonana else r["termin"],
                               f"/do-zrobienia/edytuj/{r['id']}",
                               kwota=r["szacowany_koszt"], tekst_dodatkowy=r["notatka_wykonania"] or "",
                               opis=r["opis"], priorytet=r["priorytet"]))

        c.execute("SELECT id, data, przebieg, notatka FROM odczyty_przebiegu WHERE auto_id=?",
                  (auto_id,))
        for r in c.fetchall():
            wpisy.append(_wpis("Odczyt licznika",
                               tekst_dystansu(r['przebieg'] or 0, 0, j),
                               skrot_notatki(r["notatka"]), r["data"], "/przebieg",
                               notatka=r["notatka"], nazwa=""))

        # Przejazd z ewidencji: trasa jako nazwa, cel jako opis, rodzaj jako
        # kategoria („kategoria:służbowy”), kierowca tylko do szukania tekstem.
        c.execute("SELECT id, data, skad, dokad, cel, km, powrot, sluzbowy, kierowca, notatka "
                  "FROM przejazdy WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            trasa = opis_trasy(r["skad"], r["dokad"], r["powrot"])
            rodzaj = "służbowy" if r["sluzbowy"] else "prywatny"
            czesci = [r["cel"]] if r["cel"] and trasa else []
            czesci += [tekst_km_przejazdu(r["km"], j), rodzaj]
            if r["kierowca"]:
                czesci.append(r["kierowca"])
            if r["notatka"]:
                czesci.append(skrot_notatki(r["notatka"]))
            wpisy.append(_wpis("Przejazd", trasa or r["cel"] or "Przejazd", " • ".join(czesci), r["data"],
                               f"/ewidencja/edytuj/{r['id']}", nazwa=trasa, opis=r["cel"],
                               kategoria=rodzaj, notatka=r["notatka"], tekst_dodatkowy=r["kierowca"]))

        # Dolewka: „olej” i „dolewka” trafiają przez nazwę, produkt przez opis, płyn jako kategoria.
        c.execute("SELECT d.id, d.data, d.przebieg, d.plyn, d.ilosc, d.produkt, d.notatka, k.kwota FROM dolewki d "
                  "LEFT JOIN inne_koszty k ON k.id = d.koszt_id WHERE d.auto_id=?", (auto_id,))
        for r in c.fetchall():
            plyn = RODZAJE_PLYNOW.get(r["plyn"], {})
            czesci = [tekst_litrow(r["ilosc"]), tekst_dystansu(r["przebieg"] or 0, 0, j)]
            czesci += [x for x in (r["produkt"], skrot_notatki(r["notatka"])) if x]
            wpisy.append(_wpis("Dolewka", f"Dolewka: {plyn.get('w_zdaniu', 'płyn')}", " • ".join(czesci), r["data"],
                               f"/dolewki/edytuj/{r['id']}", kwota=r["kwota"], kategoria=plyn.get("nazwa"),
                               opis=r["produkt"], notatka=r["notatka"],
                               tekst_dodatkowy=KATEGORIA_INNE_DOLEWKI if r["kwota"] is not None else ""))

        c.execute("SELECT id, nazwa, kategoria, ilosc, jednostka, cena, data_zakupu, notatki, sklep "
                  "FROM magazyn_czesci WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = f"{formatuj_liczba_eksport(r['ilosc'], 2)} {r['jednostka'] or 'szt'}"
            if r["kategoria"]:
                opis += f" • {r['kategoria']}"
            if r["sklep"]:
                opis += f" • {r['sklep']}"
            # Sklep jest polem (`sklep:inter cars`) i trafia do szukania tekstowego.
            wpisy.append(_wpis("Magazyn", r["nazwa"], opis, r["data_zakupu"], "/magazyn/czesci",
                               kwota=r["cena"], kategoria=r["kategoria"],
                               jednostka=r["jednostka"], notatka=r["notatki"], sklep=r["sklep"]))

        c.execute("SELECT id, sezon, rozmiar, marka_model, numer_dot, cena, data_zakupu, notatki, miejsce, numer_kwitu, "
                  "felgi FROM zestawy_opon WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = str(r["rozmiar"] or "") + (f" • {r['marka_model']}" if r["marka_model"] else "")
            # Przechowalnia i felgi też: „gdzie leżą zimówki” to pytanie z nazwą warsztatu.
            dodatkowy = " ".join(str(x) for x in (r["numer_dot"], r["miejsce"], r["numer_kwitu"], r["felgi"]) if x)
            wpisy.append(_wpis("Opony", f"Zestaw: {r['sezon']}", opis, r["data_zakupu"], f"/magazyn/opony/{r['id']}",
                               kwota=r["cena"], sezon=r["sezon"], notatka=r["notatki"],
                               tekst_dodatkowy=dodatkowy or None,
                               nazwa=f"{r['rozmiar'] or ''} {r['marka_model'] or ''}"))

        c.execute("SELECT id, nazwa, telefon, adres, notatki FROM warsztaty WHERE auto_id=?",
                  (auto_id,))
        for r in c.fetchall():
            opis = str(r["adres"] or "") + (f" • {r['telefon']}" if r["telefon"] else "")
            wpisy.append(_wpis("Warsztat", r["nazwa"], opis or "Brak telefonu / adresu", "",
                               "/warsztaty", warsztat=r["nazwa"], notatka=r["notatki"],
                               tekst_dodatkowy=f"{r['telefon'] or ''} {r['adres'] or ''}"))

        c.execute("SELECT id, nazwa, kwota, okres_dni, nastepna_data, czy_koszt, typ "
                  "FROM wydatki_cykliczne WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            trasa = "__wydatki_cykliczne__"
            if czy_rata(r["typ"]):
                # Rata leasingu i kredytu prowadzi do swojego harmonogramu.
                opis, trasa = f"{etykieta_umowy(r['typ'])} • rata co miesiąc", "/raty"
            elif r["czy_koszt"]:
                opis = opis_okresu_dni(r["okres_dni"])
            else:
                opis = f"Przypomnienie • {opis_okresu_dni(r['okres_dni'])}"
            wpisy.append(_wpis("Wydatek cykliczny", r["nazwa"], opis, r["nastepna_data"],
                               trasa, kwota=r["kwota"] if r["czy_koszt"] else None))

        c.execute("SELECT id, nazwa, dystans, powrot, osoby, notatki FROM trasy_szablony "
                  "WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            opis = tekst_dystansu(r['dystans'], 0, j)
            if r["powrot"]:
                opis += " • tam i z powrotem"
            opis += f" • {int(r['osoby'] or 1)} os."
            wpisy.append(_wpis("Zapisana trasa", r["nazwa"], opis, "", "/kalkulator",
                               notatka=r["notatki"]))

        c.execute("SELECT l.id, l.nazwa, l.opis, l.ostatnie_uzycie, "
                  "       (SELECT COUNT(*) FROM checklisty_pozycje p WHERE p.checklista_id = l.id) AS razem, "
                  "       (SELECT COUNT(*) FROM checklisty_pozycje p WHERE p.checklista_id = l.id AND p.odhaczone=1) AS zrobione, "
                  "       (SELECT GROUP_CONCAT(p.tresc, ', ') FROM checklisty_pozycje p WHERE p.checklista_id = l.id) AS pozycje "
                  "FROM checklisty l WHERE l.auto_id=?", (auto_id,))
        for r in c.fetchall():
            wpisy.append(_wpis("Checklista", r["nazwa"],
                               f"odhaczone {int(r['zrobione'] or 0)} z {int(r['razem'] or 0)}",
                               r["ostatnie_uzycie"], "__checklisty__",
                               opis=r["opis"], tekst_dodatkowy=r["pozycje"]))

        c.execute("SELECT id, nazwa, interwal_km, interwal_miesiace FROM zadania WHERE auto_id=?",
                  (auto_id,))
        for r in c.fetchall():
            czesci = []
            if r["interwal_km"]:
                czesci.append(f"co {tekst_dystansu(r['interwal_km'], 0, j)}")
            if r["interwal_miesiace"]:
                czesci.append(f"co {int(r['interwal_miesiace'])} mies.")
            wpisy.append(_wpis("Podzespół", r["nazwa"],
                               " • ".join(czesci) if czesci else "Brak ustawionego interwału",
                               "", f"/historia/{r['id']}"))

        # Skarbiec dokumentów: rodzaj jako kategoria (wybrany z listy, więc to dane), numer w tekście.
        c.execute("SELECT id, rodzaj, nazwa, numer, data_wystawienia, data_waznosci, notatki "
                  "FROM dokumenty_pojazdu WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            rodzaj = ETYKIETY_DOKUMENTOW.get(r["rodzaj"], "Dokument")
            czesci = [rodzaj] if r["nazwa"] else []
            if r["numer"]:
                czesci.append(f"nr {r['numer']}")
            if r["data_waznosci"]:
                czesci.append(f"ważny do {r['data_waznosci']}")
            wpisy.append(_wpis("Dokument", r["nazwa"] or rodzaj, " • ".join(czesci), r["data_wystawienia"],
                               "/dokumenty", tekst_dodatkowy=r["numer"], kategoria=rodzaj, notatka=r["notatki"]))

        c.execute("SELECT id, data, strefa, opis, typ_porownania FROM zdjecia_karoserii WHERE auto_id=?", (auto_id,))
        for r in c.fetchall():
            typ_zdjecia = str(r["typ_porownania"] or "")
            podpis = " • ".join(x for x in [r["opis"], typ_zdjecia if typ_zdjecia != "Brak" else ""] if x)
            wpisy.append(_wpis("Zdjęcie karoserii", r["strefa"], podpis, r["data"],
                               f"/karoseria/edytuj/{r['id']}", opis=r["opis"], notatka=r["opis"]))

    return wpisy


def _pasuje_do_filtrow(wpis, filtr):
    if filtr["kwota"] and not _w_zakresie(wpis["_kwota"], filtr["kwota"][0], filtr["kwota"][1]):
        return False

    if filtr["data"]:
        data = parsuj_date(wpis["data"])
        # Rekord bez czytelnej daty (warsztat, zapisana trasa) nie może trafić
        # w żaden zakres — inaczej „marzec 2026” pokazywałby całą książkę adresową.
        if data.year <= 1:
            return False
        if filtr["data"][0] and data < filtr["data"][0]:
            return False
        if filtr["data"][1] and data > filtr["data"][1]:
            return False

    for pole, wartosc in filtr["pola"]:
        if wartosc not in _uprosc(wpis["_pola"].get(pole, "")):
            return False

    if filtr["tekst"]:
        cel = _uprosc(wpis["_tekst"])
        if not all(slowo in cel for slowo in _uprosc(filtr["tekst"]).split()):
            return False

    return True


def wyszukiwanie_zaawansowane(auto_id, filtr):
    """Wyniki dla zapytania z filtrami z `parsuj_zapytanie`.

    Zwraca ten sam kształt, co `globalne_wyszukiwanie` — {typ, tytul, opis,
    data, trasa, tagi} — z dopisaną kwotą w opisie tam, gdzie wpis jakąś ma."""
    if not auto_id or not filtr:
        return []

    waluta = pobierz_walute()
    wyniki = []

    for wpis in _wszystkie_wpisy(auto_id):
        if not _pasuje_do_filtrow(wpis, filtr):
            continue
        opis = wpis["opis"]
        if wpis["_kwota"] is not None:
            kwota = f"{formatuj_liczba_eksport(wpis['_kwota'], 2)} {waluta}"
            opis = f"{opis} • {kwota}" if opis else kwota
        wyniki.append({"typ": wpis["typ"], "tytul": wpis["tytul"], "opis": opis,
                       "data": wpis["data"], "trasa": wpis["trasa"],
                       "tagi": wpis["_pola"].get("tag", "")})

    wyniki.sort(key=lambda w: parsuj_date(w["data"]), reverse=True)
    return wyniki


def globalne_wyszukiwanie(auto_id, zapytanie) -> list[dict]:
    """Przeszukuje WSZYSTKIE dane bieżącego pojazdu (tankowania, historia, podzespoły,
    wizyty, inne koszty, Do zrobienia, odczyty, magazyn, opony, warsztaty, cykliczne,
    trasy, checklisty) dla /szukaj. Przez `parsuj_zapytanie`: okres, pole i kwota są
    DODATKIEM — „orlen” znajduje to co „stacja:orlen”, tylko szerzej; słowa łączą się
    przez I; wielkość liter i ogonki bez znaczenia. Zwraca [{typ, tytul, opis, data,
    trasa, tagi}] malejąco po dacie (nierozpoznane na końcu); `tagi` tylko przy
    tankowaniu, wizycie i innym koszcie."""
    if not auto_id or not zapytanie or not zapytanie.strip():
        return []

    filtr = parsuj_zapytanie(zapytanie)

    # Sama kwota zostaje przy swojej ścieżce: jej wyniki mają kwotę na początku
    # opisu, bo o nią właśnie w takim zapytaniu chodzi.
    if filtr and filtr["kwota"] and not filtr["pola"] and not filtr["data"] and not filtr["tekst"]:
        return wyszukiwanie_po_kwocie(auto_id, filtr["kwota"][0], filtr["kwota"][1])

    if not filtr:
        filtr = {"pola": [], "data": None, "kwota": None,
                 "tekst": " ".join(zapytanie.split()), "opis": ""}
    return wyszukiwanie_zaawansowane(auto_id, filtr)


# ============================================================================
# Historia wyszukiwań
# ============================================================================
# Lista w JEDNYM wierszu `ustawienia` (bez liczników i przypinania — tabela to migracja,
# sync i kosz za nic). Rozdzielacz: koniec linii (fraza bywa z przecinkiem).

KLUCZ_HISTORII_WYSZUKIWAN = "ostatnie_wyszukiwania"

MAKS_OSTATNICH_WYSZUKIWAN = 6

# Jednoznakowe frazy zapamiętuje się same przy pierwszym dotknięciu klawiatury.
MIN_DLUGOSC_ZAPAMIETANEJ = 2


def _historia_surowa():
    """Zapisane frazy niezależnie od przełącznika — do kasowania i dopisywania."""
    zapisane = pobierz_ustawienie(KLUCZ_HISTORII_WYSZUKIWAN, "") or ""
    return [f.strip() for f in zapisane.split("\n") if f.strip()]


def _zapisz_historie(frazy):
    zapisz_ustawienie(KLUCZ_HISTORII_WYSZUKIWAN,
                      "\n".join(frazy[:MAKS_OSTATNICH_WYSZUKIWAN]))


def pobierz_ostatnie_wyszukiwania(limit=MAKS_OSTATNICH_WYSZUKIWAN) -> list[str]:
    """Ostatnio szukane frazy, najświeższa pierwsza. Pusto, gdy wyłączone."""
    if not czy_zapamietywac_wyszukiwania():
        return []
    return _historia_surowa()[:max(0, int(limit))]


def zanotuj_wyszukiwanie(zapytanie) -> list[str]:
    """Dopisuje frazę na początek historii i zwraca listę PO zmianie. Fraza
    przedłużająca zapisaną („marzec” → „marzec 2026”) WYPIERA ją (szukanie idzie przy
    każdej literze); to samo załatwia duplikaty."""
    fraza = " ".join(str(zapytanie or "").split())
    if len(fraza) < MIN_DLUGOSC_ZAPAMIETANEJ or not czy_zapamietywac_wyszukiwania():
        return pobierz_ostatnie_wyszukiwania()

    klucz = fraza.casefold()
    frazy = [fraza] + [f for f in _historia_surowa() if not klucz.startswith(f.casefold())]
    _zapisz_historie(frazy)
    return frazy[:MAKS_OSTATNICH_WYSZUKIWAN]


def usun_ostatnie_wyszukiwanie(fraza) -> list[str]:
    """Kasuje jedną frazę (długie przytrzymanie chipa). Zwraca listę po zmianie."""
    klucz = " ".join(str(fraza or "").split()).casefold()
    frazy = [f for f in _historia_surowa() if f.casefold() != klucz]
    _zapisz_historie(frazy)
    return frazy


def wyczysc_ostatnie_wyszukiwania():
    usun_ustawienie(KLUCZ_HISTORII_WYSZUKIWAN)


__all__ = [
    "KLUCZ_HISTORII_WYSZUKIWAN",
    "MAKS_CYFR_KWOTY",
    "MAKS_OSTATNICH_WYSZUKIWAN",
    "MIN_DLUGOSC_ZAPAMIETANEJ",
    "POLA_WYSZUKIWANIA",
    "PRZYKLADY_SKLADNI",
    "TOLERANCJA_KWOTY",
    "_BEZ_OGONKOW",
    "_MAKS_SLOW_POLECENIA",
    "_MIESIACE",
    "_MIESIACE_FORMY",
    "_NAZWY_MIESIECY",
    "_ROZDZIELACZE_ZAKRESU",
    "_SKROTY_MIESIECY",
    "_WZORZEC_DNIA",
    "_WZORZEC_DNIA_ODWROTNIE",
    "_WZORZEC_DO",
    "_WZORZEC_LICZBY",
    "_WZORZEC_MIESIACA",
    "_WZORZEC_MIESIACA_ODWROTNIE",
    "_WZORZEC_OD",
    "_WZORZEC_OSTATNICH",
    "_WZORZEC_POLA",
    "_WZORZEC_POROWNANIA",
    "_WZORZEC_ROKU",
    "_WZORZEC_ZAKRESU",
    "_bezpieczna_data",
    "_dzis",
    "_historia_surowa",
    "_rodzaj_do_szukania",
    "_koniec_miesiaca",
    "_kwota_jawna",
    "_liczba_z_zapytania",
    "_numer_miesiaca",
    "_opis_filtrow",
    "_pasuje_do_filtrow",
    "_punkt_daty",
    "_tekst_daty",
    "_uprosc",
    "_w_zakresie",
    "_wczesniej_o_miesiace",
    "_wpis",
    "_wszystkie_wpisy",
    "_wytnij_pola",
    "_wytnij_polecenie",
    "_zakres_miesiaca",
    "_zakres_roku",
    "_zakres_wzgledny",
    "_zakres_z_dwoch_punktow",
    "_zapisz_historie",
    "globalne_wyszukiwanie",
    "parsuj_zapytanie",
    "parsuj_zapytanie_datowe",
    "parsuj_zapytanie_kwotowe",
    "pobierz_ostatnie_wyszukiwania",
    "skrot_notatki",
    "usun_ostatnie_wyszukiwanie",
    "wyczysc_ostatnie_wyszukiwania",
    "wyszukiwanie_po_kwocie",
    "wyszukiwanie_zaawansowane",
    "zanotuj_wyszukiwanie",
]
