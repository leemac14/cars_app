import flet as ft
import os
import shutil
import zipfile
import tempfile
import asyncio
import db
import log
import sync
import utils
from state import AppState

from views.ekran_glowny import MainView
from views.history_view import HistoriaView, WizytyZbiorczeView
from views.formularze import (
    FormularzAutoView, FormularzTankowanieView, FormularzInneView,
    FormularzWizytyView, FormularzInterwalView, FormularzZadanieView,
    FormularzWpisView, FormularzRatyView, FormularzPrzejazduView, FormularzDokumentuView, FormularzDolewkiView
)
from views.settings_view import UstawieniaView
from views.todo_view import DoZrobieniaView, FormularzDoZrobieniaView
from views.garage_view import MagazynView, FormularzOponyView, FormularzCzesciView
from views.opony_view import FormularzPomiaruView, KompletOponView
from views.body_view import KaroseriaView, FormularzZdjecieKaroseriiView
from views.obchod_view import ObchodKaroseriiView
from views.porownanie_view import PorownanieView
from views.przebieg_view import OdczytyPrzebieguView
from views.eksport_view import EksportView
from views.import_view import ImportCSVView
from views.kalkulator_view import KalkulatorTrasyView
from views.wspoldzielenie_view import WspoldzielenieView
from views.timeline_view import TimelineView
from views.search_view import SzukajView
from views.podzial_view import PodzialKosztowView
from views.kosz_view import KoszView
from views.archiwum_view import ArchiwumView
from views.budzet_view import BudzetView
from views.pojazd_view import PojazdView
from views.odliczania_view import OdliczaniaView
from views.przyszlosc_view import PrzyszloscView
from views.zdrowie_danych_view import ZdrowieDanychView
from views.flota_view import FlotaView
from views.warsztaty_view import WarsztatyView
from views.do_wpisania_view import DoWpisaniaView
from views.migawka_view import MigawkaView
from views.rok_view import RokWPigulceView
from views.miesiac_view import MiesiacWPigulceView
from views.co_nowego_view import CoNowegoView
from views.polityka_view import PolitykaView
from views.licencje_view import LicencjeView
from views.premium_view import PremiumView
from views.pierwsze_auto_view import PierwszeAutoView
from views.raty_view import RatyView
from views.ewidencja_view import EwidencjaPrzebieguView
from views.dokumenty_view import DokumentyView
from views.dolewki_view import DolewkiView
from views.wykres_view import WykresView

# ===================== BLOKADA EKRANÓW ZMIENIAJĄCYCH DANE =====================
# Router to jedyna droga do formularzy, więc jedno sprawdzenie zastępuje dwadzieścia w
# widokach. To wygoda — twardą granicę stawia wyzwalacz w Supabase, drugą sync (podgląd
# nic nie wysyła).

AKCJE_DODAWANIA = ("nowy", "nowa", "nowe")

# Adresy, które tylko wybierają podzakładkę ekranu: (ekran, ogon) -> (pole AppState, wartość).
PODZAKLADKI_Z_ADRESU = {
    ("magazyn", "czesci"): ("magazyn_zakladka", 1),
    ("magazyn", "opony"): ("magazyn_zakladka", 0),
    ("do-zrobienia", "lista"): ("do_zrobienia_podzakladka", 0),
}

# Trasa -> tabela, w której siedzi edytowany rekord. Wyłącznie te z podpisem
# autora; reszta formularzy dotyczy wspólnego inwentarza pojazdu.
TABELE_TRAS = {
    "tankowanie": "tankowania",
    "inne": "inne_koszty",
    "wizyty": "wizyty",
    "wpis": "historia",
    "dolewki": "dolewki",
}


def _cel_trasy(segmenty):
    """(czy_zmienia_dane, czy_dodawanie, tabela, rekord_id) dla podanej trasy."""
    if not segmenty:
        return False, False, None, None

    glowa = segmenty[0]
    drugi = segmenty[1] if len(segmenty) > 1 else ""
    trzeci = segmenty[2] if len(segmenty) > 2 else ""

    # Import CSV i kosz zapisują do bazy, choć nie są formularzem wpisu.
    # Aparat i kolejka paragonów zakładają szkice, z których powstają wpisy.
    if glowa in ("import", "kosz", "paragon", "do-wpisania"):
        return True, True, None, None

    # /auto/nowy zakłada NOWY, własny pojazd — to wolno zawsze, niezależnie od
    # tego, jaką rolę mam przy aktualnie wybranym aucie.
    if glowa == "auto":
        if drugi == "edytuj":
            return True, False, None, None
        return False, False, None, None

    if glowa == "magazyn":
        if trzeci in AKCJE_DODAWANIA:
            return True, True, None, None
        if trzeci == "edytuj":
            return True, False, None, None
        # Pomiar bieżnika (/magazyn/opony/<id>/pomiar, /magazyn/opony/pomiar/edytuj/<id>) ma autora.
        if drugi == "opony" and len(segmenty) > 3 and segmenty[3] == "pomiar":
            return True, True, None, None
        if drugi == "opony" and trzeci == "pomiar":
            try:
                rekord_id = int(segmenty[4]) if len(segmenty) > 4 else None
            except (TypeError, ValueError):
                rekord_id = None
            return True, False, "pomiary_bieznika", rekord_id
        return False, False, None, None

    if glowa == "interwal":
        return (len(segmenty) >= 2), False, None, None

    # Ewidencja przebiegu: /ewidencja i /ewidencja/<rok>/<miesiąc> tylko czytają;
    # nowy, powtórzony i powrotny przejazd to dodawanie, edycja — wpis z autorem.
    # Formularz otwarty z kalkulatora (/kalkulator/ewidencja/…) też dodaje.
    if glowa == "ewidencja":
        if drugi in AKCJE_DODAWANIA or drugi in ("powtorz", "powrot"):
            return True, True, None, None
        if drugi == "edytuj":
            try:
                rekord_id = int(trzeci)
            except (TypeError, ValueError):
                rekord_id = None
            return True, False, "przejazdy", rekord_id
        return False, False, None, None
    if glowa == "kalkulator" and drugi == "ewidencja":
        return True, True, None, None

    # Umowa raty (/raty/nowa, /raty/edytuj/<id>) to wpis cykliczny — wspólny
    # inwentarz pojazdu bez podpisu autora, więc o edycji rozstrzyga sama rola.
    # Dokument skarbca (/dokumenty/nowy[/<rodzaj>], /dokumenty/edytuj/<id>) — tak samo.
    if glowa in ("tankowanie", "inne", "wizyty", "wpis", "zadanie", "do-zrobienia", "karoseria", "raty", "dokumenty",
                 "dolewki"):
        # Obchód auta aparatem (/karoseria/obchod) od razu zapisuje nowe zdjęcia.
        if drugi in AKCJE_DODAWANIA or (glowa == "karoseria" and drugi == "obchod"):
            return True, True, None, None
        if drugi == "edytuj":
            tabela = TABELE_TRAS.get(glowa)
            rekord_id = None
            if tabela and len(segmenty) > 2:
                try:
                    rekord_id = int(segmenty[2])
                except (TypeError, ValueError):
                    rekord_id = None
            return True, False, tabela, rekord_id
        return False, False, None, None

    return False, False, None, None


def _wolno_wejsc(auto_id, segmenty):
    """(wolno, powod). Powód trafia prosto do komunikatu — użytkownik ma
    wiedzieć, że ekran nie zniknął przez błąd, tylko przez rolę."""
    zmienia, dodawanie, tabela, rekord_id = _cel_trasy(segmenty)
    if not zmienia or not auto_id:
        return True, ""

    try:
        rola = db.rola_pojazdu(auto_id)
        if dodawanie:
            wolno = db.czy_moge_dodawac(auto_id)
        else:
            # tabela=None oznacza formularz wspólnego inwentarza (podzespół,
            # opony, zdjęcie karoserii) — tam pytanie „czyj to wpis” nie ma
            # sensu i rozstrzyga sama rola.
            wolno = db.czy_moge_edytowac_w_tabeli(auto_id, tabela, rekord_id)
    except Exception:
        return True, ""  # cokolwiek by tu nie padło, nie może zablokować aplikacji

    if wolno:
        return True, ""
    if rola == db.ROLA_PODGLAD:
        return False, "Ten pojazd masz w trybie tylko do odczytu — możesz oglądać historię, ale jej nie zmieniać."
    return False, "To nie jest Twój wpis. Jako współautor zmieniasz tylko to, co sam dodałeś."


