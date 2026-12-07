"""Formatowanie i parsowanie: liczby, daty, spalanie, odmiana rzeczowników."""

import db
import flet as ft
import math
import re
from date import parsuj_date
from datetime import datetime

from .stale import KOLOR_STATUS, formatuj_liczba


# Liczba całkowita z kropkami co trzy cyfry — „150.000” w polu licznika to
# sto pięćdziesiąt tysięcy kilometrów, a nie 150 z ułamkiem.
_WZORZEC_TYSIECY_Z_KROPKA = re.compile(r"-?\d{1,3}(?:\.\d{3})+")


def parsuj_float(wartosc, domyslna=0.0):
    """Liczba z pola formularza: '12,5', '1 234,56', '1.234,56', '45,20 zł'.

    Tym samym parserem, co import CSV i warstwa danych (db._parsuj_liczbe_csv).
    Własna wersja zamieniała każdy przecinek na kropkę, więc „1.234,56 zł”
    czytała jako 1,234, a „inf” i „nan” przepuszczała jako liczby."""
    if wartosc is None:
        return domyslna
    liczba = db._parsuj_liczbe_csv(wartosc)
    return liczba if liczba is not None and math.isfinite(liczba) else domyslna


def parsuj_int(wartosc, domyslna=0):
    if wartosc is None:
        return domyslna
    tekst = str(wartosc).replace("\xa0", "").replace(" ", "").strip()
    if _WZORZEC_TYSIECY_Z_KROPKA.fullmatch(tekst):
        tekst = tekst.replace(".", "")
    liczba = parsuj_float(tekst, None)
    return int(round(liczba)) if liczba is not None else domyslna


_MAPA_OGONKOW = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


def bez_ogonkow(tekst):
    """Porównywanie w wyszukiwarce ma działać niezależnie od ogonków: kto pisze
    w biegu „budzet” albo „przeglad”, ma dostać to samo, co po pełnym zapisie."""
    return str(tekst or "").translate(_MAPA_OGONKOW)


def formatuj_spalanie(wartosc_na_100km, decimale=1, elektryczny=False):
    """Formatuje zużycie w jednostce z Ustawień. Wejściem ZAWSZE jest zużycie
    na 100 km (l/100km albo kWh/100km) — dokładnie to, co liczy reszta aplikacji;
    przeliczenie na km/l, mpg czy km/kWh robimy dopiero tutaj."""
    # Samo przeliczenie siedzi w db.przelicz_zuzycie — korzystają z niego też
    # teksty obserwacji budowane po stronie danych. Tutaj zostaje wyłącznie
    # formatowanie liczby (spacje i przecinek dziesiętny).
    wynik, jednostka = db.przelicz_zuzycie(wartosc_na_100km, elektryczny)
    if wynik is None:
        return "—"
    return f"{formatuj_liczba(wynik, decimale)} {jednostka}"


def symbol_waluty():
    return db.pobierz_walute()


def formatuj_telefon(numer):
    """„123 456 789”, „+48 123 456 789” — polski numer w trójkach; każdy inny zostaje,
    jak go wpisano (dzwoni się i kopiuje zawsze surowy)."""
    tekst = str(numer or "").strip()
    # Własny podział („22 333 44 55”, „600-100-200”) zostaje — dzielimy tylko ciąg cyfr.
    cyfry = tekst[3:].lstrip() if tekst.startswith("+48") else tekst
    if not (cyfry.isdigit() and len(cyfry) == 9):
        return tekst
    trojki = " ".join(cyfry[i:i + 3] for i in range(0, 9, 3))
    return f"+48 {trojki}" if tekst.startswith("+48") else trojki


def jednostka_dystansu():
    """„km” albo „mi” — do etykiet pól i podpisów („Licznik (mi)”, „mi/dzień”).
    Liczby przelicza db.dystans_z_km / db.dystans_na_km (patrz db/jednostki.py)."""
    return db.jednostka_dystansu()


