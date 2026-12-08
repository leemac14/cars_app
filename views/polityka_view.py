import pkgutil

import flet as ft

import db
import log
import utils


def tekst_polityki_prywatnosci() -> str:
    """Treść docs/polityka-prywatnosci.md bez tytułu (ten stoi w pasku). Czyta przez loader modułu
    z katalogu głównego (`log`): na Androidzie kod leży w zipie, a zwykły open() po ścieżce by nie zadziałał."""
    try:
        dane = pkgutil.get_data("log", db.PLIK_POLITYKI_PRYWATNOSCI)
    except OSError:
        log.polkniety("odczyt polityki prywatności z paczki aplikacji")
        dane = None
    if not dane:
        return ""
    linie = dane.decode("utf-8").splitlines()
    if linie and linie[0].startswith("# "):
        linie = linie[1:]
    return "\n".join(linie).strip()


class PolitykaView(ft.View):
    """Polityka prywatności (/polityka) — ten sam tekst co strona pod db.ADRES_POLITYKI_PRYWATNOSCI.
    Wejście: Ustawienia › O aplikacji, menu boczne i wyszukiwarka."""

    def __init__(self, page: ft.Page, state):
        self._page = page
        self.state = state
        appbar = utils.zbuduj_pasek_z_powrotem(page, "Polityka prywatności", "/ustawienia",
                                               ikona=ft.Icons.PRIVACY_TIP)
        tekst = tekst_polityki_prywatnosci()
        if tekst:
            tresc = ft.Markdown(
                value=tekst, selectable=True, extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                on_tap_link=lambda e: utils.otworz_strone(self._page, e.data),
            )
        else:
            tresc = utils.podpis("Treść polityki nie wczytała się — pełny tekst jest na stronie.")

        super().__init__(
            route="/polityka", padding=15, spacing=12, appbar=appbar, scroll=ft.ScrollMode.AUTO,
            controls=[
                tresc,
                ft.Column([
                    ft.FilledTonalButton(
                        "Otwórz w przeglądarce", icon=ft.Icons.OPEN_IN_NEW,
                        on_click=lambda e: utils.otworz_strone(self._page, db.ADRES_POLITYKI_PRYWATNOSCI),
                    ),
                    ft.TextButton(
                        content="Napisz e-mail", icon=ft.Icons.MAIL_OUTLINE,
                        on_click=lambda e: utils.otworz_strone(self._page, f"mailto:{db.EMAIL_KONTAKTOWY}"),
                    ),
                ], spacing=utils.SPACING["sm"], horizontal_alignment=ft.CrossAxisAlignment.START),
                utils.dol_bezpieczny(10),
            ],
        )
