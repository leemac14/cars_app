"""Zakładka Serwis: podzespoły, interwały i historia wpisów."""

import db
import flet as ft
import sqlite3
import sync
import utils
from date import parsuj_date


# Status podzespołu (db.oblicz_stan_interwalu) -> kolor paska karty i ikona.
STATUS_KARTY_PODZESPOLU = {
    "przeterminowane": (utils.KOLOR_STATUS["critical"], ft.Icons.WARNING),
    "pilne": (utils.KOLOR_STATUS["warning"], ft.Icons.HOURGLASS_BOTTOM),
    "ok": (utils.KOLOR_STATUS["ok"], ft.Icons.CHECK_CIRCLE),
}


class MiksinZakladkiSerwis:
    """Zakładka Serwis: podzespoły, interwały i historia wpisów."""

    def buduj_serwis(self):
        wspolny_id, _ = sync.czy_udostepniony(self.state.auto_id)

        naglowek_serwis = utils.tytul_sekcji(ft.Icons.BUILD_CIRCLE, "Serwis")
        if wspolny_id:
            naglowek_serwis.append(utils.przycisk_synchronizacji(self._page, self._synchronizuj_teraz))

        self.elementy.append(ft.Row(naglowek_serwis, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        # --- SEKCJE „POD-SERWISOWE” JAKO KARTY, A NIE MENU ⋮ ---
        # Wizyty, zadania i magazyn jako karty z opisem i licznikiem; karoseria w grupie
        # „Pojazd”.
        self.elementy.append(utils.pasek_sekcji(
            self._page, self.state,
            ["wizyty", "do-zrobienia", "magazyn", "dolewki"],
            self.akcje_nawigacji, self.liczniki_nawigacji,
        ))

        akt_prz = int(db.pobierz_aktualny_przebieg(self.state.auto_id))
        prog_km = db.pobierz_prog_km()
        prog_dni = db.pobierz_prog_dni()
        j = utils.jednostka_dystansu()  # raz na całą listę podzespołów

        sredni_dzienny = db.oblicz_sredni_dzienny_przebieg(self.state.auto_id)
        with db.polacz_baze() as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM zadania WHERE auto_id=?", (self.state.auto_id,))
            baza_lista = [dict(row) for row in c.fetchall()]
        # Gwarancja z OSTATNIEJ wymiany podzespołu, dopóki trwa — to ona mówi,
        # czy za drugą wymianę klocków płaci się jeszcze raz (db.gwarancje_pojazdu).
        gwarancje_podzespolow = {
            g["zadanie_id"]: g for g in db.gwarancje_pojazdu(
                self.state.auto_id, aktualny_przebieg=akt_prz, sredni_dzienny=sredni_dzienny,
                prog_dni=prog_dni, prog_km=prog_km)
        }
        # Dolewki od ostatniej wymiany pod podzespołem, którego wymiany wyznaczają okresy płynu.
        dolewki_podzespolow = db.zuzycie_przy_zadaniach(self.state.auto_id)
        # Co czeka na podzespół w Do zrobienia — znacznik na karcie i pozycja w menu.
        planowane = db.pozycje_do_zrobienia_podzespolow(self.state.auto_id)

        # --- Wyraźne oddzielenie skrótów od właściwej listy podzespołów ---
        self.elementy.append(ft.Divider(height=20))

        # Kilometry na kartach niżej liczą się od ostatniego znanego przebiegu.
        # Gdy ten jest stary, każda karta jest w tyle o wszystko, co przybyło
        # od tamtej pory — mówimy to raz, nad listą, a nie na każdej karcie.
        if any(z.get("interwal_km") for z in baza_lista):
            baner = utils.baner_nieswiezego_licznika(
                self._page, self.state.auto_id,
                db.swiezosc_licznika(self.state.auto_id, aktualny_przebieg=akt_prz,
                                     sredni_dzienny=sredni_dzienny),
                po_zapisie=lambda: utils.odswiez_ekran(self._page),
            )
            if baner:
                self.elementy.append(baner)

        if not baza_lista:
            self.elementy.append(utils.ekran_braku_danych(
                ikona=ft.Icons.HANDYMAN,
                tytul="Brak podzespołów",
                opis="Dodaj podzespoły (np. olej, filtry, rozrząd), aby śledzić wymiany i interwały.",
                tekst_przycisku="Dodaj podzespół",
                on_click=lambda e: utils.przejdz(self._page, "/zadanie/nowy")
            ))
        else:
            self.tekst_licznik_zadan = ft.Text("", size=16, weight="bold", color=ft.Colors.PRIMARY)

            self.elementy.append(
                ft.Row([
                    ft.Icon(ft.Icons.HANDYMAN, color=ft.Colors.PRIMARY, size=20),
                    self.tekst_licznik_zadan,
                ], spacing=8)
            )

            opcje_sort = [
                ("Nazwa", "nazwa", lambda r: str(r.get('nazwa', '')).lower()),
                ("Ostatnia data", "data", lambda r: parsuj_date(r.get('data'))),
                ("Przebieg", "przebieg", lambda r: int(r.get('przebieg') or 0)),
            ]

            sort_ui = utils.przycisk_sortowania(self._page, self.state, "zadania", opcje_sort)
            chipy_filtrow, serwis_po_filtrach = utils.pasek_filtrow(
                self._page, self.state, baza_lista,
                [("rok", "serwis_rok", "data"), ("miesiac", "serwis_mc", "data")])

            self.elementy.append(
                ft.Row(
                    controls=[sort_ui] + chipy_filtrow,
                    scroll=ft.ScrollMode.ADAPTIVE,
                    spacing=8
                )
            )

            def filtruj_zadania(e):
                zapytanie = e.control.value.lower().strip()
                self.lista_kart_serwis.controls.clear()
                for k in self.wszystkie_karty_serwis:
                    if zapytanie in k["szukaj"]:
                        self.lista_kart_serwis.controls.append(k["karta"])

                self.tekst_licznik_zadan.value = f"Śledzone podzespoły ({len(self.lista_kart_serwis.controls)})"
                self.update()

            self.elementy.append(utils.na_cala_szerokosc(
                ft.TextField(
                    hint_text="Szukaj (np. olej, klocki, filtr)",
                    prefix_icon=ft.Icons.SEARCH,
                    on_change=utils.z_opoznieniem(self._page, filtruj_zadania),
                    **utils.styl_pola()
                )
            ))
            self.lista_kart_serwis = utils.lista_kart()
            self.wszystkie_karty_serwis = []

            po_filtrach = serwis_po_filtrach
            utils.posortuj_liste(po_filtrach, self.state, "zadania", opcje_sort)

            self.tekst_licznik_zadan.value = f"Śledzone podzespoły ({len(po_filtrach)})"

            def pokaz_menu(zid, zn):
                self.state.wybrane_zadanie_id = zid
                self.state.wybrane_zadanie_nazwa = str(zn)

                def usun_zadanie():
                    def wykonaj():
                        wynik = db.usun_zadanie_z_cofnieciem(zid)
                        utils.przejdz(self._page, "/")
                        utils.pokaz_komunikat_cofnij(self._page, "Usunięto podzespół.", wynik)
                    utils.potwierdz(self._page, "Usunąć?", "Na pewno usunąć ten podzespół?", wykonaj)

                # Jak w pozostałych zakładkach: słowniki zamiast ręcznego
                # BottomSheetu, żeby menu dało się przepuścić przez
                # utils.odsiej_akcje. Historia wymian to jedyna pozycja, która
                # niczego nie zmienia — przy podglądzie zostaje tylko ona.
                ile_planowanych = len(planowane.get(zid, []))
                pozycje = utils.odsiej_akcje(self.state.auto_id, [
                    {"ikona": ft.Icons.ADD_CIRCLE, "tekst": "Dodaj Wymianę", "kolor": ft.Colors.GREEN,
                     "akcja": lambda: utils.przejdz(self._page, f"/wpis/nowy/{zid}")},
                    {"ikona": ft.Icons.PLAYLIST_ADD, "tekst": "Zaplanuj w Do zrobienia",
                     "akcja": lambda: utils.przejdz(self._page, f"/do-zrobienia/nowe/podzespol/{zid}")},
                    {"ikona": ft.Icons.PENDING_ACTIONS, "tekst": f"Zaplanowane w Do zrobienia ({ile_planowanych})",
                     "czyta": True, "akcja": lambda: utils.przejdz(self._page, "/do-zrobienia")}
                    if ile_planowanych else None,
                    {"ikona": ft.Icons.HISTORY, "tekst": "Historia wymian", "czyta": True,
                     "akcja": lambda: utils.przejdz(self._page, f"/historia/{zid}")},
                    {"ikona": ft.Icons.TIMER, "tekst": "Ustaw interwał przypomnień",
                     "akcja": lambda: utils.przejdz(self._page, f"/interwal/{zid}")},
                    {"ikona": ft.Icons.EDIT, "tekst": "Zmień nazwę",
                     "akcja": lambda: utils.przejdz(self._page, f"/zadanie/edytuj/{zid}")},
                    {"ikona": ft.Icons.DELETE, "tekst": "Usuń podzespół", "akcja": usun_zadanie,
                     "kolor": utils.KOLOR_STATUS["destructive"]},
                ], "zadania", zid)
                utils.pokaz_menu_kontekstowe(self._page, str(zn), pozycje)

            if not po_filtrach:
                self.elementy.append(ft.Row([ft.Text("Brak wyników dla tych filtrów.", color=ft.Colors.ON_SURFACE_VARIANT)], alignment=ft.MainAxisAlignment.CENTER))
            else:
                for z in po_filtrach:
                    # Oba liczniki liczy to samo miejsce, co powiadomienia — karta
                    # i dzwonek nie mogą się nie zgadzać co do tego, co jest pilne
                    # ani który licznik skończy się pierwszy.
                    stan_interwalu = db.oblicz_stan_interwalu(
                        z, akt_prz, sredni_dzienny, prog_km=prog_km, prog_dni=prog_dni)
                    wiersz_statusu = utils.liczniki_interwalu(
                        stan_interwalu, scena=self._scena_zakladki, page=self._page)

                    if wiersz_statusu is not None:
                        kol, ico = STATUS_KARTY_PODZESPOLU[stan_interwalu["status"]]
                        final_status = " ".join(
                            " ".join(utils.opis_licznika_na_karte(stan_interwalu[r]))
                            for r in ("km", "czas") if stan_interwalu[r])
                    else:
                        final_status = "Brak interwału" if not z.get('interwal_km') and not z.get('interwal_miesiace') else "Brak wpisów"
                        kol, ico = ft.Colors.ON_SURFACE_VARIANT, ft.Icons.INFO_OUTLINE
                        # „Brak wpisów" i „Brak interwału" to informacja o BRAKU
                        # danych, a nie status pilności — pogrubione konkurowały
                        # z nazwą podzespołu nad nimi, nie mając czego powiedzieć.
                        wiersz_statusu = utils.etykieta(final_status, size=utils.FS["body_strong"])

                    data_w = str(z.get('data')) if z.get('data') else ''
                    prz_w = utils.formatuj_dystans(z.get('przebieg'), 0, j) if z.get('przebieg') else ''
                    # Bez wpisu nie ma czego podać — zamiast „Wymieniono: - | Przy: -”.
                    if data_w or prz_w:
                        wymiana_w = " ".join(["Wymieniono"] + ([data_w] if data_w else [])
                                             + ([f"przy {prz_w}"] if prz_w else []))
                    else:
                        wymiana_w = "Jeszcze nie wymieniany"

                    zid = z.get('id')
                    zn = z.get('nazwa')
                    tresc_karty = [
                        ft.Row([ft.Text(str(zn), weight="bold", size=utils.FS["title"], expand=True), ft.Icon(ico, color=kol)]),
                        ft.Text(wymiana_w, size=utils.FS["body"], color=ft.Colors.ON_SURFACE_VARIANT),
                        wiersz_statusu
                    ]
                    tekst_dolewek = ""
                    wiersz_dolewek = (utils.wiersz_zuzycia_podzespolu(dolewki_podzespolow[zid], j)
                                      if zid in dolewki_podzespolow else None)
                    if wiersz_dolewek is not None:
                        tresc_karty.append(wiersz_dolewek)
                        tekst_dolewek = wiersz_dolewek.controls[1].value
                    tekst_gwarancji = ""
                    if zid in gwarancje_podzespolow:
                        tekst_gwarancji = utils.tekst_gwarancji(gwarancje_podzespolow[zid], j, szczegoly=False)
                        tresc_karty.append(utils.wiersz_gwarancji(gwarancje_podzespolow[zid], j, szczegoly=False))
                    tekst_planu = ""
                    wiersz_planu = utils.wiersz_do_zrobienia_podzespolu(planowane.get(zid), j)
                    if wiersz_planu is not None:
                        tresc_karty.append(wiersz_planu)
                        tekst_planu = wiersz_planu.controls[1].value
                    karta_z, kontener = utils.karta_listy(
                        ft.Column(tresc_karty),
                        kolor_paska=kol,
                        page=self._page,
                    )

                    self.karty_ref[zid] = kontener
                    self.podepnij_zdarzenia_grupowe(kontener, zid, lambda zid=zid, zn=zn: pokaz_menu(zid, zn), "zadania")
                    tekst_szukaj = f"{zn} {data_w} {prz_w} {final_status} {tekst_gwarancji} {tekst_dolewek} {tekst_planu}".lower()
                    self.wszystkie_karty_serwis.append({"karta": karta_z, "szukaj": tekst_szukaj})
                    self.lista_kart_serwis.controls.append(karta_z)

                self.elementy.append(self.lista_kart_serwis)

        self.fab = self._buduj_fab_szybkich_akcji()
