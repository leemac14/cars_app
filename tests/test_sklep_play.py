"""Sklep Play: numer kompilacji z wersji, osobny identyfikator sklepu, mikrofon wycięty z manifestu,
skrypt AAB (podpis tylko w jego procesie) i polityka prywatności — jeden tekst dla ekranu i strony."""

import ast
import os
import pathlib
import re
import subprocess
import sys
import tomllib
import zipfile
from types import SimpleNamespace

import flet as ft
import pytest

import db
import pomoce
import sync
import utils
import zbuduj_do_sklepu as sklep
from views.polityka_view import tekst_polityki_prywatnosci

KORZEN = pathlib.Path(__file__).resolve().parents[1]
KEYTOOL = "keytool.exe" if os.name == "nt" else "keytool"


def _pyproject():
    with open(KORZEN / "pyproject.toml", "rb") as plik:
        return tomllib.load(plik)


@pytest.mark.parametrize("wersja, numer", [
    ("2026.12.8", 2026120800), ("2026.12.8.2", 2026120802), ("2026.1.31", 2026013100),
    ("2099.12.31.99", 2099123199),
])
def test_numer_kompilacji_z_wersji(wersja, numer):
    assert sklep.numer_kompilacji(wersja) == numer


@pytest.mark.parametrize("zla", ["2026.13.1", "2026.12.32", "2026.12", "v2026.12.8", "2100.1.1", "2026.12.8.100"])
def test_numer_kompilacji_odrzuca_zla_wersje(zla):
    with pytest.raises(ValueError):
        sklep.numer_kompilacji(zla)


def test_numer_rosnie_z_kazdym_wydaniem():
    numery = [sklep.numer_kompilacji(wydanie["wersja"]) for wydanie in db.NOWOSCI]
    assert numery == sorted(numery, reverse=True) and len(set(numery)) == len(numery)


def test_pyproject_niesie_numer_pasujacy_do_wersji():
    py = _pyproject()
    wersja, numer, identyfikator = sklep.dane_wydania(py)
    assert wersja == db.WERSJA_APLIKACJI and identyfikator == "pl.leemac.app"
    assert py["tool"]["flet"]["build_number"] == numer, \
        "nowe wydanie zmienia [project] version i [tool.flet] build_number naraz"


def test_rozjechany_numer_zatrzymuje_skrypt_przed_budowaniem(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "2026.12.8"\n[tool.flet]\nbuild_number = 1\n',
                                             encoding="utf-8")
    monkeypatch.setattr(sklep, "KORZEN", tmp_path)
    monkeypatch.setattr(sklep.subprocess, "run", lambda *args, **kwargs: pytest.fail("nie wolno nic uruchamiać"))
    assert sklep.main({}, tmp_path) == 1
    assert "build_number" in capsys.readouterr().out


def test_identyfikator_sklepu_przypiety_i_inny_niz_apk():
    py = _pyproject()
    assert py["tool"]["sklep_play"]["bundle_id"] == "pl.leemac.app", "po pierwszym wysłaniu do sklepu nie do zmiany"
    assert py["tool"]["flet"]["android"]["bundle_id"] == "com.flet.cars_app", "APK z WhatsAppa zostaje sobą"


def test_mikrofon_wyciety_a_aparat_bez_dzwieku():
    """Bez RECORD_AUDIO aparat działa tylko z `enable_audio=False`; nagrywanie filmów wymaga go z powrotem."""
    assert _pyproject()["tool"]["flet"]["android"]["permission"]["android.permission.RECORD_AUDIO"] is False
    aparaty = []
    for plik in sorted((KORZEN / "views").rglob("*.py")) + sorted((KORZEN / "utils").rglob("*.py")):
        for wezel in ast.walk(ast.parse(plik.read_text(encoding="utf-8"))):
            if not (isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute)):
                continue
            assert wezel.func.attr != "start_video_recording", f"{plik.name}: film z dźwiękiem — przywróć RECORD_AUDIO"
            if wezel.func.attr == "initialize" and getattr(wezel.func.value, "attr", "") == "aparat":
                audio = next((k.value for k in wezel.keywords if k.arg == "enable_audio"), None)
                aparaty.append((plik.name, isinstance(audio, ast.Constant) and audio.value is False))
    assert len(aparaty) >= 2 and all(bez_dzwieku for _, bez_dzwieku in aparaty), aparaty


