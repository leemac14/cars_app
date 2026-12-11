import asyncio

import flet as ft
import db
import log
import utils


class UstawieniaView(ft.View):
    def __init__(self, page: ft.Page, state):
        self._page = page
        self.state = state

        waluta_val = db.pobierz_walute()
        jednostka_val = db.pobierz_jednostke_spalania()
        prog_km_val = db.pobierz_prog_km()
        prog_dni_val = db.pobierz_prog_dni()
        moje_imie_val = db.pobierz_moje_imie()
        # Kokpit ustawiamy dla AKTYWNEGO pojazdu. Auto bez własnego układu
        # pokazuje tu wspólny — i dopiero zapis odpina je od niego.
        self.kokpit_auto_id = state.auto_id
        widgety_wlaczone = set(db.pobierz_widgety_kokpitu(self.kokpit_auto_id))
        self.kokpit_wlasny = db.czy_kokpit_wlasny(self.kokpit_auto_id)

        self.e_waluta = ft.Dropdown(
            label="Waluta",
            options=[ft.DropdownOption(key=w, text=w) for w in db.WALUTY],
            value=waluta_val,
            **utils.styl_dropdown()
        )

        self.e_jednostka = ft.Dropdown(
            label="Jednostka spalania",
            options=[ft.DropdownOption(key=j, text=db.OPISY_JEDNOSTEK_ZUZYCIA.get(j, j)) for j in db.JEDNOSTKI_SPALANIA],
            value=jednostka_val,
            **utils.styl_dropdown()
        )

        self.e_jednostka_ev = ft.Dropdown(
            label="Jednostka zużycia (pojazdy elektryczne)",
            options=[ft.DropdownOption(key=j, text=db.OPISY_JEDNOSTEK_ZUZYCIA.get(j, j)) for j in db.JEDNOSTKI_ZUZYCIA_EV],
            value=db.pobierz_jednostke_zuzycia_ev(),
            **utils.styl_dropdown()
        )

        # Dystans: km albo mile, obok jednostki spalania. Dane zostają w km —
        # przełącznik zmienia tylko to, co widać na ekranie i co się wpisuje.
        # Zmiana podpowiada naturalną parę zużycia (l/100km ↔ mpg, kWh/100km ↔
        # kWh/100mi), a powrót do poprzedniej jednostki przywraca jej parę.
        self.jednostka_dystansu = db.pobierz_jednostke_dystansu()
        self._pary_przy_jednostce = {}
        self.przelacznik_dystansu = ft.Container(width=124, content=self._segmenty_dystansu())

        self.e_prog_km = ft.Dropdown(label="", **utils.styl_dropdown())
        self._ustaw_opcje_progu(prog_km_val)

        # Każdy termin ma własny dropdown z „Jak domyślny” na pierwszym miejscu.
        # Pusty klucz = brak własnego progu, czyli obowiązuje ten z pola wyżej —
        # dzięki temu nieruszone terminy zachowują się dokładnie jak przedtem.
        def opis_progu(d):
            if d == 30: return "1 miesiąc"
            if d == 60: return "2 miesiące"
            if d == 90: return "3 miesiące"
            if d == 180: return "Pół roku"
            if d == 365: return "Rok"
            return f"{d} dni"

        self.dropdowny_terminow = {}
        for klucz, etykieta in db.PROGI_TERMINOW:
            self.dropdowny_terminow[klucz] = ft.Dropdown(
                label=etykieta,
                options=(
                    [ft.DropdownOption(key="", text="Jak domyślny (powyżej)")]
                    + [ft.DropdownOption(key=str(d), text=opis_progu(d)) for d in db.PROGI_DNI_DOKUMENTU_OPCJE]
                ),
                value=db.pobierz_wlasny_prog_dni_dokumentu(klucz),
                **utils.styl_dropdown()
            )

        # Retencja kosza: 0 to świadomie "nigdy" — pojazdy leżą w koszu do skutku.
        opcje_kosza_tekst = {7: "7 dni", 30: "30 dni", 90: "90 dni", 0: "Nigdy — czyszczę ręcznie"}
        dni_kosza_val = db.pobierz_dni_kosza()
        self.e_dni_kosza = ft.Dropdown(
            label="Trzymaj usunięte w koszu przez",
            options=[ft.DropdownOption(key=str(d), text=opcje_kosza_tekst.get(d, f"{d} dni")) for d in db.DNI_KOSZA_OPCJE],
            value=str(dni_kosza_val),
            **utils.styl_dropdown()
        )

        opcje_dni_tekst = {7: "7 dni", 14: "14 dni", 30: "1 miesiąc", 60: "60 dni", 90: "90 dni"}
        self.e_prog_dni = ft.Dropdown(
            label="Terminy: przypomnij na tyle dni przed",
            options=[ft.DropdownOption(key=str(d), text=opcje_dni_tekst.get(d, f"{d} dni")) for d in db.PROGI_DNI_OPCJE],
            value=str(prog_dni_val) if prog_dni_val in db.PROGI_DNI_OPCJE else str(db.PROGI_DNI_OPCJE[2]),
            **utils.styl_dropdown()
        )

        # Przypomnienie o odczycie licznika: po ilu dniach bez ŻADNEGO wpisu
        # z przebiegiem dzwonek o niego prosi (i znowu po każdym takim okresie).
        opcje_licznika_tekst = {14: "Po 14 dniach", 30: "Po miesiącu (30 dni)",
                                60: "Po 2 miesiącach (60 dni)", 0: "Nie przypominaj"}
        self.e_przypomnienie_licznika = ft.Dropdown(
            label="Przypominaj o odczycie licznika",
            options=[ft.DropdownOption(key=str(d), text=opcje_licznika_tekst.get(d, f"{d} dni"))
                     for d in db.DNI_PRZYPOMNIENIA_O_ODCZYCIE_OPCJE],
            value=str(db.pobierz_dni_przypomnienia_o_odczycie()),
            **utils.styl_dropdown()
        )

        # --- PALETA KOLORÓW ---
        self.wybrany_kolor = db.pobierz_kolor_motywu()
        self.wiersz_kolorow = ft.Row(wrap=True, spacing=10)

        # Parametr 'aktualizuj' blokuje błędy Fleta podczas inicjalizacji widoku
        def odswiez_palete(aktualizuj=False):
            self.wiersz_kolorow.controls.clear()
            for nazwa in db.KOLORY_MOTYWU:
                kolor_hex = utils.MAPA_KOLOROW.get(nazwa, ft.Colors.INDIGO)
                zaznaczony = (self.wybrany_kolor == nazwa)
                
                self.wiersz_kolorow.controls.append(
                    ft.Container(
                        width=45, height=45,
                        bgcolor=kolor_hex,
                        shape=ft.BoxShape.CIRCLE,
                        # POPRAWKA: ft.Colors.TRANSPARENT z dużej litery
                        border=ft.Border.all(3, ft.Colors.ON_SURFACE if zaznaczony else ft.Colors.TRANSPARENT),
                        content=ft.Icon(ft.Icons.CHECK, color=ft.Colors.WHITE, size=24) if zaznaczony else None,
                        tooltip=nazwa,
                        on_click=lambda e, n=nazwa: zmien_kolor(n)
                    )
                )
            # Zaktualizuj kontrolkę tylko podczas ręcznego klikania
            if aktualizuj:
                self.wiersz_kolorow.update()

        def zmien_kolor(nazwa):
            self.wybrany_kolor = nazwa
            utils.zastosuj_motywy(self._page, nazwa)
            self._page.update()
            
            odswiez_palete(aktualizuj=True)

        # Inicjujemy paletę, ale nie odświeżamy jej jeszcze "na siłę" w UI
        odswiez_palete(aktualizuj=False)

        paleta_sekcja = ft.Column([
            utils.etykieta("Domyślny kolor aplikacji", size=13),
            ft.Text("Używany, gdy brak wybranego pojazdu oraz dla pojazdów bez własnego koloru (ustawisz go w edycji pojazdu).", size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT),
            self.wiersz_kolorow
        ], spacing=8)
        # -----------------------

        # --- CZYSTA CZERŃ (OLED) ---
        # Przełącznik zapisuje się od razu, tak samo jak przełączanie
        # jasny/ciemny z menu ⋮ — efekt widać natychmiast, więc trzymanie go
        # w "niezapisanych zmianach" formularza tylko myliłoby.
        def przelacz_czern(e):
            db.zapisz_czysta_czern(bool(self.e_czysta_czern.value))
            utils.odswiez_cache_czerni()
            utils.zastosuj_motywy(self._page, self.wybrany_kolor)
            self._page.update()

        self.e_czysta_czern = ft.Switch(
            label="Czysta czerń (OLED)",
            value=db.pobierz_czysta_czern(),
            on_change=przelacz_czern,
        )

        # --- ANIMACJE W APLIKACJI ---
        # Zapis od razu, jak przy czerni: efekt widać dopiero na kolejnym
        # ekranie, więc trzymanie tego w „niezapisanych zmianach” formularza
        # tylko odsuwałoby sprawdzenie.
        def przelacz_animacje(e):
            db.zapisz_animacje_interfejsu(bool(self.e_animacje.value))
            # Znacznik „dla tego pojazdu już grało” zerujemy, żeby świeżo
            # włączone odliczanie pokazało się zaraz po powrocie — bez czekania
            # na restart aplikacji albo zmianę auta.
            self.state.kokpit_animacja_dla = None

        self.e_animacje = ft.Switch(
            label="Animacje w aplikacji",
            value=db.czy_animacje_interfejsu(),
            on_change=przelacz_animacje,
        )

        animacje_sekcja = ft.Column([
            self.e_animacje,
            ft.Text(
                "Dwa efekty pod jednym przełącznikiem. Przy wejściu na kokpit liczby, słupki "
                "i wskaźniki doliczają do swoich wartości — pół sekundy, raz na wejście (przy "
                "starcie aplikacji i po zmianie pojazdu, nie przy każdym powrocie). Zakładki "
                "i podzakładki przechodzą jedna w drugą zamiast przeskakiwać.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=4)

        # --- WIBRACJE, SKALA TEKSTU, GĘSTOŚĆ LIST --- zapis od razu, jak przy animacjach.
        self.e_wibracje = ft.Switch(
            label="Wibracje",
            value=db.czy_wibracje(),
            on_change=lambda e: db.zapisz_wibracje(bool(self.e_wibracje.value)),
        )
        wibracje_sekcja = ft.Column([
            self.e_wibracje,
            ft.Text(
                "Krótkie, delikatne drgnięcie telefonu przy zapisie formularza, usunięciu wpisu "
                "i przełączaniu zakładek — potwierdzenie bez patrzenia na ekran.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=4)
        uklad_sekcja = ft.Column([
            utils.etykieta("Wielkość tekstu", size=utils.FS["label"]),
            self._przelacznik_skali_tekstu(),
            utils.etykieta("Gęstość list", size=utils.FS["label"]),
            self._przelacznik_gestosci(),
            ft.Text(
                "Tekst w całej aplikacji, także w oknach i formularzach. Zwarte listy mają mniejsze "
                "odstępy między kartami — więcej wpisów na ekranie naraz.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=6)

        # --- CHOWANIE PUSTYCH KAFELKÓW ---
        # Zapis od razu, jak przy animacjach: skutek widać na kokpicie, więc
        # trzymanie tego w „niezapisanych zmianach” formularza tylko odsuwałoby
        # sprawdzenie.
        def przelacz_puste_kafelki(e):
            db.zapisz_chowanie_pustych_kafelkow(bool(self.e_puste_kafelki.value))

        self.e_puste_kafelki = ft.Switch(
            label="Chowaj puste kafelki",
            value=db.czy_chowac_puste_kafelki(),
            on_change=przelacz_puste_kafelki,
        )

        puste_kafelki_sekcja = ft.Column([
            self.e_puste_kafelki,
            ft.Text(
                "Kafelki kokpitu, które nie mają nic do powiedzenia, znikają zamiast pokazywać "
                "myślnik: budżet bez ustawionego limitu, zasięg EV w aucie spalinowym, checklista, "
                "której nie ma, pusty magazyn, opony, których nie ma w garażu. Wracają same, gdy "
                "pojawi się treść. Kafelki czekające na dane („za mało danych”) zostają widoczne.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=4)

        # --- HISTORIA WYSZUKIWAŃ ---
        def przelacz_historie_wyszukiwan(e):
            wlaczone = bool(self.e_historia_wyszukiwan.value)
            db.zapisz_zapamietywanie_wyszukiwan(wlaczone)
            if not wlaczone:
                # Wyłączenie ma znaczyć „nie chcę tej listy”, a nie „schowaj ją
                # do czasu, aż przełącznik wróci”.
                db.wyczysc_ostatnie_wyszukiwania()

        self.e_historia_wyszukiwan = ft.Switch(
            label="Zapamiętuj ostatnie wyszukiwania",
            value=db.czy_zapamietywac_wyszukiwania(),
            on_change=przelacz_historie_wyszukiwan,
        )

        historia_wyszukiwan_sekcja = ft.Column([
            self.e_historia_wyszukiwan,
            ft.Text(
                "Pod polem wyszukiwarki stoją chipy z ostatnimi frazami — jak sekcja „Ostatnio” "
                "w szufladzie. Fraza trafia tam, gdy otworzysz z niej wynik albo ekran, oraz gdy "
                "zapytanie było rozpoznanym filtrem z wynikami („marzec 2026”). Pojedynczy chip "
                "kasuje długie przytrzymanie, całą listę przycisk „Wyczyść”. Wyłączenie przełącznika "
                "kasuje zapamiętane frazy.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=4)

        czern_sekcja = ft.Column([
            self.e_czysta_czern,
            ft.Text(
                "W trybie ciemnym zamienia ciemne szarości na czystą czerń. Na ekranach OLED "
                "czarny piksel jest po prostu zgaszony, więc obraz ma większy kontrast i mniej "
                "zużywa baterię. Działa też wtedy, gdy tryb „systemowy” sam przełączy telefon na ciemny.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ], spacing=4)

        appbar = utils.zbuduj_pasek_z_powrotem(
            page, "Ustawienia aplikacji", "/", on_save=self.zapisz,
            czy_zmieniono=self._czy_zmieniono, ikona=ft.Icons.SETTINGS
        )

        wiersz_jednostek = ft.Row(
            [ft.Container(self.e_jednostka, expand=True), self.przelacznik_dystansu],
            spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        podpis_jednostek = ft.Text(
            "km albo mile — liczniki, dystanse, progi i raporty. Dane zostają w km, więc "
            "przełączać można bez obaw; jednostka zużycia podpowie się sama.",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
        )

        k1 = utils.karta_formularza(
            # Podpis o km i milach tuż pod przełącznikiem, którego dotyczy.
            [self.e_waluta, wiersz_jednostek, podpis_jednostek, self.e_jednostka_ev,
             paleta_sekcja, ft.Divider(height=1), czern_sekcja,
             ft.Divider(height=1), uklad_sekcja,
             ft.Divider(height=1), animacje_sekcja, ft.Divider(height=1), wibracje_sekcja,
             ft.Divider(height=1), puste_kafelki_sekcja,
             ft.Divider(height=1), historia_wyszukiwan_sekcja],
            "Wyświetlanie i wygląd", ft.Icons.TUNE, domyslnie_otwarte=True, page=page
        )
        k2 = utils.karta_formularza(
            [
                self.e_prog_km,
                self.e_prog_dni,
                ft.Text(
                    "Próg dni powyżej obowiązuje podzespoły z interwałem czasowym, gwarancje napraw "
                    "oraz każdy termin, któremu nie ustawisz własnego wyprzedzenia poniżej.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
                ft.Divider(height=1),
                ft.Text(
                    "Wyprzedzenie osobno dla każdego terminu — o kończącym się OC zwykle chce się "
                    "wiedzieć dużo wcześniej niż o dacie ważności apteczki.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
            ] + [self.dropdowny_terminow[k] for k, _ in db.PROGI_TERMINOW] + [
                ft.Divider(height=1),
                self.e_przypomnienie_licznika,
                ft.Text(
                    "Interwały, zasięg na baku i zużycie opon liczą się z ostatniego znanego przebiegu. "
                    "Gdy przez tyle dni nie pojawi się żaden wpis z przebiegiem (tankowanie, wizyta, "
                    "serwis, odczyt), dzwonek poprosi o stan licznika — i znowu po każdym takim okresie.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
            ],
            "Progi powiadomień", ft.Icons.NOTIFICATIONS_ACTIVE, domyslnie_otwarte=True, page=page
        )

        self.e_moje_imie = ft.TextField(
            label="Twoje imię / nazwa",
            value=moje_imie_val,
            hint_text="np. Kamil, Tata, Telefon Ani",
            **utils.styl_pola()
        )

        k3 = utils.karta_formularza(
            [self.e_moje_imie, ft.Text(
                "Widoczne przy wpisach (tankowania, serwis, koszty) we współdzielonych pojazdach — "
                "tak inni domownicy widzą, kto co dodał, a ekran „Podział kosztów” wie, kogo do czego przypisać.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            )],
            "Twoja atrybucja przy współdzieleniu", ft.Icons.PERSON, domyslnie_otwarte=True, page=page
        )

        # Dwadzieścia checkboxów w Ustawieniach ustawiało WIDOCZNOŚĆ, a kolejność
        # układało się dwa ekrany dalej, na kokpicie — czyli jedna decyzja
        # rozdzielona na dwa miejsca. Teraz jedno i drugie robi się tam, gdzie
        # kafelki widać; tutaj zostaje droga na skróty.
        def ulozenie_kafelkow(e):
            self.state.zakladka = 0
            self.state.kokpit_otworz_ukladanie = True
            utils.przejdz(self._page, "/")

        btn_ulozenie = ft.FilledTonalButton(
            "Ułóż kafelki kokpitu",
            icon=ft.Icons.DASHBOARD_CUSTOMIZE,
            on_click=ulozenie_kafelkow,
        )
        licznik_kafelkow = ft.Text(
            f"Na kokpicie: {len(widgety_wlaczone)} z {len(db.KOKPIT_WIDGETY)} kafelków.",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
        )

        k_kosz = utils.karta_formularza(
            [
                self.e_dni_kosza,
                ft.Text(
                    "Usunięty wpis albo pojazd nie znika od razu — trafia do kosza razem ze "
                    "zdjęciami i plikami (pojazd z całą historią), skąd wraca jednym dotknięciem. Kosz otworzysz "
                    "z menu bocznego (Garaż i osoby › Kosz). Po upływie tego czasu pozycje kasują się "
                    "same przy starcie aplikacji; przy ustawieniu „Nigdy” czyścisz kosz sam.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
            ],
            "Kosz na usunięte wpisy i pojazdy", ft.Icons.DELETE_SWEEP, domyslnie_otwarte=True, page=page
        )

        self._stan_poczatkowy = self._migawka_formularza()

        naglowek_kokpitu = []
        if self.kokpit_auto_id:
            naglowek_kokpitu.append(ft.Container(
                padding=ft.Padding(10, 8, 10, 8),
                border_radius=utils.RADIUS["sm"],
                bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.PRIMARY),
                content=ft.Row([
                    ft.Icon(ft.Icons.DIRECTIONS_CAR, size=16, color=ft.Colors.PRIMARY),
                    ft.Text(
                        (f"Układ własny pojazdu „{state.auto_nazwa}”"
                         if self.kokpit_wlasny else
                         f"„{state.auto_nazwa}” korzysta ze wspólnego układu"),
                        size=12, weight="bold", color=ft.Colors.PRIMARY, expand=True
                    ),
                ], spacing=6)
            ))

        # Odpięcie od wspólnego układu jest odwracalne — ten przycisk kasuje
        # własny układ pojazdu, więc auto znów podąża za wspólnym.
        self.btn_kokpit_wspolny = ft.TextButton(
            "Wróć do wspólnego układu",
            icon=ft.Icons.SETTINGS_BACKUP_RESTORE,
            visible=bool(self.kokpit_auto_id) and self.kokpit_wlasny,
            on_click=self._przywroc_kokpit_wspolny,
        )

        k_kokpit = utils.karta_formularza(
            naglowek_kokpitu + [
                ft.Text(
                    "Kafelki układa się wprost na kokpicie: przytrzymaj dowolny kafelek (albo użyj "
                    "przycisku niżej), a potem przeciągnij go tam, gdzie ma stanąć. Krzyżyk zdejmuje "
                    "kafelek z kokpitu, „Dodaj kafelek” na końcu siatki przywraca zdjęte — razem "
                    "z kafelkami akcji, które od razu dodają tankowanie albo zapisują stan licznika.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
                ft.Text(
                    "Kokpit jest osobny dla każdego pojazdu. Dopóki nie zmienisz go przy konkretnym "
                    "aucie, korzysta ono ze wspólnego układu i podąża za jego zmianami.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
            ] + [licznik_kafelkow, btn_ulozenie, self.btn_kokpit_wspolny],
            "Kokpit ekranu głównego", ft.Icons.DASHBOARD_CUSTOMIZE, domyslnie_otwarte=True, page=page
        )

        info = ft.Container(
            padding=15,
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY),
            content=ft.Row([
                ft.Icon(ft.Icons.INFO_OUTLINE, color=ft.Colors.PRIMARY, size=18),
                ft.Text(
                    "Zmiana waluty nie przelicza kwot — zmienia tylko wyświetlany symbol.",
                    size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True
                )
            ], spacing=8)
        )

        # Zdrowie danych (N-08) przejęło scalanie duplikatów nazw razem z resztą poprawek danych.
        k_zdrowie = None
        if state.auto_id:
            zdrowie = db.podsumowanie_zdrowia_danych(state.auto_id)
            kolor_zdrowia = utils.kolor_zdrowia(zdrowie)
            k_zdrowie = utils.karta_formularza(
                [
                    ft.Text(
                        "Cofki licznika, dziwne ceny, przerwany ciąg „do pełna”, martwe pliki, duplikaty nazw "
                        "i puste pola pojazdu w jednym miejscu — przy każdej poprawka albo wpis do otwarcia.",
                        size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                    ),
                    ft.Row([
                        ft.Icon(ft.Icons.WARNING_AMBER if zdrowie["razem"] else ft.Icons.CHECK_CIRCLE_OUTLINE,
                                size=18, color=kolor_zdrowia),
                        ft.Text(
                            utils.liczba_do_sprawdzenia(zdrowie["razem"]) if zdrowie["razem"]
                            else "Dane tego pojazdu bez zastrzeżeń",
                            size=12, color=kolor_zdrowia if zdrowie["razem"] else ft.Colors.ON_SURFACE_VARIANT,
                            expand=True,
                        ),
                    ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.OutlinedButton("Otwórz Zdrowie danych", icon=ft.Icons.HEALTH_AND_SAFETY,
                                      on_click=lambda e: utils.przejdz(page, "/zdrowie-danych")),
                ],
                "Zdrowie danych", ft.Icons.HEALTH_AND_SAFETY, domyslnie_otwarte=bool(zdrowie["razem"]), page=page
            )

        # --- DZIENNIK BŁĘDÓW ---
        # Karta zwinięta, dopóki w logu nie ma błędu. Ikona pozycyjnie (pole `icon` albo
        # `name` zależnie od wersji Fleta; podmienia utils.ustaw_ikone).
        self.ikona_logu = ft.Icon(ft.Icons.HISTORY, size=18)
        self.opis_logu = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        self.opis_ostatniego_bledu = ft.Text(
            size=11, italic=True, color=utils.KOLOR_STATUS["warning"], visible=False
        )
        dane_logu = self._odswiez_stan_logu(aktualizuj=False)
        awaria = log.awaria_do_zgloszenia()

        k_log = utils.karta_formularza(
            [
                ft.Text(
                    "Aplikacja w dziesiątkach miejsc świadomie idzie dalej mimo błędu — inaczej "
                    "jedna nieodświeżona kontrolka potrafiłaby zabić cały ekran. Log zapisuje, "
                    "co przy tym zostało połknięte, razem z nazwą otwartego wtedy ekranu. To on "
                    "zamienia „u mnie nie działa” w informację, z którą da się cokolwiek zrobić.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
                ft.Row([self.ikona_logu, self.opis_logu], spacing=6,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.opis_ostatniego_bledu,
                ft.Row([
                    ft.FilledTonalButton("Wyślij log", icon=ft.Icons.SHARE, on_click=self._wyslij_log),
                    ft.OutlinedButton("Podgląd", icon=ft.Icons.VISIBILITY_OUTLINED,
                                      on_click=self._podglad_logu),
                    ft.TextButton("Wyczyść", icon=ft.Icons.DELETE_OUTLINE,
                                  style=ft.ButtonStyle(color=utils.KOLOR_STATUS["destructive"]),
                                  on_click=self._wyczysc_log),
                ], wrap=True, spacing=8, run_spacing=8),
                ft.Text(
                    "Wysyłany plik ma nagłówek z wersją aplikacji i Fleta, platformą i wersją schematu bazy — "
                    "czyli tym, o co przy każdym zgłoszeniu trzeba dopytywać osobno. Nie ma w nim "
                    "VIN-ów, numerów polis, telefonów ani kwot.",
                    size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                ),
            ],
            "Dziennik błędów", ft.Icons.BUG_REPORT,
            domyslnie_otwarte=bool(dane_logu["bledy"] or awaria), page=page
        )

        k_kopia, kopia_wymaga_uwagi = self._karta_kopii()
        karty = [k for k in (k1, k2, self._karta_powiadomien_telefonu(), k3, k_kokpit, k_kopia, k_kosz, k_zdrowie,
                             k_log, self._karta_o_aplikacji())
                 if k is not None]
        if kopia_wymaga_uwagi:
            # Baner zaległej kopii na kokpicie prowadzi tutaj — karta z problemem
            # staje na górze, zamiast czekać pod czterema rozwiniętymi kartami.
            karty.remove(k_kopia)
            karty.insert(0, k_kopia)
        if awaria:
            # Tak samo baner po awarii — Dziennik błędów nad wszystkim.
            karty.remove(k_log)
            karty.insert(0, k_log)

        elementy = karty + [info, utils.przyciski_akcji(page, "Zapisz ustawienia", self.zapisz, "/")]

        super().__init__(
            route="/ustawienia",
            padding=15, spacing=15, appbar=appbar, controls=elementy, scroll=ft.ScrollMode.AUTO
        )

    # ================= O APLIKACJI =================

    def _karta_o_aplikacji(self):
        """Wersja (najnowsze wydanie z listy „Co nowego”, db/nowosci.py), wejście
        na listę zmian i przełącznik otwierania jej samej po aktualizacji.
        Wersja stoi też w tytule karty — widać ją bez rozwijania."""
        wersja = db.WERSJA_APLIKACJI
        dzien = db.data_wydania(wersja)

        # Zapis od razu, jak przy animacjach: przełącznik decyduje o NASTĘPNYM
        # starcie, więc trzymanie go w „niezapisanych zmianach” nic by nie dało.
        def przelacz_nowosci(e):
            db.zapisz_pokazywanie_nowosci_po_aktualizacji(bool(self.e_nowosci.value))

        self.e_nowosci = ft.Switch(
            label="Pokazuj nowości po aktualizacji",
            value=db.czy_pokazywac_nowosci_po_aktualizacji(),
            on_change=przelacz_nowosci,
        )
        return utils.karta_formularza(
            [
                ft.Row([
                    utils.logo_aplikacji(112),
                    utils.wartosc(db.NAZWA_APLIKACJI, size=utils.FS["heading"]),
                ], spacing=utils.SPACING["md"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Icon(ft.Icons.NEW_RELEASES, size=20, color=ft.Colors.PRIMARY),
                    ft.Column([
                        utils.wartosc(f"Wersja {wersja}"),
                        utils.podpis(f"Wydana {utils.formatuj_date_pl(dzien)}" if dzien else "Bez daty wydania"),
                    ], spacing=0, tight=True, expand=True),
                    ft.FilledTonalButton("Co nowego", icon=ft.Icons.ARROW_FORWARD,
                                         on_click=lambda e: utils.przejdz(self._page, "/co-nowego")),
                ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Icon(ft.Icons.PRIVACY_TIP, size=20, color=ft.Colors.PRIMARY),
                    ft.Column([
                        utils.wartosc("Polityka prywatności"),
                        utils.podpis("Co zostaje w telefonie, a co trafia do chmury"),
                    ], spacing=0, tight=True, expand=True),
                    ft.FilledTonalButton("Otwórz", icon=ft.Icons.ARROW_FORWARD,
                                         on_click=lambda e: utils.przejdz(self._page, "/polityka")),
                ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Icon(ft.Icons.COPYRIGHT, size=20, color=ft.Colors.PRIMARY),
                    ft.Column([
                        utils.wartosc("Licencje"),
                        utils.podpis("Ikony i biblioteki open source, z których korzysta aplikacja"),
                    ], spacing=0, tight=True, expand=True),
                    ft.FilledTonalButton("Otwórz", icon=ft.Icons.ARROW_FORWARD,
                                         on_click=lambda e: utils.przejdz(self._page, "/licencje")),
                ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Icon(ft.Icons.WORKSPACE_PREMIUM, size=20, color=utils.KOLOR_STATUS["accent"]),
                    ft.Column([
                        utils.wartosc("Premium"),
                        utils.podpis(self._opis_premium()),
                    ], spacing=0, tight=True, expand=True),
                    ft.FilledTonalButton("Otwórz", icon=ft.Icons.ARROW_FORWARD,
                                         on_click=lambda e: utils.przejdz(self._page, "/premium")),
                ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                *self._wiersz_prywatnosci_reklam(),
                ft.Column([
                    self.e_nowosci,
                    ft.Text(
                        "Po aktualizacji aplikacja raz pokazuje, co się zmieniło, a „Pokaż” przy każdej "
                        "nowości prowadzi prosto do niej. Wyłączone: lista czeka w menu bocznym "
                        "(Aplikacja › Co nowego) z liczbą nowości przy pozycji. Ta sama wersja stoi "
                        "w informacjach o aplikacji w Androidzie i w nagłówku wysyłanego logu.",
                        size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
                    ),
                ], spacing=4),
            ],
            f"O aplikacji · wersja {wersja}", ft.Icons.INFO_OUTLINE, domyslnie_otwarte=False, page=self._page
        )

    @staticmethod
    def _opis_premium():
        if not db.wersja_sklepowa():
            return "Ta wersja ma wszystko odblokowane"
        if db.czy_premium_kupione():
            return "Kupione — bez reklam i bez limitu aut"
        return "Bez reklam, więcej aut i udostępnianie"

    def _wiersz_prywatnosci_reklam(self):
        """Stałe wejście do zmiany zgody na reklamy (RODO) — tylko gdy są reklamy."""
        if not db.czy_pokazywac_reklamy():
            return []

        async def zmien(e):
            await utils.pokaz_opcje_prywatnosci_reklam(self._page)

        return [ft.Row([
            ft.Icon(ft.Icons.ADS_CLICK, size=20, color=ft.Colors.PRIMARY),
            ft.Column([
                utils.wartosc("Prywatność reklam"),
                utils.podpis("Zgoda na reklamy dopasowane do Ciebie"),
            ], spacing=0, tight=True, expand=True),
            ft.FilledTonalButton("Zmień", icon=ft.Icons.TUNE, on_click=zmien),
        ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER)]

    # ================= POWIADOMIENIA NA TELEFONIE =================

    def _karta_powiadomien_telefonu(self):
        """Powiadomienia na telefonie (utils/powiadomienia_telefonu.py): włącznik, zgoda telefonu,
        godzina, rodzaje i próbne powiadomienie. Zapis od razu (bez „Zapisz ustawienia”), plan idzie
        do telefonu w tle."""
        tytul, ikona = "Powiadomienia na telefonie", ft.Icons.NOTIFICATIONS_OUTLINED
        if not utils.powiadomienia_dostepne(self._page):
            return utils.karta_formularza([ft.Text(
                "Przypomnienia o terminach przychodzą na telefonie z Androidem — tam je włączysz i ustawisz.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            )], tytul, ikona, domyslnie_otwarte=False, page=self._page)

        self.e_powiadomienia = ft.Switch(
            label="Przypominaj o terminach", value=db.czy_powiadomienia_telefonu(),
            on_change=self._przelacz_powiadomienia,
        )
        self.ikona_zgody = ft.Icon(ft.Icons.NOTIFICATIONS_OUTLINED, size=18, color=ft.Colors.ON_SURFACE_VARIANT)
        self.opis_zgody = utils.podpis("Sprawdzam, czy telefon pokazuje powiadomienia aplikacji…", max_lines=2)
        self.btn_zgody = ft.TextButton("Zezwól", icon=ft.Icons.NOTIFICATIONS_ACTIVE, visible=False,
                                       on_click=self._zezwol_na_powiadomienia)
        self.wiersz_zgody = ft.Row([self.ikona_zgody, ft.Column([self.opis_zgody], expand=True), self.btn_zgody],
                                   spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.e_godzina_powiadomien = ft.Dropdown(
            label="Godzina przypomnień",
            options=[ft.DropdownOption(key=str(g), text=f"{g}:00") for g in db.GODZINY_POWIADOMIEN],
            value=str(db.pobierz_godzine_powiadomien()),
            on_select=self._zmien_powiadomienia,
            **utils.styl_dropdown()
        )
        wlaczone = db.pobierz_rodzaje_powiadomien()
        self.e_rodzaje_powiadomien = {
            klucz: ft.Checkbox(label=f"{etykieta} — {opis}", value=klucz in wlaczone,
                               on_change=self._zmien_powiadomienia)
            for klucz, etykieta, opis in db.RODZAJE_POWIADOMIEN_TELEFONU
        }
        self._page.run_task(self._odswiez_zgode)

        zawartosc = [
            self.e_powiadomienia,
            self.wiersz_zgody,
            self.e_godzina_powiadomien,
            ft.Text(
                "Termin przypomina na progu z „Progów powiadomień”, dzień przed i rano w dniu terminu, a po "
                "terminie co 3 dni przez miesiąc. Wymiany liczone kilometrami dostają datę z prognozy średniej "
                "jazdy. Odłożone w dzwonku milczą do końca drzemki, a dotknięcie powiadomienia otwiera dzwonek "
                "jego auta.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.Divider(height=1),
            utils.etykieta("O czym przypominać"),
        ] + [utils.pole_wyboru(self.e_rodzaje_powiadomien[k]) for k, _, _ in db.RODZAJE_POWIADOMIEN_TELEFONU] + [
            ft.Divider(height=1),
            ft.FilledTonalButton("Wyślij próbne powiadomienie", icon=ft.Icons.NOTIFICATIONS_ACTIVE,
                                 on_click=self._probne_powiadomienie),
        ]
        return utils.karta_formularza(zawartosc, tytul, ikona, domyslnie_otwarte=True, page=self._page)

    async def _odswiez_zgode(self):
        zgoda = await utils.stan_zgody(self._page)
        if zgoda is None:
            opis, ikona, kolor = ("Nie udało się sprawdzić, czy telefon pokazuje powiadomienia.",
                                  ft.Icons.NOTIFICATIONS_OUTLINED, ft.Colors.ON_SURFACE_VARIANT)
        elif zgoda:
            opis, ikona, kolor = ("Telefon pokazuje powiadomienia aplikacji.",
                                  ft.Icons.NOTIFICATIONS_ACTIVE, utils.KOLOR_STATUS["ok"])
        else:
            opis, ikona, kolor = ("Telefon nie pokazuje powiadomień aplikacji — bez zgody przypomnienia nie przyjdą.",
                                  ft.Icons.NOTIFICATIONS_OFF, utils.KOLOR_STATUS["warning"])
        self.opis_zgody.value, self.ikona_zgody.icon, self.ikona_zgody.color = opis, ikona, kolor
        self.btn_zgody.visible = zgoda is False
        try:
            self.wiersz_zgody.update()
        except RuntimeError:
            return  # Ustawienia zamknięte, zanim telefon odpowiedział — nie ma czego odświeżać.
        except Exception:
            log.polkniety("odświeżenie zgody na powiadomienia w Ustawieniach")

    def _przelacz_powiadomienia(self, e=None):
        db.zapisz_powiadomienia_telefonu(bool(self.e_powiadomienia.value))
        self._page.run_task(self._po_przelaczeniu_powiadomien)

    async def _po_przelaczeniu_powiadomien(self):
        if self.e_powiadomienia.value:
            await utils.popros_o_zgode(self._page)
        await utils.zaplanuj_powiadomienia(self._page, self.state)
        await self._odswiez_zgode()

    def _zmien_powiadomienia(self, e=None):
        db.zapisz_godzine_powiadomien(self.e_godzina_powiadomien.value)
        db.zapisz_rodzaje_powiadomien([k for k, pole in self.e_rodzaje_powiadomien.items() if pole.value])
        utils.zaplanuj_powiadomienia_w_tle(self._page, self.state)

    async def _zezwol_na_powiadomienia(self, e=None):
        await utils.popros_o_zgode(self._page)
        await self._odswiez_zgode()

    async def _probne_powiadomienie(self, e=None):
        wynik = await utils.wyslij_probne_powiadomienie(self._page)
        if wynik == "wyslane":
            utils.pokaz_komunikat(self._page, "Wysłane — powiadomienie powinno pojawić się u góry ekranu.")
        elif wynik == "bez_zgody":
            utils.pokaz_komunikat(self._page, "Telefon nie pozwala aplikacji pokazywać powiadomień — zezwól "
                                              "w ustawieniach telefonu.", utils.KOLOR_STATUS["warning"])
        else:
            utils.pokaz_komunikat(self._page, "Nie udało się wysłać powiadomienia — szczegóły w Dzienniku błędów.",
                                  utils.KOLOR_STATUS["error"])
        await self._odswiez_zgode()

    # ================= KOPIA ZAPASOWA =================

    def _karta_kopii(self):
        """Karta „Kopia zapasowa”: rytm i folder kopii automatycznej, stan ostatniej,
        „Zrób kopię teraz”, lista kopii z „Wczytaj”. Zapis od razu (bez „Zapisz
        ustawienia”). Zwraca (karta, czy_wymaga_uwagi)."""
        stan = db.stan_kopii_zapasowej()

        self.e_kopia_auto = ft.Switch(
            label="Automatyczna kopia przy starcie",
            value=stan["wlaczona"],
            on_change=self._przelacz_kopie_automatyczna,
        )
        self.e_kopia_co_dni = ft.Dropdown(
            label="Co ile dni",
            options=[ft.DropdownOption(key=str(d), text=utils.formatuj_dni(d)) for d in db.KOPIA_CO_DNI_OPCJE],
            value=str(stan["co_dni"]),
            on_select=self._zmien_rytm_kopii,
            **utils.styl_dropdown()
        )
        self.e_kopia_ile = ft.Dropdown(
            label="Ile kopii trzymać",
            options=[ft.DropdownOption(key=str(n), text=db.liczba_z_odmiana(n, "kopia", "kopie", "kopii"))
                     for n in db.KOPIA_ILE_OPCJE],
            value=str(stan["ile"]),
            on_select=self._zmien_rytm_kopii,
            **utils.styl_dropdown()
        )
        self.kopia_folder = ft.Text(size=utils.FS["label"], selectable=True)
        self.btn_kopia_domyslny = ft.TextButton(
            "Domyślny", icon=ft.Icons.RESTART_ALT, on_click=self._domyslny_folder_kopii,
        )
        self.kopia_stan = ft.Column(spacing=2, tight=True)
        self.kopia_lista = ft.Column(spacing=utils.SPACING["xs"], tight=True)
        self._odswiez_karte_kopii(stan, aktualizuj=False)

        zawartosc = [
            self.e_kopia_auto,
            ft.Row([ft.Container(self.e_kopia_co_dni, expand=True), ft.Container(self.e_kopia_ile, expand=True)],
                   spacing=utils.SPACING["sm"]),
            ft.Text(
                "Przy starcie aplikacji i po jej powrocie z tła, gdy od ostatniej kopii minęło tyle "
                "dni, aplikacja po cichu zapisuje ZIP z bazą, zdjęciami i koszem do folderu niżej "
                "i zostawia tylko ostatnie kopie. Starsze kasuje dopiero wtedy, gdy nowa przejdzie "
                "sprawdzenie. Przy wyłączonej kopii automatycznej ten sam rytm mówi, po ilu dniach "
                "bez kopii kokpit zacznie przypominać. Kopia zapisana ręcznie („Kopia zapasowa bazy” "
                "w szufladzie) też się liczy.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.Divider(height=1),
            ft.Row([
                ft.Icon(ft.Icons.FOLDER_OUTLINED, size=18, color=ft.Colors.PRIMARY),
                ft.Column([utils.etykieta("Folder kopii"), self.kopia_folder], spacing=0, tight=True, expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([
                ft.OutlinedButton("Zmień folder", icon=ft.Icons.FOLDER_OPEN, on_click=self._wybierz_folder_kopii),
                self.btn_kopia_domyslny,
            ], wrap=True, spacing=8, run_spacing=8),
            ft.Text(
                "Na telefonie wybieraj folder w Dokumentach albo Pobranych — tam Android pozwala "
                "aplikacji zapisywać, a kopie zostają nawet po jej odinstalowaniu. Przed utratą "
                "samego telefonu chroni dopiero kopia przeniesiona gdzie indziej, np. udostępniona "
                "na Dysk z „Kopii zapasowej bazy”.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.Divider(height=1),
            self.kopia_stan,
            ft.FilledTonalButton("Zrób kopię teraz", icon=ft.Icons.BACKUP, on_click=self._zrob_kopie_teraz),
            self.kopia_lista,
        ]
        wymaga_uwagi = bool(stan["zalegla"] or stan["blad"])
        karta = utils.karta_formularza(
            zawartosc, "Kopia zapasowa", ft.Icons.BACKUP, domyslnie_otwarte=wymaga_uwagi, page=self._page
        )
        return karta, wymaga_uwagi

    def _odswiez_karte_kopii(self, stan=None, aktualizuj=True):
        """Stan, folder i lista kopii od nowa — po każdej zmianie w karcie
        i po „Zrób kopię teraz”."""
        stan = stan or db.stan_kopii_zapasowej()
        self.kopia_folder.value = stan["folder"]
        self.btn_kopia_domyslny.visible = not stan["folder_domyslny"]

        if stan["ostatnia"] is None:
            ikona, kolor = ft.Icons.WARNING_AMBER, utils.KOLOR_STATUS["warning"]
            linia = "Nie ma jeszcze żadnej kopii"
        else:
            zalegla = stan["zalegla"]
            ikona = ft.Icons.WARNING_AMBER if zalegla else ft.Icons.CHECK_CIRCLE_OUTLINE
            kolor = utils.KOLOR_STATUS["warning"] if zalegla else utils.KOLOR_STATUS["ok"]
            linia = f"Ostatnia kopia: {utils.moment_kopii(stan['ostatnia'])} ({stan['rodzaj_ostatniej']})"
        self.kopia_stan.controls = [ft.Row([
            ft.Icon(ikona, size=18, color=kolor),
            ft.Text(linia, size=12, expand=True),
        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)]
        if stan["blad"]:
            self.kopia_stan.controls.append(ft.Text(
                f"Ostatnia próba kopii nie wyszła: {stan['blad']}",
                size=11, italic=True, color=utils.KOLOR_STATUS["warning"],
            ))

        kopie = db.lista_kopii(stan["folder"])
        if not kopie:
            self.kopia_lista.controls = [utils.podpis("W tym folderze nie ma jeszcze kopii automatycznych.")]
        else:
            wiersze = [utils.etykieta(f"Kopie w folderze ({len(kopie)}), od najnowszej")]
            for kopia in kopie:
                wiersze.append(ft.Row([
                    ft.Column([
                        utils.wartosc(utils.moment_kopii(kopia["data"]), size=utils.FS["body"]),
                        utils.podpis(utils.formatuj_rozmiar(kopia["rozmiar"])),
                    ], spacing=0, tight=True, expand=True),
                    ft.TextButton("Wczytaj", icon=ft.Icons.SETTINGS_BACKUP_RESTORE,
                                  on_click=lambda e, k=kopia: self._wczytaj_kopie(k)),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
            self.kopia_lista.controls = wiersze

        if aktualizuj:
            try:
                self._page.update()
            except Exception:
                log.polkniety("odświeżenie karty kopii zapasowej")

    def _przelacz_kopie_automatyczna(self, e=None):
        db.zapisz_kopie_automatyczna(bool(self.e_kopia_auto.value))
        self._odswiez_karte_kopii()

    def _zmien_rytm_kopii(self, e=None):
        # Mniejsza liczba kopii nie kasuje niczego od razu — nadmiar zabierze
        # rotacja przy następnej kopii, gdy nowa już będzie w folderze.
        db.zapisz_kopie_co_dni(self.e_kopia_co_dni.value)
        db.zapisz_ile_kopii(self.e_kopia_ile.value)
        self._odswiez_karte_kopii()

    def _domyslny_folder_kopii(self, e=None):
        db.zapisz_folder_kopii(None)
        self._odswiez_karte_kopii()

    def _wybierz_folder_kopii(self, e=None):
        async def wybierz():
            wybieracz = getattr(self._page, "zalacznik_picker", None)
            if wybieracz is None:
                utils.pokaz_komunikat(self._page, "Wybór folderu jest niedostępny w tej wersji aplikacji.",
                                      utils.KOLOR_STATUS["error"])
                return
            try:
                folder = await wybieracz.get_directory_path(
                    dialog_title="Folder kopii zapasowych", initial_directory=db.pobierz_folder_kopii())
            except Exception as ex:
                utils.pokaz_komunikat(self._page, f"Nie udało się otworzyć wyboru folderu: {ex}",
                                      utils.KOLOR_STATUS["error"])
                return
            if not folder:
                return
            # Plik próbny, zanim folder trafi do ustawień: na Androidzie o tym,
            # czy wolno pisać, decyduje miejsce, a wybór folderu tego nie sprawdza.
            wolno, powod = await asyncio.to_thread(db.sprawdz_folder_kopii, folder)
            if not wolno:
                utils.pokaz_ostrzezenie(self._page, "Tu kopia się nie zapisze",
                                        f"{powod[:1].upper()}{powod[1:]}.\n\nFolder: {folder}")
                return
            db.zapisz_folder_kopii(folder)
            self._odswiez_karte_kopii()
            utils.pokaz_komunikat(self._page, "Kopie będą trafiać do wybranego folderu.")

        self._page.run_task(wybierz)

    def _zrob_kopie_teraz(self, e=None):
        utils.zrob_kopie_teraz(self._page, po_zakonczeniu=lambda wynik: self._odswiez_karte_kopii())

    def _wczytaj_kopie(self, kopia):
        wczytaj = getattr(self._page, "wczytaj_kopie", None)
        if wczytaj is None:
            utils.pokaz_komunikat(self._page, "Wczytywanie kopii jest niedostępne w tej wersji aplikacji.",
                                  utils.KOLOR_STATUS["error"])
            return

        async def wykonaj_async():
            await wczytaj(kopia["sciezka"])

        # Podgląd zamiast ogólnego pytania: widać, z którego dnia jest kopia, ile
        # w niej wpisów i czy zgadza się z manifestem — zanim cokolwiek zniknie.
        utils.zapytaj_o_wczytanie_kopii(
            self._page, kopia["sciezka"], lambda: self._page.run_task(wykonaj_async),
        )

    # ================= DZIENNIK BŁĘDÓW =================

    def _odswiez_stan_logu(self, aktualizuj=True):
        """Jedno miejsce, w którym karta bierze swój stan — wołane przy budowie
        widoku i po wyczyszczeniu logu."""
        dane = log.podsumowanie()

        if not dane["wpisy"]:
            utils.ustaw_ikone(self.ikona_logu, ft.Icons.CHECK_CIRCLE_OUTLINE)
            self.ikona_logu.color = utils.KOLOR_STATUS["ok"]
            self.opis_logu.value = "Log jest pusty — nic się jeszcze nie zapisało."
        else:
            ma_bledy = bool(dane["bledy"])
            utils.ustaw_ikone(self.ikona_logu, ft.Icons.BUG_REPORT if ma_bledy else ft.Icons.HISTORY)
            self.ikona_logu.color = utils.KOLOR_STATUS["error"] if ma_bledy else ft.Colors.ON_SURFACE_VARIANT
            self.opis_logu.value = (
                f"{dane['wpisy']} {log.odmien(dane['wpisy'], 'wpis', 'wpisy', 'wpisów')} · "
                f"{dane['bledy']} {log.odmien(dane['bledy'], 'błąd', 'błędy', 'błędów')}, "
                f"{dane['ostrzezenia']} {log.odmien(dane['ostrzezenia'], 'ostrzeżenie', 'ostrzeżenia', 'ostrzeżeń')} · "
                f"{log.formatuj_rozmiar(dane['rozmiar'])}"
            )

        ostatni = dane["ostatni_blad"]
        self.opis_ostatniego_bledu.value = f"Ostatni błąd: {ostatni[0]} — {ostatni[1][:100]}" if ostatni else ""
        self.opis_ostatniego_bledu.visible = bool(ostatni)

        if aktualizuj:
            try:
                self._page.update()
            except Exception:
                log.polkniety("odświeżenie karty dziennika błędów")
        return dane

    def _podglad_logu(self, e=None):
        """Ostatnie wpisy w arkuszu dolnym. Podgląd jest tu warunkiem wysyłki,
        nie ozdobą: nikt nie wysyła pliku, którego nie widział na oczy."""
        tekst = log.ostatnie_linie(200).strip() or "Log jest pusty."
        plaszczyzna = utils.powierzchnia(self._page, "blok")

        bs = ft.BottomSheet(ft.Container(padding=ft.Padding(16, 16, 16, 8), bgcolor=ft.Colors.SURFACE))
        bs.content.content = ft.Column([
            ft.Row([
                ft.Icon(ft.Icons.BUG_REPORT, size=22, color=ft.Colors.PRIMARY),
                ft.Column([
                    ft.Text("Dziennik błędów", weight="bold", size=18, color=ft.Colors.PRIMARY),
                    ft.Text("Ostatnie wpisy, od najstarszego", size=utils.FS["caption"],
                            color=ft.Colors.ON_SURFACE_VARIANT),
                ], spacing=0, tight=True, expand=True),
                ft.IconButton(
                    icon=ft.Icons.CONTENT_COPY, icon_size=20, tooltip="Kopiuj do schowka",
                    on_click=lambda e, t=tekst: utils.kopiuj_do_schowka(self._page, t, "Log skopiowany"),
                ),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Divider(height=14),
            ft.Container(
                padding=10,
                **plaszczyzna,
                content=ft.Column(
                    [ft.Text(tekst, size=10, font_family="monospace",
                             color=ft.Colors.ON_SURFACE_VARIANT)],
                    scroll=ft.ScrollMode.AUTO, height=320, spacing=0,
                ),
            ),
        ], tight=True, spacing=8)
        utils.otworz_dno(self._page, bs)

    async def _wyslij_log(self, e=None):
        """Ta sama wysyłka co z banera po awarii na kokpicie (utils/dziennik_bledow.py)."""
        await utils.wyslij_log(self._page)

    def _wyczysc_log(self, e=None):
        def wykonaj():
            log.wyczysc()
            log.zapisz("Dziennik wyczyszczony z Ustawień")
            self._odswiez_stan_logu()
            utils.pokaz_komunikat(self._page, "Dziennik błędów wyczyszczony.")

        utils.potwierdz(
            self._page, "Wyczyścić dziennik?",
            "Zapisane błędy przepadną — także te, których jeszcze nikt nie widział. "
            "Nowe wpisy zapisują się dalej.",
            wykonaj, tekst_potwierdzenia="Wyczyść",
        )

    def _przywroc_kokpit_wspolny(self, e):
        """Kasuje własny układ pojazdu i przeładowuje ekran, żeby checkboxy
        pokazały to, co auto właśnie odziedziczyło ze wspólnego układu."""
        def wykonaj():
            db.przywroc_kokpit_wspolny(self.kokpit_auto_id)
            utils.przejdz(self._page, "/ustawienia")
            utils.pokaz_komunikat(
                self._page,
                f"„{self.state.auto_nazwa}” korzysta znów ze wspólnego kokpitu.",
                utils.KOLOR_STATUS["ok"],
            )

        utils.potwierdz(
            self._page,
            "Wrócić do wspólnego układu?",
            f"Własny kokpit pojazdu „{self.state.auto_nazwa}” zostanie skasowany, a auto "
            "wróci do układu wspólnego dla całego garażu. Niezapisane zmiany w tym "
            "formularzu przepadną.",
            wykonaj,
            tekst_potwierdzenia="Wróć do wspólnego",
        )

    def _segmenty_dystansu(self):
        return utils.segmented_control(
            self._page, [(j, i) for i, j in enumerate(db.JEDNOSTKI_DYSTANSU)],
            db.JEDNOSTKI_DYSTANSU.index(self.jednostka_dystansu), self._przelacz_dystans,
        )

    ETYKIETY_SKALI_TEKSTU = {"mniejszy": "Mniejszy", "normalny": "Normalny", "wiekszy": "Większy"}

    def _przelacznik_skali_tekstu(self):
        skale = list(db.SKALE_TEKSTU)
        kontener = ft.Container()

        def wybierz(idx):
            skala = skale[idx]
            if skala == db.pobierz_skale_tekstu():
                return
            db.zapisz_skale_tekstu(skala)
            utils.ustaw_skale_tekstu(db.SKALE_TEKSTU[skala])
            utils.zastosuj_motywy(self._page, self.wybrany_kolor)
            if self._czy_zmieniono():
                kontener.content = utils.segmented_control(
                    self._page, [(self.ETYKIETY_SKALI_TEKSTU[s], i) for i, s in enumerate(skale)], idx, wybierz)
                self._page.update()
                utils.pokaz_komunikat(self._page, "Napisy tego ekranu zmienią się po zapisaniu ustawień.")
            else:
                utils.przejdz(self._page, "/ustawienia")

        kontener.content = utils.segmented_control(
            self._page, [(self.ETYKIETY_SKALI_TEKSTU[s], i) for i, s in enumerate(skale)],
            skale.index(db.pobierz_skale_tekstu()), wybierz)
        return kontener

    def _przelacznik_gestosci(self):
        gestosci = list(db.GESTOSCI_LIST)
        kontener = ft.Container()

        def wybierz(idx):
            db.zapisz_gestosc_list(gestosci[idx])
            kontener.content = utils.segmented_control(
                self._page, [(g.capitalize(), i) for i, g in enumerate(gestosci)], idx, wybierz)
            self._page.update()

        kontener.content = utils.segmented_control(
            self._page, [(g.capitalize(), i) for i, g in enumerate(gestosci)],
            gestosci.index(db.pobierz_gestosc_list()), wybierz)
        return kontener

    def _ustaw_opcje_progu(self, prog_km):
        """Lista progów w bieżącej jednostce; zapis dalej w km. Próg spoza listy
        zostaje jako dodatkowa opcja — nic nie zmienia się bez ruchu człowieka."""
        j = self.jednostka_dystansu
        prog_km = prog_km or db.najblizszy_prog_km(db.PROG_KM_POWIADOMIEN, j)
        self.e_prog_km.label = f"Wymiany: przypomnij na tyle {db.slowo_dystansu('dopelniacz', j)} przed"
        self.e_prog_km.options = [ft.DropdownOption(key=str(km), text=tekst)
                                  for km, tekst in db.opcje_progow_km(j, obecny_km=prog_km)]
        self.e_prog_km.value = str(int(prog_km))

    def _przelacz_dystans(self, idx):
        nowa = db.JEDNOSTKI_DYSTANSU[idx]
        stara = self.jednostka_dystansu
        if nowa == stara:
            return
        self._pary_przy_jednostce[stara] = (self.e_jednostka.value, self.e_jednostka_ev.value)
        if nowa in self._pary_przy_jednostce:
            self.e_jednostka.value, self.e_jednostka_ev.value = self._pary_przy_jednostce[nowa]
        else:
            pary = db.PARY_JEDNOSTEK_ZUZYCIA[nowa]
            self.e_jednostka.value = pary.get(self.e_jednostka.value, self.e_jednostka.value)
            self.e_jednostka_ev.value = pary.get(self.e_jednostka_ev.value, self.e_jednostka_ev.value)
        self.jednostka_dystansu = nowa
        # Próg przechodzi na najbliższy okrągły w nowej jednostce: 1500 km → 1000 mi.
        self._ustaw_opcje_progu(db.najblizszy_prog_km(utils.parsuj_int(self.e_prog_km.value, None), nowa))
        self.przelacznik_dystansu.content = self._segmenty_dystansu()
        try:
            self._page.update()
        except Exception:
            log.polkniety("odświeżenie Ustawień po zmianie jednostki dystansu")

    def _migawka_formularza(self):
        return (self.e_waluta.value, self.e_jednostka.value, self.e_jednostka_ev.value, self.jednostka_dystansu,
                self.e_prog_km.value, self.e_prog_dni.value,
                self.e_dni_kosza.value, self.e_moje_imie.value, self.wybrany_kolor,
                self.e_przypomnienie_licznika.value,
                tuple(self.dropdowny_terminow[k].value for k, _ in db.PROGI_TERMINOW))

    def _czy_zmieniono(self):
        return self._migawka_formularza() != self._stan_poczatkowy

    def zapisz(self, e):
        db.zapisz_ustawienie("waluta", self.e_waluta.value)
        db.zapisz_ustawienie("jednostka_spalania", self.e_jednostka.value)
        db.zapisz_ustawienie("jednostka_zuzycia_ev", self.e_jednostka_ev.value)
        db.zapisz_jednostke_dystansu(self.jednostka_dystansu)
        db.zapisz_ustawienie("prog_km_powiadomien", self.e_prog_km.value)
        db.zapisz_ustawienie("prog_dni_powiadomien", self.e_prog_dni.value)
        for klucz, _etykieta in db.PROGI_TERMINOW:
            db.zapisz_prog_dni_dokumentu(klucz, self.dropdowny_terminow[klucz].value)
        db.zapisz_dni_kosza(self.e_dni_kosza.value)
        db.zapisz_dni_przypomnienia_o_odczycie(self.e_przypomnienie_licznika.value)
        db.zapisz_moje_imie(self.e_moje_imie.value)
        
        # --- Zapis i odświeżenie wybranego koloru ---
        db.zapisz_ustawienie("kolor_motywu", self.wybrany_kolor)
        utils.zastosuj_motywy(self._page, self.wybrany_kolor)
        self._page.update()
        # Układ kokpitu NIE przechodzi przez ten formularz: kafelki zapisują się
        # w chwili przestawienia, na kokpicie.

        utils.przejdz(self._page, "/")
        utils.pokaz_komunikat(self._page, "Zapisano ustawienia!")