"""Dzwonek, panel przypomnień i panel wydatków cyklicznych."""

import db
import flet as ft
import log
from datetime import datetime

from .stale import IKONY_PLYNOW, IKONY_UMOW_RAT, KOLOR_STATUS, RADIUS, formatuj_liczba
from .format import _odmiana_liczby, formatuj_dni, kolor_i_tekst_terminu, parsuj_float, parsuj_int, symbol_waluty
from .typografia import podpis
from .zgodnosc import ustaw_blad, ustaw_ikone
from .wyglad import dol_bezpieczny, tlo_stanu
from .dialogi import otworz_dialog, otworz_dno, pokaz_komunikat, potwierdz, przejdz, zamknij_dialog, zamknij_dno
from .formularze import pole_daty, pole_wyboru, styl_dropdown, styl_pola
from .magazyn import liczba_do_pola
from .sync_ui import odmowa_podgladu
from .pojazd import dialog_odczytu_przebiegu
from .komponenty import znacznik_wykonania
from .kopie import zrob_kopie_teraz
from .opony import kandydat_zmiany, okno_zmiany_opon


def opis_dzwonka(liczba, nowych):
    """Podpowiedź przy dzwonku: ile jest wszystkich, a ile z nich nowych — bo
    odznaka liczy już tylko te drugie."""
    if not liczba:
        return "Brak powiadomień"
    tekst = f"{liczba} {_odmiana_liczby(liczba, 'powiadomienie', 'powiadomienia', 'powiadomień')}"
    if nowych:
        tekst += f", w tym {nowych} {_odmiana_liczby(nowych, 'nowe', 'nowe', 'nowych')}"
    return tekst


def znacznik_nowego(page=None):
    """Pigułka „nowe” przy powiadomieniu, które zapaliło odznakę. Otwarcie panelu
    zapisuje wszystko jako widziane — bez tego znacznika nowa pozycja ginęłaby
    wśród tych, które użytkownik zna od tygodnia."""
    return ft.Container(
        padding=ft.Padding(6, 1, 6, 1), border_radius=RADIUS["pill"],
        bgcolor=tlo_stanu(page, "info"),
        content=ft.Text("nowe", size=10, weight="bold", color=KOLOR_STATUS["info"], no_wrap=True),
    )


# Wpis typu „opony” nie jest ani płatnością, ani gołym przypomnieniem — jego
# odhaczenie przestawia zamontowany komplet, więc i przycisk, i komunikat muszą
# mówić o czymś innym niż „Zapłacone”.
def etykieta_wykonania_cyklicznego(typ, czy_koszt):
    if typ == db.TYP_CYKLICZNY_OPONY:
        return "Zmieniono"
    return "Zapłacone" if czy_koszt else "Wykonano"


def ikona_wpisu_cyklicznego(typ, czy_koszt):
    if typ == db.TYP_CYKLICZNY_OPONY:
        return ft.Icons.TIRE_REPAIR
    if typ in IKONY_UMOW_RAT:
        return IKONY_UMOW_RAT[typ]
    return ft.Icons.AUTORENEW if czy_koszt else ft.Icons.NOTIFICATIONS_ACTIVE


def zmien_opony_z_przypomnienia(page: ft.Page, state, wydatek_id, po_zapisie=None):
    """„Zmieniono” przy przypomnieniu o sezonowej zmianie: okno zmiany z dniem, licznikiem i kosztem
    (kwota przypomnienia) dla kompletu z drugiego sezonu. False — nie ma czego założyć (termin przesunie
    zwykłe odhaczenie)."""
    kandydat = kandydat_zmiany(state.auto_id)
    if not kandydat:
        return False
    wpis = next((w for w in db.pobierz_przypomnienia_o_oponach(state.auto_id) if w[0] == wydatek_id), None)
    return okno_zmiany_opon(page, state, kandydat, przypomnienie_id=wydatek_id,
                            koszt=wpis[2] if wpis and wpis[2] else None, po_zapisie=po_zapisie) is not None


def komunikat_zmiany_opon(opony):
    """Zdanie opisujące, co się stało z kompletem opon. Osobno od reszty, bo tę
    samą informację pokazuje panel przypomnień i ekran Magazyn → Opony."""
    opony = opony or {}
    if opony.get("ok"):
        skad = f" (zdjęto: {opony['z'].lower()})" if opony.get("z") else ""
        opis = f" — {opony['opis_zestawu']}" if opony.get("opis_zestawu") else ""
        return f"Zamontowano opony {str(opony.get('na') or '').lower()}{opis}{skad}."
    if opony.get("powod") == "brak_zestawow":
        return "W magazynie nie ma żadnego zestawu opon do zamontowania."
    docelowy = str(opony.get("docelowy_sezon") or "").lower()
    return f"Nie zmieniono opon — brak wolnego zestawu ({docelowy}) w magazynie."


def komunikat_po_wykonaniu(wynik, czy_koszt=True):
    """Zdanie po odhaczeniu wpisu cyklicznego. Przy zmianie opon mówi, co stało się z
    DANYMI: „zamontowano zimowe” albo że termin przesunięto bez zmiany opon (brak
    drugiego kompletu)."""
    if not isinstance(wynik, dict):
        return "Zapisano płatność i przesunięto termin." if czy_koszt else "Oznaczono jako wykonane i przesunięto termin."

    czy_koszt = wynik.get("czy_koszt", czy_koszt)
    if db.czy_rata(wynik.get("typ")):
        return komunikat_platnosci_raty(wynik)
    if wynik.get("typ") != db.TYP_CYKLICZNY_OPONY:
        return "Zapisano płatność i przesunięto termin." if czy_koszt else "Oznaczono jako wykonane i przesunięto termin."

    opony = wynik.get("opony") or {}
    if opony.get("ok"):
        return komunikat_zmiany_opon(opony)
    return "Przesunięto termin. " + komunikat_zmiany_opon(opony)


