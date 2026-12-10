"""Odczyt danych z numeru VIN: zapytanie do NHTSA i rozpoznanie lokalne."""

import json
import unicodedata
import urllib.request
from datetime import date


def pobierz_dane_vin(vin: str) -> dict:
    """Dane pojazdu z publicznego API NHTSA (vPIC) po VIN. SYNCHRONICZNA i blokująca —
    tylko przez `await asyncio.to_thread(pobierz_dane_vin, vin)`. Zwraca słownik pól
    (Make, Model, ModelYear, DisplacementCC, EngineHP...); błąd rzuca wyjątkiem."""
    url = f"https://vpic.nhtsa.dot.gov/api/vehicles/decodevinvalues/{urllib.parse.quote(vin)}?format=json"
    zapytanie = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})

    with urllib.request.urlopen(zapytanie, timeout=12) as odpowiedz:
        surowe_dane = odpowiedz.read()

    dane_json = json.loads(surowe_dane)
    wyniki = dane_json.get("Results") or []
    if not wyniki:
        raise ValueError("Pusta odpowiedź z bazy NHTSA.")

    return wyniki[0]


# Tablica kodowania roku produkcji wg normy ISO 3779 (10. znak VIN).
# NHTSA rozpoznaje ją głównie dla aut sprzedawanych w USA — dla europejskich
# pojazdów pole ModelYear bywa puste, więc to lokalny fallback.
_ISO3779_KOD_ROKU = {
    "A": 1980, "B": 1981, "C": 1982, "D": 1983, "E": 1984, "F": 1985, "G": 1986, "H": 1987,
    "J": 1988, "K": 1989, "L": 1990, "M": 1991, "N": 1992, "P": 1993, "R": 1994, "S": 1995,
    "T": 1996, "V": 1997, "W": 1998, "X": 1999, "Y": 2000,
    "1": 2001, "2": 2002, "3": 2003, "4": 2004, "5": 2005, "6": 2006, "7": 2007, "8": 2008, "9": 2009,
}


def rok_produkcji_z_vin(vin: str):
    """Przybliżony rok produkcji z 10. znaku VIN; cykl 30-letni rozstrzyga 7. znak
    (litera — 2010+, cyfra — 1980–2009), chyba że wyszedłby rok z przyszłości. None przy
    nietypowej długości albo nieznanym znaku."""
    vin = (vin or "").strip().upper()
    if len(vin) != 17:
        return None
    bazowy_rok = _ISO3779_KOD_ROKU.get(vin[9])
    if bazowy_rok is None:
        return None
    rok = bazowy_rok + 30 if vin[6].isalpha() else bazowy_rok
    # Reguła 7. znaku jest z Ameryki Płn.: w VIN-ie z Europy litera stoi i w autach sprzed 2010
    # (Opel 2007 wychodził jako 2037) — rocznik z przyszłości to poprzedni cykl.
    return bazowy_rok if rok > date.today().year + 1 else rok


