"""Wersja do Sklepu Play: pakiet AAB podpisany kluczem przesyłania.

Uruchom w folderze projektu, z włączonym .venv:  python zbuduj_do_sklepu.py
Za pierwszym razem zakłada klucz przesyłania (keytool z JDK; hasło wpisujesz sam), potem
pyta tylko o hasło. APK na WhatsAppa budujesz dalej zwykłym `flet build apk` — ten skrypt
go nie rusza (podpis debug i identyfikator com.flet.cars_app zostają)."""

import getpass
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

KORZEN = Path(__file__).resolve().parent
ALIAS_KLUCZA = "upload"
ZMIENNA_KLUCZA = "LEEMAC_KLUCZ_SKLEPU"
ZMIENNA_HASLA = "FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD"
# Sklep Play nie przyjmie versionCode od tej liczby w górę.
NAJWIEKSZY_NUMER = 2_100_000_000
WZOR_WERSJI = re.compile(r"(\d{4})\.(\d{1,2})\.(\d{1,2})(?:\.(\d{1,2}))?")
WZOR_IDENTYFIKATORA = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
# AdMob (flet-ads): ID aplikacji w manifeście; testowy wydawca Google = db.ADMOB_WYDAWCA_TESTOWY.
KLUCZ_ADMOB = "com.google.android.gms.ads.APPLICATION_ID"
ADMOB_TESTOWY = "ca-app-pub-3940256099942544"


class BladWydania(Exception):
    """Konfiguracja nie pozwala zbudować wersji do sklepu; treść jest dla człowieka."""


def numer_kompilacji(wersja: str) -> int:
    """`2026.12.8` → 2026120800, `2026.12.8.2` → 2026120802: rośnie z każdym wydaniem."""
    dopasowanie = WZOR_WERSJI.fullmatch(str(wersja).strip())
    if not dopasowanie:
        raise ValueError(f"wersja „{wersja}” nie ma postaci RRRR.M.D albo RRRR.M.D.N")
    rok, miesiac, dzien, kolejne = (int(czesc or 0) for czesc in dopasowanie.groups())
    numer = rok * 1_000_000 + miesiac * 10_000 + dzien * 100 + kolejne
    if not (1 <= miesiac <= 12 and 1 <= dzien <= 31) or numer >= NAJWIEKSZY_NUMER:
        raise ValueError(f"wersja „{wersja}” daje numer spoza zakresu Sklepu Play")
    return numer


def dane_wydania(pyproject: dict) -> tuple[str, int, str]:
    """(wersja, numer kompilacji, identyfikator sklepu) z pyproject.toml, po sprawdzeniu zgodności."""
    wersja = pyproject.get("project", {}).get("version", "")
    numer = pyproject.get("tool", {}).get("flet", {}).get("build_number")
    identyfikator = pyproject.get("tool", {}).get("sklep_play", {}).get("bundle_id", "")
    try:
        oczekiwany = numer_kompilacji(wersja)
    except ValueError as ex:
        raise BladWydania(f"pyproject.toml: {ex}") from ex
    if numer != oczekiwany:
        raise BladWydania(
            f"pyproject.toml: build_number = {numer}, a do wersji {wersja} pasuje {oczekiwany}. "
            "Popraw build_number — sklep przyjmie tylko wyższy numer niż poprzednio."
        )
    if not WZOR_IDENTYFIKATORA.fullmatch(identyfikator):
        raise BladWydania("pyproject.toml: brak poprawnego identyfikatora w [tool.sklep_play] bundle_id.")
    return wersja, numer, identyfikator


