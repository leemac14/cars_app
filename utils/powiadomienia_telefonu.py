"""Powiadomienia na telefonie (flet-notifications, Android): plan z db.plan_powiadomien_telefonu
zastępuje zaplanowane w telefonie po starcie, po powrocie z tła i przy wyjściu z aplikacji. Tu też
zgoda Androida, próbne powiadomienie i dotknięcie powiadomienia (jego auto, kokpit i dzwonek)."""

import asyncio
import hashlib
import json
import zlib

import flet as ft

import db
import log

from .dialogi import potwierdz, przejdz
from .format import formatuj_date_pl
from .powiadomienia import pokaz_panel_powiadomien

try:  # z requirements; usługa i tak działa tylko na Androidzie (część w Darcie jest w buildzie)
    import flet_notifications as ftn
except ImportError:
    ftn = None

# Biała sylwetka auta z logo (android_res/, `res_dir` w pyproject.toml). Build bez niej kończy się
# błędem „invalid_icon” przy pierwszym wywołaniu — wtedy zostaje ikona rozszerzenia.
IKONA_POWIADOMIEN = "ic_stat_leemac"
IKONA_ZAPASOWA = "flet_notifications_icon"
KANAL_POWIADOMIEN = "terminy"
ID_PROBNEGO_POWIADOMIENIA = 1
PIERWSZE_ID_PLANU = 1000
PRZEDROSTEK_CELU = "auto:"
TRESC_PROBNEGO_POWIADOMIENIA = ("Tak przyjdzie przypomnienie o terminie — o wybranej godzinie, "
                                "także gdy aplikacja jest zamknięta.")


def powiadomienia_dostepne(page: ft.Page) -> bool:
    """Czy to urządzenie ma powiadomienia systemowe (Android z rozszerzeniem)."""
    return ftn is not None and getattr(page, "platform", None) == ft.PagePlatform.ANDROID


def przygotuj_powiadomienia(page: ft.Page, state):
    """Usługa przy starcie (w kontekście strony): dotknięcie powiadomienia, które otworzyło
    aplikację, przychodzi, gdy usługa wstanie."""
    _usluga(page, state)


def _usluga(page, state=None):
    """Jedna usługa na stronę, tylko na Androidzie; None gdzie indziej. Nie rzuca — wyjątek
    w zadaniu w tle byłby dla aplikacji awarią."""
    if not powiadomienia_dostepne(page):
        return None
    if state is not None:
        page._stan_powiadomien = state
    usluga = getattr(page, "_powiadomienia_telefonu", None)
    if usluga is None:
        try:
            usluga = ftn.Notifications(android_default_icon=IKONA_POWIADOMIEN,
                                       on_tap=lambda e: _po_dotknieciu(page, e))
            page._powiadomienia_telefonu = usluga
            page.services.append(usluga)
        except Exception:
            log.polkniety("usługa powiadomień na telefonie")
            return getattr(page, "_powiadomienia_telefonu", None)
    return usluga


async def _wywolaj(usluga, metoda, **argumenty):
    """Wywołanie usługi; brak własnej ikony w buildzie przełącza na ikonę rozszerzenia i ponawia."""
    try:
        return await getattr(usluga, metoda)(**argumenty)
    except Exception as blad:
        if "invalid_icon" not in str(blad) or usluga.android_default_icon == IKONA_ZAPASOWA:
            raise
        log.polkniety("ikona powiadomień — zostaje ikona rozszerzenia")
        usluga.android_default_icon = IKONA_ZAPASOWA
        usluga.update()
        return await getattr(usluga, metoda)(**argumenty)


def _opcje(tekst):
    """Kanał „Terminy i przypomnienia” i rozwijana treść — długi opis z dzwonka nie urywa się na jednej linii."""
    kanal = ftn.NotificationChannel(
        id=KANAL_POWIADOMIEN, name="Terminy i przypomnienia",
        description="OC, przegląd, wymiany, płatności i inne przypomnienia z dzwonka.",
        importance=ftn.AndroidImportance.HIGH,
    )
    return ftn.NotificationOptions(android=ftn.AndroidOptions(
        channel=kanal, style=ftn.AndroidBigTextStyle(text=tekst) if tekst else None,
        priority=ftn.AndroidPriority.HIGH))