def main(page: ft.Page):
    # Log rusza PRZED czymkolwiek innym. Najdroższe błędy tej aplikacji —
    # nieudana migracja, brak dostępu do katalogu danych, brakująca zależność —
    # zdarzają się w kilku pierwszych linijkach, czyli dokładnie tam, gdzie
    # jeszcze nie ma komu pokazać komunikatu.
    log.wlacz()
    log.zapisz(f"=== Start aplikacji · wersja {db.WERSJA_APLIKACJI} · Flet {utils.wersja_fleta()} "
               f"· platforma {page.platform} ===")

    page.title = db.NAZWA_APLIKACJI
    # Ikona okna przy `flet run` na Windows (assets/); telefon dostaje ikonę z buildu.
    page.window.icon = "icon.ico"
    page.window.width = 400
    page.window.height = 800
    page.padding = 0
    page.spacing = 0

    # Ekran startowy idzie na wyświetlacz PRZED otwarciem bazy — to migracje
    # są najdłuższym kawałkiem startu i to je trzeba czymś przykryć. Tablica
    # nosi na razie nazwę aplikacji; numer wskoczy na jej miejsce, gdy baza
    # wstanie (patrz utils.start).
    ekran_startowy = utils.pokaz_ekran_startowy(page)

    # Schemat bazy SPRZED migracji. „Co nowego” zgaduje z niego, od którego
    # wydania zacząć na telefonie, który nie zna jeszcze tego ekranu
    # (db/nowosci.py). Brak pliku albo pusty plik to świeża instalacja — zero.
    schemat_przed_startem = 0
    if os.path.exists(db.BAZA_DANYCH) and os.path.getsize(db.BAZA_DANYCH) > 0:
        schemat_przed_startem = db.wersja_schematu_pliku(db.BAZA_DANYCH)

    # Mierzone, bo start to jedyny moment, w którym czas widać gołym okiem —
    # i jedyny, którego nie da się zmierzyć u siebie: na komputerze wszystko
    # jest szybkie. Pomiar jedzie w logu razem z „Wyślij log", więc mówi, ile to
    # trwało NA TYM telefonie i przy TYCH danych.
    with log.zmierz("init_db"):
        db.init_db()

    try:
        od_wersji = db.przygotuj_nowosci_po_starcie(schemat_przed_startem)
        # Ślad aktualizacji w logu: „u mnie po aktualizacji nie działa” zaczyna
        # się od pytania, z której wersji ta aktualizacja przyszła.
        if schemat_przed_startem and schemat_przed_startem != db.wersja_schematu_aplikacji():
            log.zapisz(f"Aktualizacja: schemat bazy {schemat_przed_startem} → "
                       f"{db.wersja_schematu_aplikacji()}, „Co nowego” od wersji {od_wersji}")
    except Exception:
        log.polkniety("przygotowanie ekranu „Co nowego”")

    kolor_ustawiony = db.pobierz_kolor_motywu()

    MAPA_TRYBU_MOTYWU = {"jasny": ft.ThemeMode.LIGHT, "ciemny": ft.ThemeMode.DARK, "system": ft.ThemeMode.SYSTEM}

    def zastosuj_tryb_motywu():
        page.theme_mode = MAPA_TRYBU_MOTYWU.get(db.pobierz_tryb_motywu(), ft.ThemeMode.LIGHT)

    # Motywy budujemy przez utils.zastosuj_motywy — tam mieszka też wariant
    # „czysta czerń (OLED)”, więc nie trzeba go powtarzać w każdym z miejsc,
    # w których przebudowujemy motyw.
    with log.zmierz("motyw"):
        utils.ustaw_skale_tekstu(db.SKALE_TEKSTU[db.pobierz_skale_tekstu()])
        utils.zastosuj_motywy(page, kolor_ustawiony)
        zastosuj_tryb_motywu()

    # Baza stoi, więc tablica może pokazać prawdziwy numer. Motyw wgrywamy
    # tuż przed tym, żeby podmiana i zmiana kolorów poszły jednym patchem.
    try:
        ekran_startowy.ustaw_numer(db.pobierz_rejestracje_startowa())
        page.update()
    except Exception:
        log.polkniety("numer rejestracyjny na ekranie startowym")

    # Zapamiętujemy ostatnio zastosowany kolor motywu i auto, dla którego go
    # policzyliśmy — każdy pojazd może mieć teraz własny kolor interfejsu.
    kolor_motywu_zastosowany = {"nazwa": kolor_ustawiony, "auto_id": None}

    app_state = AppState()
    # Zakładkę odtwarzamy tu, raz — pojazdem zajmuje się db.zainicjuj_domyslne_auto,
    # które i tak biegnie przy każdej nawigacji i samo sięga po zapamiętane auto.
    app_state.zakladka = db.pobierz_ostatnia_zakladke()
    app_state.koszty_podzakladka = db.pobierz_podzakladke_kosztow()
    # Zakładka startowa w okruszkach — awaria tuż po starcie też wie, na którym jest ekranie.
    log.ekran(zakladka=(app_state.zakladka, app_state.koszty_podzakladka))

    # Ostatnio zapisana pozycja startowa — trzymana w pamięci, żeby nawigacja
    # nie waliła w bazę UPDATE-em przy każdym przejściu między ekranami.
    ostatnia_pozycja_zapisana = {"auto_id": None, "zakladka": None}

    # Formularz (adres) i ekran, z którego go otwarto — patrz _ekran_powrotu.
    pamiec_powrotu = {"trasa": None, "powrot": None}

    # ---- EKSPORT / IMPORT (Z poziomu głównego modułu) ----
    # Archiwum kopii buduje db/kopie.py — jedno dla kopii ręcznej i automatycznej,
    # więc „Wczytaj kopię bazy” przyjmuje obie tak samo.
    _skopiuj_baze = db.skopiuj_baze
    _przygotuj_zip_eksportu = db.przygotuj_zip_kopii

    # Foldery rozpakowywane z kopii (te same, które pakuje db/kopie.py). FOLDER_KOSZ
    # jest tu obowiązkowo: baza niesie migawki pojazdów z kosza, więc bez jego
    # zdjęć import odtworzyłby kosz z pustymi odsyłaczami do plików.
    FOLDERY_KOPII = (db.FOLDER_ZALACZNIKI, db.FOLDER_KOSZ)

    def _zapisz_tymczasowy_zip():
        # Wprost do pliku, bez drugiej kopii archiwum w pamięci — na telefonie
        # zdjęcia potrafią ważyć dziesiątki megabajtów.
        sciezka = os.path.join(tempfile.gettempdir(), "kopia_baza.zip")
        db.zapisz_archiwum_kopii(sciezka)
        return sciezka

    def _zanotuj_kopie_reczna():
        """Zapisana albo udostępniona kopia ręczna gasi baner zaległej kopii
        i przypomnienie w dzwonku — ekran główny pokazuje to od razu, a nie
        dopiero przy następnym wejściu."""
        byla_zalegla = db.stan_kopii_zapasowej()["zalegla"]
        db.zanotuj_kopie_reczna()
        if byla_zalegla and (page.route or "/") == "/":
            utils.odswiez_ekran(page)

    def _wczytaj_zip_importu(sciezka_zip):
        """Rozpakowuje archiwum kopii zapasowej: bazę danych oraz folder załączników."""
        with zipfile.ZipFile(sciezka_zip, "r") as zf:
            nazwa_bazy = os.path.basename(db.BAZA_DANYCH)
            if nazwa_bazy not in zf.namelist():
                raise ValueError("Archiwum nie zawiera pliku bazy danych.")

            with tempfile.TemporaryDirectory() as tmp:
                tmp_abs = os.path.abspath(tmp)
                for member in zf.namelist():
                    docelowa = os.path.abspath(os.path.join(tmp_abs, member))
                    if not docelowa.startswith(tmp_abs + os.sep):
                        raise ValueError("Archiwum zawiera nieprawidłową ścieżkę pliku.")

                zf.extractall(tmp)
                shutil.copyfile(os.path.join(tmp, nazwa_bazy), db.BAZA_DANYCH)

                for folder in FOLDERY_KOPII:
                    if os.path.isdir(folder):
                        shutil.rmtree(folder, ignore_errors=True)
                    folder_tmp = os.path.join(tmp, os.path.basename(folder))
                    if os.path.isdir(folder_tmp):
                        shutil.copytree(folder_tmp, folder)

        for folder in FOLDERY_KOPII:
            os.makedirs(folder, exist_ok=True)

    def wykonaj_import(sciezka_zrodlowa):
        """Podmienia bazę, załączniki i kosz na zawartość kopii. Sama praca na plikach, bez
        interfejsu — woła ją wątek w tle, a przebudowa ekranu z wątku ścigała się z pętlą Fleta
        (zawieszenie po wczytaniu). Ekran rysuje `_po_imporcie` z wyniku:
        {"stan": "ok" | "brak_pliku" | "odmowa" | "blad_bazy" | "blad", …}."""
        import sqlite3
        baza_bak = db.BAZA_DANYCH + ".bak"
        kopia_zrobiona = False

        def przywroc_kopie_bezpieczenstwa():
            """Cofa bazę, załączniki i kosz do stanu sprzed nieudanego importu."""
            try:
                if os.path.exists(baza_bak):
                    shutil.copyfile(baza_bak, db.BAZA_DANYCH)
                for folder in FOLDERY_KOPII:
                    zapasowy = folder + "_bak"
                    if os.path.isdir(zapasowy):
                        if os.path.isdir(folder):
                            shutil.rmtree(folder, ignore_errors=True)
                        shutil.copytree(zapasowy, folder)
                db.init_db()
            except Exception:
                log.polkniety("przywracanie kopii bezpieczeństwa po nieudanym imporcie")

        try:
            if not sciezka_zrodlowa or not os.path.exists(sciezka_zrodlowa):
                return {"stan": "brak_pliku"}

            # PRZED kopią bezpieczeństwa i przed czymkolwiek innym: migracje idą
            # tylko w przód, więc kopia z nowszej wersji aplikacji nie ma jak się
            # cofnąć. Odmowa na tym etapie nie rusza ani jednego pliku na dysku.
            wolno, powod = db.sprawdz_kopie_przed_wczytaniem(sciezka_zrodlowa)
            if not wolno:
                log.ostrzezenie(f"Odmowa wczytania kopii: {powod}")
                return {"stan": "odmowa", "powod": powod}

            # Folder, rytm i daty kopii zapasowych należą do TEGO urządzenia, nie
            # do danych: kopia z komputera nie może przynieść telefonowi folderu
            # E:\…, a kopia sprzed miesiąca — przekonania, że od miesiąca nic nie
            # zapisano (patrz db/kopie.py).
            ustawienia_kopii = db.ustawienia_kopii_urzadzenia()

            if os.path.exists(db.BAZA_DANYCH):
                shutil.copyfile(db.BAZA_DANYCH, baza_bak)
            for folder in FOLDERY_KOPII:
                if os.path.isdir(folder):
                    zapasowy = folder + "_bak"
                    shutil.rmtree(zapasowy, ignore_errors=True)
                    shutil.copytree(folder, zapasowy)
            kopia_zrobiona = True

            if sciezka_zrodlowa.lower().endswith(".zip"):
                _wczytaj_zip_importu(sciezka_zrodlowa)
            else:
                # Stary format kopii zapasowej (sam plik .db, bez załączników)
                _skopiuj_baze(sciezka_zrodlowa, db.BAZA_DANYCH)

            db.init_db()
            db.przywroc_ustawienia_kopii_urzadzenia(ustawienia_kopii)

            # Kopia z telefonu ma ścieżki załączników Androida
            # (/data/user/0/<pakiet>/files/data/zalaczniki/...) — bez tej naprawy import
            # „się udaje”, a zdjęcia się nie pokazują.
            naprawione, brakujace_zalaczniki = db.napraw_sciezki_zalacznikow()
            return {"stan": "ok", "naprawione": naprawione, "brakujace": brakujace_zalaczniki}
        except sqlite3.DatabaseError:
            if kopia_zrobiona:
                przywroc_kopie_bezpieczenstwa()
            return {"stan": "blad_bazy", "przywrocono": kopia_zrobiona}
        except Exception as ex:
            if kopia_zrobiona:
                przywroc_kopie_bezpieczenstwa()
            return {"stan": "blad", "blad": str(ex), "przywrocono": kopia_zrobiona}

    def _po_imporcie(wynik):
        """Ekran po `wykonaj_import` — już w pętli Fleta: pojazd, motyw, kokpit i komunikat."""
        stan = wynik["stan"]
        if stan == "brak_pliku":
            utils.pokaz_komunikat(page, "Nie można odczytać wybranego pliku.", utils.KOLOR_STATUS["error"])
            return
        if stan == "odmowa":
            utils.pokaz_ostrzezenie(page, "Kopia z nowszej wersji aplikacji", wynik["powod"])
            return
        if stan != "ok":
            if wynik.get("przywrocono"):
                app_state.auto_id = None
                utils.przejdz(page, "/")
            if stan == "blad_bazy":
                utils.pokaz_komunikat(page, "Wybrany plik nie jest poprawną bazą danych SQLite. Przywrócono poprzednią bazę.", utils.KOLOR_STATUS["error"])
            else:
                utils.pokaz_komunikat(page, f"Błąd importu: {wynik['blad']}. Przywrócono poprzednią bazę.", utils.KOLOR_STATUS["error"])
            return

        app_state.auto_id = None
        app_state.wybrane_zadanie_id = None
        app_state.wybrane_zadanie_nazwa = ""
        db.zainicjuj_domyslne_auto(app_state)

        kolor_biezacy = db.pobierz_kolor_auta(app_state.auto_id)
        # Import podmienił całą bazę, więc razem z kolorem mógł się zmienić
        # także przełącznik czystej czerni — czyścimy jego pamięć podręczną.
        utils.odswiez_cache_czerni()
        utils.zastosuj_motywy(page, kolor_biezacy)
        zastosuj_tryb_motywu()
        page.update()
        kolor_motywu_zastosowany["nazwa"] = kolor_biezacy
        kolor_motywu_zastosowany["auto_id"] = app_state.auto_id

        utils.przejdz(page, "/")
        komunikat = "Pomyślnie wczytano bazę! Stara zapisana jako .bak"
        if wynik["naprawione"]:
            komunikat += (f" Dopasowano do tego urządzenia "
                          f"{db.liczba_z_odmiana(wynik['naprawione'], 'załącznik', 'załączniki', 'załączników')}.")
        if wynik["brakujace"]:
            komunikat += (f" Uwaga: w archiwum brakuje "
                          f"{db.liczba_z_odmiana(wynik['brakujace'], 'załącznika', 'załączników', 'załączników')}.")
        utils.pokaz_komunikat(page, komunikat)

    async def _wczytaj_kopie(sciezka, okno_ladowania=None):
        """Import w wątku, ekran po nim w pętli; `okno_ladowania` — napis okna na czas pracy na plikach."""
        dlg = utils.pokaz_ladowanie(page, okno_ladowania) if okno_ladowania else None
        try:
            wynik = await asyncio.to_thread(wykonaj_import, sciezka)
        finally:
            utils.ukryj_ladowanie(page, dlg)
        try:
            _po_imporcie(wynik)
        except Exception:
            log.polkniety("ekran po wczytaniu kopii")

    def zapytaj_o_import(sciezka):
        """Podgląd kopii i pytanie „wczytać?” — dopiero po „Wczytaj” rusza
        wykonaj_import, który nadpisuje bazę (utils/kopie.py). Tą drogą idą
        oba wybierania pliku; „Wczytaj” z listy kopii w Ustawieniach pyta tak
        samo (views/settings_view.py). Plik pojazdu idzie do okna wczytania auta."""
        if db.rodzaj_archiwum(sciezka) == "pojazd":
            utils.zapytaj_o_wczytanie_pojazdu(page, app_state, sciezka)
            return

        async def _wczytaj():
            await _wczytaj_kopie(sciezka)

        utils.zapytaj_o_wczytanie_kopii(page, sciezka, lambda: page.run_task(_wczytaj))

    # Okno wczytania pojazdu oddaje tu kopię bazy wybraną zamiast pliku pojazdu.
    page.zapytaj_o_import = zapytaj_o_import

    # Flet 1.0: wybór i zapis pliku tylko przez `await` (on_result FilePickera obsługuje
    # wyłącznie akcje klienta, nie pick_files/save_file).
    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    zalacznik_picker = ft.FilePicker()
    page.services.append(zalacznik_picker)
    page.zalacznik_picker = zalacznik_picker

    share_service = ft.Share()
    page.services.append(share_service)
    page.share_service = share_service  # widoki udostępniają nim pliki (np. podgląd PDF)

    page.haptyka = ft.HapticFeedback()  # utils.wibracja
    page.services.append(page.haptyka)

    def _na_telefonie():
        # page.platform to enum PagePlatform — porównanie z napisem „android” nigdy nie trafiało.
        return getattr(page, "platform", None) in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)

    async def eksportuj_baze(e=None):
        dlg_ladowania = utils.pokaz_ladowanie(page, "Przygotowywanie kopii zapasowej...")

        def _schowaj_ladowanie():
            nonlocal dlg_ladowania
            if dlg_ladowania is not None:
                utils.ukryj_ladowanie(page, dlg_ladowania)
                dlg_ladowania = None

        try:
            if _na_telefonie() and share_service is not None:
                try:
                    sciezka_zip = await asyncio.to_thread(_zapisz_tymczasowy_zip)
                    _schowaj_ladowanie()
                    res = await share_service.share_files([ft.ShareFile.from_path(sciezka_zip)])
                    # Liczy się tylko arkusz, w którym wybrano aplikację (Dysk,
                    # Gmail, Pliki) — zamknięty bez wyboru niczego nie zapisał.
                    if utils.czy_udostepniono(res):
                        _zanotuj_kopie_reczna()
                    return
                except Exception:
                    log.polkniety("udostępnianie kopii zapasowej przez system")

            zip_bytes = await asyncio.to_thread(_przygotuj_zip_eksportu)
            _schowaj_ladowanie()

            if await file_picker.save_file(file_name="kopia_baza.zip", src_bytes=zip_bytes):
                _zanotuj_kopie_reczna()
                utils.pokaz_komunikat(page, "Zapisano pomyślnie!", utils.KOLOR_STATUS["ok"])
        except Exception as ex:
            utils.pokaz_komunikat(page, f"Błąd otwierania menedżera: {ex}", utils.KOLOR_STATUS["error"])
        finally:
            _schowaj_ladowanie()

    async def _zapisz_bajty_pliku(nazwa_pliku, dane_bytes):
        """Uniwersalny zapis/udostępnienie gotowych bajtów pliku (eksport CSV/PDF, grafika
        roku, kalendarz). True, gdy plik dotarł: wybrana aplikacja w „Udostępnij” albo zapis."""
        if _na_telefonie() and share_service is not None:
            try:
                sciezka_tmp = os.path.join(tempfile.gettempdir(), nazwa_pliku)
                with open(sciezka_tmp, "wb") as f:
                    f.write(dane_bytes)
                wynik = await share_service.share_files([ft.ShareFile.from_path(sciezka_tmp)])
                return utils.czy_udostepniono(wynik)
            except Exception:
                log.polkniety(f"udostępnianie pliku {nazwa_pliku} przez system")

        try:
            if await file_picker.save_file(file_name=nazwa_pliku, src_bytes=dane_bytes):
                utils.pokaz_komunikat(page, "Wyeksportowano pomyślnie!", utils.KOLOR_STATUS["ok"])
                return True
        except Exception as ex:
            utils.pokaz_komunikat(page, f"Błąd otwierania menedżera: {ex}", utils.KOLOR_STATUS["error"])
        return False

    # Widoki generujące własne pliki (np. grafika „Rok w pigułce”) korzystają
    # z TEGO SAMEGO mechanizmu zapisu, co eksport danych — łącznie z udostępnianiem
    # na telefonie. Wystawiamy go na page, tak jak zalacznik_picker i share_service.
    page.zapisz_bajty_pliku = _zapisz_bajty_pliku

    def _bezpieczna_nazwa_pliku(tekst):
        return utils.bezpieczna_nazwa_pliku(tekst)

    async def eksportuj_dane_zaawansowane(auto_id, auto_nazwa, kategorie, od_d, do_d, opis_okresu, format_pliku, dolacz_podsumowanie, dolacz_paszport=False, po_zakonczeniu=None):
        try:
            dane = await asyncio.to_thread(db.pobierz_dane_eksportu, auto_id, kategorie, od_d, do_d)
            nazwa_bazowa = _bezpieczna_nazwa_pliku(auto_nazwa)

            if format_pliku == "pdf":
                podsumowanie = None
                if dolacz_podsumowanie:
                    podsumowanie = await asyncio.to_thread(db.oblicz_podsumowanie_okresu, auto_id, od_d, do_d)

                dane_paszportu = {}
                if dolacz_paszport:
                    dane_paszportu = await asyncio.to_thread(db.pobierz_dane_paszportu, auto_id)

                try:
                    dane_pliku = await asyncio.to_thread(
                        db.generuj_pdf_raportu, auto_nazwa, dane, opis_okresu, podsumowanie,
                        dolacz_paszport, **dane_paszportu
                    )
                except RuntimeError as ex:
                    utils.pokaz_komunikat(page, str(ex), utils.KOLOR_STATUS["error"])
                    return
                nazwa_pliku = f"paszport_{nazwa_bazowa}.pdf" if dolacz_paszport else f"raport_{nazwa_bazowa}.pdf"
            else:
                dane_pliku, rozszerzenie = await asyncio.to_thread(db.generuj_eksport_csv, dane)
                nazwa_pliku = f"eksport_{nazwa_bazowa}.{rozszerzenie}"

            await _zapisz_bajty_pliku(nazwa_pliku, dane_pliku)
        except Exception as ex:
            utils.pokaz_komunikat(page, f"Błąd eksportu: {ex}", utils.KOLOR_STATUS["error"])
        finally:
            if po_zakonczeniu:
                po_zakonczeniu()

    async def wczytaj_kopie_z_folderu(sciezka):
        """„Wczytaj” z listy kopii w Ustawieniach — ta sama droga co plik wybrany
        ręcznie: sprawdzenie wersji schematu, kopia bezpieczeństwa (.bak)
        i przywrócenie poprzedniej bazy, gdy coś pójdzie nie tak."""
        if db.kopia_w_toku():
            utils.pokaz_komunikat(page, "Właśnie zapisuje się kopia zapasowa — spróbuj za chwilę.",
                                  utils.KOLOR_STATUS["warning"])
            return
        await _wczytaj_kopie(sciezka, "Wczytywanie kopii zapasowej...")

    page.wczytaj_kopie = wczytaj_kopie_z_folderu

    async def importuj_baze(e=None):
        try:
            files = await file_picker.pick_files(file_type=ft.FilePickerFileType.ANY)
            if files:
                zapytaj_o_import(files[0].path)
        except Exception as ex:
            utils.pokaz_komunikat(page, f"Błąd otwierania menedżera: {ex}", utils.KOLOR_STATUS["error"])

    def przelacz_tryb(e=None):
        obecny = db.pobierz_tryb_motywu()
        nowy = db.KOLEJNOSC_TRYBOW_MOTYWU[
            (db.KOLEJNOSC_TRYBOW_MOTYWU.index(obecny) + 1) % len(db.KOLEJNOSC_TRYBOW_MOTYWU)
        ]
        db.zapisz_tryb_motywu(nowy)
        utils.zastosuj_motywy(page, db.pobierz_kolor_auta(app_state.auto_id))
        zastosuj_tryb_motywu()
        utils.przejdz(page, page.route)

    # ---- SYSTEM ROUTINGU ----
    def _ekran_powrotu(trasa):
        """Trasa ekranu na wierzchu przed przebudową — tam wróci formularz otwarty pod `trasa`
        (utils.powrot_formularza). Przebudowa formularza pod tym samym adresem zostawia zapamiętany
        ekran; z innego formularza nie wraca się do niego (None — powrót formularza jak dotąd)."""
        wierzch = page.views[-1] if page.views else None
        if utils.jest_formularzem(wierzch):
            return pamiec_powrotu["powrot"] if pamiec_powrotu["trasa"] == trasa else None
        pamiec_powrotu["trasa"], pamiec_powrotu["powrot"] = trasa, getattr(wierzch, "route", None) or None
        return pamiec_powrotu["powrot"]

    def trasa_zmieniona(e):
        db.zainicjuj_domyslne_auto(app_state)

        # Motyw przebudowujemy TYLKO przy faktycznej zmianie koloru (pojazd może mieć
        # własny, db.pobierz_kolor_auta). Porównanie z kolorem wgranym w page.theme —
        # podgląd palety w Ustawieniach zmienia motyw poza routerem, a wyjście bez
        # zapisu musi go cofnąć.
        kolor_biezacy = db.pobierz_kolor_auta(app_state.auto_id)
        if (kolor_biezacy != kolor_motywu_zastosowany["nazwa"]
                or kolor_biezacy != utils.ostatni_zastosowany_motyw()
                or app_state.auto_id != kolor_motywu_zastosowany["auto_id"]):
            utils.zastosuj_motywy(page, kolor_biezacy)
            kolor_motywu_zastosowany["nazwa"] = kolor_biezacy
            kolor_motywu_zastosowany["auto_id"] = app_state.auto_id

        # Zapamiętujemy, gdzie użytkownik jest, żeby następne uruchomienie
        # otworzyło się dokładnie tu, a nie na pierwszym aucie i Serwisie.
        if (app_state.auto_id, app_state.zakladka) != (ostatnia_pozycja_zapisana["auto_id"], ostatnia_pozycja_zapisana["zakladka"]):
            # Zmiana POJAZDU kasuje zapamiętane pozycje przewijania: to samo
            # miejsce na liście, ale zupełnie inne wpisy — powrót na dwa
            # tysiące pikseli w dół nie znaczyłby już nic.
            if app_state.auto_id != ostatnia_pozycja_zapisana["auto_id"]:
                utils.zapomnij_pozycje(app_state)
            db.zapamietaj_ostatnia_pozycje(app_state.auto_id, app_state.zakladka)
            ostatnia_pozycja_zapisana["auto_id"] = app_state.auto_id
            ostatnia_pozycja_zapisana["zakladka"] = app_state.zakladka

        trasa = page.route
        # Okruszek do logu. Sam błąd mówi CO padło; dopiero ostatnie kilka
        # ekranów mówi, co użytkownik przy tym robił — a to jest ta połowa
        # zgłoszenia, której nikt nigdy nie pamięta. Ostatni idzie też do znacznika awarii.
        log.ekran(trasa)
        segmenty = [s for s in trasa.split("/") if s != ""]

        # Adres z wybraną podzakładką (dzwonek, wyszukiwarka, obserwacje, kondycja): stan idzie
        # do AppState, adres wraca do ekranu — odświeżenie nie cofa ręcznie zmienionej podzakładki.
        podzakladka = PODZAKLADKI_Z_ADRESU.get(tuple(segmenty)) if len(segmenty) == 2 else None
        if podzakladka:
            setattr(app_state, podzakladka[0], podzakladka[1])
            trasa = page.route = f"/{segmenty[0]}"
            segmenty = segmenty[:1]

        # Historia „ostatnio używanych ekranów” zapisuje się TUTAJ, w jednym
        # miejscu — niezależnie od tego, czy ekran otwarto z menu bocznego,
        # ze skrótu na kokpicie, czy z odnośnika wewnątrz innego ekranu.
        utils.zanotuj_ekran_dla_trasy(app_state, segmenty)

        # Rola przy tym pojeździe decyduje, czy formularz w ogóle ma prawo się
        # otworzyć. Sprawdzamy PRZED zbudowaniem widoków — inaczej użytkownik
        # zobaczyłby ekran, wypełnił go i dopiero przy zapisie dowiedział się,
        # że nie wolno.
        wolno, powod_odmowy = _wolno_wejsc(app_state.auto_id, segmenty)
        if not wolno:
            utils.pokaz_komunikat(page, powod_odmowy, utils.KOLOR_STATUS["warning"])
            if page.route != "/":
                utils.przejdz(page, "/")
                return
            segmenty = []

        # Kłódka Premium (tylko wersja ze Sklepu Play): drugie własne auto zamiast formularza
        # pokazuje ekran Premium. Wszystkie przyciski „Dodaj pojazd” idą przez ten adres
        # (i „Pierwsze auto” z powitania, gdyby trafiło tu przy aucie w garażu).
        if segmenty[:2] in (["auto", "nowy"], ["auto", "pierwsze"]) and not db.wolno_dodac_pojazd():
            utils.pokaz_premium(page, "pojazd")
            return

        app_state.powrot_formularza = _ekran_powrotu(trasa)
        page.views.clear()
        page.views.append(MainView(page, app_state, eksportuj_baze, importuj_baze, przelacz_tryb))

        if not segmenty:
            pass
        elif segmenty[0] == "auto" and len(segmenty) >= 2 and segmenty[1] == "nowy":
            page.views.append(FormularzAutoView(page, app_state, None))
        elif segmenty[0] == "auto" and len(segmenty) >= 2 and segmenty[1] == "pierwsze":
            # Trzy kroki z powitania pustego garażu (N-17); plik z „Mam dane z Fuelio” w app_state.
            page.views.append(PierwszeAutoView(page, app_state))
        elif segmenty[0] == "auto" and len(segmenty) >= 3 and segmenty[1] == "edytuj":
            page.views.append(FormularzAutoView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "historia" and len(segmenty) >= 2:
            page.views.append(HistoriaView(page, app_state, utils.parsuj_int(segmenty[1], None)))
        elif segmenty[0] == "wizyty":
            # Wizyta ze szkicu paragonu wraca do kolejki, nie na listę wizyt.
            szkic_id = utils.szkic_z_trasy(segmenty)
            page.views.append(DoWpisaniaView(page, app_state) if szkic_id else WizytyZbiorczeView(page, app_state))
            if len(segmenty) >= 2 and segmenty[1] == "nowa":
                page.views.append(FormularzWizytyView(page, app_state, None, szkic_id=szkic_id))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                page.views.append(FormularzWizytyView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "tankowanie" and len(segmenty) >= 2 and segmenty[1] == "nowe":
            szkic_id = utils.szkic_z_trasy(segmenty)
            if szkic_id:
                page.views.append(DoWpisaniaView(page, app_state))
            page.views.append(FormularzTankowanieView(page, app_state, None, szkic_id=szkic_id))
        elif segmenty[0] == "tankowanie" and len(segmenty) >= 3 and segmenty[1] == "edytuj":
            page.views.append(FormularzTankowanieView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "inne" and len(segmenty) >= 2 and segmenty[1] == "nowy":
            szkic_id = utils.szkic_z_trasy(segmenty)
            if szkic_id:
                page.views.append(DoWpisaniaView(page, app_state))
            page.views.append(FormularzInneView(page, app_state, None, szkic_id=szkic_id))
        elif segmenty[0] == "inne" and len(segmenty) >= 3 and segmenty[1] == "edytuj":
            page.views.append(FormularzInneView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "wpis":
            if len(segmenty) >= 3 and segmenty[1] == "nowy":
                z_id = utils.parsuj_int(segmenty[2], None)
                # Wymiana z pozycji Do zrobienia (/wpis/nowy/<z>/do-zrobienia/<p>) ma pod spodem listę,
                # ze szkicu (/wpis/nowy/<z>/szkic/<s>) — kolejkę „Do wpisania”.
                pozycja_id = utils.pozycja_z_trasy(segmenty)
                szkic_id = utils.szkic_z_trasy(segmenty)
                if pozycja_id:
                    page.views.append(DoZrobieniaView(page, app_state))
                elif szkic_id:
                    page.views.append(DoWpisaniaView(page, app_state))
                elif z_id:
                    page.views.append(HistoriaView(page, app_state, z_id))
                page.views.append(FormularzWpisView(page, app_state, None, z_id, pozycja_id=pozycja_id, szkic_id=szkic_id))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                h_id = utils.parsuj_int(segmenty[2], None)
                z_id_nadrzedny = None
                if h_id:
                    with db.polacz_baze() as conn:
                        c = conn.cursor()
                        c.execute("SELECT zadanie_id FROM historia WHERE id=?", (h_id,))
                        w = c.fetchone()
                        z_id_nadrzedny = w[0] if w else None
                if z_id_nadrzedny:
                    page.views.append(HistoriaView(page, app_state, z_id_nadrzedny))
                page.views.append(FormularzWpisView(page, app_state, h_id, None))
        elif segmenty[0] == "interwal" and len(segmenty) >= 2:
            page.views.append(FormularzInterwalView(page, app_state, utils.parsuj_int(segmenty[1], None)))
        elif segmenty[0] == "zadanie" and len(segmenty) >= 2 and segmenty[1] == "nowy":
            pozycja_id = utils.pozycja_z_trasy(segmenty)  # /zadanie/nowy/do-zrobienia/<p>
            szkic_id = utils.szkic_z_trasy(segmenty)  # /zadanie/nowy/szkic/<s>
            if pozycja_id:
                page.views.append(DoZrobieniaView(page, app_state))
            elif szkic_id:
                page.views.append(DoWpisaniaView(page, app_state))
            page.views.append(FormularzZadanieView(page, app_state, None, pozycja_id=pozycja_id, szkic_id=szkic_id))
        elif segmenty[0] == "zadanie" and len(segmenty) >= 3 and segmenty[1] == "edytuj":
            page.views.append(FormularzZadanieView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "magazyn":
            page.views.append(MagazynView(page, app_state))
            if len(segmenty) >= 3 and segmenty[1] == "opony" and segmenty[2] == "nowy":
                page.views.append(FormularzOponyView(page, app_state, None))
            elif len(segmenty) >= 4 and segmenty[1] == "opony" and segmenty[2] == "edytuj":
                page.views.append(FormularzOponyView(page, app_state, utils.parsuj_int(segmenty[3], None)))
            elif len(segmenty) >= 5 and segmenty[1] == "opony" and segmenty[2] == "pomiar" and segmenty[3] == "edytuj":
                pomiar = db.pobierz_pomiar(utils.parsuj_int(segmenty[4], None)) or {}
                if pomiar:
                    page.views.append(KompletOponView(page, app_state, pomiar["zestaw_id"]))
                page.views.append(FormularzPomiaruView(page, app_state, None, utils.parsuj_int(segmenty[4], None)))
            elif len(segmenty) >= 3 and segmenty[1] == "opony" and segmenty[2].isdigit():
                # Ekran kompletu leży NA magazynie, formularz pomiaru — na ekranie kompletu.
                zestaw_id = int(segmenty[2])
                page.views.append(KompletOponView(page, app_state, zestaw_id))
                if len(segmenty) >= 4 and segmenty[3] == "pomiar":
                    page.views.append(FormularzPomiaruView(page, app_state, zestaw_id))
            elif len(segmenty) >= 3 and segmenty[1] == "czesci" and segmenty[2] == "nowa":
                page.views.append(FormularzCzesciView(page, app_state, None))
            elif len(segmenty) >= 4 and segmenty[1] == "czesci" and segmenty[2] == "edytuj":
                page.views.append(FormularzCzesciView(page, app_state, utils.parsuj_int(segmenty[3], None)))
        elif segmenty[0] == "karoseria":
            page.views.append(KaroseriaView(page, app_state))
            if len(segmenty) >= 2 and segmenty[1] == "nowe":
                page.views.append(FormularzZdjecieKaroseriiView(page, app_state, None))
            elif len(segmenty) >= 2 and segmenty[1] == "obchod":
                page.views.append(ObchodKaroseriiView(page, app_state))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                page.views.append(FormularzZdjecieKaroseriiView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "ustawienia":
            page.views.append(UstawieniaView(page, app_state))
        elif segmenty[0] == "kosz":
            page.views.append(KoszView(page, app_state))
        elif segmenty[0] == "archiwum":
            page.views.append(ArchiwumView(page, app_state))
        elif segmenty[0] == "porownanie":
            page.views.append(PorownanieView(page, app_state))
        elif segmenty[0] == "wspoldzielenie":
            page.views.append(WspoldzielenieView(page, app_state))
        elif segmenty[0] == sync.TRASA_DOLACZENIA:
            # Link zaproszenia carsapp://app/dolacz/<KOD> — kod QR zeskanowany
            # aparatem albo link z SMS-a. Flet podaje samą ścieżkę (/dolacz/<KOD>),
            # na zimnym starcie jako pierwszą trasę. Ekran tylko wpisuje kod:
            # dołącza dopiero dotknięcie „Dołącz”, nigdy sam link.
            page.views.append(WspoldzielenieView(
                page, app_state,
                kod_zaproszenia=sync.kod_z_zaproszenia(segmenty[1]) if len(segmenty) > 1 else "",
            ))
        elif segmenty[0] == "podzial":
            page.views.append(PodzialKosztowView(page, app_state))
        elif segmenty[0] == "przebieg":
            page.views.append(OdczytyPrzebieguView(page, app_state))
        elif segmenty[0] == "eksport":
            page.views.append(EksportView(page, app_state, eksportuj_dane_zaawansowane))
        elif segmenty[0] == "import":
            page.views.append(ImportCSVView(page, app_state))
        elif segmenty[0] == "pojazd":
            page.views.append(PojazdView(page, app_state))
        elif segmenty[0] == "ile-zostalo":
            page.views.append(OdliczaniaView(page, app_state))
        elif segmenty[0] == "co-przede-mna":
            page.views.append(PrzyszloscView(page, app_state))
        elif segmenty[0] == "zdrowie-danych":
            page.views.append(ZdrowieDanychView(page, app_state))
        elif segmenty[0] == "flota":
            page.views.append(FlotaView(page, app_state))
        elif segmenty[0] == "do-wpisania":
            page.views.append(DoWpisaniaView(page, app_state))
        elif segmenty[0] == "paragon":
            page.views.append(MigawkaView(page, app_state))
        elif segmenty[0] == "warsztaty":
            page.views.append(WarsztatyView(page, app_state))
        elif segmenty[0] == "budzet":
            page.views.append(BudzetView(page, app_state))
        elif segmenty[0] == "dokumenty":
            # Skarbiec dokumentów (N-05). Formularz leży NA liście, więc „wstecz” wraca do niej.
            page.views.append(DokumentyView(page, app_state))
            if len(segmenty) >= 2 and segmenty[1] == "nowy":
                page.views.append(FormularzDokumentuView(
                    page, app_state, None, rodzaj=segmenty[2] if len(segmenty) >= 3 else None))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                page.views.append(FormularzDokumentuView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "dolewki":
            # Dolewki płynów (N-12): /dolewki[/<płyn>]; formularz (/dolewki/nowa[/<płyn>], /dolewki/edytuj/<id>)
            # leży NA liście płynu, więc „wstecz” wraca do niej.
            drugi = segmenty[1] if len(segmenty) > 1 else ""
            trzeci = segmenty[2] if len(segmenty) > 2 else None
            if drugi in ("nowa", "nowy", "nowe"):
                page.views.append(DolewkiView(page, app_state, trzeci))
                page.views.append(FormularzDolewkiView(page, app_state, None, plyn=trzeci))
            elif drugi == "edytuj" and trzeci:
                wpis = db.pobierz_dolewke(utils.parsuj_int(trzeci, None))
                page.views.append(DolewkiView(page, app_state, wpis["plyn"] if wpis else None))
                page.views.append(FormularzDolewkiView(page, app_state, utils.parsuj_int(trzeci, None)))
            else:
                page.views.append(DolewkiView(page, app_state, drugi or None))
        elif segmenty[0] == "raty":
            # Leasing i kredyt (M-22). Formularz umowy leży NA harmonogramie, więc
            # strzałka w pasku i systemowe „wstecz” wracają do listy umów.
            page.views.append(RatyView(page, app_state))
            if len(segmenty) >= 2 and segmenty[1] == "nowa":
                page.views.append(FormularzRatyView(page, app_state, None))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                page.views.append(FormularzRatyView(page, app_state, utils.parsuj_int(segmenty[2], None)))
        elif segmenty[0] == "rok":
            # /rok albo /rok/2025 — rok w adresie, żeby powrót z podglądu wracał
            # do tego samego podsumowania, a nie zawsze do bieżącego roku.
            rok_trasy = utils.parsuj_int(segmenty[1], None) if len(segmenty) >= 2 else None
            page.views.append(RokWPigulceView(page, app_state, rok_trasy))
            # /rok/2025/7 — miesiąc otwarty dotknięciem słupka leży NA roku, więc
            # strzałka w pasku i systemowe „wstecz” wracają do roku.
            if len(segmenty) >= 3:
                page.views.append(MiesiacWPigulceView(
                    page, app_state, rok_trasy, utils.parsuj_int(segmenty[2], None), z_roku=True
                ))
        elif segmenty[0] == "miesiac":
            # /miesiac albo /miesiac/2026/9 — z szuflady i wyszukiwarki.
            page.views.append(MiesiacWPigulceView(
                page, app_state,
                utils.parsuj_int(segmenty[1], None) if len(segmenty) >= 2 else None,
                utils.parsuj_int(segmenty[2], None) if len(segmenty) >= 3 else None,
            ))
        elif segmenty[0] == "wykres":
            # /wykres/<klucz> — jeden wykres Analizy na ekranie głównym; „wstecz” wraca do spisu.
            page.views.append(WykresView(page, app_state, segmenty[1] if len(segmenty) >= 2 else None))
        elif segmenty[0] == "kalkulator":
            page.views.append(KalkulatorTrasyView(page, app_state))
            # /kalkulator/ewidencja/<metry w jedną stronę>/<0|1>/<id trasy albo 0> —
            # „Dodaj do ewidencji” pod wynikiem: formularz przejazdu leży NA
            # kalkulatorze, więc „wstecz” wraca do policzonej trasy.
            if len(segmenty) >= 4 and segmenty[1] == "ewidencja":
                km = utils.parsuj_int(segmenty[2], 0) / 1000
                szablon = utils.parsuj_int(segmenty[4], 0) if len(segmenty) >= 5 else 0
                page.views.append(FormularzPrzejazduView(
                    page, app_state, None,
                    zrodlo={"kalkulator": (km, segmenty[3] == "1", szablon or None)}, powrot_do="/kalkulator",
                ))
        elif segmenty[0] == "ewidencja":
            # Ewidencja przebiegu (N-01): /ewidencja, /ewidencja/2026/10; formularz
            # przejazdu leży NA miesiącu, którego dotyczy (nowy — na bieżącym albo
            # na dniu z adresu), więc „wstecz” wraca do tego miesiąca.
            drugi = segmenty[1] if len(segmenty) > 1 else ""
            trzeci = segmenty[2] if len(segmenty) > 2 else ""
            rok_trasy = miesiac_trasy = None
            formularz = None
            if drugi in ("nowy", "nowa", "nowe"):
                zrodlo = {}
                if trzeci == "dzien" and len(segmenty) > 3:
                    zrodlo["dzien"] = segmenty[3]
                elif trzeci == "szablon" and len(segmenty) > 3:
                    zrodlo["szablon"] = utils.parsuj_int(segmenty[3], None)
                formularz = (None, zrodlo)
            elif drugi in ("edytuj", "powtorz", "powrot") and trzeci:
                przejazd_id = utils.parsuj_int(trzeci, None)
                if drugi == "edytuj":
                    formularz = (przejazd_id, {})
                else:
                    formularz = (None, {drugi: przejazd_id})
                if drugi != "powtorz":
                    zrodlowy = db.pobierz_przejazd(przejazd_id)
                    if zrodlowy and zrodlowy["data_obj"]:
                        rok_trasy, miesiac_trasy = zrodlowy["data_obj"].year, zrodlowy["data_obj"].month
            elif drugi and trzeci:
                rok_trasy, miesiac_trasy = utils.parsuj_int(drugi, None), utils.parsuj_int(trzeci, None)
            if formularz and formularz[1].get("dzien"):
                czesci = str(formularz[1]["dzien"]).split(".")  # DD.MM.RRRR
                if len(czesci) == 3:
                    rok_trasy, miesiac_trasy = utils.parsuj_int(czesci[2], None), utils.parsuj_int(czesci[1], None)
            page.views.append(EwidencjaPrzebieguView(page, app_state, rok_trasy, miesiac_trasy))
            if formularz:
                page.views.append(FormularzPrzejazduView(page, app_state, formularz[0], zrodlo=formularz[1]))
        elif segmenty[0] == "co-nowego":
            # „Pokaż” przy nowości znika tam, gdzie router i tak by nie wpuścił —
            # tę samą decyzję podajemy ekranowi wprost, zamiast ją powielać.
            page.views.append(CoNowegoView(
                page, app_state,
                wolno_wejsc=lambda trasa: _wolno_wejsc(app_state.auto_id, [s for s in trasa.split("/") if s])[0],
            ))
        elif segmenty[0] == "polityka":
            page.views.append(PolitykaView(page, app_state))
        elif segmenty[0] == "licencje":
            # Tekst licencji stoi NA spisie — systemowe „wstecz” wraca do spisu, nie na kokpit.
            page.views.append(LicencjeView(page, app_state))
            if len(segmenty) > 1:
                page.views.append(LicencjeView(page, app_state, segmenty[1]))
        elif segmenty[0] == "premium":
            page.views.append(PremiumView(page, app_state, segmenty[1] if len(segmenty) > 1 else None))
        elif segmenty[0] == "timeline":
            page.views.append(TimelineView(page, app_state))
        elif segmenty[0] == "szukaj":
            # /szukaj/wyniki — powrót z otwartego wyniku: ta sama fraza i wyniki (app_state.fraza_powrotu).
            page.views.append(SzukajView(page, app_state, wyniki=segmenty[1:2] == ["wyniki"]))
        elif segmenty[0] == "do-zrobienia":
            # Z dziennika życia auta: wykonane zadanie otwiera podzakładkę Wykonane.
            if len(segmenty) >= 2 and segmenty[1] == "wykonane":
                app_state.do_zrobienia_podzakladka = 2
            # Pozycja planowana z karty podzespołu (/do-zrobienia/nowe/podzespol/<id>) wraca do Serwisu.
            zadanie_id = utils.parsuj_int(segmenty[3], None) \
                if len(segmenty) >= 4 and segmenty[1] == "nowe" and segmenty[2] == "podzespol" else None
            if not zadanie_id:
                page.views.append(DoZrobieniaView(page, app_state))
            if len(segmenty) >= 2 and segmenty[1] == "nowe":
                page.views.append(FormularzDoZrobieniaView(page, app_state, None, zadanie_id=zadanie_id))
            elif len(segmenty) >= 3 and segmenty[1] == "edytuj":
                page.views.append(FormularzDoZrobieniaView(page, app_state, utils.parsuj_int(segmenty[2], None)))

        # Ekran zostaje tam, gdzie był: router przebudowuje CAŁY stos przy sortowaniu,
        # filtrze i akcji na wpisie, więc pozycję przewijania podpinamy tu, raz dla
        # wszystkich ekranów (utils.pozycja).
        for widok in page.views:
            utils.pamietaj_pozycje(page, app_state, utils.przewijana_kontrolka(widok),
                                   lambda w=widok: utils.klucz_ekranu(w, app_state))
            utils.pilnuj_gestu_wstecz(widok)

        # Baner reklamy pod listą albo statystyką na wierzchu (wersja ze sklepu bez Premium).
        utils.dolacz_baner(page)

        page.update()

    def widok_zamkniety(e):
        if len(page.views) > 1:
            page.views.pop()
            utils.przejdz(page, page.views[-1].route)

    page.on_route_change = trasa_zmieniona
    page.on_view_pop = widok_zamkniety

    async def _nadgon_kolejke_sync():
        try:
            await asyncio.to_thread(sync.przetworz_kolejke_sync, 10)
        except Exception:
            # Start aplikacji nigdy nie może się wywalić przez brak sieci — ale
            # od dziś zostaje po tym ślad, zamiast ciszy.
            log.polkniety("nadganianie kolejki synchronizacji przy starcie")
        # Po nadgonieniu zaległości dociągamy jeszcze cudze zmiany. Bez tego
        # ktoś, kto tylko OGLĄDA współdzielony pojazd — a przy roli „tylko
        # podgląd” to jedyne, co robi — nie zobaczyłby nic nowego, dopóki sam
        # czegoś nie kliknął.
        try:
            if db.czy_auto_synchronizacja():
                await utils.synchronizuj_cicho(page, app_state.auto_id)
        except Exception:
            log.polkniety("ciche dociąganie zmian przy starcie")
    page.run_task(_nadgon_kolejke_sync)

    async def _kopia_w_tle():
        """Automatyczna kopia (db/kopie.py), jeśli minęło N dni — w wątku w tle po
        pierwszym renderze. Kokpit odświeża się tylko, gdy zmienił się baner zaległej
        kopii."""
        try:
            przed = await asyncio.to_thread(db.stan_kopii_zapasowej)
            if not przed["nalezna"]:
                return
            with log.zmierz("kopia zapasowa"):
                wynik = await asyncio.to_thread(db.wykonaj_kopie)
            if wynik["pominieta"] or wynik["w_toku"]:
                return
            po = await asyncio.to_thread(db.stan_kopii_zapasowej)
            if po["zalegla"] != przed["zalegla"] and (page.route or "/") == "/":
                utils.odswiez_ekran(page)
        except Exception:
            log.polkniety("automatyczna kopia zapasowa")

    async def _porzadki_po_starcie():
        """Sprzątanie przeniesione z init_db() (kosz, odroczone załączniki, naprawa
        ścieżek): `run_task` rusza po pierwszym renderze, a samo sprzątanie idzie na
        osobny wątek."""
        try:
            with log.zmierz("porządki w tle"):
                naprawione, brakujace = await asyncio.to_thread(db.porzadki_startowe)
        except Exception:
            log.polkniety("porządki po starcie")
            naprawione = brakujace = 0

        # Naprawa ścieżek idzie raz w życiu instalacji, ale gdy coś dopasuje,
        # pierwszy render zdążył już narysować zdjęcia jako brakujące.
        if naprawione:
            log.zapisz(f"Naprawa ścieżek: dopasowano {naprawione} załączników, brakuje {brakujace}")
            utils.przejdz(page, page.route)

        # Kopia PO porządkach, nie obok nich: sprzątanie kosza kasuje pliki,
        # które kopia właśnie pakuje.
        await _kopia_w_tle()

    page.run_task(_porzadki_po_starcie)

    # Cykliczne dociąganie w tle plus jedno przy powrocie aplikacji z tła.
    try:
        utils.uruchom_auto_synchronizacje(page, app_state)
    except Exception:
        log.polkniety("uruchomienie automatycznej synchronizacji")

    # Powrót z tła też jest „startem” dla kopii zapasowej: Android rzadko
    # naprawdę zamyka aplikację, więc telefon, który tygodniami tylko ją chowa
    # i przywraca, nie doczekałby się kopii. Obsługa synchronizacji zostaje —
    # nasza idzie po niej.
    obsluga_stanu_aplikacji = getattr(page, "on_app_lifecycle_state_change", None)

    # Powiadomienia na telefonie: powrót z tła (zmiany z synchronizacji) i wyjście z aplikacji
    # (zmiany z tej wizyty) — ten sam plan nie idzie do telefonu drugi raz.
    async def _powiadomienia_po_powrocie():
        await utils.powiadomienia_w_tle(page, app_state)

    async def _powiadomienia_przy_wyjsciu():
        await utils.powiadomienia_w_tle(page, app_state, zapytaj=False)

    def _po_zmianie_stanu_aplikacji(e):
        if callable(obsluga_stanu_aplikacji):
            obsluga_stanu_aplikacji(e)
        stan = str(getattr(e, "state", "")).upper()
        try:
            if stan.endswith("RESUME"):
                page.run_task(_kopia_w_tle)
        except Exception:
            log.polkniety("kopia zapasowa po powrocie z tła")
        try:
            if stan.endswith("RESUME"):
                page.run_task(_powiadomienia_po_powrocie)
            elif stan.endswith("PAUSE"):
                page.run_task(_powiadomienia_przy_wyjsciu)
        except Exception:
            log.polkniety("powiadomienia przy zmianie stanu aplikacji")

    try:
        page.on_app_lifecycle_state_change = _po_zmianie_stanu_aplikacji
    except Exception:
        log.polkniety("podpięcie kopii zapasowej pod powrót z tła")

    # „Co nowego” raz po aktualizacji: pierwszym ekranem jest lista zmian nad
    # kokpitem, a „wstecz” prowadzi na kokpit. Próg „nowego” idzie do stanu,
    # bo ekran przy wejściu zapisuje wszystko jako widziane (db/nowosci.py).
    trasa_startowa = page.route or "/"
    if trasa_startowa == "/":
        try:
            if db.czy_pokazac_nowosci_po_starcie():
                app_state.nowosci_od = db.pobierz_widziana_wersje()
                trasa_startowa = "/co-nowego"
        except Exception:
            log.polkniety("sprawdzenie nowości po aktualizacji")

    with log.zmierz("pierwszy ekran"):
        utils.przejdz(page, trasa_startowa)

    # Wersja ze Sklepu Play: najpierw Sklep Play mówi, czy kupiono Premium (kupujący nie zobaczy
    # okna zgody ani banera), potem zgoda na reklamy i baner. Gdzie indziej obie od razu wracają.
    async def _premium_i_reklamy():
        try:
            await utils.sprawdz_premium_po_starcie(page)
        except Exception:
            log.polkniety("sprawdzenie Premium przy starcie")
        try:
            await utils.przygotuj_reklamy(page)
        except Exception:
            log.polkniety("przygotowanie reklam przy starcie")
    page.run_task(_premium_i_reklamy)

    # Powiadomienia na telefonie: usługa w kontekście strony (dotknięcie, które otworzyło aplikację,
    # przychodzi, gdy usługa wstanie), plan po pierwszym ekranie — przy starcie zawsze, bo
    # „Wymuś zatrzymanie” kasuje zaplanowane alarmy aplikacji.
    utils.przygotuj_powiadomienia(page, app_state)

    async def _powiadomienia_po_starcie():
        await utils.powiadomienia_w_tle(page, app_state, wymus=True)
    page.run_task(_powiadomienia_po_starcie)

    log.zapisz(f"=== Start gotowy: {log.podsumowanie_pomiarow()} ===")

ft.run(main)