def komunikat_platnosci_raty(wynik):
    """Zdanie po „Zapłacone” przy racie leasingu albo kredytu (db.zaplac_rate):
    KTÓRA płatność poszła i ile jeszcze zostało — albo że umowa jest spłacona."""
    platnosc = wynik.get("platnosc")
    if not platnosc:
        if not wynik.get("kompletna", True):
            return "Uzupełnij umowę — bez liczby rat i pierwszej raty nie ma czego zapłacić."
        return "Ta umowa jest już spłacona."
    if platnosc["rodzaj"] == db.PLATNOSC_WYKUP:
        co = "ratę balonową" if wynik.get("typ") == db.TYP_CYKLICZNY_KREDYT else "wykup"
    else:
        co = f"ratę {platnosc['numer']} z {wynik.get('liczba_rat')}"
    if wynik.get("zakonczona"):
        return f"Zapisano {co} — umowa spłacona."
    return f"Zapisano {co} • do spłaty {formatuj_liczba(wynik.get('do_splaty') or 0)} {symbol_waluty()}."


def pokaz_komunikat_wykonania(page: ft.Page, wynik, czy_koszt=True, po_cofnieciu=None):
    """Komunikat po odhaczeniu wpisu cyklicznego. Przy racie z „Cofnij”:
    płatność przesuwa harmonogram umowy i dopisuje koszt, więc przypadkowe
    dotknięcie nie może zostać na stałe. `po_cofnieciu` (bez argumentów)
    przebudowuje to, co pokazywało stan sprzed cofnięcia."""
    tekst = komunikat_po_wykonaniu(wynik, czy_koszt)
    cofniecie = wynik.get("cofnij") if isinstance(wynik, dict) else None
    if not cofniecie:
        pokaz_komunikat(page, tekst)
        return

    def cofnij(e):
        if db.cofnij_platnosc_raty(cofniecie):
            pokaz_komunikat(page, "Cofnięto płatność — rata znowu czeka na zapłatę.")
        else:
            pokaz_komunikat(page, "Nie cofnięto: w międzyczasie umowa się zmieniła.", KOLOR_STATUS["warning"])
        if po_cofnieciu:
            po_cofnieciu()

    snack = ft.SnackBar(ft.Text(str(tekst)), bgcolor=KOLOR_STATUS["ok"], action="Cofnij",
                        on_action=cofnij, duration=6000)
    if hasattr(page, "open"):
        page.open(snack)
    else:
        page.overlay.append(snack)
        snack.open = True
        page.update()


def przycisk_dzwonka(page: ft.Page, state) -> ft.Control:
    # „Widziane” liczy się osobno dla każdego powiadomienia (patrz
    # db.powiadomienia). Odznaka pokazuje TYLKO nowe albo pogorszone — pięć
    # znanych od tygodnia nie może zasłaniać szóstego, które przyszło dziś.
    powiadomienia = db.pobierz_powiadomienia(state.auto_id)
    liczba = len(powiadomienia)
    widziane = db.przytnij_widziane_powiadomienia(state.auto_id, powiadomienia)
    nowe = db.niewidziane_powiadomienia(powiadomienia, widziane)

    if not nowe:
        kolor_ikony = ft.Colors.ON_SURFACE
    elif any(p["status"] == "przeterminowane" for p in nowe):
        kolor_ikony = KOLOR_STATUS["critical"]
    else:
        kolor_ikony = KOLOR_STATUS["warning"]

    # Odznaka M3 na samej ikonie (nie w rogu przycisku); przycisk ma pełne 48 dp dotyku.
    znak = ft.Icon(
        ft.Icons.NOTIFICATIONS_ROUNDED if liczba else ft.Icons.NOTIFICATIONS_OUTLINED,
        color=kolor_ikony, size=22,
        badge=ft.Badge(label=str(len(nowe)) if len(nowe) < 10 else "9+",
                       bgcolor=KOLOR_STATUS["critical"], text_color=ft.Colors.WHITE) if nowe else None,
    )
    ikona = ft.IconButton(icon=znak, tooltip=opis_dzwonka(liczba, len(nowe)))

    def po_kliknieciu(e):
        # Samo zapamiętanie obejrzenia robi panel — dzięki temu działa też
        # wtedy, gdy otwiera się go z kafla „Termin” na kokpicie.
        znak.color = ft.Colors.ON_SURFACE
        znak.badge = None
        ikona.tooltip = opis_dzwonka(liczba, 0)
        page.update()
        pokaz_panel_powiadomien(page, state)

    ikona.on_click = po_kliknieciu if liczba else (lambda e: pokaz_panel_powiadomien(page, state))
    return ikona