# ============================================================================
#  TREŚĆ I PLAN
# ============================================================================

def opis_pozycji_powiadomienia(p) -> str:
    """„Zostało 14 dni (25 grudnia)”, „Termin mija dziś · rata 3 z 24”; bez daty — opis z dzwonka."""
    if p["termin"] is None:
        return p["opis"] or ""
    tekst = db.opis_terminu_dni(p["dni"])
    if p["dni"]:
        tekst += f" ({formatuj_date_pl(p['termin'])})"
    dopiski = (["najpóźniej"] if p["najpozniej"] else []) + (["prognoza z przebiegu"] if p["prognoza"] else [])
    dopiski += [str(p["platnosc"])] if p["platnosc"] else []
    return " · ".join([tekst] + dopiski)


def tresc_powiadomienia(chwila) -> tuple[str, str, str | None]:
    """(tytuł, treść, rozwinięcie albo None) powiadomienia o jednej chwili planu."""
    pozycje, nazwa = chwila["pozycje"], chwila["nazwa"]
    if len(pozycje) == 1:
        p = pozycje[0]
        return (f"{nazwa} · {p['tytul']}" if nazwa else p["tytul"]), opis_pozycji_powiadomienia(p), None
    ile = db.liczba_z_odmiana(len(pozycje), "przypomnienie", "przypomnienia", "przypomnień")
    linie = []
    for p in pozycje:
        opis = opis_pozycji_powiadomienia(p)
        linie.append(f"{p['tytul']}: {opis[:1].lower()}{opis[1:]}" if opis else p["tytul"])
    return (f"{nazwa} · {ile}" if nazwa else ile.capitalize()), ", ".join(p["tytul"] for p in pozycje), "\n".join(linie)


def _id_chwili(chwila, zajete):
    """Stałe dla auta i dnia — ponowne planowanie podmienia to samo powiadomienie."""
    zakres = 2 ** 31 - 1 - PIERWSZE_ID_PLANU
    numer = zlib.crc32(f"{chwila['auto_id'] or 0}|{chwila['dzien'].isoformat()}".encode()) % zakres
    while PIERWSZE_ID_PLANU + numer in zajete:
        numer = (numer + 1) % zakres
    return PIERWSZE_ID_PLANU + numer


def plan_powiadomien(chwile) -> list[dict]:
    """Chwile z db.plan_powiadomien_telefonu jako powiadomienia: id, kiedy, tytul, tresc, rozwiniecie, cel."""
    plan, zajete = [], set()
    for chwila in chwile:
        tytul, tresc, rozwiniecie = tresc_powiadomienia(chwila)
        numer = _id_chwili(chwila, zajete)
        zajete.add(numer)
        cel = f"{PRZEDROSTEK_CELU}{chwila['auto_id']}" if chwila["auto_id"] else ""
        plan.append({"id": numer, "kiedy": chwila["kiedy"], "tytul": tytul, "tresc": tresc,
                     "rozwiniecie": rozwiniecie, "cel": cel})
    return plan


def podpis_planu(plan) -> str:
    dane = [[p["id"], p["kiedy"].isoformat(), p["tytul"], p["tresc"], p["rozwiniecie"], p["cel"]] for p in plan]
    return hashlib.sha1(json.dumps(dane, ensure_ascii=False).encode("utf-8")).hexdigest()


# ============================================================================
#  PLANOWANIE
# ============================================================================