def ostrzezenia_wydania(pyproject: dict) -> list[str]:
    """Uwagi, które nie blokują testów zamkniętych; brak ID AdMob blokuje (aplikacja padłaby na starcie)."""
    meta = pyproject.get("tool", {}).get("flet", {}).get("android", {}).get("meta_data", {})
    id_admob = str(meta.get(KLUCZ_ADMOB, ""))
    if not id_admob:
        raise BladWydania(f"pyproject.toml: brak {KLUCZ_ADMOB} w [tool.flet.android.meta_data] — "
                          "wtyczka reklam wyłożyłaby aplikację przy starcie.")
    if id_admob.startswith(ADMOB_TESTOWY):
        return ["reklamy mają TESTOWE identyfikatory AdMob — dobre do testów zamkniętych. Przed produkcją wpisz "
                "prawdziwe: ID aplikacji w pyproject.toml i db/stale.py, ID banera w db/stale.py."]
    return []


def sciezka_klucza(srodowisko, dom: Path) -> Path:
    """Zmienna LEEMAC_KLUCZ_SKLEPU albo ~/leemac-klucz/upload.jks — poza projektem, żeby nie trafił do repo."""
    wlasna = srodowisko.get(ZMIENNA_KLUCZA)
    return Path(wlasna).expanduser() if wlasna else dom / "leemac-klucz" / "upload.jks"


def znajdz_keytool(srodowisko, dom: Path):
    """keytool z JAVA_HOME, z JDK, które Flet instaluje w ~/java, albo z PATH; None, gdy go nie ma."""
    nazwa = "keytool.exe" if os.name == "nt" else "keytool"
    kandydaci = []
    if srodowisko.get("JAVA_HOME"):
        kandydaci.append(Path(srodowisko["JAVA_HOME"]) / "bin" / nazwa)
    kandydaci += sorted((dom / "java").glob(f"*/bin/{nazwa}"), reverse=True)
    for kandydat in kandydaci:
        if kandydat.is_file():
            return kandydat
    z_path = shutil.which("keytool", path=srodowisko.get("PATH", ""))
    return Path(z_path) if z_path else None


def znajdz_flet(srodowisko):
    """`flet` z tego samego .venv co Python, który uruchomił skrypt, inaczej z PATH."""
    obok = Path(sys.executable).parent / ("flet.exe" if os.name == "nt" else "flet")
    if obok.is_file():
        return str(obok)
    return shutil.which("flet", path=srodowisko.get("PATH", ""))


def polecenie_nowego_klucza(keytool: Path, klucz: Path) -> list[str]:
    """Klucz RSA 2048 ważny ~27 lat; o hasło keytool pyta sam (dwa razy)."""
    return [
        str(keytool), "-genkeypair", "-v", "-storetype", "PKCS12", "-keystore", str(klucz),
        "-alias", ALIAS_KLUCZA, "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
        "-dname", "CN=LEEMAC APP, C=PL",
    ]


def polecenie_sprawdzenia_hasla(keytool: Path, klucz: Path) -> list[str]:
    """keytool -list z hasłem ze zmiennej środowiskowej — hasło nie stoi w wierszu poleceń."""
    return [str(keytool), "-list", "-keystore", str(klucz), "-alias", ALIAS_KLUCZA,
            "-storepass:env", ZMIENNA_HASLA]


def srodowisko_buildu(srodowisko, klucz: Path, haslo: str) -> dict:
    """Zmienne podpisu dla Fleta tylko w procesie budowania; `flet build apk` dalej podpisuje kluczem debug."""
    env = dict(srodowisko)
    env.update({
        "FLET_ANDROID_SIGNING_KEY_STORE": str(klucz),
        ZMIENNA_HASLA: haslo,
        "FLET_ANDROID_SIGNING_KEY_PASSWORD": haslo,
        "FLET_ANDROID_SIGNING_KEY_ALIAS": ALIAS_KLUCZA,
    })
    return env


def polecenie_buildu(flet: str, identyfikator: str) -> list[str]:
    """AAB z identyfikatorem sklepu i nowoczesnym pakowaniem (pyproject trzyma kompresję dla APK)."""
    return [str(flet), "build", "aab", "--bundle-id", identyfikator, "--no-android-legacy-packaging"]