def formatuj_dystans(km, decimale=0, jednostka=None):
    """Dystans z bazy (ZAWSZE w km) jako tekst w jednostce z Ustawień:
    „12 345 km” albo „7 671 mi”. Ten sam skład, co teksty warstwy danych."""
    return db.tekst_dystansu(km, decimale, jednostka)


def formatuj_na_dystans(wartosc_na_km, przyrostek, decimale=2, jednostka=None):
    """Wielkość NA dystans — „0,73 zł/km”, „731 zł / 1000 km” — w jednostce
    z Ustawień. `przyrostek` to to, co stoi przed jednostką („zł/”, „zł / 1000 ”).
    Koszt mili jest większy niż koszt kilometra — przelicza db.na_jednostke_dystansu."""
    j = db.jednostka_dystansu(jednostka)
    return f"{formatuj_liczba(db.na_jednostke_dystansu(wartosc_na_km, j), decimale)} {przyrostek}{j}"


MIESIACE_DOPELNIACZ = [
    "stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
    "lipca", "sierpnia", "września", "października", "listopada", "grudnia"
]

# Miejscownik — do zdań „w maju”, „w grudniu”. Dopełniacz („w maja”) brzmi jak
# błąd literowy, a aplikacja jest po polsku od pierwszej etykiety.
MIESIACE_MIEJSCOWNIK = [
    "styczniu", "lutym", "marcu", "kwietniu", "maju", "czerwcu",
    "lipcu", "sierpniu", "wrześniu", "październiku", "listopadzie", "grudniu"
]


def formatuj_date_pl(d):
    tekst = f"{d.day} {MIESIACE_DOPELNIACZ[d.month - 1]}"
    if d.year != datetime.now().year:
        tekst += f" {d.year}"
    return tekst


def _opis_prognozy_dni(dni):
    if dni <= 0:
        return "dziś"
    if dni == 1:
        return "jutro"
    return f"ok. {dni} dni"


def formatuj_dni(n):
    """„1 dzień”, „2 dni”, „1 234 dni” — liczba dni z jednostką w dobrej formie."""
    return f"{formatuj_liczba(n, 0)} {'dzień' if abs(n) == 1 else 'dni'}"


def formatuj_dni_dopelniacz(n):
    """„od 1 dnia”, „sprzed 34 dni” — liczba dni w dopełniaczu."""
    return f"{formatuj_liczba(n, 0)} {'dnia' if abs(n) == 1 else 'dni'}"


def formatuj_rozmiar(bajty):
    """„850 kB”, „12,4 MB”, „1,2 GB” — rozmiar pliku do pokazania na ekranie.
    Jednostki binarne (1 MB = 1024 kB), jak w menedżerach plików na telefonie."""
    bajty = max(0, int(bajty or 0))
    if bajty < 1024 ** 2:
        return f"{formatuj_liczba(math.ceil(bajty / 1024), 0)} kB"
    if bajty < 1024 ** 3:
        return f"{formatuj_liczba(bajty / 1024 ** 2, 1)} MB"
    return f"{formatuj_liczba(bajty / 1024 ** 3, 1)} GB"


def formatuj_okres(dni):
    """Odległość w czasie do pokazania na karcie: dni do dwóch miesięcy, dalej
    miesiące. „143 dni” trzeba przeliczać w głowie, „~5 mies.” już nie."""
    dni = abs(int(dni))
    if dni == 0:
        return "dziś"
    if dni <= 60:
        return formatuj_dni(dni)
    return f"~{formatuj_liczba(round(dni / db.DNI_W_MIESIACU_INTERWALU), 0)} mies."


# ---------------------------------------------------------------------------
#  Interwał podzespołu słowami (liczby liczy db.oblicz_stan_interwalu)
# ---------------------------------------------------------------------------

