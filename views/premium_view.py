import flet as ft

import db
import log
import utils


class PremiumView(ft.View):
    """Premium (/premium, /premium/<powod>) — co daje, zakup i przywracanie w wersji ze Sklepu
    Play (utils/premium.py). Kłódki (drugi pojazd, zakładanie współdzielenia) prowadzą tu
    z `powod`; po zakupie przycisk wraca do przerwanej czynności. Poza sklepem: wszystko
    odblokowane. Wejście też z menu bocznego i Ustawień › O aplikacji."""

    KORZYSCI = (
        (ft.Icons.BLOCK, "Bez reklam", "Znika baner pod listami i statystykami."),
        (ft.Icons.DIRECTIONS_CAR, "Drugi i kolejny pojazd", "Garaż bez limitu, a z nim Flota i porównanie aut."),
        (ft.Icons.PEOPLE, "Udostępnianie auta", "Wspólne auto z domownikami. Zaproszeni nic nie płacą."),
        (ft.Icons.ALL_INCLUSIVE, "Jeden zakup na zawsze",
         "Bez abonamentu. Wraca na każdym telefonie z tym samym kontem Google."),
    )
    # Po zakupie z kłódki: dokąd wrócić.
    DALEJ = {
        "pojazd": ("Dodaj pojazd", ft.Icons.ADD, "/auto/nowy"),
        "wspoldzielenie": ("Udostępnij auto", ft.Icons.SHARE, "/wspoldzielenie"),
    }

    def __init__(self, page: ft.Page, state, powod=None):
        self._page = page
        self.state = state
        self.powod = powod if powod in db.POWODY_PREMIUM else None
        self.sklep = db.wersja_sklepowa()
        self.kupione = db.czy_premium_kupione()
        self.przycisk_kup = None

        appbar = utils.zbuduj_pasek_z_powrotem(page, "Premium", "/", ikona=ft.Icons.WORKSPACE_PREMIUM)

        elementy = [self._naglowek()]
        if self.powod and self.sklep and not self.kupione:
            elementy.append(self._klodka())
        elementy.append(self._korzysci())
        if self.sklep and not self.kupione:
            elementy.append(self._zakup())
        elif self.powod:
            elementy.append(self._dalej())
        if db.czy_pokazywac_reklamy():
            elementy.append(self._prywatnosc_reklam())
        elementy.append(utils.dol_bezpieczny(10))

        super().__init__(
            route=f"/premium/{self.powod}" if self.powod else "/premium",
            padding=15, spacing=12, appbar=appbar, controls=elementy, scroll=ft.ScrollMode.AUTO,
        )

        if self.przycisk_kup is not None and utils.platnosci_dostepne(page):
            page.run_task(self._wczytaj_cene)

    # ================= TREŚĆ =================

    def _kolko(self, ikona, kolor, rozmiar=36):
        return ft.Container(
            width=rozmiar, height=rozmiar, border_radius=utils.RADIUS["pill"],
            bgcolor=ft.Colors.with_opacity(0.12, kolor), alignment=ft.Alignment.CENTER,
            content=ft.Icon(ikona, size=round(rozmiar * 0.55), color=kolor),
        )

    def _naglowek(self):
        if not self.sklep:
            tytul = "Ta wersja ma wszystko odblokowane"
            opis = "Premium i reklamy dotyczą tylko wersji pobranej ze Sklepu Play."
        elif self.kupione:
            tytul = "Premium działa — dziękuję!"
            opis = "Bez reklam, z dowolną liczbą aut i udostępnianiem."
        else:
            tytul = f"{db.NAZWA_APLIKACJI} Premium"
            opis = "Jednorazowy zakup, bez abonamentu. Wszystko, co już wpisane, zostaje dostępne także bez niego."
        return ft.Container(
            padding=utils.SPACING["md"],
            **utils.powierzchnia(self._page, "karta"),
            content=ft.Row([
                self._kolko(ft.Icons.WORKSPACE_PREMIUM, utils.KOLOR_STATUS["accent"], rozmiar=44),
                ft.Column([
                    utils.wartosc(tytul, size=utils.FS["title"], max_lines=2),
                    utils.podpis(opis),
                ], spacing=2, tight=True, expand=True),
            ], spacing=utils.SPACING["md"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def _klodka(self):
        """Dlaczego tu jesteś: kłódka, która przerwała dodawanie auta albo udostępnianie."""
        opis = {
            "pojazd": "W wersji bezpłatnej prowadzisz jedno własne auto. Sprzedane auta z Archiwum "
                      "i auta, do których dołączasz kodem, się nie liczą.",
            "wspoldzielenie": "Zakładanie współdzielenia jest w Premium. Dołączanie kodem do cudzego auta "
                              "i auta już udostępnione działają bez opłat.",
        }[self.powod]
        kolor = utils.KOLOR_STATUS["info"]
        return ft.Container(
            padding=utils.SPACING["md"],
            **utils.powierzchnia(self._page, "karta"),
            content=ft.Row([
                ft.Icon(ft.Icons.LOCK_OUTLINE, size=20, color=kolor),
                ft.Column([
                    utils.wartosc(db.POWODY_PREMIUM[self.powod], max_lines=2),
                    utils.podpis(opis),
                ], spacing=2, tight=True, expand=True),
            ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.START),
        )

    def _korzysci(self):
        wiersze = [
            ft.Row([
                self._kolko(ikona, ft.Colors.PRIMARY),
                ft.Column([utils.wartosc(tytul), utils.podpis(opis)], spacing=0, tight=True, expand=True),
            ], spacing=utils.SPACING["md"], vertical_alignment=ft.CrossAxisAlignment.CENTER)
            for ikona, tytul, opis in self.KORZYSCI
        ]
        return utils.karta_formularza(wiersze, page=self._page)

    def _zakup(self):
        self.przycisk_kup = ft.FilledButton(
            "Kup Premium", icon=ft.Icons.SHOPPING_CART_OUTLINED, on_click=self._kup,
        )
        return ft.Column([
            self.przycisk_kup,
            ft.TextButton(content="Przywróć zakup", icon=ft.Icons.RESTORE, on_click=self._przywroc),
            utils.podpis("Płatność obsługuje Google Play — aplikacja nie widzi danych karty ani konta. "
                         "Zakup przypisuje się do konta Google w Sklepie Play."),
        ], spacing=utils.SPACING["sm"], horizontal_alignment=ft.CrossAxisAlignment.START)

    def _dalej(self):
        napis, ikona, trasa = self.DALEJ[self.powod]
        return ft.FilledButton(napis, icon=ikona, on_click=lambda e: utils.przejdz(self._page, trasa))

    def _prywatnosc_reklam(self):
        return ft.Row([
            ft.Icon(ft.Icons.PRIVACY_TIP, size=20, color=ft.Colors.PRIMARY),
            ft.Column([
                utils.wartosc("Prywatność reklam"),
                utils.podpis("Zgoda na reklamy dopasowane do Ciebie — zmienisz ją w każdej chwili."),
            ], spacing=0, tight=True, expand=True),
            ft.TextButton(content="Zmień", on_click=self._prywatnosc),
        ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER)

    # ================= AKCJE =================

    async def _wczytaj_cene(self):
        cena = await utils.cena_premium(self._page)
        if not cena or self.przycisk_kup is None:
            return
        self.przycisk_kup.content = f"Kup Premium · {cena}"
        try:
            self.przycisk_kup.update()
        except Exception:
            log.polkniety("cena na przycisku Premium")

    async def _kup(self, e):
        await utils.kup_premium(self._page)

    async def _przywroc(self, e):
        await utils.przywroc_premium(self._page)

    async def _prywatnosc(self, e):
        await utils.pokaz_opcje_prywatnosci_reklam(self._page)