# --- Lokalne rozpoznawanie WMI (3 pierwsze znaki VIN) ---
# Offline i dla każdego regionu (NHTSA zna głównie auta z rynku USA); baza niepełna, ale
# obejmuje popularne marki w Europie.
WMI_PRODUCENCI = {
    # Niemcy
    "WVW": "Volkswagen", "WV1": "Volkswagen", "WV2": "Volkswagen", "WV3": "Volkswagen",
    "WAU": "Audi", "WA1": "Audi", "WUA": "Audi Sport",
    "WBA": "BMW", "WBS": "BMW M", "WBY": "BMW i",
    "WMW": "MINI",
    "WDB": "Mercedes-Benz", "WDC": "Mercedes-Benz", "WDD": "Mercedes-Benz", "WDF": "Mercedes-Benz",
    "W1K": "Mercedes-Benz", "W1N": "Mercedes-Benz", "W1V": "Mercedes-Benz",
    "WME": "smart",
    "WP0": "Porsche", "WP1": "Porsche",
    "W0L": "Opel", "W0V": "Opel",
    "WF0": "Ford",
    # Francja
    "VF1": "Renault", "VF6": "Renault",
    "VF3": "Peugeot",
    "VF7": "Citroën",
    "VSS": "SEAT",
    # Włochy
    "ZFA": "Fiat",
    "ZAR": "Alfa Romeo",
    "ZLA": "Lancia",
    "ZFF": "Ferrari",
    "ZAM": "Maserati",
    # Czechy
    "TMB": "Škoda",
    # Wielka Brytania
    "SAJ": "Jaguar", "SAL": "Land Rover",
    "SCC": "Lotus", "SCA": "Rolls-Royce", "SCB": "Bentley",
    "SB1": "Toyota",
    # Szwecja
    "YV1": "Volvo", "YV4": "Volvo", "YS3": "Saab",
    # Rumunia
    "UU1": "Dacia",
    # Słowacja / Węgry
    "TMK": "Kia", "TSM": "Suzuki",
    # Popularne importy spoza Europy
    "KMH": "Hyundai", "KNA": "Kia", "KNM": "Renault Samsung",
    "JTD": "Toyota", "JTN": "Toyota", "JHM": "Honda", "JN1": "Nissan", "JMZ": "Mazda", "JF1": "Subaru",
    "1FA": "Ford", "1FT": "Ford", "1G1": "Chevrolet", "1HG": "Honda",
}


# Region na podstawie SAMEGO pierwszego znaku VIN (wg ISO 3780) — używany jako
# informacja zapasowa, gdy dokładny 3-znakowy kod producenta nie jest w bazie wyżej.
REGION_WMI = {
    "W": "Niemcy", "V": "Francja/Hiszpania", "Z": "Włochy", "T": "Czechy/Szwajcaria/Węgry",
    "S": "Wielka Brytania", "Y": "Szwecja/Finlandia/Belgia", "U": "Rumunia/Węgry/Dania",
    "X": "Rosja/Holandia", "J": "Japonia", "K": "Korea Południowa", "L": "Chiny",
    "1": "USA", "4": "USA", "5": "USA", "2": "Kanada", "3": "Meksyk", "9": "Brazylia/Argentyna",
    "6": "Australia",
}


def dekoduj_wmi_lokalnie(vin: str):
    """Marka WYŁĄCZNIE z kodu WMI, bez internetu. Zwraca (marka, region); marka None,
    gdy WMI nie ma w bazie."""
    vin = (vin or "").strip().upper()
    if len(vin) != 17:
        return None, None
    marka = WMI_PRODUCENCI.get(vin[:3])
    region = REGION_WMI.get(vin[0])
    return marka, region


# FuelTypePrimary z NHTSA → typ paliwa aplikacji; wygrywa pierwszy pasujący fragment.
_PALIWO_NHTSA = (
    ("diesel", "Diesel"), ("electric", "Elektryczny"), ("hybrid", "Hybryda"),
    ("natural gas", "LPG"), ("propane", "LPG"), ("liquefied petroleum", "LPG"),
    ("gasoline", "Benzyna"), ("flexible fuel", "Benzyna"),
)


def _calkowita(tekst, mnoznik=1):
    try:
        return str(int(round(float(tekst) * mnoznik)))
    except (TypeError, ValueError):
        return None


def _klucz_marki(marka):
    return unicodedata.normalize("NFKD", marka).encode("ascii", "ignore").decode().casefold()


def _marka_z_api(tekst):
    """NHTSA pisze marki wersalikami („VOLKSWAGEN”, „SKODA”): znana z WMI wraca w swoim zapisie,
    inna dłuższa niż skrót — jak nazwa („TESLA” → „Tesla”); „BMW”, „KIA” zostają."""
    marka = " ".join(str(tekst or "").split())
    znane = {_klucz_marki(m): m for m in WMI_PRODUCENCI.values()}
    if _klucz_marki(marka) in znane:
        return znane[_klucz_marki(marka)]
    return marka.title() if marka.isupper() and len(marka) > 3 else marka