def _zostalo(liczba, reszta):
    """Czasownik zgodny z liczbą: „Został 1 dzień”, „Zostały 3 dni”, „Zostało 640 km”."""
    return f"{_odmiana_liczby(abs(liczba), 'Został', 'Zostały', 'Zostało')} {reszta}"


def _zdanie_pierwszego_licznika(licznik):
    """Pełne zdanie o liczniku, który skończy się pierwszy — z datą, bo to
    właśnie ona jest terminem wynikowym całego podzespołu."""
    zostalo = licznik["zostalo"]
    if licznik["rodzaj"] == "km":
        j = db.jednostka_dystansu()
        if zostalo < 0:
            return f"Przekroczono o {formatuj_dystans(-zostalo, 0, j)}"
        # Czasownik zgadza się z liczbą NA EKRANIE (w milach inna niż w km).
        tekst = _zostalo(round(db.dystans_z_km(zostalo, j)), formatuj_dystans(zostalo, 0, j))
        if licznik.get("dni") is not None and licznik.get("data"):
            tekst += f" ({_opis_prognozy_dni(licznik['dni'])} - {formatuj_date_pl(licznik['data'])})"
        return tekst
    if zostalo < 0:
        return f"Przekroczono o {formatuj_dni(-zostalo)}"
    if zostalo == 0:
        return f"Termin mija dziś ({formatuj_date_pl(licznik['data'])})"
    return _zostalo(zostalo, f"{formatuj_dni(zostalo)} ({formatuj_date_pl(licznik['data'])})")


def _zdanie_drugiego_licznika(licznik):
    """Krótsze zdanie o liczniku, który przyjdzie później. „Dopiero” jest tu
    całym znacznikiem kolejności — mówi, że to nie on wyznacza termin."""
    zostalo = licznik["zostalo"]
    if licznik["rodzaj"] == "km":
        j = db.jednostka_dystansu()
        limit = f"Limit {db.slowo_dystansu('dopelniacz', j)}"
        if zostalo < 0:
            return f"{limit} też przekroczony (o {formatuj_dystans(-zostalo, 0, j)})"
        tekst = f"{limit} dopiero za {formatuj_dystans(zostalo, 0, j)}"
        if licznik.get("data"):
            tekst += f" (ok. {formatuj_date_pl(licznik['data'])})"
        return tekst
    if zostalo < 0:
        return f"Termin też minął ({formatuj_date_pl(licznik['data'])})"
    return f"Termin dopiero {formatuj_date_pl(licznik['data'])}"


def linie_opisu_interwalu(stan):
    """[zdanie o liczniku, który przyjdzie pierwszy, zdanie o drugim]. Drugiego
    nie ma, gdy interwał ma jeden licznik; pusta lista — gdy nie ma żadnego."""
    pierwsze = (stan or {}).get("pierwsze")
    if not pierwsze:
        return []
    drugie = "czas" if pierwsze == "km" else "km"
    linie = [_zdanie_pierwszego_licznika(stan[pierwsze])]
    if stan.get(drugie):
        linie.append(_zdanie_drugiego_licznika(stan[drugie]))
    return linie


def polacz_linie_opisu(linie):
    """Linie opisu jako jedno zdanie — dla miejsc, które mają na tekst jedną
    linijkę (kafel „Termin” na kokpicie, rozpiska kondycji)."""
    if not linie:
        return ""
    return " • ".join([linie[0]] + [linia[:1].lower() + linia[1:] for linia in linie[1:]])


