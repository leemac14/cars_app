"""Rola uczestnika: kto może wypchnąć zmianę. Interfejs to wygoda,
`_wolno_wypchnac_zmiane` druga warstwa, wyzwalacz w Supabase
(supabase/role_wspoldzielenia.sql) trzecia."""

import secrets

import db
import log

# (uid, wspolny_pojazd_id) potwierdzone w tym uruchomieniu — członkostwo odnawiamy raz na sesję.
_CZLONKOSTWA_POTWIERDZONE = set()


def czy_udostepniony(auto_id):
    if not auto_id:
        return None, None
    with db.polacz_baze() as conn:
        c = conn.cursor()
        c.execute("SELECT wspolny_pojazd_id, kod_zaproszenia FROM samochody WHERE id=?", (auto_id,))
        w = c.fetchone()
    return (w[0], w[1]) if w and w[0] else (None, None)


def _nowy_kod():
    """10 znaków szesnastkowych (od 2026.12.8.2); starsze kody mają 6 i działają dalej."""
    return secrets.token_hex(5).upper()


def odnow_czlonkostwo(klient, uid, wspolny_id, kod):
    """Raz na uruchomienie telefon z zapisanym kodem pełnym potwierdza w chmurze, że jest
    uczestnikiem pojazdu — po utracie sesji anonimowej (nowy uid) wraca tak na listę, bo Supabase
    pokazuje wpisy tylko uczestnikom (supabase/napraw_bezpieczenstwo.sql)."""
    if not (uid and wspolny_id and kod) or (uid, wspolny_id) in _CZLONKOSTWA_POTWIERDZONE:
        return False
    try:
        wynik = klient.rpc("dolacz_do_pojazdu", {"p_kod": kod}).execute()
    except Exception:
        log.polkniety("odnowienie członkostwa we współdzielonym pojeździe")
        return False
    _CZLONKOSTWA_POTWIERDZONE.add((uid, wspolny_id))
    return bool(wynik.data)


def _wolno_wypchnac_zmiane(auto_id, rola, tabela, wiersz):
    """Czy wolno wysłać ZMIANĘ istniejącego rekordu. Podgląd — nic; współautor — nie
    cudze, ale tylko w tabelach z `dodane_przez` (wspólne słowniki pojazdu są wolne)."""
    if rola == db.ROLA_PODGLAD:
        return False
    if rola != db.ROLA_WSPOLAUTOR:
        return True
    if tabela not in db.TABELE_Z_AUTOREM:
        return True
    klucze = wiersz.keys()
    autor = wiersz["dodane_przez"] if "dodane_przez" in klucze else None
    return db.czy_moge_zmieniac_wpis(auto_id, autor)


__all__ = [
    "_CZLONKOSTWA_POTWIERDZONE",
    "_nowy_kod",
    "_wolno_wypchnac_zmiane",
    "czy_udostepniony",
    "odnow_czlonkostwo",
]
