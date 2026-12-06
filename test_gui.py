"""
test_gui.py - Test della logica dell'interfaccia (senza display e senza Stockfish)
==================================================================================
Sostituisce il modulo `tkinter` con una versione finta che registra le chiamate,
così si può provare cosa succede quando si "cliccano" tessere, slider, pulsanti e
caselle, con un MotoreFinto al posto di Stockfish. Non verifica l'aspetto grafico
reale (colori, hover, spaziature): per quello serve guardare la finestra.

Esecuzione:  python test_gui.py   (da solo: sostituisce tkinter nel processo)
"""

import sys
import time
import types
import unittest
from unittest import mock

if "tkinter" in sys.modules:
    raise unittest.SkipTest("tkinter reale già importato: eseguire test_gui.py da solo")


# --------------------------------------------------------------------------
# Tkinter finto
# --------------------------------------------------------------------------
class W:
    """Widget finto: ricorda opzioni, binding e chiamate; ogni altro metodo non fa nulla."""
    timer = {}
    _contatore = [0]

    def __init__(self, *args, **kw):
        self.opt = dict(kw)
        self.chiamate = []
        self.bindings = {}
        self._man = ""

    def config(self, **kw):
        self.opt.update(kw)

    configure = config

    def cget(self, chiave):
        return self.opt.get(chiave)

    def bind(self, sequenza, funzione):
        self.bindings[sequenza] = funzione

    def pack(self, *args, **kw):
        self._man = "pack"

    def pack_forget(self):
        self._man = ""

    def winfo_manager(self):
        return self._man

    def winfo_width(self):
        return 100

    def winfo_height(self):
        return 100

    def after(self, ms, funzione=None, *args):
        W._contatore[0] += 1
        W.timer[W._contatore[0]] = funzione
        return W._contatore[0]

    def after_cancel(self, identificativo):
        W.timer.pop(identificativo, None)

    def __getattr__(self, nome):
        if nome.startswith("__"):
            raise AttributeError(nome)

        def registra(*args, **kw):
            self.chiamate.append((nome, args))
        return registra


def _installa_tkinter_finto():
    tk = types.ModuleType("tkinter")
    for nome in ("Frame", "Label", "Canvas", "Text"):
        setattr(tk, nome, type(nome, (W,), {}))
    tk.Tk = type("Tk", (W,), {})
    tk.TclError = Exception
    font = types.ModuleType("tkinter.font")
    font.Font = type("Font", (W,), {})
    font.families = lambda: ["DejaVu Sans"]
    ttk = types.ModuleType("tkinter.ttk")
    ttk.Style = type("Style", (W,), {})
    ttk.Scrollbar = type("Scrollbar", (W,), {})
    tk.font, tk.ttk = font, ttk
    sys.modules.update({"tkinter": tk, "tkinter.font": font, "tkinter.ttk": ttk})
    return tk


tk = _installa_tkinter_finto()

import gui                                                   # noqa: E402  (dopo il finto tkinter)
import schermata_gioco                                       # noqa: E402
from motore_finto import MotoreFinto                         # noqa: E402
from partita import (                                        # noqa: E402
    COLORE_CASUALE, GestorePartita, MODALITA_BOT, MODALITA_LOCALE, MSG_NON_TROVATO,
)
from pezzi import BIANCO, NERO                               # noqa: E402
from scacchiera import Scacchiera                            # noqa: E402
from stile import STILI_BANNER                               # noqa: E402


def evento(x=0, y=0):
    return types.SimpleNamespace(x=x, y=y)