def linie_opisu_odczytu(swiezosc):
    """[co się stało, co z tego wynika] — dwie linie przypomnienia o stanie
    licznika. Liczby liczy db.swiezosc_licznika; tu tylko słowa."""
    if not swiezosc:
        return []
    j = db.jednostka_dystansu()
    if swiezosc.get("dni") is None:
        return ["Brak jakiegokolwiek stanu licznika",
                f"Bez przebiegu nie ma prognoz interwałów, zasięgu ani kosztu na {j}"]
    druga = (f"Prognozy liczą z {formatuj_dystans(swiezosc['przebieg'], 0, j)} "
             f"({swiezosc['data'].strftime('%d.%m.%Y')})")
    if swiezosc.get("przybylo_km"):
        druga += f" — mogło przybyć ok. {formatuj_dystans(swiezosc['przybylo_km'], 0, j)}"
    return [f"Brak nowego przebiegu od {formatuj_dni_dopelniacz(swiezosc['dni'])}", druga]


def opis_licznika_na_karte(licznik):
    """(wartość, podpis) licznika do kolumny na karcie podzespołu. Wartość jest
    krótka, bo stoi obok drugiej; datę niesie podpis."""
    zostalo = licznik["zostalo"]
    if licznik["rodzaj"] == "km":
        j = db.jednostka_dystansu()
        wartosc = formatuj_dystans(abs(zostalo), 0, j)
        if zostalo < 0:
            return wartosc, "ponad limit"
        if licznik.get("data"):
            return wartosc, f"ok. {licznik['data'].strftime('%d.%m.%Y')}"
        return wartosc, f"z {formatuj_dystans(licznik['interwal'], 0, j)}"
    if zostalo < 0:
        return formatuj_okres(zostalo), "po terminie"
    return formatuj_okres(zostalo), f"do {licznik['data'].strftime('%d.%m.%Y')}"


# ---------------------------------------------------------------------------
#  „Ile zostało do…” słowami (liczby liczy db.odliczania_pojazdu)
# ---------------------------------------------------------------------------

def _odleglosc_w_czasie(dni):
    """„12 dni” do dwóch miesięcy, dalej „~5 mies.”, od dwóch lat „~3 lata” —
    „~40 mies.” przy gwarancji trzeba by znowu przeliczać w głowie."""
    dni = abs(int(dni))
    if round(dni / db.DNI_W_MIESIACU_INTERWALU) < 24:
        return formatuj_okres(dni)
    lata = round(dni / 365.25)
    return f"~{formatuj_liczba(lata, 0)} {_odmiana_liczby(lata, 'rok', 'lata', 'lat')}"


def tytul_odliczania(pozycja, j=None):
    """Nazwa wiersza. Dokument i podzespół mają ją z bazy; limit gwarancji
    i okrągły przebieg zależą od jednostki z Ustawień, więc składa je ekran."""
    if pozycja.get("tytul"):
        return str(pozycja["tytul"])
    j = db.jednostka_dystansu(j)
    if pozycja.get("rodzaj") == "przebieg":
        return f"{formatuj_dystans(pozycja['cel_km'], 0, j)} na liczniku"
    return f"Gwarancja — limit {db.slowo_dystansu('dopelniacz', j)}"


def opis_odliczania(pozycja, j=None):
    """Główne zdanie wiersza: ile zostało. Termin w dniach („za 143 dni
    (~5 mies.)”, „5 dni po terminie”) albo licznik w kilometrach z prognozą
    dni, gdy jest średni przebieg („zostało 3 200 km (ok. 40 dni)”)."""
    dni = pozycja.get("dni")
    zostalo_km = pozycja.get("zostalo_km")
    if zostalo_km is not None:
        j = db.jednostka_dystansu(j)
        if zostalo_km < 0:
            return f"przekroczono o {formatuj_dystans(-zostalo_km, 0, j)}"
        # Czasownik zgadza się z liczbą NA EKRANIE (w milach inna niż w km).
        tekst = _zostalo(round(db.dystans_z_km(zostalo_km, j)), formatuj_dystans(zostalo_km, 0, j))
        tekst = tekst[:1].lower() + tekst[1:]
        if dni is None:
            return tekst
        if dni <= 1:
            return f"{tekst} ({_opis_prognozy_dni(dni)})"
        if dni <= 60:
            return f"{tekst} (ok. {formatuj_dni(dni)})"
        return f"{tekst} ({_odleglosc_w_czasie(dni)})"
    if dni is None:
        return ""
    if dni < 0:
        return f"{formatuj_dni(-dni)} po terminie"
    if dni == 0:
        return "dzisiaj"
    if dni == 1:
        return "jutro"
    if dni <= 60:
        return f"za {formatuj_dni(dni)}"
    return f"za {formatuj_dni(dni)} ({_odleglosc_w_czasie(dni)})"


