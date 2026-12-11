"""Spis licencji (`docs/licencje.json`, ekran Ustawienia › O aplikacji › Licencje): każda paczka
Pythona, która jedzie do APK, z pełnym tekstem licencji. Po zmianie zależności — albo gdy test
pokaże paczki, które doszły lub zniknęły — odśwież spis:

    python tests/test_licencje.py --zapisz
"""

import importlib.metadata as md
import json
import pathlib
import re
import subprocess
import sys
import tomllib
import zipfile

from packaging.requirements import Requirement

KORZEN = pathlib.Path(__file__).resolve().parents[1]
PLIK = KORZEN / "docs" / "licencje.json"
TEKSTY_SYSTEMU = pathlib.Path("/usr/share/common-licenses")

# Własne rozszerzenie płatności (rozszerzenia/flet_platnosci) — kod aplikacji, nie cudza biblioteka.
WLASNE = {"flet-platnosci"}
# Koła bez pliku licencji: ta sama licencja co w paczce z tego samego repozytorium.
ZASTEPCZE = {"flet": "flet-charts", "postgrest": "supabase", "realtime": "supabase", "storage3": "supabase",
             "supabase-auth": "supabase", "supabase-functions": "supabase"}
OPISY = {"flet": "Interfejs aplikacji", "flet-ads": "Reklamy", "flet-camera": "Aparat",
         "flet-charts": "Wykresy", "flet-notifications": "Powiadomienia", "pillow": "Zdjęcia i paragony", "fpdf2": "Raporty PDF",
         "supabase": "Synchronizacja w chmurze"}
NAZWY = {"pillow": "Pillow"}
NAZWY_LICENCJI = {"MIT License": "MIT", "Apache-2.0": "Apache 2.0", "Apache Software License": "Apache 2.0",
                  "BSD-3-Clause": "BSD 3-Clause", "BSD-2-Clause": "BSD 2-Clause",
                  "Apache-2.0 OR BSD-2-Clause": "Apache 2.0 lub BSD 2-Clause",
                  "Mozilla Public License 2.0 (MPL 2.0)": "MPL 2.0", "LGPL-3.0-only": "LGPL 3.0",
                  "PSF-2.0": "PSF 2.0"}
PSF = "Copyright (c) 2001 Python Software Foundation; All Rights Reserved"
# Tekst PSF zaczyna wiersze od praw CWI i CNRI — na liście ma stać prawo PSF.
PRAWA = {"typing-extensions": [PSF]}
NAZWA_PLIKU_LICENCJI = re.compile(r"LICEN[CS]E|COPYING|NOTICE", re.I)
GLOWNY_PLIK = re.compile(r"(LICEN[CS]E|COPYING)(\.(txt|md))?", re.I)
# „Copyright (c) 2020 Supabase”, „Copyright © 1997 by …”, „Copyright 2016, …” — bez „copyright notice…”
# z treści licencji i bez szablonu „Copyright [yyyy]”.
LINIA_PRAW = re.compile(r"\s*Copyright\s+(\([cC]\)|©|\d{4}|by\s|[A-Z])")


def _klucz(nazwa):
    return re.sub(r"[-_.]+", "-", nazwa).lower()


def paczki_aplikacji():
    """{klucz: (dystrybucja, wprost)}: zależności z pyproject.toml i wszystko, czego wymagają
    (znaczniki środowiska liczone dla bieżącego Pythona)."""
    with open(KORZEN / "pyproject.toml", "rb") as plik:
        wprost = {_klucz(Requirement(z).name) for z in tomllib.load(plik)["project"]["dependencies"]} - WLASNE
    wynik, kolejka = {}, sorted(wprost)
    while kolejka:
        klucz = _klucz(kolejka.pop())
        if klucz in wynik:
            continue
        dystrybucja = md.distribution(klucz)
        wynik[klucz] = (dystrybucja, klucz in wprost)
        for wymaganie in map(Requirement, dystrybucja.requires or []):
            if not wymaganie.marker or wymaganie.marker.evaluate({"extra": ""}):
                kolejka.append(wymaganie.name)
    return wynik


def _normalizuj(tekst):
    tekst = tekst.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "")
    return "\n".join(linia.rstrip() for linia in tekst.split("\n")).strip("\n")


def _pliki(dystrybucja):
    pliki = [p for p in dystrybucja.files or [] if NAZWA_PLIKU_LICENCJI.search(p.name)]
    pliki.sort(key=lambda p: (not GLOWNY_PLIK.fullmatch(p.name), p.name))
    return [(p.name, _normalizuj(p.locate().read_text(encoding="utf-8", errors="replace"))) for p in pliki]