class TestInterfaccia(unittest.TestCase):
    def setUp(self):
        self.motore = MotoreFinto()
        self.sc = Scacchiera()
        self.partita = GestorePartita(self.sc, fabbrica_motore=lambda: self.motore)
        self.addCleanup(self.partita.chiudi)
        self.colore_casuale = BIANCO
        self.root = tk.Tk()
        self.ui = gui.InterfacciaScacchi(self.root, self.partita,
                                         scelta_casuale=lambda opzioni: self.colore_casuale)
        self.menu = self.ui.schermata_menu
        self.gioco = self.ui.schermata_gioco

    # --- Utilità ------------------------------------------------------------
    def clic_tessera(self, tessera):
        tessera._corpo.bindings["<Button-1>"](None)

    def clic_segmento(self, selettore, valore):
        selettore._segmenti[valore].bindings["<Button-1>"](None)

    def clic_bottone(self, bottone):
        bottone._rilascia(evento(5, 5))

    def clic_casella(self, riga, col):
        self.gioco._al_click(evento(schermata_gioco.MARGINE + col * schermata_gioco.DIM_CASELLA + 5,
                                    schermata_gioco.MARGINE + riga * schermata_gioco.DIM_CASELLA + 5))

    def scegli_bot(self, elo=None, colore=None):
        self.clic_tessera(self.menu.tessera_bot)
        if elo:
            self.clic_bottone(self.menu._chip[elo])
        if colore:
            self.clic_segmento(self.menu.seg_colore, colore)

    def inizia(self):
        self.clic_bottone(self.menu.btn_inizia)

    def aspetta(self, condizione, timeout=3.0):
        fine = time.monotonic() + timeout
        while time.monotonic() < fine:
            self.gioco.poll()                  # come farebbe after()
            if condizione():
                return
            time.sleep(0.01)
        self.fail("timeout")

    def contenuto_storico(self):
        parti = []
        for nome, args in self.gioco.txt_storico.chiamate:
            if nome == "delete":
                parti = []
            elif nome == "insert":
                parti.append(args[1])
        return "".join(parti)

    def titolo_banner(self):
        return self.gioco.lbl_banner_titolo.opt["text"]

    def sfondo_banner(self):
        return self.gioco.banner.opt["bg"]

    def visibile(self, widget):
        return widget.winfo_manager() == "pack"

    # --- 1) Schermata iniziale ----------------------------------------------
    def test_all_avvio_c_e_solo_il_menu(self):
        self.assertTrue(self.visibile(self.menu))
        self.assertFalse(self.visibile(self.gioco))         # scacchiera nascosta
        self.assertFalse(hasattr(schermata_gioco, "messagebox"))

    def test_locale_nasconde_elo_e_colore(self):
        self.assertEqual(self.menu.modalita, MODALITA_LOCALE)
        self.assertFalse(self.visibile(self.menu.blocco_bot))
        self.assertTrue(self.visibile(self.menu.btn_inizia))

    def test_contro_stockfish_mostra_elo_e_colore(self):
        self.clic_tessera(self.menu.tessera_bot)
        self.assertEqual(self.menu.modalita, MODALITA_BOT)
        self.assertTrue(self.visibile(self.menu.blocco_bot))
        self.assertTrue(self.visibile(self.menu.btn_inizia))
        self.clic_tessera(self.menu.tessera_locale)         # si torna a Locale: opzioni nascoste
        self.assertFalse(self.visibile(self.menu.blocco_bot))

    def test_selettore_elo_slider_e_preset(self):
        self.clic_tessera(self.menu.tessera_bot)
        self.clic_bottone(self.menu._chip[2000])
        self.assertEqual(self.menu.elo, 2000)
        self.assertEqual(self.menu.lbl_elo.opt["text"], "2000 Elo")
        self.menu.cursore_elo._muovi(evento(x=-50))         # estremo sinistro
        self.assertEqual(self.menu.elo, 800)
        self.menu.cursore_elo._muovi(evento(x=500))         # estremo destro
        self.assertEqual(self.menu.elo, 3000)
        self.menu.cursore_elo._muovi(evento(x=53))          # a metà circa
        self.assertEqual(self.menu.elo, 2000)
        self.assertEqual(self.menu._chip[2000]._colore_testo, "#ffffff")   # preset evidenziato

    # --- 2) Passaggio alla partita --------------------------------------------
    def test_inizia_locale_mostra_la_partita_e_nasconde_il_menu(self):
        self.inizia()
        self.assertFalse(self.visibile(self.menu))
        self.assertTrue(self.visibile(self.gioco))
        self.assertEqual(self.partita.modalita, MODALITA_LOCALE)
        self.assertEqual(self.gioco.lbl_modalita.opt["text"], "Locale 1 v 1")
        self.assertFalse(self.gioco.capovolta)

    def test_pulsanti_contestuali_in_locale(self):
        self.inizia()
        self.assertTrue(self.visibile(self.gioco.btn_ruota))
        self.assertTrue(self.visibile(self.gioco.btn_annulla))
        self.assertTrue(self.visibile(self.gioco.btn_ricomincia))
        self.assertTrue(self.visibile(self.gioco.btn_menu))
        self.clic_bottone(self.gioco.btn_ruota)             # capovolge la scacchiera
        self.assertTrue(self.gioco.capovolta)
        self.clic_bottone(self.gioco.btn_ruota)
        self.assertFalse(self.gioco.capovolta)

    def test_annulla_in_locale_toglie_l_ultima_mossa(self):
        self.inizia()
        self.assertFalse(self.gioco.btn_annulla._abilitato)
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)
        self.assertTrue(self.gioco.btn_annulla._abilitato)
        self.clic_bottone(self.gioco.btn_annulla)
        self.assertEqual(self.sc.storico, [])
        self.assertFalse(self.gioco.btn_annulla._abilitato)

    def test_pulsanti_contestuali_contro_stockfish(self):
        self.scegli_bot(elo=1600)
        self.inizia()
        self.assertEqual(self.gioco.lbl_modalita.opt["text"], "vs Stockfish - Elo 1600")
        self.assertTrue(self.visibile(self.gioco.btn_annulla))
        self.assertFalse(self.visibile(self.gioco.btn_ruota))
        self.assertTrue(self.visibile(self.gioco.btn_ricomincia))
        self.assertTrue(self.visibile(self.gioco.btn_menu))
        self.gioco.ruota()                                  # anche forzando, non succede nulla
        self.assertFalse(self.gioco.capovolta)

    def test_elo_passato_al_motore(self):
        self.scegli_bot(elo=2500)
        self.inizia()
        self.aspetta(lambda: self.motore.elo_impostati == [2500])

    def test_colore_nero_orienta_la_scacchiera_e_il_bot_muove_per_primo(self):
        self.scegli_bot(colore=NERO)
        self.inizia()
        self.assertTrue(self.gioco.capovolta)               # pezzi neri in basso
        self.assertEqual(self.titolo_banner(), "Stockfish sta pensando…")
        self.aspetta(lambda: len(self.sc.storico) == 1)
        self.assertEqual(self.titolo_banner(), "Tocca a te")
        # con la scacchiera capovolta, in alto a sinistra c'è la casella h1
        schermata = self.gioco
        casella = schermata._pixel_a_casella(schermata_gioco.MARGINE + 5, schermata_gioco.MARGINE + 5)
        self.assertEqual(casella, (7, 7))

    def test_colore_bianco_non_capovolge(self):
        self.scegli_bot(colore=BIANCO)
        self.inizia()
        self.assertFalse(self.gioco.capovolta)
        self.assertEqual(self.sc.storico, [])               # muove prima l'utente

    def test_colore_casuale_viene_estratto(self):
        self.colore_casuale = NERO
        self.scegli_bot(colore=COLORE_CASUALE)
        self.inizia()
        self.assertEqual(self.partita.colore_utente, NERO)
        self.assertTrue(self.gioco.capovolta)

    def test_in_partita_modalita_ed_elo_non_sono_modificabili(self):
        self.scegli_bot()
        self.inizia()
        for nome in ("cursore_elo", "seg_colore", "tessera_bot", "tessera_locale"):
            self.assertNotIn(nome, vars(self.gioco))        # nella schermata di gioco non esistono
        self.assertFalse(self.visibile(self.menu))

    # --- 3) Sidebar: banner e storico ------------------------------------------
    def test_banner_turno_in_locale(self):
        self.inizia()
        self.assertEqual(self.titolo_banner(), "Tocca al Bianco")
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)
        self.assertEqual(self.titolo_banner(), "Tocca al Nero")

    def test_banner_scacco_matto_e_stallo_con_colori_distinti(self):
        self.inizia()
        g = self.gioco
        # Scacco
        self.sc.carica_fen("4k3/8/8/8/8/8/4R3/4K3 b - - 0 1")
        self.partita.stato = self.sc.stato()
        g._aggiorna_stato()
        self.assertEqual(self.titolo_banner(), "Scacco!")
        self.assertEqual(self.sfondo_banner(), STILI_BANNER["scacco"][0])
        # Scacco matto (matto del barbiere)
        self.sc.nuova_partita()
        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            self.partita.gioca_utente(self.sc.mossa_da_uci(uci))
        g._aggiorna_stato()
        self.assertEqual(self.titolo_banner(), "Scacco matto!")
        self.assertEqual(self.sfondo_banner(), STILI_BANNER["matto"][0])
        self.assertIn("Vince il Nero", g.lbl_banner_dettaglio.opt["text"])
        # Stallo
        self.sc.carica_fen("k7/2Q5/1K6/8/8/8/8/8 b - - 0 1")
        self.partita.stato = self.sc.stato()
        g._aggiorna_stato()
        self.assertEqual(self.titolo_banner(), "Stallo")
        self.assertEqual(self.sfondo_banner(), STILI_BANNER["stallo"][0])
        stili = {STILI_BANNER[k][0] for k in ("scacco", "matto", "stallo")}
        self.assertEqual(len(stili), 3)                      # tre colori diversi

    def test_storico_due_colonne_e_scroll_all_ultima_mossa(self):
        self.inizia()
        self.assertIn("Nessuna mossa", self.contenuto_storico())
        intestazione = self.gioco.lbl_intest_storico.opt["text"]
        self.assertIn("Bianco", intestazione)
        self.assertIn("Nero", intestazione)
        for uci in ("e2e4", "e7e5", "g1f3"):
            self.partita.gioca_utente(self.sc.mossa_da_uci(uci))
        self.gioco._aggiorna_storico()
        testo = self.contenuto_storico()
        self.assertIn("  1. e4", testo)
        self.assertIn("e5", testo)
        self.assertIn("  2. Nf3", testo)
        self.assertEqual(self.gioco.txt_storico.chiamate[-1], ("see", ("end",)))   # scroll in fondo

    def test_mossa_dell_utente_risposta_del_bot_e_storico(self):
        self.scegli_bot()
        self.inizia()
        self.motore.bloccato = True                          # il bot "pensa" a lungo
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)                              # e2-e4
        self.assertEqual(self.titolo_banner(), "Stockfish sta pensando…")
        self.clic_casella(6, 3)                              # ignorato mentre pensa
        self.assertIsNone(self.gioco.selezionata)
        self.motore.rilascio.set()
        self.aspetta(lambda: len(self.sc.storico) == 2)
        self.assertIn("e4", self.contenuto_storico())
        self.assertIn("a5", self.contenuto_storico())        # risposta del motore finto
        self.assertEqual(self.titolo_banner(), "Tocca a te")

    def test_annulla_contro_il_bot_toglie_la_coppia(self):
        self.scegli_bot()
        self.inizia()
        self.assertFalse(self.gioco.btn_annulla._abilitato)  # niente da annullare
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)
        self.aspetta(lambda: len(self.sc.storico) == 2)
        self.assertTrue(self.gioco.btn_annulla._abilitato)
        self.clic_bottone(self.gioco.btn_annulla)
        self.assertEqual(self.sc.storico, [])
        self.assertEqual(self.sc.turno, BIANCO)
        self.assertIn("Nessuna mossa", self.contenuto_storico())

    # --- 4) Ricomincia e ritorno al menu ---------------------------------------
    def test_ricomincia_chiede_conferma_e_mantiene_le_impostazioni(self):
        self.scegli_bot(elo=1200, colore=NERO)
        self.inizia()
        self.aspetta(lambda: len(self.sc.storico) == 1)
        self.partita.gioca_utente(self.sc.tutte_le_mosse_legali()[0])
        self.gioco._aggiorna_storico()
        self.clic_bottone(self.gioco.btn_ricomincia)         # 1° click: conferma
        self.assertIn("Confermi", self.gioco.btn_ricomincia.opt["text"])
        self.assertEqual(len(self.sc.storico), 2)
        self.clic_bottone(self.gioco.btn_ricomincia)         # 2° click: si ricomincia
        self.assertEqual(self.gioco.btn_ricomincia.opt["text"], "Ricomincia partita")
        self.assertEqual(self.partita.modalita, MODALITA_BOT)
        self.assertEqual(self.partita.elo, 1200)
        self.assertEqual(self.partita.colore_utente, NERO)
        self.assertTrue(self.gioco.capovolta)
        self.assertTrue(self.partita.bot_pensa)              # il bot (Bianco) rimuove subito

    def test_torna_al_menu_con_conferma_e_chiusura_della_partita(self):
        self.scegli_bot()
        self.inizia()
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)
        self.clic_bottone(self.gioco.btn_menu)               # 1° click: conferma
        self.assertTrue(self.visibile(self.gioco))
        self.assertIn("Confermi", self.gioco.btn_menu.opt["text"])
        self.clic_bottone(self.gioco.btn_menu)               # 2° click: esce
        self.assertTrue(self.visibile(self.menu))
        self.assertFalse(self.visibile(self.gioco))
        self.assertEqual(self.sc.storico, [])                # partita chiusa
        self.assertIsNone(self.partita.bot)                  # bot fermato
        self.assertEqual(self.gioco.btn_menu.opt["text"], "Torna al menu / Cambia modalità")

    def test_torna_al_menu_senza_mosse_non_chiede_conferma(self):
        self.inizia()
        self.clic_bottone(self.gioco.btn_menu)
        self.assertTrue(self.visibile(self.menu))

    def test_dal_menu_si_puo_cambiare_modalita_e_ripartire(self):
        self.inizia()                                        # locale
        self.clic_bottone(self.gioco.btn_menu)               # nessuna mossa: esce subito
        self.scegli_bot(elo=1200)                            # le scelte restano nel menu
        self.inizia()
        self.assertEqual(self.partita.modalita, MODALITA_BOT)
        self.assertEqual(self.gioco.lbl_modalita.opt["text"], "vs Stockfish - Elo 1200")
        self.assertTrue(self.visibile(self.gioco.btn_annulla))
        self.assertFalse(self.visibile(self.gioco.btn_ruota))

    # --- 5) Errori e Stockfish non disponibile ----------------------------------
    def test_stockfish_non_trovato_avviso_nel_menu(self):
        with mock.patch("partita.trova_stockfish", return_value=None):
            partita = GestorePartita(Scacchiera())
        ui = gui.InterfacciaScacchi(tk.Tk(), partita)
        menu = ui.schermata_menu
        self.assertFalse(menu.tessera_bot._abilitata)        # tessera disattivata
        self.assertTrue(menu.lbl_avviso.opt["text"].startswith("Stockfish non trovato"))
        self.assertTrue(self.visibile(menu.lbl_avviso))
        self.clic_tessera(menu.tessera_bot)
        self.assertEqual(menu.modalita, MODALITA_LOCALE)     # nessun cambio, nessun crash
        self.assertFalse(self.visibile(menu.blocco_bot))

    def test_errore_del_motore_ripiega_su_due_giocatori(self):
        self.motore.errore = "boom"
        self.scegli_bot()
        self.inizia()
        self.clic_casella(6, 4)
        self.clic_casella(4, 4)
        self.aspetta(lambda: self.partita.modalita == MODALITA_LOCALE)
        self.assertEqual(self.gioco.lbl_modalita.opt["text"], "Locale 1 v 1")
        self.assertTrue(self.visibile(self.gioco.btn_ruota))
        self.assertTrue(self.visibile(self.gioco.btn_annulla))
        self.assertEqual(self.titolo_banner(), "Stockfish non risponde")
        self.assertEqual(len(self.sc.storico), 1)            # la mossa non si perde

    def test_avvio_contro_il_bot_non_riuscito_riporta_al_menu(self):
        with mock.patch("partita.trova_stockfish", return_value=None):
            partita = GestorePartita(Scacchiera())
        ui = gui.InterfacciaScacchi(tk.Tk(), partita)
        ui._inizia({"modalita": MODALITA_BOT, "colore": BIANCO, "elo": 1500})
        self.assertTrue(self.visibile(ui.schermata_menu))
        self.assertFalse(self.visibile(ui.schermata_gioco))
        self.assertEqual(partita.modalita, MODALITA_LOCALE)
        self.assertIn(MSG_NON_TROVATO, ui.schermata_menu.lbl_avviso.opt["text"])

    # --- 6) Altro --------------------------------------------------------------
    def test_promozione_nella_sidebar(self):
        self.inizia()
        self.sc.carica_fen("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        self.partita.stato = self.sc.stato()
        self.clic_casella(1, 0)
        self.clic_casella(0, 0)
        self.assertEqual(len(self.gioco.promo_candidate), 4)
        self.assertTrue(self.visibile(self.gioco.card_promo))
        self.clic_casella(5, 5)                              # click altrove: avviso
        self.assertEqual(self.titolo_banner(), "Scegli un pezzo")
        self.gioco._scegli_promozione("donna")
        self.assertEqual(self.sc.griglia[0][0].tipo, "donna")
        self.assertIn("a8=Q+", self.contenuto_storico())
        self.assertFalse(self.visibile(self.gioco.card_promo))

    def test_chiusura_finestra_ferma_il_bot(self):
        self.scegli_bot()
        self.inizia()
        self.assertIsNotNone(self.partita.bot)
        self.ui._alla_chiusura()
        self.assertIsNone(self.partita.bot)
        self.assertIn("destroy", [nome for nome, _ in self.root.chiamate])


if __name__ == "__main__":
    unittest.main(verbosity=2)