def krotki_opis_odliczania(pozycja, j=None):
    """To samo w kilku znakach — na kafelek kokpitu: „za 12 dni”, „za ~5 mies.”,
    „3 dni po terminie”, a przy kilometrach bez prognozy — sam dystans."""
    dni = pozycja.get("dni")
    zostalo_km = pozycja.get("zostalo_km")
    if dni is not None:
        if dni < 0:
            return f"{_odleglosc_w_czasie(dni)} po terminie"
        if dni == 0:
            return "dziś"
        if dni == 1:
            return "jutro"
        if pozycja.get("prognoza") and dni <= 60:
            return f"za ok. {formatuj_dni(dni)}"
        return f"za {_odleglosc_w_czasie(dni)}"
    if zostalo_km is not None:
        if zostalo_km < 0:
            return "ponad limit"
        return formatuj_dystans(zostalo_km, 0, db.jednostka_dystansu(j))
    return ""


def data_odliczania(pozycja):
    """Data końca na prawą stronę wiersza; prognoza z przedrostkiem „ok.”."""
    dzien = pozycja.get("data")
    if not dzien:
        return ""
    tekst = dzien.strftime("%d.%m.%Y")
    return f"ok. {tekst}" if pozycja.get("prognoza") else tekst


def podpis_odliczania(pozycja, j=None):
    """Druga linijka wiersza albo None: drugi licznik podzespołu, brak prognozy
    daty, to, od kiedy liczy się gwarancja, a przy gwarancji naprawy — dzień
    wymiany i oba limity."""
    rodzaj = pozycja.get("rodzaj")
    if rodzaj == "podzespol" and pozycja.get("drugi"):
        return _zdanie_drugiego_licznika(pozycja["drugi"])
    if rodzaj == "rata" and pozycja.get("rata"):
        return podpis_postepu_raty(pozycja["rata"])
    if rodzaj == "do_zrobienia" and pozycja.get("do_zrobienia"):
        return podpis_do_zrobienia(pozycja["do_zrobienia"], j)
    if rodzaj == "gwarancja_naprawy" and pozycja.get("gwarancja"):
        gwarancja = pozycja["gwarancja"]
        return f"Wymiana {gwarancja['data']} · {db.zakres_gwarancji(gwarancja, j)}"
    zostalo_km = pozycja.get("zostalo_km")
    if zostalo_km is not None and zostalo_km >= 0 and pozycja.get("dni") is None:
        return "Bez średniego przebiegu nie ma prognozy daty"
    if rodzaj == "dokument" and pozycja.get("ikona") == "gwarancja":
        if pozycja.get("poczatek") is None:
            return "Bez daty pierwszej rejestracji ani zakupu pasek nie ma początku"
        skad = ("od pierwszej rejestracji" if pozycja.get("poczatek_z") == db.POCZATEK_REJESTRACJA
                else "od zakupu")
        return f"Liczona {skad}: {pozycja['poczatek'].strftime('%d.%m.%Y')}"
    return None