def test_polecenie_buildu_z_identyfikatorem_i_nowoczesnym_pakowaniem():
    polecenie = sklep.polecenie_buildu("flet", "pl.leemac.app")
    assert polecenie[:3] == ["flet", "build", "aab"]
    assert polecenie[polecenie.index("--bundle-id") + 1] == "pl.leemac.app"
    assert "--no-android-legacy-packaging" in polecenie


def test_haslo_tylko_w_srodowisku_procesu(tmp_path):
    klucz = tmp_path / "upload.jks"
    env = sklep.srodowisko_buildu({"PATH": "/bin"}, klucz, "tajne-haslo")
    assert env["FLET_ANDROID_SIGNING_KEY_STORE"] == str(klucz) and env["PATH"] == "/bin"
    assert env["FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD"] == env["FLET_ANDROID_SIGNING_KEY_PASSWORD"] == "tajne-haslo"
    assert env["FLET_ANDROID_SIGNING_KEY_ALIAS"] == "upload"
    sprawdzenie = sklep.polecenie_sprawdzenia_hasla(pathlib.Path(KEYTOOL), klucz)
    assert sprawdzenie[-2:] == ["-storepass:env", sklep.ZMIENNA_HASLA]
    assert "tajne-haslo" not in " ".join(sklep.polecenie_buildu("flet", "pl.leemac.app") + sprawdzenie)


def test_klucz_domyslnie_poza_projektem(tmp_path):
    assert sklep.sciezka_klucza({}, tmp_path) == tmp_path / "leemac-klucz" / "upload.jks"
    assert sklep.sciezka_klucza({"LEEMAC_KLUCZ_SKLEPU": str(tmp_path / "k.jks")}, tmp_path) == tmp_path / "k.jks"
    assert KORZEN not in sklep.sciezka_klucza({}, pathlib.Path.home()).parents


def test_keytool_z_java_home_albo_z_jdk_fleta(tmp_path):
    def zaloz(katalog):
        plik = tmp_path / katalog / "bin" / KEYTOOL
        plik.parent.mkdir(parents=True)
        plik.write_text("", encoding="utf-8")
        return plik

    assert sklep.znajdz_keytool({"PATH": ""}, tmp_path) is None
    zaloz("java/17.0.13+11")
    nowszy = zaloz("java/21.0.5+11")
    assert sklep.znajdz_keytool({"PATH": ""}, tmp_path) == nowszy
    wlasny = zaloz("jdk")
    assert sklep.znajdz_keytool({"PATH": "", "JAVA_HOME": str(tmp_path / "jdk")}, tmp_path) == wlasny