def pokaz_panel_powiadomien(page: ft.Page, state):
    # Jak w panelu wydatków: podmieniamy TREŚĆ stałej kolumny, a nie cały
    # `bs.content` — inaczej odłożenie albo odhaczenie powiadomienia nie było
    # widać w już otwartym arkuszu.
    lista_pozycji = ft.Column([], tight=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    bs = ft.BottomSheet(ft.Container(
        padding=20, bgcolor=ft.Colors.SURFACE, content=lista_pozycji,
    ))

    # Klucze powiadomień, które były NOWE w chwili otwarcia panelu. Ustalane raz:
    # pierwsze odświeżenie zapisuje wszystko jako widziane, a znacznik „nowe” ma
    # zostać przy tych samych pozycjach także po odłożeniu czy „Zapłacone”.
    nowe_przy_otwarciu = None

    def idz_do(trasa):
        def handler(e):
            zamknij_dno(page, bs)
            przejdz(page, trasa)
        return handler

    def po_zmianie(wynik):
        # Zmiana opon z okna: lista panelu (obejrzenie) i ekran pod spodem — jak po „Zapłacone”.
        odswiez()
        przejdz(page, page.route)

    def zaplac_cykliczny(wydatek_id, czy_koszt=True, kafelek=None, typ=None):
        def handler(e):
            if odmowa_podgladu(page, state.auto_id):
                return
            if typ == db.TYP_CYKLICZNY_OPONY and zmien_opony_z_przypomnienia(page, state, wydatek_id, po_zmianie):
                return
            wynik = db.oznacz_zaplacony_wydatek_cykliczny(wydatek_id, state.auto_id)

            def po_cofnieciu():
                odswiez()
                przejdz(page, page.route)

            def dokoncz():
                pokaz_komunikat_wykonania(page, wynik, czy_koszt, po_cofnieciu=po_cofnieciu)
                # Najpierw lista (zapisuje obejrzenie), potem dzwonek w tle —
                # w odwrotnej kolejności odznaka zdążyłaby policzyć to, co
                # użytkownik ma właśnie przed oczami. Panel zostaje otwarty.
                odswiez()
                przejdz(page, page.route)

            if kafelek is None:
                dokoncz()
                return

            # Przycisk zamienia się w ptaszka, który „wskakuje” na swoje miejsce,
            # i dopiero po tej chwili lista się przebudowuje — inaczej wiersz
            # znikał w tej samej klatce, w której użytkownik go dotknął.
            pokaz_wykonanie(kafelek, znacznik_wykonania(
                page,
                etykieta_wykonania_cyklicznego(typ, czy_koszt),
                po_zakonczeniu=dokoncz,
            ))
            try:
                page.update()
            except Exception:
                pass
        return handler

    def wpisz_stan_licznika(kafelek):
        """Odczyt licznika wpisany wprost z panelu. Po zapisie przycisk zamienia
        się w ptaszka, a dopiero potem lista się przebudowuje i przypomnienie
        znika — tak samo jak po „Zapłacone”."""
        def handler(e):
            def po_zapisie():
                def dokoncz():
                    # Najpierw lista (zapisuje obejrzenie), potem ekran pod
                    # spodem — odświeża przebieg, kafle i dzwonek w tle.
                    odswiez()
                    przejdz(page, page.route)

                pokaz_wykonanie(kafelek, znacznik_wykonania(page, "Zapisano", po_zakonczeniu=dokoncz))
                try:
                    page.update()
                except Exception:
                    log.polkniety("ptaszek po odczycie licznika w panelu powiadomień")

            dialog_odczytu_przebiegu(page, state.auto_id, po_zapisie=po_zapisie)
        return handler

    def zrob_kopie_z_panelu(kafelek):
        """Kopia zapasowa wprost z panelu. Udana zamienia przycisk w ptaszka
        i dopiero potem przypomnienie znika — jak po odczycie licznika.
        Nieudana zostawia wiersz z nowym powodem, a okno mówi, co poszło nie tak."""
        def handler(e):
            def po_kopii(wynik):
                if not wynik["ok"]:
                    odswiez()
                    return

                def dokoncz():
                    odswiez()
                    przejdz(page, page.route)

                pokaz_wykonanie(kafelek, znacznik_wykonania(page, "Zapisano", po_zakonczeniu=dokoncz))
                try:
                    page.update()
                except Exception:
                    log.polkniety("ptaszek po kopii zapasowej w panelu powiadomień")

            zrob_kopie_teraz(page, po_zakonczeniu=po_kopii)
        return handler

    def odloz(powiadomienie, dni):
        """Wycisza JEDNO powiadomienie na wybraną liczbę dni. Nie oznacza niczego
        jako wykonane i nie rusza terminu — po prostu znika z listy do czasu."""
        # Pod kluczem drzemki, nie pod kluczem powiadomienia: przypomnienie
        # o liczniku zmienia 'klucz' z każdym okresem ciszy, a drzemka ma
        # trwać tyle dni, ile wybrano (patrz db.klucz_drzemki).
        db.odloz_powiadomienie(state.auto_id, db.klucz_drzemki(powiadomienie), dni, powiadomienie.get("tytul"))
        pokaz_komunikat(page, f"Odłożono „{powiadomienie['tytul']}” na {formatuj_dni(dni)}.")
        odswiez()
        przejdz(page, page.route)   # odświeża licznik przy dzwonku w tle

    def okno_wlasnej_liczby_dni(powiadomienie):
        e_dni = ft.TextField(label="Za ile dni przypomnieć?", value="14",
                             keyboard_type=ft.KeyboardType.NUMBER, **styl_pola())

        def zapisz(e):
            dni = parsuj_int(e_dni.value, 0)
            if dni < 1:
                ustaw_blad(e_dni, "Podaj liczbę dni (min. 1)")
                e_dni.update()
                return
            zamknij_dialog(page, dlg)
            odloz(powiadomienie, dni)

        dlg = ft.AlertDialog(
            title=ft.Text("Odłóż przypomnienie", weight="bold"),
            content=ft.Column([
                ft.Text(powiadomienie["tytul"], weight="bold"),
                ft.Text("Wróci na listę po tylu dniach. Termin i status pozostają bez zmian.",
                        size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                e_dni,
            ], tight=True, spacing=10),
            actions=[
                ft.TextButton("Anuluj", on_click=lambda e: zamknij_dialog(page, dlg)),
                ft.Button("Odłóż", on_click=zapisz, bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY),
            ],
        )
        otworz_dialog(page, dlg)

    def przycisk_odlozenia(powiadomienie):
        if not powiadomienie.get("klucz"):
            return None
        pozycje_menu = [
            ft.PopupMenuItem(
                content=ft.Row([ft.Icon(ft.Icons.SNOOZE, size=16, color=ft.Colors.PRIMARY),
                                ft.Text(f"Za {d} dni")], spacing=6),
                on_click=lambda e, dni=d, p=powiadomienie: odloz(p, dni),
            )
            for d in db.DNI_ODLOZENIA_OPCJE
        ]
        pozycje_menu.append(ft.PopupMenuItem(
            content=ft.Row([ft.Icon(ft.Icons.EDIT_CALENDAR, size=16, color=ft.Colors.PRIMARY),
                            ft.Text("Własna liczba dni")], spacing=6),
            on_click=lambda e, p=powiadomienie: okno_wlasnej_liczby_dni(p),
        ))
        return ft.PopupMenuButton(
            items=pozycje_menu,
            tooltip="Odłóż to przypomnienie",
            content=ft.Container(
                width=36, height=36, alignment=ft.Alignment.CENTER,
                content=ft.Icon(ft.Icons.SNOOZE, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
            ),
        )

    def sekcja_odlozonych():
        odlozone = db.pobierz_odlozone_powiadomienia(state.auto_id)
        if not odlozone:
            return []

        wiersze = ft.Column([], spacing=0, tight=True, visible=False)
        strzalka = ft.Icon(ft.Icons.KEYBOARD_ARROW_DOWN, size=20, color=ft.Colors.ON_SURFACE_VARIANT)

        for o in odlozone:
            # Drzemka gaśnie W DNIU `do_dnia` (db._posprzataj_wygasle_wyciszenia), więc 1 = jutro.
            podtytul = f"Wróci {o['data_tekst']}"
            if o["dni_do_powrotu"] <= 1:
                podtytul = "Wróci jutro" if o["dni_do_powrotu"] == 1 else "Wróci dziś"
            elif o["dni_do_powrotu"] > 1:
                podtytul = f"Wróci za {o['dni_do_powrotu']} dni ({o['data_tekst']})"
            if not o["nadal_aktualne"]:
                podtytul += " • powód już nieaktualny"

            wiersze.controls.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.SNOOZE, color=ft.Colors.ON_SURFACE_VARIANT),
                title=ft.Text(o["tytul"], color=ft.Colors.ON_SURFACE_VARIANT),
                subtitle=ft.Text(podtytul, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                trailing=ft.TextButton(
                    "Przywróć",
                    # Przywrócone wraca na listę na oczach użytkownika, więc
                    # odświeżenie listy zapisuje je jako widziane ZANIM dzwonek
                    # w tle zdąży je policzyć jako nowe.
                    on_click=lambda e, k=o["klucz"]: (
                        db.przywroc_powiadomienie(state.auto_id, k),
                        odswiez(),
                        przejdz(page, page.route),
                    ),
                ),
            ))

        def przelacz(e):
            wiersze.visible = not wiersze.visible
            ustaw_ikone(strzalka, ft.Icons.KEYBOARD_ARROW_UP if wiersze.visible else ft.Icons.KEYBOARD_ARROW_DOWN)
            try:
                page.update()
            except Exception:
                pass

        naglowek = ft.Container(
            padding=ft.Padding(12, 10, 12, 10),
            border_radius=RADIUS["sm"],
            ink=True, on_click=przelacz,
            content=ft.Row([
                ft.Icon(ft.Icons.SNOOZE, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(f"Odkładane ({len(odlozone)})",
                        color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                strzalka,
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )
        return [ft.Divider(height=8), naglowek, wiersze]

    def tytul_pozycji(p):
        """Tytuł powiadomienia, a przy nowym — z pigułką tuż za nim."""
        if db.klucz_powiadomienia(p) not in nowe_przy_otwarciu:
            return ft.Text(p["tytul"], weight="bold")
        return ft.Row([
            # Luźne rozciągnięcie: długi tytuł się zawija, krótki nie odsuwa
            # pigułki na drugi koniec wiersza.
            ft.Text(p["tytul"], weight="bold", expand=True, expand_loose=True),
            znacznik_nowego(page),
        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    def podtytul_pozycji(p, kolor):
        """Opis powiadomienia. Podzespół z dwoma licznikami dostaje dwa wiersze:
        u góry ten, który przyjdzie pierwszy (w kolorze statusu), pod nim drugi.
        Polisa OC/AC z notatką o ofercie dostaje pod terminem jeszcze jeden,
        przygaszony wiersz."""
        linie = list(p.get("linie_opisu") or [p["opis"]])
        # Polisa OC/AC dostaje pod terminem notatkę „najlepsza oferta OC/AC”
        # (z datą zapisu) — jako zwykły drugi plan, bez koloru statusu.
        if p.get("opis_oferty"):
            linie.append(p["opis_oferty"])
        if len(linie) == 1:
            return ft.Text(linie[0], color=kolor, size=13)
        return ft.Column([
            ft.Text(linie[0], color=kolor, size=13),
            *[podpis(linia) for linia in linie[1:]],
        ], spacing=1, tight=True)

    przyciski_akcji = {}

    def z_akcja(kafelek, przycisk, p):
        """Przycisk akcji pod opisem, odkładanie po prawej. Oba w `trailing` zabierały
        ~160 dp i tytuł łamał się po kilka liter w linii."""
        przycisk.style = ft.ButtonStyle(padding=ft.Padding(0, 0, 8, 0))
        kafelek.subtitle = ft.Column([kafelek.subtitle, przycisk], spacing=0, tight=True)
        kafelek.trailing = przycisk_odlozenia(p)
        przyciski_akcji[id(kafelek)] = przycisk
        return kafelek

    def pokaz_wykonanie(kafelek, znacznik):
        """Ptaszek po prawej, a przycisk akcji pod opisem znika — jak dawniej w `trailing`."""
        kafelek.trailing = znacznik
        if id(kafelek) in przyciski_akcji:
            przyciski_akcji[id(kafelek)].visible = False

    def odswiez():
        nonlocal nowe_przy_otwarciu
        powiadomienia = db.pobierz_powiadomienia(state.auto_id)
        # Wszystko, co panel pokazuje, jest od tej chwili widziane — w stanie,
        # w jakim jest teraz. Odznaka zapali się znowu dopiero przy nowym
        # powiadomieniu albo przy pogorszeniu tego (pilne → po terminie).
        swiezo_nowe = db.oznacz_powiadomienia_jako_widziane(state.auto_id, powiadomienia)
        if nowe_przy_otwarciu is None:
            nowe_przy_otwarciu = swiezo_nowe
        pozycje = [
            ft.Row([
                ft.Icon(ft.Icons.NOTIFICATIONS_ROUNDED, color=ft.Colors.PRIMARY),
                ft.Text("Powiadomienia", weight="bold", size=18, color=ft.Colors.PRIMARY)
            ], spacing=8),
            ft.Divider(height=1),
        ]

        if not powiadomienia:
            pozycje.append(ft.Container(
                padding=ft.Padding.symmetric(vertical=20),
                content=ft.Row([
                    ft.Icon(ft.Icons.TASK_ALT, size=18, color=KOLOR_STATUS["ok"]),
                    ft.Text("Brak zbliżających się terminów", italic=True, color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                ], spacing=8)
            ))
        else:
            for p in powiadomienia:
                kolor = KOLOR_STATUS["critical"] if p["status"] == "przeterminowane" else KOLOR_STATUS["warning"]
                ikona = ft.Icons.WARNING if p["status"] == "przeterminowane" else ft.Icons.HOURGLASS_BOTTOM
                if p["typ"] == "cykliczny":
                    czy_koszt_p = p.get("czy_koszt", True)
                    typ_p = p.get("typ_cykliczny", db.TYP_CYKLICZNY_WYDATEK)
                    # Sezonowa zmiana opon dostaje własną ikonę zamiast klepsydry:
                    # na liście przypomnień ma się od razu odróżniać od rat i polis.
                    ikona_p = ft.Icons.TIRE_REPAIR if typ_p == db.TYP_CYKLICZNY_OPONY else ikona
                    kafelek = ft.ListTile(
                        leading=ft.Icon(ikona_p, color=kolor),
                        title=tytul_pozycji(p),
                        subtitle=podtytul_pozycji(p, kolor),
                    )
                    pozycje.append(z_akcja(kafelek, ft.TextButton(
                        etykieta_wykonania_cyklicznego(typ_p, czy_koszt_p),
                        icon=ft.Icons.CHECK,
                        on_click=zaplac_cykliczny(p["wydatek_id"], czy_koszt_p, kafelek, typ_p),
                    ), p))
                elif p["typ"] == "licznik":
                    # Dotknięcie wiersza prowadzi do historii licznika jak każde
                    # inne powiadomienie; sam odczyt wpisuje się przyciskiem, bez
                    # schodzenia z panelu.
                    kafelek = ft.ListTile(
                        leading=ft.Icon(ft.Icons.SPEED, color=kolor),
                        title=tytul_pozycji(p),
                        subtitle=podtytul_pozycji(p, kolor),
                        on_click=idz_do(p["trasa"]),
                    )
                    pozycje.append(z_akcja(kafelek, ft.TextButton(
                        "Wpisz stan", icon=ft.Icons.EDIT, on_click=wpisz_stan_licznika(kafelek)), p))
                elif p["typ"] == "kopia":
                    # Wiersz prowadzi do Ustawień (folder, rytm, lista kopii),
                    # a samą kopię robi przycisk, bez schodzenia z panelu.
                    kafelek = ft.ListTile(
                        leading=ft.Icon(ft.Icons.BACKUP, color=kolor),
                        title=tytul_pozycji(p),
                        subtitle=podtytul_pozycji(p, kolor),
                        on_click=idz_do(p["trasa"]),
                    )
                    pozycje.append(z_akcja(kafelek, ft.TextButton(
                        "Zrób teraz", icon=ft.Icons.BACKUP, on_click=zrob_kopie_z_panelu(kafelek)), p))
                else:
                    # Gwarancja naprawy ma swoją tarczę: to nie termin do
                    # dotrzymania, tylko ostatnia chwila na reklamację za darmo.
                    if p["typ"] == "gwarancja":
                        ikona = ft.Icons.GPP_MAYBE
                    elif p["typ"] == "szkice":
                        ikona = ft.Icons.PENDING_ACTIONS
                    elif p["typ"] == "ewidencja":
                        ikona = ft.Icons.ALT_ROUTE
                    elif p["typ"] == "zdrowie":
                        ikona = ft.Icons.HEALTH_AND_SAFETY
                    elif p["typ"] == "plyn":
                        ikona = IKONY_PLYNOW.get(p.get("plyn"), ft.Icons.WATER_DROP)
                    elif p["typ"] == "opony":
                        ikona = ft.Icons.TIRE_REPAIR
                    elif p["typ"] == "do_zrobienia":
                        ikona = ft.Icons.CHECKLIST_RTL
                    pozycje.append(ft.ListTile(
                        leading=ft.Icon(ikona, color=kolor),
                        title=tytul_pozycji(p),
                        subtitle=podtytul_pozycji(p, kolor),
                        trailing=przycisk_odlozenia(p),
                        on_click=idz_do(p["trasa"]),
                    ))

        # Dzwonek mówi tylko o tym, co już weszło w próg przypomnienia — resztę
        # roku do przodu (raty, wpisy cykliczne, prognozę miesięcy) pokazuje
        # oś przyszłości.
        pozycje.append(ft.Row([ft.TextButton(
            "Co przede mną", icon=ft.Icons.EVENT_NOTE, on_click=idz_do("/co-przede-mna"),
        )], alignment=ft.MainAxisAlignment.CENTER))

        # Odłożone trzymamy w zwijanej sekcji na dole: nie zaśmiecają listy,
        # ale nie znikają bez śladu — widać datę powrotu i można ją cofnąć.
        pozycje.extend(sekcja_odlozonych())

        pozycje.append(dol_bezpieczny(20))
        lista_pozycji.controls = pozycje
        try:
            lista_pozycji.update()
        except Exception:
            try:
                page.update()
            except Exception:
                pass

    odswiez()
    otworz_dno(page, bs)


# Pozycja „Rata leasingu / kredytu” w polu „Rodzaj wpisu”: nie rodzaj do
# zapisania, tylko przejście do formularza umowy (views/formularze/rata.py).
RODZAJ_RATY_W_PANELU = "__raty__"


def pokaz_panel_wydatkow_cyklicznych(page: ft.Page, state, po_zamknieciu=None):
    """Panel (BottomSheet) wydatków cyklicznych pojazdu i przypomnień bez kosztu, bez
    osobnej trasy (jak pokaz_panel_powiadomien()). `po_zamknieciu` — ekran pod spodem
    przelicza się po zamknięciu (trasa pod arkuszem się nie zmienia)."""
    # Stała kolumna, której podmieniamy tylko `controls`. Podmiana całego
    # `bs.content` po każdej zmianie nie trafiała do już otwartego arkusza —
    # świeżo dodany wpis (np. sezonowa zmiana opon) pojawiał się dopiero po
    # zamknięciu i ponownym otwarciu panelu.
    lista_pozycji = ft.Column([], tight=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    bs = ft.BottomSheet(ft.Container(
        padding=20, bgcolor=ft.Colors.SURFACE, content=lista_pozycji,
    ), on_dismiss=(lambda e: po_zamknieciu()) if po_zamknieciu else None)

    def idz_do(trasa):
        def handler(e):
            zamknij_dno(page, bs)
            przejdz(page, trasa)
        return handler

    # Podgląd ogląda listę i harmonogram; „Zapłacone”, edycja, usuwanie i dodawanie znikają.
    moze_zmieniac = db.czy_moge_dodawac(state.auto_id)

    def odswiez():
        wpisy = db.pobierz_wydatki_cykliczne(state.auto_id)
        # Raty leasingu i kredytu z harmonogramem — podpis mówi, KTÓRA rata
        # przyjdzie i ile zostało, a dotknięcie prowadzi do harmonogramu.
        umowy = {u["id"]: u for u in db.pobierz_raty(state.auto_id)}
        pozycje = [
            ft.Row([
                ft.Icon(ft.Icons.AUTORENEW, color=ft.Colors.PRIMARY),
                ft.Text("Wydatki cykliczne i przypomnienia", weight="bold", size=18, color=ft.Colors.PRIMARY, expand=True)
            ], spacing=8),
            ft.Divider(height=1),
        ]

        if not wpisy:
            pozycje.append(ft.Container(
                padding=ft.Padding.symmetric(vertical=15),
                content=ft.Text("Brak zapisanych wydatków cyklicznych ani przypomnień.", italic=True, color=ft.Colors.ON_SURFACE_VARIANT)
            ))
        else:
            for w_id, nazwa, kwota, okres_dni, nastepna_data, czy_koszt, typ in wpisy:
                kolor, tekst_daty = kolor_i_tekst_terminu(nastepna_data)
                czy_koszt = bool(czy_koszt)
                termin_txt = f"{db.opis_okresu_dni(okres_dni)} • {tekst_daty or nastepna_data}"
                if w_id in umowy:
                    pozycje.append(wiersz_umowy(umowy[w_id], kolor, tekst_daty))
                    continue
                if typ == db.TYP_CYKLICZNY_OPONY:
                    # Przy zmianie opon najważniejsze jest, CO stoi na aucie i co
                    # zostanie zamontowane — sam termin mówi tu najmniej.
                    stan = db.pobierz_stan_opon(state.auto_id) or {}
                    teraz = stan.get("sezon")
                    docelowy = stan.get("docelowy_sezon")
                    kierunek = f"{teraz} → {docelowy}" if teraz else (f"→ {docelowy}" if docelowy else "brak zestawów")
                    podtytul = f"Zmiana opon: {kierunek} • {termin_txt}"
                    if not stan.get("ma_para"):
                        podtytul += " • brak wolnego kompletu"
                elif czy_koszt:
                    podtytul = f"{formatuj_liczba(kwota)} {symbol_waluty()} • {termin_txt}"
                else:
                    podtytul = f"Przypomnienie • {termin_txt}"
                pozycje.append(ft.ListTile(
                    leading=ft.Icon(ikona_wpisu_cyklicznego(typ, czy_koszt), color=kolor),
                    title=ft.Text(str(nazwa), weight="bold"),
                    subtitle=ft.Text(podtytul, size=12, color=kolor),
                    trailing=None if not moze_zmieniac else ft.PopupMenuButton(items=[
                        ft.PopupMenuItem(
                            content=ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.GREEN, size=18),
                                            ft.Text(etykieta_wykonania_cyklicznego(typ, czy_koszt))]),
                            on_click=lambda e, wid=w_id, ck=czy_koszt, t=typ: zaplac(wid, ck, t)
                        ),
                        ft.PopupMenuItem(
                            content=ft.Row([ft.Icon(ft.Icons.EDIT, size=18), ft.Text("Edytuj")]),
                            on_click=lambda e, w=(w_id, nazwa, kwota, okres_dni, nastepna_data, czy_koszt, typ): formularz(w)
                        ),
                    ] + ([
                        # Rata wpisana kiedyś jako zwykły wydatek dostaje harmonogram
                        # w miejscu — z tą samą nazwą, kwotą i terminem.
                        ft.PopupMenuItem(
                            content=ft.Row([ft.Icon(ft.Icons.ACCOUNT_BALANCE, size=18), ft.Text("Przestaw na raty")]),
                            on_click=idz_do(f"/raty/edytuj/{w_id}"),
                        ),
                    ] if czy_koszt and typ == db.TYP_CYKLICZNY_WYDATEK else []) + [
                        ft.PopupMenuItem(
                            content=ft.Row([ft.Icon(ft.Icons.DELETE, color=KOLOR_STATUS["destructive"], size=18), ft.Text("Usuń")]),
                            on_click=lambda e, wid=w_id: usun(wid)
                        ),
                    ])
                ))

        pozycje.append(ft.Divider(height=1))
        if moze_zmieniac:
            pozycje.append(ft.TextButton("Dodaj wydatek / przypomnienie", icon=ft.Icons.ADD,
                                         on_click=lambda e: formularz(None)))
            pozycje.append(ft.TextButton("Dodaj leasing lub kredyt", icon=ft.Icons.ACCOUNT_BALANCE,
                                         on_click=idz_do("/raty/nowa")))
        else:
            pozycje.append(podpis(db.OPISY_ROL[db.ROLA_PODGLAD]))
        if moze_zmieniac and state.auto_id and not any(w[6] == db.TYP_CYKLICZNY_OPONY for w in wpisy):
            # Skrót zamiast pustego pola: sezonowa zmiana opon ma ten sam okres
            # i tę samą nazwę u każdego, więc nie ma czego wpisywać ręcznie.
            def dodaj_opony(e):
                db.dodaj_przypomnienie_o_oponach(state.auto_id)
                odswiez()
                pokaz_komunikat(page, "Dodano przypomnienie o sezonowej zmianie opon (co pół roku).")

            pozycje.append(ft.TextButton(
                "Dodaj sezonową zmianę opon", icon=ft.Icons.TIRE_REPAIR, on_click=dodaj_opony,
            ))

        # Margines na przyciski systemowe telefonu doklejamy SAMI: otworz_dno robi
        # to jednorazowo, a my podmieniamy zawartość kolumny przy każdym odświeżeniu.
        pozycje.append(dol_bezpieczny(20))
        lista_pozycji.controls = pozycje
        try:
            lista_pozycji.update()
        except Exception:
            # Kolumna nie jest jeszcze w drzewie strony (pierwsze budowanie
            # panelu) — otworz_dno pokaże ją już z aktualną treścią.
            try:
                page.update()
            except Exception:
                pass

    def zaplac(wydatek_id, czy_koszt=True, typ=None):
        if typ == db.TYP_CYKLICZNY_OPONY and zmien_opony_z_przypomnienia(page, state, wydatek_id,
                                                                         lambda wynik: odswiez()):
            return
        wynik = db.oznacz_zaplacony_wydatek_cykliczny(wydatek_id, state.auto_id)
        pokaz_komunikat_wykonania(page, wynik, czy_koszt, po_cofnieciu=odswiez)
        odswiez()

    def wiersz_umowy(umowa, kolor, tekst_daty):
        """Rata z harmonogramem: najbliższa płatność, a po spłacie — sam stan."""
        h = umowa["harmonogram"]
        w_id = umowa["id"]
        if not h["kompletna"]:
            kolor, podtytul = KOLOR_STATUS["warning"], "Umowa do uzupełnienia"
        elif h["zakonczona"]:
            kolor = KOLOR_STATUS["neutral"]
            podtytul = f"Spłacona • ostatnia rata {h['data_ostatniej_raty'].strftime('%d.%m.%Y')}"
        else:
            podtytul = (f"{formatuj_liczba(h['nastepna']['kwota'])} {symbol_waluty()} • "
                        f"{db.opis_postepu_umowy(umowa)} • {tekst_daty or umowa['nastepna_data']}")
        menu = []
        if moze_zmieniac and h["kompletna"] and not h["zakonczona"]:
            menu.append(ft.PopupMenuItem(
                content=ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE, color=KOLOR_STATUS["ok"], size=18),
                                ft.Text(etykieta_wykonania_cyklicznego(umowa["typ"], True))]),
                on_click=lambda e, wid=w_id: zaplac(wid, True),
            ))
        menu.append(ft.PopupMenuItem(
            content=ft.Row([ft.Icon(ft.Icons.TABLE_ROWS, size=18), ft.Text("Harmonogram")]),
            on_click=idz_do("/raty"),
        ))
        if moze_zmieniac:
            menu += [
                ft.PopupMenuItem(
                    content=ft.Row([ft.Icon(ft.Icons.EDIT, size=18), ft.Text("Edytuj umowę")]),
                    on_click=idz_do(f"/raty/edytuj/{w_id}"),
                ),
                ft.PopupMenuItem(
                    content=ft.Row([ft.Icon(ft.Icons.DELETE, color=KOLOR_STATUS["destructive"], size=18),
                                    ft.Text("Usuń")]),
                    on_click=lambda e, wid=w_id: usun(wid),
                ),
            ]
        return ft.ListTile(
            leading=ft.Icon(ikona_wpisu_cyklicznego(umowa["typ"], True), color=kolor),
            title=ft.Text(str(umowa["nazwa"]), weight="bold"),
            subtitle=ft.Text(podtytul, size=12, color=kolor),
            trailing=ft.PopupMenuButton(items=menu),
            on_click=idz_do("/raty"),
        )

    def usun(wydatek_id):
        def wykonaj():
            db.usun_wydatek_cykliczny(wydatek_id)
            odswiez()
            pokaz_komunikat(page, "Usunięto wpis.")
        potwierdz(page, "Usunąć?", "Czy na pewno usunąć ten wpis?", wykonaj)

    def formularz(istniejacy):
        edycja = istniejacy is not None
        w_id, nazwa_val, kwota_val, okres_val, data_val, czy_koszt_val, typ_val = (
            istniejacy if istniejacy is not None
            else (None, "", "", 30, datetime.now().strftime("%d.%m.%Y"), 1, db.TYP_CYKLICZNY_WYDATEK)
        )

        e_nazwa = ft.TextField(label="Nazwa (np. Rata leasingu, Sprawdź ciśnienie w oponach)", value=str(nazwa_val), **styl_pola())
        e_kwota = ft.TextField(label=f"Kwota ({symbol_waluty()})", value=liczba_do_pola(kwota_val) if kwota_val else "", keyboard_type=ft.KeyboardType.NUMBER, **styl_pola())
        e_tylko_przypomnienie = ft.Switch(label="Tylko przypomnienie (bez kwoty)", value=not bool(czy_koszt_val))
        e_kwota.visible = not e_tylko_przypomnienie.value

        # Rodzaj wpisu. „Sezonowa zmiana opon” to jedyny rodzaj, który przy
        # odhaczeniu ZMIENIA DANE (montuje drugi komplet), więc dostaje własną
        # pozycję zamiast chować się jako zwykłe przypomnienie z nazwą „opony”.
        e_rodzaj = ft.Dropdown(
            label="Rodzaj wpisu",
            options=[
                ft.DropdownOption(key=db.TYP_CYKLICZNY_WYDATEK, text="Wydatek / czynność cykliczna"),
                ft.DropdownOption(key=db.TYP_CYKLICZNY_OPONY, text="Sezonowa zmiana opon"),
                # Rata z umową ma własny formularz (liczba rat, wykup, kwota
                # finansowania) — wybór od razu do niego prowadzi.
                ft.DropdownOption(key=RODZAJ_RATY_W_PANELU, text="Rata leasingu / kredytu"),
            ],
            value=typ_val if typ_val in db.TYPY_CYKLICZNE else db.TYP_CYKLICZNY_WYDATEK,
            **styl_dropdown()
        )
        podpowiedz_opon = ft.Text(
            "Po odhaczeniu aplikacja sama przestawi zamontowany zestaw opon na komplet z drugiego sezonu.",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
        )

        def odswiez_rodzaj():
            czy_opony = e_rodzaj.value == db.TYP_CYKLICZNY_OPONY
            podpowiedz_opon.visible = czy_opony
            e_kwota.visible = not e_tylko_przypomnienie.value
            if not e_kwota.visible:
                ustaw_blad(e_kwota)
            if czy_opony and not (e_nazwa.value or "").strip():
                e_nazwa.value = "Sezonowa zmiana opon"
            try:
                page.update()
            except Exception:
                pass

        def przelacz_typ(e):
            odswiez_rodzaj()
        e_tylko_przypomnienie.on_change = przelacz_typ

        def przelacz_rodzaj(e):
            if e_rodzaj.value == RODZAJ_RATY_W_PANELU:
                zamknij_dialog(page, dlg)
                zamknij_dno(page, bs)
                przejdz(page, f"/raty/edytuj/{w_id}" if edycja else "/raty/nowa")
                return
            if e_rodzaj.value == db.TYP_CYKLICZNY_OPONY:
                # Zmiana opon wypada dwa razy w roku — podstawiamy pół roku,
                # żeby nie trzeba było tego poprawiać po każdym wyborze rodzaju.
                e_okres.value = "180"
                e_tylko_przypomnienie.value = True
            odswiez_rodzaj()
        # Dropdown w Flet 0.8x ma on_select, nie on_change (patrz utils/zgodnosc).
        e_rodzaj.on_select = przelacz_rodzaj

        e_okres = ft.Dropdown(
            label="Powtarzaj co",
            options=[
                ft.DropdownOption(key="30", text="Miesiąc"),
                ft.DropdownOption(key="90", text="Kwartał"),
                ft.DropdownOption(key="180", text="Pół roku"),
                ft.DropdownOption(key="365", text="Rok"),
            ],
            # Okresy liczą się kalendarzowo (db.termin_po_okresach); 182 dni przypomnienia o oponach to pół roku.
            value={1: "30", 3: "90", 6: "180", 12: "365"}.get(
                db.MIESIACE_OKRESU.get(db.parsuj_int_bezpiecznie(okres_val, 0)), "30"),
            **styl_dropdown()
        )
        e_data = pole_daty(page, "Następny termin", str(data_val))
        podpowiedz_opon.visible = e_rodzaj.value == db.TYP_CYKLICZNY_OPONY

        def zapisz(e):
            ustaw_blad(e_nazwa)
            ustaw_blad(e_kwota)
            n = (e_nazwa.value or "").strip()
            czy_koszt = not e_tylko_przypomnienie.value
            kw = parsuj_float(e_kwota.value, None) if czy_koszt else 0.0
            bledy = []
            if not n: bledy.append((e_nazwa, "Podaj nazwę"))
            if czy_koszt and (kw is None or kw <= 0): bledy.append((e_kwota, "Podaj poprawną kwotę"))
            if bledy:
                for kontrolka, komunikat in bledy: ustaw_blad(kontrolka, komunikat)
                page.update()
                return
            okres_dni = parsuj_int(e_okres.value, 30)
            typ = e_rodzaj.value if e_rodzaj.value in db.TYPY_CYKLICZNE else db.TYP_CYKLICZNY_WYDATEK
            if edycja:
                db.edytuj_wydatek_cykliczny(w_id, n, kw or 0.0, okres_dni, e_data.value, czy_koszt, typ)
            else:
                db.dodaj_wydatek_cykliczny(state.auto_id, n, kw or 0.0, okres_dni, e_data.value, czy_koszt, typ)
            zamknij_dialog(page, dlg)
            odswiez()

        dlg = ft.AlertDialog(
            title=ft.Text("Edytuj wpis" if edycja else "Nowy wydatek cykliczny / przypomnienie", weight="bold"),
            content=ft.Column(
                [e_nazwa, e_rodzaj, podpowiedz_opon, pole_wyboru(e_tylko_przypomnienie), e_kwota, e_okres, e_data],
                tight=True, spacing=10, scroll=ft.ScrollMode.AUTO,
            ),
            actions=[
                ft.TextButton("Anuluj", on_click=lambda e: zamknij_dialog(page, dlg)),
                ft.Button("Zapisz", on_click=zapisz, bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY)
            ]
        )
        otworz_dialog(page, dlg)

    odswiez()
    otworz_dno(page, bs)


__all__ = [
    "RODZAJ_RATY_W_PANELU",
    "etykieta_wykonania_cyklicznego",
    "ikona_wpisu_cyklicznego",
    "komunikat_zmiany_opon",
    "komunikat_platnosci_raty",
    "komunikat_po_wykonaniu",
    "opis_dzwonka",
    "pokaz_panel_powiadomien",
    "pokaz_komunikat_wykonania",
    "pokaz_panel_wydatkow_cyklicznych",
    "przycisk_dzwonka",
    "zmien_opony_z_przypomnienia",
    "znacznik_nowego",
]
