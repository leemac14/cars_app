import flet as ft
import db
import utils
from date import parsuj_date

class KalkulatorTrasyView(ft.View):
    def __init__(self, page: ft.Page, state):
        self._page = page
        self.state = state
        # Dystans trasy w jednostce z Ustawień; spalanie zostaje w l/100km, więc
        # do rachunku idą kilometry. Zapisane trasy trzymają km, jak baza.
        self.j = utils.jednostka_dystansu()
        self._dystans_wczytany_km = None
        self._trasa_wczytana = None  # id zapisanej trasy — przechodzi do ewidencji (skąd, dokąd, cel)

        appbar = utils.zbuduj_pasek_z_powrotem(page, "Kalkulator podróży", "/", ikona=ft.Icons.MAP)

        if not self.state.auto_id:
            super().__init__(
                route="/kalkulator", padding=15, spacing=15, appbar=appbar,
                controls=[utils.ekran_braku_danych(
                    ikona=ft.Icons.DIRECTIONS_CAR,
                    tytul="Brak wybranego pojazdu",
                    opis="Wybierz pojazd, aby obliczyć koszty trasy.",
                    tekst_przycisku="Wróć na start",
                    on_click=lambda e: utils.przejdz(self._page, "/")
                )]
            )
            return

        # Domyślne: średnie zużycie tym samym rachunkiem co Kokpit i Analiza (główne źródło
        # energii auta), cena z ostatniego wpisu tego źródła. Elektryk liczy w kWh.
        rodzaj = db.domyslny_rodzaj_energii(self.state.auto_id)
        self.prad = rodzaj == db.ENERGIA_PRAD
        self.jednostka_energii = "kWh" if self.prad else "L"
        spalanie_domyslne = next((float(s["zuzycie"] or 0) for s in db.pobierz_statystyki_energii(self.state.auto_id)
                                  if s["rodzaj"] == rodzaj), 0.0)
        cena_paliwa_domyslna = 0.0
        with db.polacz_baze() as conn:
            wpisy = conn.execute("SELECT kwota, litry, data, id, rodzaj_energii FROM tankowania "
                                 "WHERE auto_id=? AND litry > 0", (self.state.auto_id,)).fetchall()
        wpisy = [w for w in wpisy if str(w[4] or rodzaj) == rodzaj]
        if wpisy:
            ostatni = max(wpisy, key=lambda w: (parsuj_date(w[2]), w[3]))
            cena_paliwa_domyslna = float(ostatni[0] or 0) / float(ostatni[1] or 1)

        # Pola tekstowe (podpięte pod event on_change dla wyliczeń w locie)
        self.e_dystans = ft.TextField(label=f"Dystans w jedną stronę ({self.j})", keyboard_type=ft.KeyboardType.NUMBER, on_change=self.przelicz, **utils.styl_pola())
        self.c_powrot = ft.Checkbox(label="Podróż w obie strony (×2 dystans)", value=False, on_change=self.przelicz)
        self.e_osoby = ft.TextField(
            label="Liczba osób (z kierowcą)",
            value="1", keyboard_type=ft.KeyboardType.NUMBER, on_change=self.przelicz, **utils.styl_pola()
        )
        
        self.e_spalanie = ft.TextField(
            label="Średnie zużycie (kWh/100km)" if self.prad else "Średnie spalanie (l/100km)",
            value=utils.formatuj_liczba(spalanie_domyslne, 1) if spalanie_domyslne > 0 else "", 
            keyboard_type=ft.KeyboardType.NUMBER, on_change=self.przelicz, **utils.styl_pola()
        )
        self.e_cena = ft.TextField(
            label=(f"Cena prądu za kWh ({utils.symbol_waluty()})" if self.prad
                   else f"Cena paliwa za litr ({utils.symbol_waluty()})"),
            value=utils.formatuj_liczba(cena_paliwa_domyslna, 2) if cena_paliwa_domyslna > 0 else "", 
            keyboard_type=ft.KeyboardType.NUMBER, on_change=self.przelicz, **utils.styl_pola()
        )
        self.e_dodatkowe = ft.TextField(label=f"Opłaty (autostrady, winiety) ({utils.symbol_waluty()})", value="0", keyboard_type=ft.KeyboardType.NUMBER, on_change=self.przelicz, **utils.styl_pola())

        # --- Zapisane trasy ---
        # Szablon pamięta WYŁĄCZNIE parametry trasy; spalanie i cena paliwa zawsze z
        # aktualnych tankowań.
        self.moge_dodawac = db.czy_moge_dodawac(self.state.auto_id)
        self.rzad_tras = ft.Row(spacing=6, run_spacing=6, wrap=True,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.karta_tras = ft.Container(
            padding=utils.SPACING["md"], border_radius=utils.RADIUS["lg"],
            bgcolor=utils.tlo_karty(page, poziom=1),
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.BOOKMARKS, size=16, color=ft.Colors.PRIMARY),
                    ft.Text("Zapisane trasy", weight="bold", size=13, color=ft.Colors.PRIMARY, expand=True),
                ] + ([ft.TextButton("Zapisz obecną", icon=ft.Icons.BOOKMARK_ADD,
                                    on_click=lambda e: self._okno_zapisu())] if self.moge_dodawac else []),
                    spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.rzad_tras,
            ], spacing=8),
        )
        self._odswiez_trasy()

        # Dynamiczne teksty wyników — zero w tym samym zapisie co po przeliczeniu
        # (było „0.00” z kropką i bez waluty, dopóki nie wpisało się dystansu).
        zero = f"{utils.formatuj_liczba(0, 2)} {utils.symbol_waluty()}"
        self.t_koszt_paliwa = ft.Text(zero, size=24, weight="bold", color=ft.Colors.PRIMARY)
        self.t_koszt_calkowity = ft.Text(zero, size=24, weight="bold", color=utils.KOLOR_STATUS["cost"])
        self.t_koszt_osoba = ft.Text(zero, size=24, weight="bold", color=ft.Colors.GREEN_700)  # paleta: tożsamość — druga kwota odróżniona kolorem od pierwszej
        self.t_litry = ft.Text(self._tekst_energii(0), size=14,
                               color=ft.Colors.ON_SURFACE_VARIANT)

        # Karty interfejsu
        k1 = utils.karta_formularza(
            [self.e_dystans, self.c_powrot, self.e_osoby],
            "Trasa i ekipa", ft.Icons.ROUTE, domyslnie_otwarte=True
        )
        
        k2 = utils.karta_formularza(
            [self.e_spalanie, self.e_cena, self.e_dodatkowe,
             ft.Text(("Zużycie i cena zostały pobrane automatycznie z ostatnich ładowań." if self.prad
                      else "Wartości spalania i ceny zostały pobrane automatycznie z ostatnich tankowań.")
                     + " Możesz je dowolnie modyfikować.", size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT)],
            "Parametry pojazdu i opłaty", ft.Icons.TUNE, domyslnie_otwarte=True
        )

        def kafel_wyniku(ikona, tytul, kontrolka_wartosci, podtytul=None):
            kolumna = [ft.Text(tytul, size=12, color=ft.Colors.ON_SURFACE_VARIANT), kontrolka_wartosci]
            if podtytul:
                kolumna.append(podtytul)
            return ft.Container(
                padding=15, **utils.powierzchnia(self._page, "blok"),
                content=ft.Row([
                    ft.Icon(ikona, size=30, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Column(kolumna, spacing=2)
                ], spacing=15, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            )

        k3 = ft.Container(
            padding=20, border_radius=16, bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.PRIMARY),
            content=ft.Column([
                ft.Row([ft.Icon(ft.Icons.CALCULATE, color=ft.Colors.PRIMARY), ft.Text("Podsumowanie kosztów", weight="bold", size=16, color=ft.Colors.PRIMARY)], spacing=8),
                ft.Divider(height=10),
                kafel_wyniku(ft.Icons.EV_STATION if self.prad else ft.Icons.LOCAL_GAS_STATION,
                             "Sam prąd" if self.prad else "Samo paliwo", self.t_koszt_paliwa, self.t_litry),
                kafel_wyniku(ft.Icons.ACCOUNT_BALANCE_WALLET, "Całkowity koszt trasy", self.t_koszt_calkowity),
                kafel_wyniku(ft.Icons.PEOPLE, "Koszt na osobę (zrzutka)", self.t_koszt_osoba),
            ], spacing=10)
        )

        elementy = [self.karta_tras, k1, k2, k3]
        # Policzona trasa jednym dotknięciem trafia do ewidencji przebiegu
        # (N-01): formularz przejazdu dostaje kilometry, powrót i — gdy trasa
        # była wczytana z zapisanych — jej skąd, dokąd, cel i rodzaj.
        if db.czy_moge_dodawac(self.state.auto_id):
            elementy.append(ft.OutlinedButton(
                "Dodaj do ewidencji przebiegu", icon=ft.Icons.ALT_ROUTE, width=10000, height=44,
                on_click=lambda e: self._do_ewidencji(),
            ))
        elementy.append(utils.dol_bezpieczny(30))

        super().__init__(
            route="/kalkulator", padding=15, spacing=15, appbar=appbar, controls=elementy, scroll=ft.ScrollMode.AUTO
        )

    # ==================== ZAPISANE TRASY ====================

    def _odswiez_trasy(self):
        """Przebudowuje pasek chipów. Wołane po każdym zapisie i usunięciu —
        lista trzymana w bazie, nie w polu klasy, żeby nie rozjechała się
        z rzeczywistością po powrocie z innego ekranu."""
        trasy = db.pobierz_trasy_szablony(self.state.auto_id)
        self.rzad_tras.controls.clear()

        if not trasy:
            self.rzad_tras.controls.append(ft.Text(
                "Ustaw trasę poniżej i dotknij „Zapisz obecną”, żeby nie przeliczać jej za każdym razem."
                if self.moge_dodawac else "Brak zapisanych tras.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        else:
            for t in trasy:
                self.rzad_tras.controls.append(self._chip_trasy(t))
        try:
            self.karta_tras.update()
        except Exception:
            # Kontener nie jest jeszcze w drzewie strony (budowa widoku) —
            # pierwszy render i tak pokaże aktualny stan.
            pass

    def _chip_trasy(self, trasa):
        opis = utils.formatuj_dystans(trasa['dystans'], 0, self.j)
        if trasa["powrot"]:
            opis += " ×2"
        return ft.Container(
            padding=ft.Padding(12, 7, 12, 7), border_radius=utils.RADIUS["pill"],
            bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.PRIMARY), ink=True,
            tooltip="Dotknij, aby wczytać • przytrzymaj, aby zarządzać",
            on_click=lambda e, t=trasa: self._wczytaj_trase(t),
            on_long_press=lambda e, t=trasa: self._menu_trasy(t),
            content=ft.Row([
                ft.Icon(ft.Icons.ROUTE, size=15, color=ft.Colors.PRIMARY),
                ft.Text(trasa["nazwa"], size=13, weight="bold", color=ft.Colors.PRIMARY, no_wrap=True),
                ft.Text(opis, size=11, color=ft.Colors.ON_SURFACE_VARIANT, no_wrap=True),
            ], spacing=6, tight=True),
        )

    def _do_ewidencji(self):
        """Formularz przejazdu z policzoną trasą. Kilometry jadą w adresie
        w metrach — liczba całkowita, której nie pomyli żaden separator."""
        wpisany = self._pobierz_float(self.e_dystans)
        if wpisany <= 0:
            utils.pokaz_komunikat(self._page, "Najpierw podaj dystans trasy.", utils.KOLOR_STATUS["warning"])
            return
        km = db.dystans_na_km(wpisany, self.j, km_przy_otwarciu=self._dystans_wczytany_km)
        utils.przejdz(self._page, f"/kalkulator/ewidencja/{int(round(km * 1000))}/"
                                  f"{1 if self.c_powrot.value else 0}/{self._trasa_wczytana or 0}")

    def _wczytaj_trase(self, trasa):
        self.e_dystans.value = utils.formatuj_liczba(db.dystans_z_km(trasa["dystans"], self.j), 0)
        self._dystans_wczytany_km = trasa["dystans"]
        self._trasa_wczytana = trasa["id"]
        self.c_powrot.value = bool(trasa["powrot"])
        self.e_osoby.value = str(trasa["osoby"])
        self.e_dodatkowe.value = utils.formatuj_liczba(trasa["oplaty"], 2)
        self.przelicz(None)
        utils.pokaz_komunikat(self._page, f"Wczytano trasę „{trasa['nazwa']}”.")

    def _okno_zapisu(self, trasa=None):
        """Jeden dialog do zapisu nowej trasy i do zmiany nazwy istniejącej.
        Zapisujemy stan pól z ekranu, a nie przekazane wartości — użytkownik
        mógł je poprawić tuż przed kliknięciem."""
        if utils.odmowa_podgladu(self._page, self.state.auto_id):
            return
        e_nazwa = ft.TextField(
            label="Nazwa trasy", hint_text="np. Do teściów",
            value=str(trasa["nazwa"]) if trasa else "",
            **utils.styl_pola()
        )
        dystans = self._pobierz_float(self.e_dystans)
        podsumowanie = ft.Text(
            f"Zapamiętam: {utils.formatuj_liczba(dystans, 0)} {self.j}"
            + (" (tam i z powrotem)" if self.c_powrot.value else "")
            + f" • {int(utils.parsuj_float(self.e_osoby.value, 1.0)) or 1} os."
            + f" • opłaty {utils.formatuj_liczba(self._pobierz_float(self.e_dodatkowe), 2)} {utils.symbol_waluty()}",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
        )

        def zapisz(e):
            utils.ustaw_blad(e_nazwa)
            nazwa = (e_nazwa.value or "").strip()
            if not nazwa:
                utils.ustaw_blad(e_nazwa, "Podaj nazwę trasy")
                self._page.update()
                return
            if dystans <= 0:
                utils.ustaw_blad(e_nazwa, "Najpierw podaj dystans trasy")
                self._page.update()
                return
            db.zapisz_trase_szablon(
                self.state.auto_id, nazwa,
                db.dystans_na_km(dystans, self.j, km_przy_otwarciu=self._dystans_wczytany_km),
                powrot=self.c_powrot.value,
                osoby=int(utils.parsuj_float(self.e_osoby.value, 1.0)) or 1,
                oplaty=self._pobierz_float(self.e_dodatkowe),
                trasa_id=trasa["id"] if trasa else None,
            )
            utils.zamknij_dialog(self._page, dlg)
            self._odswiez_trasy()
            utils.pokaz_komunikat(self._page, f"Zapisano trasę „{nazwa}”.")

        dlg = ft.AlertDialog(
            title=ft.Text("Zaktualizuj trasę" if trasa else "Zapisz trasę", weight="bold"),
            content=ft.Column([e_nazwa, podsumowanie], tight=True, spacing=10),
            actions=[
                ft.TextButton("Anuluj", on_click=lambda e: utils.zamknij_dialog(self._page, dlg)),
                ft.Button("Zapisz", on_click=zapisz, bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY),
            ],
        )
        utils.otworz_dialog(self._page, dlg)

    def _menu_trasy(self, trasa):
        def usun():
            db.usun_trase_szablon(trasa["id"])
            self._odswiez_trasy()
            utils.pokaz_komunikat(self._page, f"Usunięto trasę „{trasa['nazwa']}”.")

        utils.pokaz_menu_kontekstowe(self._page, f"Trasa: {trasa['nazwa']}", utils.odsiej_akcje(self.state.auto_id, [
            {"ikona": ft.Icons.PLAY_ARROW, "tekst": "Wczytaj do kalkulatora", "czyta": True,
             "akcja": lambda: self._wczytaj_trase(trasa)},
            {"ikona": ft.Icons.ALT_ROUTE, "tekst": "Wpisz przejazd tą trasą",
             "opis": "Nowy przejazd w ewidencji przebiegu",
             "akcja": lambda: utils.przejdz(self._page, f"/ewidencja/nowy/szablon/{trasa['id']}")},
            {"ikona": ft.Icons.SAVE_AS, "tekst": "Nadpisz obecnymi wartościami",
             "opis": "Zapisze dystans, powrót, liczbę osób i opłaty z ekranu",
             "akcja": lambda: self._okno_zapisu(trasa)},
            {"ikona": ft.Icons.DELETE, "tekst": "Usuń trasę", "kolor": utils.KOLOR_STATUS["destructive"],
             "akcja": lambda: utils.potwierdz(
                 self._page, "Usunąć trasę?",
                 f"Czy na pewno usunąć zapisaną trasę „{trasa['nazwa']}”?", usun)},
        ]))

    def _tekst_energii(self, ilosc):
        """„Potrzebne paliwo: 12,5 L” albo „Potrzebna energia: 18,0 kWh” (elektryk)."""
        nazwa = "Potrzebna energia" if self.prad else "Potrzebne paliwo"
        return f"{nazwa}: {utils.formatuj_liczba(ilosc, 1)} {self.jednostka_energii}"

    def _pobierz_float(self, kontrolka):
        return utils.parsuj_float(kontrolka.value, 0.0)

    def przelicz(self, e):
        dystans_wpisany = self._pobierz_float(self.e_dystans)
        dystans = dystans_wpisany * 2 if self.c_powrot.value else dystans_wpisany

        osoby = int(utils.parsuj_float(self.e_osoby.value, 1.0))
        if osoby < 1: osoby = 1

        spalanie = self._pobierz_float(self.e_spalanie)
        cena = self._pobierz_float(self.e_cena)
        dodatkowe = self._pobierz_float(self.e_dodatkowe)

        # Spalanie jest na 100 KILOMETRÓW — dystans w milach najpierw na km.
        potrzebne_litry = (db.dystans_na_km(dystans, self.j) / 100.0) * spalanie
        koszt_paliwa = potrzebne_litry * cena
        koszt_calkowity = koszt_paliwa + dodatkowe
        koszt_osoba = koszt_calkowity / osoby

        waluta = utils.symbol_waluty()
        self.t_koszt_paliwa.value = f"{utils.formatuj_liczba(koszt_paliwa, 2)} {waluta}"
        self.t_koszt_calkowity.value = f"{utils.formatuj_liczba(koszt_calkowity, 2)} {waluta}"
        self.t_koszt_osoba.value = f"{utils.formatuj_liczba(koszt_osoba, 2)} {waluta}"

        opis_trasy = f" • trasa {utils.formatuj_liczba(dystans, 0)} {self.j}" if dystans > 0 else ""
        if self.c_powrot.value and dystans > 0:
            opis_trasy += " (tam i z powrotem)"
        self.t_litry.value = self._tekst_energii(potrzebne_litry) + opis_trasy

        self._page.update()