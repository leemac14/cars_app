import flet as ft
import asyncio
import db
import sync
import utils


class WspoldzielenieView(ft.View):
    def __init__(self, page: ft.Page, state, kod_zaproszenia=None):
        """`kod_zaproszenia` — wejście z linku carsapp://app/dolacz/<KOD> (trasa
        /dolacz/<KOD>, QR zeskanowany aparatem albo link z SMS-a): ekran pokazuje
        wtedy samo dołączanie z wpisanym kodem. Pusty napis = link bez kodu."""
        self._page = page
        self.state = state

        if kod_zaproszenia is not None:
            super().__init__(
                route=f"/{sync.TRASA_DOLACZENIA}" + (f"/{kod_zaproszenia}" if kod_zaproszenia else ""),
                padding=15, spacing=15,
                scroll=ft.ScrollMode.AUTO,
                appbar=utils.zbuduj_pasek_z_powrotem(page, "Dołącz do pojazdu", "/", ikona=ft.Icons.LOGIN),
                controls=[self._karta_dolaczenia(kod_zaproszenia, z_linku=True), utils.dol_bezpieczny(20)],
            )
            return

        appbar = utils.zbuduj_pasek_z_powrotem(page, "Współdzielenie pojazdu", "/", ikona=ft.Icons.GROUPS)

        wspolny_id, kod = (None, None)
        if self.state.auto_id:
            wspolny_id, kod = sync.czy_udostepniony(self.state.auto_id)

        self.rola = db.rola_pojazdu(self.state.auto_id) if self.state.auto_id else db.ROLA_WLASCICIEL
        self.jestem_gospodarzem = self.rola in db.ROLE_Z_PELNYM_DOSTEPEM

        elementy = []

        if wspolny_id:
            elementy.append(self._karta_statusu(kod))
            if self.jestem_gospodarzem:
                elementy.append(self._karta_zaproszen())
            elementy.append(self._karta_synchronizacji())
            elementy.append(self._karta_rozlaczenia())

        elif self.state.auto_id:
            elementy.append(utils.karta_formularza([
                ft.Text(
                    f"Udostępnij „{self.state.auto_nazwa}”, aby partner, rodzina albo mechanik "
                    f"widzieli historię tego auta na własnym telefonie — bez zakładania kont, tylko kodem.",
                    size=13, color=ft.Colors.ON_SURFACE_VARIANT
                ),
                ft.Container(height=4),
                ft.Text("Po udostępnieniu dostaniesz trzy różne kody:", size=12, weight="bold"),
            ] + [self._wiersz_opisu_roli(rola, ikona, opis) for _, rola, ikona, opis in utils.OPIS_KODOW] + [
                ft.Container(height=6),
                ft.Button("Udostępnij ten pojazd", on_click=self._udostepnij,
                          icon=None if db.wolno_udostepnic_pojazd() else ft.Icons.LOCK_OUTLINE,
                          bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY)
            ] + ([] if db.wolno_udostepnic_pojazd() else [utils.podpis(
                "Zakładanie współdzielenia jest w Premium. Dołączanie kodem do cudzego auta — bez opłat."
            )]), "Udostępnij", ft.Icons.SHARE, domyslnie_otwarte=True))

        elementy.append(self._karta_dolaczenia())

        elementy.append(utils.dol_bezpieczny(20))

        super().__init__(
            route="/wspoldzielenie", padding=15, spacing=15,
            scroll=ft.ScrollMode.AUTO, appbar=appbar, controls=elementy
        )

    # ------------------------------------------------------------ KARTY
    def _karta_dolaczenia(self, kod="", z_linku=False):
        """Pole kodu z „Wklej” obok: przyjmie sam kod, link carsapp:// albo całe
        zaproszenie z SMS-a. Z linku przychodzi otwarta i z wpisanym kodem —
        dołącza dopiero dotknięcie przycisku, nigdy sam link."""
        self.e_kod = ft.TextField(label="Kod zaproszenia", hint_text="Kod albo link",
                                  value=kod, expand=True, **utils.styl_pola())
        if z_linku and kod:
            opis = ("Kod z zaproszenia jest już wpisany. Dotknij „Dołącz”, a na liście pojawi się nowy pojazd "
                    "ze wspólną historią — Twoje auta zostają bez zmian. Co będziesz mógł w nim robić, "
                    "zależy od kodu; zobaczysz to zaraz po dołączeniu.")
        elif z_linku:
            opis = ("W linku nie było kodu zaproszenia. Poproś o kod albo o nowy link — kod możesz też "
                    "wpisać albo wkleić tutaj.")
        else:
            opis = ("Masz kod od kogoś innego? Wpisz go albo wklej link zaproszenia — na liście pojawi się "
                    "nowy pojazd ze wspólną historią. To, co będziesz mógł w nim zrobić, zależy od tego, "
                    "który kod dostałeś. Kod QR zeskanuj aparatem telefonu — link otworzy aplikację "
                    "z wpisanym kodem.")
        return utils.karta_formularza([
            ft.Text(opis, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Row([
                self.e_kod,
                ft.IconButton(ft.Icons.CONTENT_PASTE, tooltip="Wklej kod albo link ze schowka",
                              on_click=self._wklej_kod),
            ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Button("Dołącz" if z_linku else "Dołącz po kodzie", icon=ft.Icons.LOGIN, on_click=self._dolacz,
                      bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY),
        ], "Dołącz do cudzego pojazdu", ft.Icons.LOGIN,
            # Pusty garaż („Mam kod zaproszenia” z powitania) — to jedyna karta na ekranie.
            domyslnie_otwarte=z_linku or not self.state.auto_id)

    def _wiersz_opisu_roli(self, rola, ikona, opis):
        kolor = utils.KOLORY_ROL.get(rola, ft.Colors.PRIMARY)
        return ft.Row([
            ft.Icon(ikona, size=17, color=kolor),
            ft.Column([
                ft.Text(db.ETYKIETY_ROL.get(rola, rola), size=12, weight="bold", color=kolor),
                ft.Text(opis, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
            ], spacing=0, tight=True, expand=True),
        ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.START)

    def _karta_statusu(self, kod):
        """Co ten pojazd znaczy dla MNIE. U gospodarza — że jest rozdawany;
        u gościa — z jakimi prawami go widzi."""
        kolor = utils.KOLORY_ROL.get(self.rola, ft.Colors.PRIMARY)
        tresc = [
            ft.Row([
                ft.Icon(utils.IKONY_ROL.get(self.rola, ft.Icons.CHECK_CIRCLE), color=kolor),
                ft.Text(
                    "Ten pojazd jest współdzielony" if self.jestem_gospodarzem
                    else f"Dołączyłeś do tego pojazdu — {db.ETYKIETY_ROL.get(self.rola, self.rola).lower()}",
                    weight="bold", expand=True
                ),
            ]),
            ft.Text(db.OPISY_ROL.get(self.rola, ""), size=13, color=ft.Colors.ON_SURFACE_VARIANT),
        ]

        if not self.jestem_gospodarzem:
            tresc.append(ft.Text(
                "Kody zaproszeń wystawia wyłącznie właściciel pojazdu — dlatego nie widzisz ich u siebie.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ))

        tresc.append(ft.Text(
            "Synchronizują się wszystkie dane pojazdu (dane pojazdu, tankowania, serwis, wizyty, magazyn, "
            "opony, koszty, warsztaty, wydatki cykliczne, odczyty przebiegu, trasy, checklisty, budżety, "
            "tagi i lista Do zrobienia) — poza zdjęciami (profilowym, karoserii i załącznikami), które "
            "zawsze zostają lokalnie na każdym urządzeniu.",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
        ))
        tresc.append(ft.OutlinedButton("Zobacz podział kosztów", icon=ft.Icons.PIE_CHART,
                                       on_click=lambda e: utils.przejdz(self._page, "/podzial")))
        tresc.append(ft.Text(
            "Wskazówka: ustaw swoje imię w Ustawieniach, aby nowe wpisy były podpisywane Twoim imieniem — "
            "bez podpisu współautor nie odróżni swoich wpisów od cudzych.",
            size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
        ))

        return utils.karta_formularza(tresc, "Status współdzielenia", ft.Icons.PEOPLE, domyslnie_otwarte=True)

    def _karta_zaproszen(self):
        """Trzy kody, każdy z jednym zdaniem o tym, co daje. Wcześniej kod był
        jeden i dawał wszystko — także prawo skasowania cudzego tankowania
        sprzed roku."""
        kody = db.kody_dostepu(self.state.auto_id)
        elementy = [ft.Text(
            "Każdy kod otwiera ten sam pojazd, ale z innymi prawami. Rozdawaj ten, który pasuje do osoby.",
            size=13, color=ft.Colors.ON_SURFACE_VARIANT
        )]

        for klucz, rola, ikona, opis in utils.OPIS_KODOW:
            elementy.append(self._wiersz_kodu(kody, klucz, rola, ikona, opis))

        brakuje = not kody.get("wspolautor") or not kody.get("podglad")
        if brakuje:
            elementy.append(ft.Container(
                padding=ft.Padding(10, 8, 10, 8),
                border_radius=utils.RADIUS["sm"],
                bgcolor=ft.Colors.with_opacity(0.12, utils.KOLOR_STATUS["warning"]),
                content=ft.Text(
                    "Kody ograniczonego dostępu nie są jeszcze założone. Wymagają jednorazowego wgrania "
                    "pliku supabase/role_wspoldzielenia.sql w edytorze SQL Twojego projektu Supabase — "
                    "bez tego serwer nie wie, co znaczy „tylko podgląd”.",
                    size=11, color=utils.KOLOR_STATUS["warning"]
                ),
            ))
            elementy.append(ft.Button("Utwórz kody ról", icon=ft.Icons.ADD_MODERATOR,
                                              on_click=self._utworz_kody))
        else:
            elementy.append(ft.OutlinedButton("Wygeneruj nowe kody ról", icon=ft.Icons.AUTORENEW,
                                              on_click=self._odswiez_kody))
            elementy.append(ft.Text(
                "Nowe kody unieważniają stare. Osoby, które już dołączyły, zostają — kod służy do wejścia, "
                "nie do trzymania dostępu.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ))

        return utils.karta_formularza(elementy, "Kogo zapraszasz", ft.Icons.QR_CODE_2, domyslnie_otwarte=True)

    def _wiersz_kodu(self, kody, klucz, rola, ikona, opis):
        kolor = utils.KOLORY_ROL.get(rola, ft.Colors.PRIMARY)
        kod = kody.get(klucz)

        def _kopiuj(e, k=kod):
            # Przez utils, bo page.set_clipboard istnieje tylko w starszych
            # wersjach Fleta — wcześniej wyjątek był łykany, a komunikat
            # „Skopiowano kod!” pokazywał się mimo pustego schowka.
            utils.kopiuj_do_schowka(self._page, k or "", "Skopiowano kod!")

        naglowek = ft.Row([
            ft.Icon(ikona, size=17, color=kolor),
            ft.Text(db.ETYKIETY_ROL.get(rola, rola), size=13, weight="bold", color=kolor, expand=True),
        ], spacing=8)

        if kod:
            pasek = ft.Row([
                ft.Text(kod, size=20, weight="bold", color=kolor, selectable=True, expand=True),
                ft.IconButton(ft.Icons.QR_CODE_2, tooltip="Pokaż kod QR do zeskanowania", icon_color=kolor,
                              on_click=lambda e, k=klucz: self._pokaz_qr(kody, k)),
                ft.IconButton(ft.Icons.COPY, tooltip="Kopiuj kod", icon_color=kolor, on_click=_kopiuj),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        else:
            pasek = ft.Text("— jeszcze nie założony —", size=13, italic=True,
                            color=ft.Colors.ON_SURFACE_VARIANT)

        return ft.Container(
            padding=ft.Padding(12, 10, 12, 10),
            border_radius=utils.RADIUS["sm"],
            bgcolor=ft.Colors.with_opacity(0.07, kolor),
            content=ft.Column([
                naglowek,
                ft.Text(opis, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                pasek,
            ], spacing=4, tight=True),
        )

    def _karta_synchronizacji(self):
        """Pełny stan synchronizacji mieszka tutaj, a nie pod przyciskiem
        w nagłówkach zakładek — tam rozpychał wiersz, w którym obok stoją inne
        akcje, i został skrócony do samego czasu z kropką."""
        zalegle = db.opis_oczekujacej_synchronizacji()
        tylko_czytam = (self.rola == db.ROLA_PODGLAD)

        elementy = [
            ft.Row([
                ft.Icon(ft.Icons.SCHEDULE, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(utils.tekst_ostatniej_synchronizacji(krotki=False).split(" • ")[0],
                        size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
            ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        ]

        if zalegle and not tylko_czytam:
            elementy.append(ft.Container(
                padding=ft.Padding(10, 8, 10, 8),
                border_radius=utils.RADIUS["sm"],
                bgcolor=ft.Colors.with_opacity(0.12, utils.KOLOR_STATUS["warning"]),
                content=ft.Row([
                    ft.Icon(ft.Icons.CLOUD_UPLOAD, size=16, color=utils.KOLOR_STATUS["warning"]),
                    ft.Text(f"{zalegle} — wyślą się przy najbliższej udanej synchronizacji.",
                            size=12, color=utils.KOLOR_STATUS["warning"], expand=True),
                ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ))

        elementy.append(ft.Text(
            "Pobierz najnowszą historię pojazdu." if tylko_czytam
            else "Dotknij, aby wysłać swoje nowe i zmienione dane oraz pobrać te od pozostałych.",
            size=13, color=ft.Colors.ON_SURFACE_VARIANT
        ))
        elementy.append(ft.Button(
            "Pobierz zmiany" if tylko_czytam else "Synchronizuj teraz",
            icon=ft.Icons.SYNC, on_click=self._synchronizuj,
            bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY
        ))

        # --- automatyczna synchronizacja ---
        elementy += [
            ft.Container(height=6),
            ft.Divider(height=1),
            ft.Switch(
                label="Sprawdzaj zmiany automatycznie",
                value=db.czy_auto_synchronizacja(),
                on_change=self._przelacz_auto,
            ),
            ft.Text(
                "Aplikacja sama dociąga cudze zmiany przy starcie, przy powrocie z tła i co jakiś czas, "
                "gdy jest otwarta. Bez tego zobaczysz je dopiero, gdy sam coś zapiszesz.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
        ]
        if db.czy_auto_synchronizacja():
            biezacy = db.interwal_auto_synchronizacji()
            opcje = [("co 5 min", 5, None), ("co 15 min", 15, None), ("co godzinę", 60, None)]
            wybrany = min((o[1] for o in opcje), key=lambda m: abs(m - biezacy))
            elementy.append(utils.segmented_control(self._page, opcje, wybrany, self._ustaw_interwal))

        # --- ratunki ---
        elementy += [
            ft.Container(height=6),
            ft.Divider(height=1),
            ft.Text(
                "Przypadkowo coś skasowałeś i jeszcze NIE kliknąłeś „Synchronizuj teraz”? "
                "To przywróci to z chmury, zanim usunięcie zdąży się wysłać. Jeśli usunięcie "
                "już zostało zsynchronizowane, tędy się go nie cofnie — trzeba dodać wpis ponownie ręcznie.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.OutlinedButton("Przywróć z chmury", icon=ft.Icons.CLOUD_DOWNLOAD, on_click=self._przywroc),
            ft.Text(
                "Zwykła synchronizacja pobiera tylko to, co zmieniło się od ostatniego razu. Jeśli coś się "
                "rozjechało (np. po wgraniu kopii bazy), każ jej przejść całą chmurę od nowa.",
                size=11, italic=True, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.OutlinedButton("Pobierz wszystko od nowa", icon=ft.Icons.REFRESH, on_click=self._pelna_sync),
        ]

        return utils.karta_formularza(elementy, "Synchronizacja", ft.Icons.SYNC)

    def _karta_rozlaczenia(self):
        if self.jestem_gospodarzem:
            return utils.karta_formularza([
                ft.Text(
                    "Odłącz ten pojazd od chmury. Wróci do trybu w pełni offline, a wszystkie kody "
                    "przestaną działać. Dotychczasowe dane pozostaną bezpieczne na Twoim telefonie, "
                    "ale przestaną się synchronizować z innymi.",
                    size=13, color=ft.Colors.ON_SURFACE_VARIANT
                ),
                ft.Button("Rozłącz pojazd", on_click=self._odlacz,
                                  bgcolor=utils.KOLOR_STATUS["destructive"], color=ft.Colors.WHITE)
            ], "Niebezpieczna strefa", ft.Icons.WARNING_AMBER_ROUNDED)

        return utils.karta_formularza([
            ft.Text(
                "Przestań obserwować ten pojazd. Zniknie z Twojej listy aktualizacji, a to, co masz "
                "pobrane, zostanie na telefonie jako zwykły, offline'owy pojazd. Właściciela to nie dotknie.",
                size=13, color=ft.Colors.ON_SURFACE_VARIANT
            ),
            ft.Button("Przestań obserwować", on_click=self._odlacz,
                              bgcolor=utils.KOLOR_STATUS["destructive"], color=ft.Colors.WHITE)
        ], "Niebezpieczna strefa", ft.Icons.WARNING_AMBER_ROUNDED)

    # ------------------------------------------------------------ AKCJE
    def _pokaz_qr(self, kody, klucz):
        utils.pokaz_kod_qr(self._page, kody, self.state.auto_nazwa, klucz)

    def _wklej_kod(self, e):
        def _po_wklejeniu(kod):
            utils.ustaw_blad(self.e_kod)

        utils.wklej_kod_zaproszenia(self._page, self.e_kod, _po_wklejeniu)

    def _przelacz_auto(self, e):
        db.zapisz_auto_synchronizacje(bool(e.control.value))
        utils.przejdz(self._page, "/wspoldzielenie")

    def _ustaw_interwal(self, minuty):
        db.zapisz_interwal_auto_synchronizacji(int(minuty))
        utils.pokaz_komunikat(self._page, f"Sprawdzanie zmian co {int(minuty)} min.")

    def _utworz_kody(self, e):
        self._zroba_kody(sync.utworz_kody_rol, "Kody ról są gotowe.")

    def _odswiez_kody(self, e):
        def wykonaj():
            self._zroba_kody(sync.uniewaznij_kody_rol, "Wystawiono nowe kody. Stare przestały działać.")

        utils.potwierdz(
            self._page,
            "Wygenerować nowe kody?",
            "Dotychczasowy kod współautora i kod podglądu przestaną działać. Osoby, które już dołączyły, "
            "zachowają dostęp — kod służy do wejścia, nie do jego utrzymania.",
            wykonaj,
            tekst_potwierdzenia="Wygeneruj"
        )

    def _zroba_kody(self, funkcja, komunikat):
        async def _zrob():
            dlg = utils.pokaz_ladowanie(self._page, "Przygotowywanie kodów...")
            try:
                await asyncio.to_thread(funkcja, self.state.auto_id)
                utils.ukryj_ladowanie(self._page, dlg)
                utils.przejdz(self._page, "/wspoldzielenie")
                utils.pokaz_komunikat(self._page, komunikat)
            except Exception as ex:
                utils.ukryj_ladowanie(self._page, dlg)
                utils.pokaz_komunikat(
                    self._page,
                    f"Nie udało się założyć kodów ról: {ex}. Najczęstsza przyczyna to niewgrany plik "
                    f"supabase/role_wspoldzielenia.sql — kod pełnego dostępu działa niezależnie.",
                    utils.KOLOR_STATUS["error"]
                )
        self._page.run_task(_zrob)

    def _odlacz(self, e):
        gospodarz = self.jestem_gospodarzem

        def wykonaj():
            sync.odlacz_wspoldzielenie(self.state.auto_id)
            utils.przejdz(self._page, "/wspoldzielenie")
            utils.pokaz_komunikat(
                self._page,
                "Pomyślnie odłączono pojazd z chmury." if gospodarz
                else "Pojazd przestał się aktualizować. Pobrane dane zostały na telefonie."
            )

        utils.potwierdz(
            self._page,
            "Zakończyć współdzielenie?" if gospodarz else "Przestać obserwować pojazd?",
            "Twój pojazd zostanie odłączony od chmury. Zapisane dane pozostaną na telefonie, ale przestaną "
            "się aktualizować u innych. Kopia wysłana do chmury zostaje na serwerze — jak ją usunąć, mówi "
            "polityka prywatności (Ustawienia › O aplikacji)." if gospodarz else
            "Pojazd zostanie u Ciebie jako zwykłe, offline'owe auto z tym, co zdążyłeś pobrać. "
            "Żeby wrócić, będziesz potrzebował kodu od właściciela.",
            wykonaj,
            tekst_potwierdzenia="Rozłącz" if gospodarz else "Przestań obserwować"
        )

    def _udostepnij(self, e):
        # Kłódka Premium (wersja ze sklepu): zakładanie współdzielenia; dołączanie jest wolne.
        if not db.wolno_udostepnic_pojazd():
            utils.pokaz_premium(self._page, "wspoldzielenie")
            return

        async def _zrob():
            dlg = utils.pokaz_ladowanie(self._page, "Tworzenie udostępnionego pojazdu...")
            try:
                kod = await asyncio.to_thread(sync.utworz_udostepniony_pojazd, self.state.auto_id, self.state.auto_nazwa)
                utils.ukryj_ladowanie(self._page, dlg)
                utils.przejdz(self._page, "/wspoldzielenie")
                utils.pokaz_komunikat(self._page, f"Udostępniono! Kod pełnego dostępu: {kod}")
            except Exception as ex:
                utils.ukryj_ladowanie(self._page, dlg)
                utils.pokaz_komunikat(self._page, f"Błąd łączenia z Supabase: {utils.opis_bledu_synchronizacji(ex)}",
                                      utils.KOLOR_STATUS["error"])
        self._page.run_task(_zrob)

    def _dolacz(self, e):
        kod = (self.e_kod.value or "").strip()
        if not kod:
            utils.ustaw_blad(self.e_kod, "Podaj kod")
            self._page.update()
            return

        async def _zrob():
            dlg = utils.pokaz_ladowanie(self._page, "Dołączanie do pojazdu...")
            try:
                nowy_auto_id, nazwa, kolizja_nazwy, rola = await asyncio.to_thread(sync.dolacz_po_kodzie, kod)
                utils.ukryj_ladowanie(self._page, dlg)
                self.state.auto_id = nowy_auto_id
                self.state.auto_nazwa = nazwa
                utils.przejdz(self._page, "/")
                etykieta = db.ETYKIETY_ROL.get(rola, rola).lower()
                if kolizja_nazwy:
                    utils.pokaz_komunikat(
                        self._page,
                        f"Dołączono jako nowy, osobny pojazd „{nazwa}” ({etykieta}). Miałeś/aś już auto o tej samej "
                        f"nazwie, więc dopisaliśmy odróżnik, żeby ich nie pomylić — to dwa niezależne pojazdy.",
                        utils.KOLOR_STATUS["warning"]
                    )
                elif rola == db.ROLA_PODGLAD:
                    utils.pokaz_komunikat(
                        self._page,
                        f"Dołączono do pojazdu „{nazwa}” w trybie tylko do odczytu — widzisz historię, ale jej nie zmieniasz."
                    )
                elif rola == db.ROLA_WSPOLAUTOR:
                    utils.pokaz_komunikat(
                        self._page,
                        f"Dołączono do pojazdu „{nazwa}” jako współautor — dopisujesz własne wpisy, cudzych nie zmieniasz."
                    )
                else:
                    utils.pokaz_komunikat(self._page, f"Dołączono do pojazdu „{nazwa}”! Zaimportowano dotychczasową historię.")
            except Exception as ex:
                utils.ukryj_ladowanie(self._page, dlg)
                utils.pokaz_komunikat(self._page, f"Błąd: {utils.opis_bledu_synchronizacji(ex)}",
                                      utils.KOLOR_STATUS["error"])
        self._page.run_task(_zrob)

    def _synchronizuj(self, e):
        self._uruchom_synchronizacje(lambda: sync.synchronizuj_wszystko(self.state.auto_id))

    def _pelna_sync(self, e):
        def wykonaj():
            self._uruchom_synchronizacje(
                lambda: sync.pelna_synchronizacja(self.state.auto_id),
                komunikat="Przechodzenie całej chmury od nowa..."
            )

        utils.potwierdz(
            self._page,
            "Pobrać wszystko od nowa?",
            "Aplikacja przejdzie komplet rekordów z chmury zamiast samych zmian. Potrwa dłużej i zużyje "
            "więcej transferu, ale wyrówna wszystko, co mogło się rozjechać.",
            wykonaj,
            tekst_potwierdzenia="Pobierz"
        )

    def _uruchom_synchronizacje(self, funkcja, komunikat="Synchronizowanie danych..."):
        async def _zrob():
            dlg = utils.pokaz_ladowanie(self._page, komunikat)
            try:
                wyslano, pobrano = await asyncio.to_thread(funkcja)
                await asyncio.to_thread(sync.przetworz_kolejke_sync)
                utils.ukryj_ladowanie(self._page, dlg)
                utils.przejdz(self._page, "/wspoldzielenie")

                konflikty = sync.pobierz_konflikty_ostatniej_synchronizacji()
                odrzucone = sync.pobierz_odrzucone_ostatniej_synchronizacji()
                if konflikty:
                    utils.pokaz_komunikat(self._page, utils.podsumowanie_konfliktow(konflikty), utils.KOLOR_STATUS["warning"])
                    utils.pokaz_dialog_konfliktow(self._page, konflikty, self.state.auto_id)
                elif odrzucone:
                    utils.pokaz_komunikat(self._page, utils.podsumowanie_odrzuconych(odrzucone), utils.KOLOR_STATUS["warning"])
                elif self.rola == db.ROLA_PODGLAD:
                    utils.pokaz_komunikat(self._page, f"Pobrano {db.liczba_z_odmiana(pobrano, 'zmianę', 'zmiany', 'zmian')}.")
                else:
                    utils.pokaz_komunikat(self._page, f"Wysłano {db.liczba_z_odmiana(wyslano, 'rekord', 'rekordy', 'rekordów')}, "
                                          f"pobrano {db.liczba_z_odmiana(pobrano, 'rekord', 'rekordy', 'rekordów')}.")
            except sync.SynchronizacjaWToku:
                utils.ukryj_ladowanie(self._page, dlg)
                utils.pokaz_komunikat(self._page, "Synchronizacja już trwa — chwilę to potrwa.")
            except Exception as ex:
                db.zakolejkuj_synchronizacje(self.state.auto_id, "reczna", str(ex))
                utils.ukryj_ladowanie(self._page, dlg)
                utils.pokaz_komunikat(
                    self._page,
                    f"Błąd synchronizacji: {utils.opis_bledu_synchronizacji(ex)}. Zmiany zostały zakolejkowane "
                    f"i spróbujemy ponownie automatycznie.",
                    utils.KOLOR_STATUS["error"]
                )
        self._page.run_task(_zrob)

    def _przywroc(self, e):
        def wykonaj():
            async def _zrob():
                dlg = utils.pokaz_ladowanie(self._page, "Przywracanie danych z chmury...")
                try:
                    przywrocono = await asyncio.to_thread(sync.przywroc_z_chmury, self.state.auto_id)
                    utils.ukryj_ladowanie(self._page, dlg)
                    utils.przejdz(self._page, "/wspoldzielenie")
                    if przywrocono:
                        utils.pokaz_komunikat(self._page, f"Przywrócono {db.liczba_z_odmiana(przywrocono, 'rekord', 'rekordy', 'rekordów')} z chmury.")
                    else:
                        utils.pokaz_komunikat(self._page, "Brak danych do przywrócenia — wszystko już jest na miejscu.")
                except Exception as ex:
                    utils.ukryj_ladowanie(self._page, dlg)
                    utils.pokaz_komunikat(self._page, f"Błąd przywracania: {utils.opis_bledu_synchronizacji(ex)}",
                                          utils.KOLOR_STATUS["error"])
            self._page.run_task(_zrob)

        utils.potwierdz(
            self._page,
            "Przywrócić dane z chmury?",
            "Pobierze wszystko, co jest jeszcze żywe na serwerze, a czego brakuje lokalnie. Nie cofnie usunięć, które zdążyły się już zsynchronizować.",
            wykonaj,
            tekst_potwierdzenia="Przywróć"
        )