def _licencja(dystrybucja, pliki):
    meta = dystrybucja.metadata
    wyrazenie = meta.get("License-Expression") or next(
        (c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")), "")
    if not wyrazenie and len(meta.get("License") or "") < 40:
        wyrazenie = (meta.get("License") or "").strip()
    if wyrazenie == "BSD License":
        wyrazenie = "BSD-3-Clause" if any("Neither the name" in t for _, t in pliki) else "BSD-2-Clause"
    return NAZWY_LICENCJI.get(wyrazenie, wyrazenie)


def _prawa(pliki, dystrybucja):
    """Do trzech wierszy praw autorskich z plików licencji; bez nich — autorzy z metadanych."""
    prawa = []
    for tytul, tekst in pliki:
        if tytul.endswith(".external") or tytul.startswith("GNU GPL"):
            continue
        for linia in tekst.split("\n"):
            if LINIA_PRAW.match(linia) and "Free Software Foundation" not in linia:
                linia = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", linia)
                linia = re.sub(r"\s*<[^>]*@[^>]*>", "", linia).strip()
                if linia not in prawa:
                    prawa.append(linia)
    if not prawa:
        meta = dystrybucja.metadata
        autor = meta.get("Author") or re.sub(r"\s*<[^>]*>", "", meta.get("Author-email") or "")
        autor = re.sub(r"\s*\(@[^)]*\)", "", autor).strip().strip('"')
        if autor:
            prawa.append(f"Autorzy: {autor}")
    return prawa[:3]


def zbuduj_spis():
    systemowe = {nazwa: _normalizuj((TEKSTY_SYSTEMU / nazwa).read_text(encoding="utf-8"))
                 for nazwa in ("Apache-2.0", "GPL-3", "LGPL-3", "MPL-2.0")}
    kanoniczne = {systemowe[n]: tid for n, tid in (("Apache-2.0", "apache-2.0"), ("GPL-3", "gpl-3.0"),
                                                    ("LGPL-3", "lgpl-3.0"), ("MPL-2.0", "mpl-2.0"))}
    python = pathlib.Path(sys.base_prefix) / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "LICENSE.txt"
    teksty, id_tresci = {}, {}

    def tekst_id(tresc, propozycja):
        if tresc not in id_tresci:
            id_tresci[tresc] = kanoniczne.get(tresc, propozycja)
            teksty[id_tresci[tresc]] = tresc
        return id_tresci[tresc]

    pozycje = [
        {"id": "material-icons", "nazwa": "Material Icons", "grupa": "reczne", "opis": "Ikony w całej aplikacji",
         "licencja": "Apache 2.0", "prawa": ["Autorzy: Google"],
         "teksty": [["LICENSE", tekst_id(systemowe["Apache-2.0"], "apache-2.0")]]},
        {"id": "python", "nazwa": "Python", "grupa": "reczne", "opis": "Język, w którym działa aplikacja",
         "licencja": "PSF 2.0", "prawa": [PSF],
         "teksty": [["LICENSE", tekst_id(_normalizuj(python.read_text(encoding="utf-8")), "python/LICENSE")]]},
    ]
    paczki = paczki_aplikacji()
    for klucz, (dystrybucja, wprost) in sorted(paczki.items(), key=lambda kv: (not kv[1][1], kv[0])):
        pliki = _pliki(dystrybucja) or (_pliki(md.distribution(ZASTEPCZE[klucz])) if klucz in ZASTEPCZE else [])
        assert pliki, f"{klucz}: koło nie ma pliku licencji — dopisz paczkę z tego samego repozytorium do ZASTEPCZE"
        licencja = _licencja(dystrybucja, pliki)
        if licencja.startswith("LGPL"):
            pliki.append(("GNU GPL 3.0 — część warunków LGPL", systemowe["GPL-3"]))
        pozycje.append({
            "id": klucz, "nazwa": NAZWY.get(klucz, dystrybucja.metadata["Name"]),
            "grupa": "aplikacja" if wprost else "zaleznosci",
            **({"opis": OPISY[klucz]} if klucz in OPISY else {}),
            "licencja": licencja, "prawa": PRAWA.get(klucz) or _prawa(pliki, dystrybucja),
            "teksty": [[tytul, tekst_id(tresc, f"{klucz}/{tytul}")] for tytul, tresc in pliki],
        })
    return {"uwaga": "Wygenerowane: python tests/test_licencje.py --zapisz — ręczne zmiany znikną przy odświeżeniu.",
            "pozycje": pozycje, "teksty": teksty}


def _spis():
    return json.loads(PLIK.read_text(encoding="utf-8"))


def test_spis_ma_kazda_paczke_z_apk():
    w_spisie = {p["id"] for p in _spis()["pozycje"] if p["grupa"] != "reczne"}
    w_apk = set(paczki_aplikacji())
    assert w_spisie == w_apk, (f"doszły: {sorted(w_apk - w_spisie)}, zniknęły: {sorted(w_spisie - w_apk)} — "
                               "odśwież spis: python tests/test_licencje.py --zapisz")


def test_kazda_pozycja_ma_licencje_i_pelny_tekst():
    spis = _spis()
    for pozycja in spis["pozycje"]:
        assert pozycja["licencja"] and pozycja["teksty"], pozycja["id"]
        for _, tid in pozycja["teksty"]:
            assert len(spis["teksty"].get(tid, "")) > 100, f"{pozycja['id']}: brak tekstu {tid}"
    lgpl = [p for p in spis["pozycje"] if p["licencja"].startswith("LGPL")]
    assert lgpl and all("gpl-3.0" in {tid for _, tid in p["teksty"]} for p in lgpl), "LGPL wymaga tekstu GNU GPL"
    assert {p["id"]: p["licencja"] for p in spis["pozycje"]}["material-icons"] == "Apache 2.0"


def test_spis_czyta_sie_takze_z_zipa(tmp_path):
    """Na Androidzie kod leży w zipie — spis idzie przez loader modułu `log`, jak polityka prywatności."""
    from views.licencje_view import PLIK_LICENCJI as SCIEZKA

    paczka = tmp_path / "app.zip"
    with zipfile.ZipFile(paczka, "w") as z:
        z.write(KORZEN / "log.py", "log.py")
        z.write(KORZEN / SCIEZKA, SCIEZKA)
    kod = "import pkgutil, sys; sys.path.insert(0, sys.argv[1]); print(len(pkgutil.get_data('log', sys.argv[2])))"
    wynik = subprocess.run([sys.executable, "-I", "-c", kod, str(paczka), SCIEZKA],
                           capture_output=True, text=True, check=True)
    assert int(wynik.stdout) == (KORZEN / SCIEZKA).stat().st_size


def test_ekran_spisu_i_tekstu_licencji(baza):
    import pomoce
    from views.licencje_view import LicencjeView

    strona = pomoce.zbuduj_strone()
    stan = pomoce.stan_aplikacji()
    assert {"Material Icons", "Python", "fpdf2", "LGPL 3.0"} <= set(pomoce.napisy(LicencjeView(strona.page, stan)))
    tekst = " ".join(pomoce.napisy(LicencjeView(strona.page, stan, "fpdf2")))
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in tekst and "GNU GENERAL PUBLIC LICENSE" in tekst
    assert "Nie ma takiej pozycji" in " ".join(pomoce.napisy(LicencjeView(strona.page, stan, "nie-ma-takiej")))


def test_licencje_z_routera_i_ustawien(baza, monkeypatch):
    """Tekst licencji leży w stosie NA spisie — systemowe „wstecz” wraca do spisu. Wejście tylko z Ustawień."""
    import flet as ft

    import db
    import pomoce
    import utils

    monkeypatch.setattr(ft, "run", lambda *args, **kwargs: None)
    import log
    import main
    from views.settings_view import UstawieniaView

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    db.zapisz_widziana_wersje(db.WERSJA_APLIKACJI)
    strona = pomoce.zbuduj_strone()
    page = strona.page
    monkeypatch.setattr(type(page), "run_task", lambda self, *args, **kwargs: None)
    main.main(page)

    utils.przejdz(page, "/licencje/fpdf2")
    assert [type(w).__name__ for w in page.views] == ["MainView", "LicencjeView", "LicencjeView"]
    assert [w.route for w in page.views[1:]] == ["/licencje", "/licencje/fpdf2"]
    page.on_view_pop(None)
    assert [w.route for w in page.views] == ["/", "/licencje"]
    assert main._cel_trasy(["licencje", "fpdf2"])[0] is False

    assert "licencje" in utils.EKRANY_SPOZA_SPISU and all(e.get("trasa") != "/licencje" for e in utils.EKRANY)
    druga = pomoce.zbuduj_strone()
    assert "Licencje" in pomoce.napisy(pomoce.zbuduj_widok(UstawieniaView, druga, pomoce.stan_aplikacji()))


if __name__ == "__main__":
    if "--zapisz" not in sys.argv:
        sys.exit("Użycie: python tests/test_licencje.py --zapisz")
    dane = zbuduj_spis()
    PLIK.write_text(json.dumps(dane, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"docs/licencje.json: {len(dane['pozycje'])} pozycji, {len(dane['teksty'])} tekstów licencji")