def zaloz_klucz(keytool, klucz: Path) -> bool:
    """Pierwsze uruchomienie: za zgodą zakłada klucz przesyłania."""
    print(f"Nie ma jeszcze klucza przesyłania ({klucz}).")
    if keytool is None:
        print("BŁĄD: nie znalazłem programu keytool (jest w JDK). Zbuduj raz `flet build apk` — Flet "
              "zainstaluje JDK — albo ustaw zmienną JAVA_HOME.")
        return False
    print("Ten klucz podpisuje każdą wersję wysyłaną do sklepu. Keytool zapyta dwa razy o hasło: "
          "wymyśl mocne i ZAPISZ je, np. w menedżerze haseł.")
    if input("Założyć klucz teraz? [t/n] ").strip().lower() not in ("t", "tak"):
        return False
    klucz.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.run(polecenie_nowego_klucza(keytool, klucz)).returncode != 0 or not klucz.is_file():
        print("BŁĄD: keytool nie założył klucza.")
        return False
    print(f"Klucz zapisany: {klucz}")
    print("Zrób kopię tego pliku (pendrive, dysk w chmurze). Bez klucza i hasła nie wyślesz aktualizacji — "
          "nowy klucz przyznaje dopiero pomoc Google, a to trwa kilka dni.")
    return True


def main(srodowisko=None, dom=None) -> int:
    srodowisko = os.environ if srodowisko is None else srodowisko
    dom = Path.home() if dom is None else dom
    try:
        with open(KORZEN / "pyproject.toml", "rb") as plik:
            pyproject = tomllib.load(plik)
        wersja, numer, identyfikator = dane_wydania(pyproject)
        ostrzezenia = ostrzezenia_wydania(pyproject)
    except BladWydania as ex:
        print(f"BŁĄD: {ex}")
        return 1
    print(f"LEEMAC APP {wersja} · numer kompilacji {numer} · identyfikator {identyfikator}")
    for uwaga in ostrzezenia:
        print(f"UWAGA: {uwaga}")

    klucz = sciezka_klucza(srodowisko, dom)
    keytool = znajdz_keytool(srodowisko, dom)
    if not klucz.is_file() and not zaloz_klucz(keytool, klucz):
        return 1

    haslo = srodowisko.get(ZMIENNA_HASLA) or getpass.getpass("Hasło klucza przesyłania (nie widać go): ")
    if not haslo:
        print("BŁĄD: bez hasła nie podpiszę pakietu.")
        return 1
    env = srodowisko_buildu(srodowisko, klucz, haslo)
    if keytool is not None:
        sprawdzenie = subprocess.run(polecenie_sprawdzenia_hasla(keytool, klucz), env=env, capture_output=True)
        if sprawdzenie.returncode != 0:
            print("BŁĄD: hasło nie pasuje do klucza (albo plik klucza jest uszkodzony). Uruchom skrypt jeszcze raz.")
            return 1

    flet = znajdz_flet(srodowisko)
    if not flet:
        print("BŁĄD: nie widzę polecenia flet. Włącz .venv projektu (.venv\\Scripts\\activate) "
              "i uruchom skrypt ponownie.")
        return 1

    print("Buduję pakiet AAB do Sklepu Play — zwykle kilka minut…")
    if subprocess.run(polecenie_buildu(flet, identyfikator), cwd=KORZEN, env=env).returncode != 0:
        print("BŁĄD: budowanie nie wyszło — przyczyna jest wyżej, w wypisie Fleta.")
        return 1

    pakiety = sorted((KORZEN / "build" / "aab").glob("*.aab"), key=lambda p: p.stat().st_mtime)
    if not pakiety:
        print("BŁĄD: Flet skończył, ale w build/aab nie ma pliku .aab.")
        return 1
    print(f"GOTOWE: {pakiety[-1]}")
    print("Wgraj ten plik w Konsoli Play: Testy → Test zamknięty → Utwórz nową wersję.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