def podpis_do_zrobienia(pozycja, j=None):
    """„Do zrobienia · priorytet wysoki · także przy 115 000 km · ok. 500,00 zł” — skąd wiersz,
    drugi termin pozycji (ten, który nie prowadzi) i szacowany koszt."""
    czesci = ["Do zrobienia", f"priorytet {str(pozycja.get('priorytet') or '').lower()}"]
    if pozycja.get("pierwsze") == "km" and pozycja.get("termin"):
        czesci.append(f"także do {pozycja['termin'].strftime('%d.%m.%Y')}")
    elif pozycja.get("pierwsze") == "data" and pozycja.get("termin_km"):
        czesci.append(f"także przy {formatuj_dystans(pozycja['termin_km'], 0, db.jednostka_dystansu(j))}")
    if pozycja.get("szacowany_koszt"):
        czesci.append(f"ok. {formatuj_liczba(pozycja['szacowany_koszt'])} {symbol_waluty()}")
    return " · ".join(czesci)


def podpis_postepu_raty(harmonogram):
    """„Zapłacono 9 z 47 rat · do spłaty 96 200,00 zł · 1 płatność po terminie”
    — jedna linijka o umowie rat (db.harmonogram_umowy) pod paskiem postępu."""
    h = harmonogram
    czesci = [f"Zapłacono {h['zaplacone_raty']} z {h['liczba_rat']} "
              f"{_odmiana_liczby(h['liczba_rat'], 'raty', 'rat', 'rat')}"]
    if h.get("do_splaty") is not None:
        czesci.append(f"do spłaty {formatuj_liczba(h['do_splaty'])} {symbol_waluty()}")
    if h.get("po_terminie"):
        czesci.append(f"{db.liczba_z_odmiana(h['po_terminie'], 'płatność', 'płatności', 'płatności')} po terminie")
    return " · ".join(czesci)


def stan_odliczan(pozycje):
    """„1 pozycja po terminie · 2 pozycje blisko terminu” albo None, gdy nic
    nie goni. „Blisko” znaczy to samo, co w dzwonku: w progu powiadomienia."""
    po_terminie = sum(1 for p in pozycje if p.get("status") == "po_terminie")
    blisko = sum(1 for p in pozycje if p.get("status") == "blisko")
    czesci = []
    if po_terminie:
        czesci.append(f"{db.liczba_z_odmiana(po_terminie, 'pozycja', 'pozycje', 'pozycji')} po terminie")
    if blisko:
        czesci.append(f"{db.liczba_z_odmiana(blisko, 'pozycja', 'pozycje', 'pozycji')} blisko terminu")
    return " · ".join(czesci) or None


def kolor_i_tekst_terminu(termin_str):
    if not termin_str:
        return KOLOR_STATUS["neutral"], ""
        
    d_obj = parsuj_date(termin_str)
    if d_obj == datetime.min.date():
        return ft.Colors.ON_SURFACE_VARIANT, termin_str
        
    dzis = datetime.now().date()
    roznica = (d_obj - dzis).days
    
    if roznica < 0:
        return KOLOR_STATUS["critical"], f"Po terminie ({formatuj_dni(abs(roznica))})"
    elif roznica == 0:
        return KOLOR_STATUS["critical"], "Na dzisiaj!"
    elif roznica == 1:
        return KOLOR_STATUS["warning"], "Na jutro"
    elif roznica <= 7:
        return KOLOR_STATUS["warning"], f"Za {roznica} dni"
    else:
        return KOLOR_STATUS["ok"], str(termin_str)