async def zaplanuj_powiadomienia(page: ft.Page, state=None, wymus=False):
    """Plan z bazy zastępuje zaplanowane w telefonie; ten sam plan (odcisk) idzie drugi raz tylko
    przy `wymus`. Liczba powiadomień w planie albo None (poza Androidem, przy błędzie). Wywołanie
    w trakcie planowania odkłada się na jego koniec."""
    usluga = _usluga(page, state)
    if usluga is None:
        return None
    if getattr(page, "_planuje_powiadomienia", False):
        page._powiadomienia_ponownie = True
        return None
    page._planuje_powiadomienia = True
    try:
        chwile = await asyncio.to_thread(db.plan_powiadomien_telefonu)
        plan = plan_powiadomien(chwile)
        podpis = podpis_planu(plan)
        if not wymus and podpis == await asyncio.to_thread(db.pobierz_podpis_powiadomien):
            return len(plan)
        await _wywolaj(usluga, "cancel_all_pending")
        odrzucone = 0
        for p in plan:
            try:
                await _wywolaj(usluga, "schedule", id=p["id"], when=p["kiedy"], title=p["tytul"], body=p["tresc"],
                               payload=p["cel"], options=_opcje(p["rozwiniecie"] or p["tresc"]))
            except Exception:
                # Chwila tuż za „teraz” (strefa czasu Pythona kontra telefonu) albo jedno złe pole —
                # reszta planu idzie dalej, a pusty odcisk każe spróbować przy następnej okazji.
                odrzucone += 1
        if odrzucone:
            log.zapisz(f"Powiadomienia: telefon nie przyjął {odrzucone} z {len(plan)}")
        await asyncio.to_thread(db.zapisz_podpis_powiadomien, "" if odrzucone else podpis)
        return len(plan)
    except Exception:
        log.polkniety("planowanie powiadomień na telefonie")
        return None
    finally:
        page._planuje_powiadomienia = False
        if getattr(page, "_powiadomienia_ponownie", False):
            page._powiadomienia_ponownie = False
            page.run_task(_zaplanuj_odlozone, page, state)


async def _zaplanuj_odlozone(page, state):
    await zaplanuj_powiadomienia(page, state)


async def powiadomienia_w_tle(page: ft.Page, state, wymus=False, zapytaj=True):
    """Start (`wymus`), powrót z tła i wyjście z aplikacji (`zapytaj=False` — bez okien)."""
    ile = await zaplanuj_powiadomienia(page, state, wymus=wymus)
    if ile and zapytaj:
        await zapytaj_o_zgode_raz(page)


def zaplanuj_powiadomienia_w_tle(page: ft.Page, state=None):
    """Po zmianie ustawień powiadomień — plan idzie do telefonu bez czekania na wyjście."""
    async def _po_zmianie_ustawien():
        await zaplanuj_powiadomienia(page, state)
    page.run_task(_po_zmianie_ustawien)


# ============================================================================
#  ZGODA, PRÓBNE POWIADOMIENIE, DOTKNIĘCIE
# ============================================================================

async def stan_zgody(page: ft.Page):
    """True/False — czy telefon pokazuje powiadomienia aplikacji; None, gdy nie da się zapytać."""
    usluga = _usluga(page)
    if usluga is None:
        return None
    try:
        return bool(await _wywolaj(usluga, "are_notifications_enabled"))
    except Exception:
        log.polkniety("odczyt zgody na powiadomienia")
        return None


async def popros_o_zgode(page: ft.Page) -> bool:
    """Prośba Androida o zgodę; po wcześniejszej odmowie Android nie pyta drugi raz — wtedy
    otwierają się ustawienia powiadomień aplikacji."""
    usluga = _usluga(page)
    if usluga is None:
        return False
    try:
        if await _wywolaj(usluga, "request_permissions"):
            return True
        await _wywolaj(usluga, "open_settings")
    except Exception:
        log.polkniety("prośba o zgodę na powiadomienia")
    return False