def _rok_z_api(tekst):
    """ModelYear z NHTSA liczy się tą samą regułą 7. znaku — rok z przyszłości odpada."""
    rok = _calkowita(tekst)
    return rok if rok and int(rok) <= date.today().year + 1 else None


def odczytaj_vin(vin: str) -> dict:
    """Marka i rok z WMI bez sieci, reszta z NHTSA, gdy odpowie (bonus — jej brak to nie
    porażka). BLOKUJĄCA — tylko przez `asyncio.to_thread`. Klucze: marka, model, rok,
    pojemnosc (cm³), moc (KM), paliwo, skrzynia (None = nie wiadomo), region, lokalnie, z_api."""
    vin = (vin or "").strip().upper()
    marka, region = dekoduj_wmi_lokalnie(vin)
    rok = rok_produkcji_z_vin(vin)
    wynik = {"marka": marka, "model": None, "rok": str(rok) if rok else None, "pojemnosc": None, "moc": None,
             "paliwo": None, "skrzynia": None, "region": region, "lokalnie": bool(marka), "z_api": False}
    try:
        dane = pobierz_dane_vin(vin)
    except Exception:
        dane = {}
    paliwo = (dane.get("FuelTypePrimary") or "").lower()
    skrzynia = (dane.get("TransmissionStyle") or "").lower()
    z_api = {
        "marka": _marka_z_api(dane.get("Make")),
        "model": (dane.get("Model") or "").strip(),
        "rok": _rok_z_api(dane.get("ModelYear")),
        "pojemnosc": _calkowita(dane.get("DisplacementCC")) or _calkowita(dane.get("DisplacementL"), 1000),
        "moc": _calkowita(dane.get("EngineHP")),
        "paliwo": next((typ for fragment, typ in _PALIWO_NHTSA if fragment in paliwo), None),
        "skrzynia": ("Manualna" if "manual" in skrzynia
                     else "Automatyczna" if "automatic" in skrzynia or "cvt" in skrzynia else None),
    }
    for klucz, wartosc in z_api.items():
        if wartosc:
            wynik[klucz] = wartosc
            wynik["z_api"] = True
    return wynik


def komunikat_odczytu_vin(wynik) -> tuple[str, str]:
    """(komunikat, klucz KOLOR_STATUS) dopasowany do tego, co faktycznie się udało."""
    if wynik["lokalnie"] and wynik["z_api"]:
        return "Rozkodowano VIN! Markę i rok rozpoznano lokalnie, resztę uzupełniono z bazy NHTSA.", "ok"
    if wynik["lokalnie"]:
        return ("Rozpoznano markę i rok produkcji lokalnie (baza WMI). Baza NHTSA nie miała dodatkowych "
                "danych dla tego VIN-u (typowe dla aut spoza USA) — resztę uzupełnij ręcznie.", "warning")
    if wynik["z_api"]:
        return "Rozkodowano dane z numeru VIN! Sprawdź uzupełnione pola.", "ok"
    if wynik["region"]:
        return (f"Nie rozpoznano dokładnej marki, ale VIN wskazuje na region: {wynik['region']}. "
                "Uzupełnij dane ręcznie.", "warning")
    return "Nie udało się rozkodować VIN-u — sprawdź poprawność numeru albo uzupełnij dane ręcznie.", "error"


__all__ = [
    "REGION_WMI",
    "WMI_PRODUCENCI",
    "_ISO3779_KOD_ROKU",
    "dekoduj_wmi_lokalnie",
    "komunikat_odczytu_vin",
    "odczytaj_vin",
    "pobierz_dane_vin",
    "rok_produkcji_z_vin",
]