def opis_przerwanego_ciagu(ciag, rodzaj=None, przebieg=None):
    """Zdanie pod polem „do pełna”, gdy wpis byłby kolejnym bez pełnego baku (`ciag` z
    db.pobierz_ciag_do_pelna); None, gdy nie ma o czym mówić. „Policzy się dopiero” —
    niepełne czekają na następny pełny bak. `przebieg` — licznik z formularza albo None."""
    if not ciag or ciag.get("zamkniety") or not ciag.get("niepelnych"):
        return None

    prad = rodzaj == db.ENERGIA_PRAD
    ile = ciag["niepelnych"] + 1
    formy = ("ładowanie", "ładowania", "ładowań") if prad else ("tankowanie", "tankowania", "tankowań")
    poczatek = f"{ile} {_odmiana_liczby(ile, *formy)} z rzędu bez „do pełna”"

    if ciag.get("pelny_przebieg") is None:
        zdarzenia = "ładowania" if prad else "tankowania"
        return f"{poczatek} — zużycie zacznie się liczyć dopiero od pierwszego {zdarzenia} do pełna."

    odcinek = ""
    km = max(przebieg or 0, ciag.get("najdalej") or 0) - ciag["pelny_przebieg"]
    if km > 0:
        odcinek += f" za {formatuj_dystans(km)}"
    dzien = parsuj_date(ciag.get("pelny_data"))
    if dzien != datetime.min.date():
        odcinek += f" od {formatuj_date_pl(dzien)}"
    po_czym = "ładowaniu" if prad else "tankowaniu"
    return f"{poczatek} — zużycie{odcinek} policzy się dopiero po {po_czym} do pełna."


def opis_nietypowej_ceny(wynik, rodzaj=None):
    """Zdanie pod litrami, ceną i kwotą, gdy cena odstaje od cen z wpisów
    najbliższych w czasie (`wynik` z db.nietypowa_cena). None, gdy nie ma o czym
    mówić. Mówi, w którą stronę i ile razy — dziesięć razy to prawie zawsze cyfra
    albo przecinek za dużo lub za mało w którymś z pól."""
    if not wynik:
        return None

    def cena(wartosc):
        # Groszowa cena z literówki („0,004 zł/L”) nie może udawać zera.
        return formatuj_liczba(wartosc, 2 if wartosc >= 0.1 else 3)

    za = f"{symbol_waluty()}/{db.etykiety_energii(rodzaj)['jednostka']}"
    kierunek = "więcej" if wynik["wyzsza"] else "mniej"
    wpisy = "ładowaniach" if rodzaj == db.ENERGIA_PRAD else "tankowaniach"
    return (
        f"{cena(wynik['cena'])} {za} — ok. {formatuj_liczba(wynik['krotnosc'], 0)} razy {kierunek} "
        f"niż w ostatnich {wpisy} (najbliżej {cena(wynik['odniesienie'])} {za}). "
        "Sprawdź cyfry i przecinek w polach powyżej."
    )


def _odmiana_liczby(n, forma_1, forma_2_4, forma_pozostale):
    """Generyczna polska odmiana liczebnikowa: 1 -> forma_1, 2-4 (poza
    nastolatkami 12-14) -> forma_2_4, pozostałe -> forma_pozostale.
    Liczy `db.odmien` — jedno miejsce dla ekranu i warstwy danych."""
    return db.odmien(n, forma_1, forma_2_4, forma_pozostale)


__all__ = [
    "MIESIACE_DOPELNIACZ",
    "MIESIACE_MIEJSCOWNIK",
    "_MAPA_OGONKOW",
    "_odmiana_liczby",
    "bez_ogonkow",
    "data_odliczania",
    "formatuj_date_pl",
    "formatuj_dni",
    "formatuj_dni_dopelniacz",
    "formatuj_dystans",
    "formatuj_na_dystans",
    "formatuj_okres",
    "formatuj_rozmiar",
    "formatuj_spalanie",
    "formatuj_telefon",
    "jednostka_dystansu",
    "kolor_i_tekst_terminu",
    "krotki_opis_odliczania",
    "linie_opisu_interwalu",
    "linie_opisu_odczytu",
    "opis_licznika_na_karte",
    "opis_nietypowej_ceny",
    "opis_odliczania",
    "opis_przerwanego_ciagu",
    "parsuj_float",
    "parsuj_int",
    "podpis_odliczania",
    "podpis_do_zrobienia",
    "podpis_postepu_raty",
    "polacz_linie_opisu",
    "stan_odliczan",
    "symbol_waluty",
    "tytul_odliczania",
]