async def zapytaj_o_zgode_raz(page: ft.Page):
    """Raz na telefon: plan coś ma, a telefon powiadomień nie pokazuje — okno z prośbą. Poza kokpitem
    (np. „Co nowego” po aktualizacji) czeka na powrót z tła albo następny start."""
    if (page.route or "/") != "/" or await asyncio.to_thread(db.czy_zapytano_o_powiadomienia):
        return
    zgoda = await stan_zgody(page)
    if zgoda is None:
        return
    await asyncio.to_thread(db.zapisz_zapytano_o_powiadomienia)
    if zgoda:
        return

    async def _zezwol():
        await popros_o_zgode(page)

    potwierdz(page, "Przypomnienia na telefonie",
              "Aplikacja przypomni o OC, przeglądzie, wymianach i płatnościach o wybranej godzinie — także "
              "wtedy, gdy jest zamknięta. Android zapyta o zgodę; godzinę i rodzaje przypomnień zmienisz "
              "w Ustawieniach.",
              lambda: page.run_task(_zezwol), tekst_potwierdzenia="Zezwól", destrukcyjne=False)


async def wyslij_probne_powiadomienie(page: ft.Page) -> str:
    """„wyslane”, „bez_zgody” albo „blad” — próbne powiadomienie od razu, po prośbie o zgodę."""
    usluga = _usluga(page)
    if usluga is None:
        return "blad"
    try:
        if not await _wywolaj(usluga, "request_permissions"):
            return "bez_zgody"
        await _wywolaj(usluga, "show", id=ID_PROBNEGO_POWIADOMIENIA, title=db.NAZWA_APLIKACJI,
                       body=TRESC_PROBNEGO_POWIADOMIENIA, options=_opcje(TRESC_PROBNEGO_POWIADOMIENIA))
        return "wyslane"
    except Exception:
        log.polkniety("próbne powiadomienie")
        return "blad"


def _formularz_z_niezapisanym(page):
    widok = page.views[-1] if page.views else None
    sprawdz = getattr(widok, "_czy_zmieniono", None)
    try:
        return bool(callable(sprawdz) and sprawdz())
    except Exception:
        log.polkniety("sprawdzenie niezapisanego formularza przed otwarciem powiadomienia")
        return False


def _po_dotknieciu(page, e):
    """Dotknięcie powiadomienia: jego auto (gdy wciąż jest w garażu), kokpit i dzwonek. Formularz
    z niezapisanymi zmianami zostaje na wierzchu."""
    try:
        state = getattr(page, "_stan_powiadomien", None)
        if state is None or _formularz_z_niezapisanym(page):
            return
        cel = str(getattr(e, "payload", "") or "")
        auto_id = int(cel[len(PRZEDROSTEK_CELU):]) if cel.startswith(PRZEDROSTEK_CELU) and \
            cel[len(PRZEDROSTEK_CELU):].isdigit() else None
        auta = dict(db.pobierz_pojazdy())
        if auto_id in auta:
            state.auto_id, state.auto_nazwa = auto_id, str(auta[auto_id])
        state.zakladka = 0
        przejdz(page, "/")
        if state.auto_id:
            pokaz_panel_powiadomien(page, state)
    except Exception:
        log.polkniety("otwarcie aplikacji z powiadomienia")


__all__ = [
    "ID_PROBNEGO_POWIADOMIENIA",
    "IKONA_POWIADOMIEN",
    "IKONA_ZAPASOWA",
    "KANAL_POWIADOMIEN",
    "PIERWSZE_ID_PLANU",
    "PRZEDROSTEK_CELU",
    "TRESC_PROBNEGO_POWIADOMIENIA",
    "opis_pozycji_powiadomienia",
    "plan_powiadomien",
    "podpis_planu",
    "popros_o_zgode",
    "powiadomienia_dostepne",
    "powiadomienia_w_tle",
    "przygotuj_powiadomienia",
    "stan_zgody",
    "tresc_powiadomienia",
    "wyslij_probne_powiadomienie",
    "zaplanuj_powiadomienia",
    "zaplanuj_powiadomienia_w_tle",
    "zapytaj_o_zgode_raz",
]