def test_skrypt_buduje_podpisany_aab(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text((KORZEN / "pyproject.toml").read_text(encoding="utf-8"),
                                             encoding="utf-8")
    klucz = tmp_path / "klucz.jks"
    klucz.write_bytes(b"klucz")
    (tmp_path / "jdk" / "bin").mkdir(parents=True)
    (tmp_path / "jdk" / "bin" / KEYTOOL).write_text("", encoding="utf-8")
    srodowisko = {"LEEMAC_KLUCZ_SKLEPU": str(klucz), "JAVA_HOME": str(tmp_path / "jdk"), "PATH": "",
                  sklep.ZMIENNA_HASLA: "tajne"}
    wywolania = []

    def uruchom(polecenie, **kwargs):
        wywolania.append((polecenie, kwargs))
        if polecenie[:3] == ["flet", "build", "aab"]:
            (tmp_path / "build" / "aab").mkdir(parents=True)
            (tmp_path / "build" / "aab" / "LEEMAC_APP.aab").write_bytes(b"aab")
        return subprocess.CompletedProcess(polecenie, 0)

    monkeypatch.setattr(sklep, "KORZEN", tmp_path)
    monkeypatch.setattr(sklep, "znajdz_flet", lambda srodowisko: "flet")
    monkeypatch.setattr(sklep.subprocess, "run", uruchom)
    assert sklep.main(srodowisko, tmp_path) == 0
    (sprawdzenie, przy_sprawdzeniu), (budowanie, przy_budowaniu) = wywolania
    assert "-list" in sprawdzenie and przy_sprawdzeniu["env"][sklep.ZMIENNA_HASLA] == "tajne"
    assert budowanie[:3] == ["flet", "build", "aab"] and przy_budowaniu["cwd"] == tmp_path
    assert przy_budowaniu["env"]["FLET_ANDROID_SIGNING_KEY_STORE"] == str(klucz)
    assert "GOTOWE" in capsys.readouterr().out


def test_skrypt_nie_jedzie_do_aplikacji_a_klucze_nie_do_repo():
    exclude = _pyproject()["tool"]["flet"]["app"]["exclude"]
    assert "zbuduj_do_sklepu.py" in exclude
    assert "docs" not in exclude, "ekran polityki czyta tekst z docs/ w paczce aplikacji"
    assert {"*.jks", "*.keystore"} <= set((KORZEN / ".gitignore").read_text(encoding="utf-8").split())


def test_polityka_jeden_tekst_dla_aplikacji_i_strony():
    plik = KORZEN / db.PLIK_POLITYKI_PRYWATNOSCI
    tekst = plik.read_text(encoding="utf-8")
    assert tekst.startswith("# Polityka prywatności")
    assert db.ADRES_POLITYKI_PRYWATNOSCI == f"https://leemac14.github.io/cars_app/{plik.stem}.html", \
        "GitHub Pages z folderu docs/ robi z pliku .md stronę .html o tej samej nazwie"
    w_aplikacji = tekst_polityki_prywatnosci()
    assert w_aplikacji and w_aplikacji in tekst and not w_aplikacji.startswith("#")
    for musi_byc in (db.EMAIL_KONTAKTOWY, "Kamil Wroczyński", "Supabase", "NHTSA", "Obowiązuje od"):
        assert musi_byc in tekst, musi_byc


def test_polityka_mowi_prawde_o_polaczeniach():
    """Polityka obiecuje: do sieci idzie tylko synchronizacja (Supabase, bez plików) i dekoder VIN."""
    z_siecia = {
        plik.relative_to(KORZEN).as_posix()
        for plik in KORZEN.rglob("*.py")
        if not ({".venv", "build", "tests"} & set(plik.relative_to(KORZEN).parts))
        and "urlopen(" in plik.read_text(encoding="utf-8")
    }
    assert z_siecia == {"views/formularze/vin.py"}, "nowe połączenie z siecią — dopisz je do polityki prywatności"
    for plik in (KORZEN / "sync").glob("*.py"):
        assert ".storage" not in plik.read_text(encoding="utf-8"), "pliki w chmurze — popraw politykę prywatności"


def test_polityka_czyta_sie_takze_z_zipa(tmp_path):
    """Na Androidzie kod aplikacji leży w zipie (zipimport) — tekst idzie przez loader modułu `log`."""
    paczka = tmp_path / "app.zip"
    with zipfile.ZipFile(paczka, "w") as z:
        z.write(KORZEN / "log.py", "log.py")
        z.write(KORZEN / db.PLIK_POLITYKI_PRYWATNOSCI, db.PLIK_POLITYKI_PRYWATNOSCI)
    kod = "import pkgutil, sys; sys.path.insert(0, sys.argv[1]); print(len(pkgutil.get_data('log', sys.argv[2])))"
    wynik = subprocess.run([sys.executable, "-I", "-c", kod, str(paczka), db.PLIK_POLITYKI_PRYWATNOSCI],
                           capture_output=True, text=True, check=True)
    assert int(wynik.stdout) == (KORZEN / db.PLIK_POLITYKI_PRYWATNOSCI).stat().st_size


def test_polityka_z_routera_rejestru_i_ustawien(baza, monkeypatch):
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

    utils.przejdz(page, "/polityka")
    widok = page.views[-1]
    assert type(widok).__name__ == "PolitykaView" and widok.route == "/polityka"
    (tresc,) = [k for k in widok.controls if isinstance(k, ft.Markdown)]
    assert db.EMAIL_KONTAKTOWY in tresc.value
    assert main._cel_trasy(["polityka"])[0] is False

    ekran = next(e for e in utils.EKRANY if e["id"] == "polityka")
    assert ekran["trasa"] == "/polityka" and ekran["wymaga_pojazdu"] is False
    ustawienia = pomoce.zbuduj_widok(UstawieniaView, pomoce.zbuduj_strone(), pomoce.stan_aplikacji())
    assert "Polityka prywatności" in pomoce.napisy(ustawienia)


# --- Współdzielenie w publicznej aplikacji: długie kody i odnawianie członkostwa ---

class _KlientChmury:
    """Supabase w miniaturze: zapisuje wywołania RPC, oddaje `dane` albo rzuca `blad`."""

    def __init__(self, dane=({"pojazd_id": "P-1", "nazwa": "Astra"},), blad=None):
        self.wywolania, self.dane, self.blad = [], list(dane), blad

    def rpc(self, nazwa, parametry):
        klient = self

        class _Wywolanie:
            def execute(self):
                klient.wywolania.append((nazwa, parametry))
                if klient.blad:
                    raise klient.blad
                return SimpleNamespace(data=klient.dane)
        return _Wywolanie()


def test_nowe_kody_zaproszen_maja_10_znakow():
    kody = {sync._nowy_kod() for _ in range(300)}
    assert len(kody) == 300
    assert all(re.fullmatch(r"[0-9A-F]{10}", kod) for kod in kody)
    assert all(sync.kod_z_zaproszenia(kod) == kod for kod in sorted(kody)[:5]), "pole kodu przyjmuje długi kod"
    assert sync.kod_z_zaproszenia("3F9A2C") == "3F9A2C", "stare 6-znakowe kody działają dalej"


def test_odnowienie_czlonkostwa_raz_na_uruchomienie_i_po_nowej_sesji(monkeypatch):
    monkeypatch.setattr(sync.role, "_CZLONKOSTWA_POTWIERDZONE", set())
    klient = _KlientChmury()
    assert sync.odnow_czlonkostwo(klient, "uid-1", "P-1", "ABC123") is True
    assert sync.odnow_czlonkostwo(klient, "uid-1", "P-1", "ABC123") is False
    assert klient.wywolania == [("dolacz_do_pojazdu", {"p_kod": "ABC123"})]
    assert sync.odnow_czlonkostwo(klient, "uid-2", "P-1", "ABC123") is True, "nowa sesja anonimowa = nowy uid"
    assert len(klient.wywolania) == 2
    assert sync.odnow_czlonkostwo(klient, "uid-3", "P-1", None) is False, "gość z kodem roli nie trzyma kodu"
    assert len(klient.wywolania) == 2


def test_odnowienie_bez_sieci_probuje_przy_nastepnej_synchronizacji(monkeypatch):
    monkeypatch.setattr(sync.role, "_CZLONKOSTWA_POTWIERDZONE", set())
    polkniete = []
    monkeypatch.setattr(sync.role.log, "polkniety", lambda opis: polkniete.append(opis))
    zepsuty = _KlientChmury(blad=ConnectionError("brak sieci"))
    assert sync.odnow_czlonkostwo(zepsuty, "uid-1", "P-1", "ABC123") is False
    assert polkniete, "błąd sieci trafia do logu, nie wywraca synchronizacji"
    assert sync.odnow_czlonkostwo(_KlientChmury(), "uid-1", "P-1", "ABC123") is True
    zly_kod = _KlientChmury(dane=())
    assert sync.odnow_czlonkostwo(zly_kod, "uid-9", "P-9", "ZLYKOD") is False
    assert sync.odnow_czlonkostwo(zly_kod, "uid-9", "P-9", "ZLYKOD") is False
    assert len(zly_kod.wywolania) == 1, "zły kod nie nabija prób przy każdej synchronizacji"


def test_synchronizacja_najpierw_odnawia_czlonkostwo(baza, monkeypatch):
    class Stop(Exception):
        pass

    def zatrzymaj(*args, **kwargs):
        raise Stop

    with db.polacz_baze() as conn:
        auto_id = conn.execute(
            "INSERT INTO samochody (nazwa, wspolny_pojazd_id, kod_zaproszenia, rola_wspoldzielenia) "
            "VALUES ('Wspólna Astra', 'P-1', 'A1B2C3D4E5', ?)", (db.ROLA_WLASCICIEL,)).lastrowid
    klient = _KlientChmury()
    monkeypatch.setattr(sync.role, "_CZLONKOSTWA_POTWIERDZONE", set())
    monkeypatch.setattr(sync.przebieg, "_upewnij_sesje", lambda: (klient, "uid-nowy"))
    monkeypatch.setattr(sync.przebieg, "_wypchnij_nagrobki", zatrzymaj)
    monkeypatch.setattr(sync.przebieg, "_synchronizuj_info_pojazdu", zatrzymaj)
    with pytest.raises(Stop):
        sync.synchronizuj_wszystko(auto_id)
    assert klient.wywolania == [("dolacz_do_pojazdu", {"p_kod": "A1B2C3D4E5"})], \
        "przed wysyłką i pobraniem telefon potwierdza, że jest uczestnikiem"
