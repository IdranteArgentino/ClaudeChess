"""
test_bot.py - Test della modalità Giocatore vs Stockfish (senza Stockfish vero)
===============================================================================
Si usano due tipi di "finto Stockfish":
  * uno SCRIPT che parla davvero UCI su pipe (verifica il protocollo: comandi inviati,
    parsing di uciok/readyok/bestmove, opzioni Elo, stop, errori, crash);
  * un oggetto MotoreFinto (motore_finto.py) per provare la logica di partita,
    il thread asincrono, "Annulla mossa" e i fallback senza passare dai processi.

Esecuzione:  python test_bot.py        (oppure: python -m unittest test_bot -v)
"""

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import bot_engine
from bot_engine import BotAsincrono, ErroreMotore, MotoreUCI, trova_stockfish
from motore_finto import MotoreFinto
from partita import GestorePartita, MODALITA_BOT, MODALITA_LOCALE, MSG_NON_TROVATO
from pezzi import BIANCO, NERO
from scacchiera import Scacchiera

# --------------------------------------------------------------------------
# Script che simula un motore UCI (viene scritto in una cartella temporanea)
# --------------------------------------------------------------------------
SCRIPT_MOTORE_FINTO = r'''
import os, sys, threading

log = open(os.environ["FAKE_LOG"], "a", buffering=1)
modo = os.environ.get("FAKE_MODE", "normale")
fermo = threading.Event()

def out(testo):
    print(testo, flush=True)

def rispondi(ms):
    fermo.wait(ms / 1000.0)             # attende movetime oppure un "stop"
    out("bestmove (none)" if modo == "nessuna" else "bestmove e2e4 ponder e7e5")

for riga in sys.stdin:
    riga = riga.strip()
    log.write(riga + "\n")
    if riga == "uci":
        out("id name FakeFish")
        out("option name UCI_LimitStrength type check default false")
        out("option name UCI_Elo type spin default 1320 min 1320 max 3190")
        out("uciok")
    elif riga == "isready":
        out("readyok")
    elif riga.startswith("go"):
        if modo == "crash":
            sys.exit(1)
        fermo.clear()
        parti = riga.split()
        ms = int(parti[2]) if "movetime" in parti else 1000
        threading.Thread(target=rispondi, args=(ms,), daemon=True).start()
    elif riga == "stop":
        fermo.set()
    elif riga == "quit":
        break
'''


def crea_eseguibile(percorso):
    with open(percorso, "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(percorso, 0o755)


# --------------------------------------------------------------------------
# 1) Rilevamento automatico di Stockfish
# --------------------------------------------------------------------------
class TestTrovaStockfish(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cartella, True)
        # Isola il test da ciò che c'è davvero sul computer
        for patcher in (mock.patch.dict(os.environ, {}, clear=False),
                        mock.patch.object(bot_engine.shutil, "which", return_value=None),
                        mock.patch.object(bot_engine, "CARTELLE_COMUNI", ())):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("STOCKFISH_PATH", None)

    @unittest.skipIf(os.name == "nt", "usa i permessi di esecuzione POSIX")
    def test_variabile_ambiente(self):
        eseguibile = os.path.join(self.cartella, "mio_motore")
        crea_eseguibile(eseguibile)
        os.environ["STOCKFISH_PATH"] = eseguibile
        self.assertEqual(trova_stockfish(self.cartella), eseguibile)

    def test_nel_path_di_sistema(self):
        with mock.patch.object(bot_engine.shutil, "which", return_value="/usr/bin/stockfish"):
            self.assertEqual(trova_stockfish(self.cartella), "/usr/bin/stockfish")

    @unittest.skipIf(os.name == "nt", "usa i permessi di esecuzione POSIX")
    def test_cartella_del_progetto_e_sottocartella(self):
        eseguibile = os.path.join(self.cartella, "stockfish-ubuntu-x86-64-avx2")
        crea_eseguibile(eseguibile)
        self.assertEqual(trova_stockfish(self.cartella), eseguibile)

        sotto = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, sotto, True)
        os.mkdir(os.path.join(sotto, "stockfish"))
        interno = os.path.join(sotto, "stockfish", "stockfish")
        crea_eseguibile(interno)
        self.assertEqual(trova_stockfish(sotto), interno)

    def test_file_non_eseguibili_o_altro_nome_vengono_ignorati(self):
        open(os.path.join(self.cartella, "stockfish.txt"), "w").close()
        open(os.path.join(self.cartella, "altro_motore"), "w").close()
        self.assertIsNone(trova_stockfish(self.cartella))

    def test_non_trovato(self):
        self.assertIsNone(trova_stockfish(self.cartella))


# --------------------------------------------------------------------------
# 2) Protocollo UCI (script esterno che simula Stockfish)
# --------------------------------------------------------------------------
class TestMotoreUCI(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cartella, True)
        self.script = os.path.join(self.cartella, "motore_finto_uci.py")
        with open(self.script, "w") as f:
            f.write(SCRIPT_MOTORE_FINTO)
        self.log = os.path.join(self.cartella, "comandi.log")
        patcher = mock.patch.dict(os.environ, {"FAKE_LOG": self.log})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.motore = None

    def crea(self, movetime_ms=50, **kw):
        self.motore = MotoreUCI([sys.executable, self.script], movetime_ms=movetime_ms, **kw)
        self.addCleanup(self.motore.chiudi)
        return self.motore

    def comandi(self):
        with open(self.log) as f:
            return [riga.strip() for riga in f]

    def test_handshake_e_intervallo_elo(self):
        m = self.crea()
        m.avvia()
        self.assertTrue(m.avviato)
        self.assertEqual(m.intervallo_elo, (1320, 3190))
        self.assertIn("uci", self.comandi())

    def test_imposta_elo_invia_le_opzioni_uci(self):
        m = self.crea()
        m.avvia()
        self.assertEqual(m.imposta_elo(2000), 2000)
        self.assertIn("setoption name UCI_LimitStrength value true", self.comandi())
        self.assertIn("setoption name UCI_Elo value 2000", self.comandi())

    def test_elo_fuori_intervallo_viene_riportato_nel_limite(self):
        m = self.crea()
        m.avvia()
        self.assertEqual(m.imposta_elo(800), 1320)      # il minimo di questo "Stockfish"
        self.assertIn("setoption name UCI_Elo value 1320", self.comandi())
        self.assertEqual(m.imposta_elo(3500), 3190)

    def test_miglior_mossa_da_posizione_iniziale(self):
        m = self.crea(movetime_ms=50)
        m.avvia()
        self.assertEqual(m.miglior_mossa(["e2e4", "e7e5"]), "e2e4")
        comandi = self.comandi()
        self.assertIn("position startpos moves e2e4 e7e5", comandi)
        self.assertIn("go movetime 50", comandi)

    def test_miglior_mossa_da_fen(self):
        m = self.crea()
        m.avvia()
        fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
        m.miglior_mossa(fen=fen)
        self.assertIn(f"position fen {fen}", self.comandi())

    def test_nuova_partita_invia_ucinewgame(self):
        m = self.crea()
        m.avvia()
        m.nuova_partita()
        self.assertIn("ucinewgame", self.comandi())

    def test_nessuna_mossa_solleva_errore(self):
        with mock.patch.dict(os.environ, {"FAKE_MODE": "nessuna"}):
            m = self.crea()
            m.avvia()
            with self.assertRaises(ErroreMotore):
                m.miglior_mossa([])

    def test_crash_del_motore_solleva_errore(self):
        with mock.patch.dict(os.environ, {"FAKE_MODE": "crash"}):
            m = self.crea(timeout=3.0)
            m.avvia()
            with self.assertRaises(ErroreMotore):
                m.miglior_mossa([])

    def test_interrompi_ferma_il_calcolo_in_corso(self):
        m = self.crea(movetime_ms=5000)          # senza stop servirebbero 5 secondi
        m.avvia()
        risultato = []
        t = threading.Thread(target=lambda: risultato.append(m.miglior_mossa([])))
        inizio = time.monotonic()
        t.start()
        time.sleep(0.3)
        m.interrompi()
        t.join(3)
        self.assertFalse(t.is_alive())
        self.assertLess(time.monotonic() - inizio, 3)
        self.assertEqual(risultato, ["e2e4"])
        self.assertIn("stop", self.comandi())

    def test_eseguibile_inesistente(self):
        m = MotoreUCI(["/percorso/che/non/esiste/stockfish"])
        with self.assertRaises(ErroreMotore):
            m.avvia()

    def test_chiudi_termina_il_processo(self):
        m = self.crea()
        m.avvia()
        m.chiudi()
        self.assertFalse(m.avviato)


# --------------------------------------------------------------------------
# 3) BotAsincrono + GestorePartita (con MotoreFinto)
# --------------------------------------------------------------------------
def attendi(gestore, condizione, timeout=3.0):
    """Fa polling come la GUI (root.after) finché la condizione sugli eventi è vera."""
    eventi = []
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        eventi += gestore.poll()
        if condizione(eventi):
            return eventi
        time.sleep(0.01)
    raise AssertionError(f"Timeout in attesa di eventi (ricevuti: {eventi})")


def ha_mossa_bot(eventi):
    return any(e[0] == "mossa_bot" for e in eventi)


def osserva(gestore, secondi=0.4):
    """Raccoglie gli eventi per un po' (serve a verificare che NON succeda nulla)."""
    eventi = []
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        eventi += gestore.poll()
        time.sleep(0.01)
    return eventi


class TestBotAsincrono(unittest.TestCase):
    def test_prepara_e_richiedi_mossa(self):
        motore = MotoreFinto()
        bot = BotAsincrono(motore)
        self.addCleanup(bot.chiudi)
        bot.prepara(1, 1700)
        bot.richiedi_mossa(2, ["e2e4"], 1700)
        risultati = []
        fine = time.monotonic() + 3
        while len(risultati) < 2 and time.monotonic() < fine:
            risultati += bot.preleva()
            time.sleep(0.01)
        self.assertEqual([r.tipo for r in risultati], ["prepara", "muovi"])
        self.assertEqual(risultati[0].intervallo_elo, (1320, 3190))
        self.assertEqual(risultati[1].mossa, "a7a5")
        self.assertEqual(motore.elo_impostati, [1700])      # impostato una volta sola
        self.assertEqual(motore.partite_nuove, 1)

    def test_richiesta_obsoleta_non_viene_calcolata(self):
        motore = MotoreFinto(bloccato=True, ignora_stop=True)
        bot = BotAsincrono(motore)
        self.addCleanup(bot.chiudi)
        bot.richiedi_mossa(1, [], 1500)                     # occupa il motore
        self.assertTrue(motore.iniziato.wait(2))
        bot.richiedi_mossa(2, ["e2e4"], 1500)               # resta in coda...
        bot.invalida(3)                                     # ...e viene resa obsoleta
        motore.rilascio.set()
        time.sleep(0.3)
        self.assertEqual(len(motore.richieste), 1)          # la seconda non è mai partita


class TestGestorePartita(unittest.TestCase):
    def setUp(self):
        self.motore = MotoreFinto()
        self.sc = Scacchiera()
        self.g = GestorePartita(self.sc, fabbrica_motore=lambda: self.motore)
        self.addCleanup(self.g.chiudi)

    def gioca(self, uci):
        mossa = self.sc.mossa_da_uci(uci)
        self.assertIsNotNone(mossa, f"mossa illegale nel test: {uci}")
        self.assertTrue(self.g.gioca_utente(mossa))

    def gioca_prima_mossa_legale(self):
        self.assertTrue(self.g.gioca_utente(self.sc.tutte_le_mosse_legali()[0]))

    # --- Modalità locale ---------------------------------------------------
    def test_locale_annulla_una_semimossa(self):
        self.g.nuova_partita(MODALITA_LOCALE)
        self.gioca("e2e4")
        self.gioca("e7e5")
        self.assertTrue(self.g.annulla())
        self.assertEqual(self.sc.mosse_uci(), ["e2e4"])
        self.assertEqual(self.sc.turno, NERO)
        self.assertIsNone(self.g.bot)

    # --- Vs bot: avvio e risposta -------------------------------------------
    def test_utente_bianco_il_bot_risponde(self):
        self.assertIsNone(self.g.nuova_partita(MODALITA_BOT, BIANCO, 1800))
        self.assertEqual(self.sc.storico, [])               # il Bianco (utente) muove per primo
        self.gioca("e2e4")
        self.assertTrue(self.g.bot_pensa)
        attendi(self.g, ha_mossa_bot)
        self.assertFalse(self.g.bot_pensa)
        self.assertEqual(self.sc.turno, BIANCO)
        self.assertEqual(len(self.sc.storico), 2)
        self.assertEqual(self.motore.richieste[0], ("e2e4",))
        self.assertEqual(self.motore.elo_impostati, [1800])

    def test_utente_nero_il_bot_muove_per_primo(self):
        self.g.nuova_partita(MODALITA_BOT, NERO, 1500)
        self.assertTrue(self.g.bot_pensa)
        self.assertFalse(self.g.puo_muovere())              # l'utente non può muovere ora
        attendi(self.g, ha_mossa_bot)
        self.assertEqual(len(self.sc.storico), 1)
        self.assertEqual(self.sc.turno, NERO)
        self.assertTrue(self.g.puo_muovere())
        self.assertEqual(self.motore.richieste[0], ())      # prima mossa: posizione iniziale

    def test_il_bot_non_muove_per_l_utente(self):
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.assertEqual(osserva(self.g, 0.2), [("info_motore",)])
        self.assertEqual(self.sc.storico, [])

    def test_utente_non_puo_muovere_durante_il_calcolo(self):
        self.motore.bloccato = True
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        self.assertFalse(self.g.puo_muovere())
        self.assertFalse(self.g.gioca_utente(self.sc.tutte_le_mosse_legali()[0]))
        self.motore.rilascio.set()

    def test_intervallo_elo_noto_dopo_l_avvio(self):
        self.g.nuova_partita(MODALITA_BOT, BIANCO, 800)
        attendi(self.g, lambda ev: ("info_motore",) in ev)
        self.assertEqual(self.g.intervallo_elo, (1320, 3190))
        self.assertEqual(self.g.elo_effettivo(800), 1320)
        self.assertEqual(self.g.elo_effettivo(2000), 2000)

    def test_livello_elo_cambiato_a_partita_in_corso(self):
        self.g.nuova_partita(MODALITA_BOT, BIANCO, 1000)
        self.gioca("e2e4")
        attendi(self.g, ha_mossa_bot)
        self.g.imposta_elo(2200)
        self.gioca_prima_mossa_legale()
        attendi(self.g, ha_mossa_bot)
        self.assertEqual(self.motore.elo_impostati, [1000, 2200])

    # --- Vs bot: Annulla mossa ----------------------------------------------
    def test_annulla_toglie_la_coppia_e_il_bot_non_rigioca(self):
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        attendi(self.g, ha_mossa_bot)
        self.assertEqual(len(self.sc.storico), 2)

        self.assertTrue(self.g.annulla())
        self.assertEqual(self.sc.storico, [])               # sia la mossa del bot sia la sua
        self.assertEqual(self.sc.turno, BIANCO)
        self.assertEqual(self.sc.a_fen(), Scacchiera().a_fen())
        self.assertFalse(self.g.bot_pensa)

        eventi = osserva(self.g)                            # il bot NON deve rimuovere nulla
        self.assertFalse(ha_mossa_bot(eventi))
        self.assertEqual(self.sc.storico, [])
        self.assertEqual(len(self.motore.richieste), 1)     # nessuna nuova richiesta

    def test_annulla_coppia_con_utente_nero(self):
        self.g.nuova_partita(MODALITA_BOT, NERO)
        attendi(self.g, ha_mossa_bot)                       # [b0]
        self.gioca_prima_mossa_legale()                     # [b0, u1]
        attendi(self.g, ha_mossa_bot)                       # [b0, u1, b1]
        self.assertEqual(len(self.sc.storico), 3)
        self.assertTrue(self.g.annulla())
        self.assertEqual(len(self.sc.storico), 1)           # resta solo la prima mossa del bot
        self.assertEqual(self.sc.turno, NERO)
        self.assertFalse(ha_mossa_bot(osserva(self.g)))

    def test_nulla_da_annullare_se_l_utente_nero_non_ha_ancora_mosso(self):
        self.g.nuova_partita(MODALITA_BOT, NERO)
        attendi(self.g, ha_mossa_bot)
        self.assertFalse(self.g.puo_annullare())
        self.assertFalse(self.g.annulla())
        self.assertEqual(len(self.sc.storico), 1)           # la mossa del bot non viene toccata
        self.assertFalse(ha_mossa_bot(osserva(self.g, 0.2)))

    def test_annulla_mentre_il_bot_pensa_scarta_il_calcolo(self):
        self.motore.bloccato = True
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        self.assertTrue(self.motore.iniziato.wait(2))       # il bot sta davvero calcolando
        self.assertTrue(self.g.annulla())                   # toglie SOLO la mossa dell'utente
        self.assertEqual(self.sc.storico, [])
        self.assertEqual(self.sc.turno, BIANCO)
        self.assertFalse(self.g.bot_pensa)
        eventi = osserva(self.g)                            # il motore risponde, ma tardi
        self.assertFalse(ha_mossa_bot(eventi))
        self.assertEqual(self.sc.storico, [])

    def test_risposta_tardiva_di_un_motore_che_ignora_lo_stop_viene_scartata(self):
        self.motore.bloccato = True
        self.motore.ignora_stop = True
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        self.assertTrue(self.motore.iniziato.wait(2))
        self.g.annulla()
        self.motore.rilascio.set()                          # la risposta vecchia arriva ora
        self.assertFalse(ha_mossa_bot(osserva(self.g)))
        self.assertEqual(self.sc.storico, [])
        self.assertEqual(self.sc.turno, BIANCO)

    def test_dopo_annulla_si_puo_rigiocare_e_il_bot_risponde(self):
        self.motore.bloccato = True
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        self.assertTrue(self.motore.iniziato.wait(2))
        self.g.annulla()
        self.motore.bloccato = False
        self.motore.rilascio.set()
        self.gioca("d2d4")
        attendi(self.g, ha_mossa_bot)
        self.assertEqual(self.sc.mosse_uci()[0], "d2d4")
        self.assertEqual(len(self.sc.storico), 2)

    def test_nuova_partita_scarta_il_calcolo_in_corso(self):
        self.motore.bloccato = True
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        self.assertTrue(self.motore.iniziato.wait(2))
        self.g.nuova_partita(MODALITA_LOCALE)
        self.assertEqual(self.sc.storico, [])
        self.assertFalse(ha_mossa_bot(osserva(self.g)))

    def test_partita_finita_con_la_mossa_dell_utente(self):
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.sc.carica_fen("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")   # matto in una: Ta8#
        self.g.stato = self.sc.stato()
        self.gioca("a1a8")
        self.assertEqual(self.g.stato, "scacco_matto")
        self.assertFalse(self.g.bot_pensa)                  # il bot non viene interpellato
        self.assertEqual(self.motore.richieste, [])
        self.assertTrue(self.g.annulla())                   # il turno è del bot: toglie 1 sola mossa
        self.assertEqual(self.sc.storico, [])
        self.assertEqual(self.g.stato, "in_corso")

    # --- Errori e Stockfish non disponibile ---------------------------------
    def test_errore_del_motore_passa_alla_modalita_locale(self):
        self.motore.errore = "boom"
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        eventi = attendi(self.g, lambda ev: any(e[0] == "errore" for e in ev))
        self.assertIn("boom", [e for e in eventi if e[0] == "errore"][0][1])
        self.assertEqual(self.g.modalita, MODALITA_LOCALE)
        self.assertIsNone(self.g.bot)
        self.assertEqual(self.sc.mosse_uci(), ["e2e4"])     # la partita non si perde
        self.assertTrue(self.g.puo_muovere())               # ora muove l'altro giocatore umano

    def test_mossa_illegale_del_motore_non_viene_giocata(self):
        self.motore.mossa_fissa = "a1a8"
        self.g.nuova_partita(MODALITA_BOT, BIANCO)
        self.gioca("e2e4")
        attendi(self.g, lambda ev: any(e[0] == "errore" for e in ev))
        self.assertEqual(self.sc.mosse_uci(), ["e2e4"])
        self.assertEqual(self.g.modalita, MODALITA_LOCALE)

    def test_motore_che_non_si_avvia(self):
        class MotoreRotto(MotoreFinto):
            def avvia(self):
                raise ErroreMotore("eseguibile corrotto")
        sc = Scacchiera()
        g = GestorePartita(sc, fabbrica_motore=lambda: MotoreRotto())
        self.addCleanup(g.chiudi)
        g.nuova_partita(MODALITA_BOT, BIANCO)
        eventi = attendi(g, lambda ev: any(e[0] == "errore" for e in ev))
        self.assertIn("corrotto", eventi[-1][1])
        self.assertEqual(g.modalita, MODALITA_LOCALE)

    def test_stockfish_non_trovato(self):
        with mock.patch("partita.trova_stockfish", return_value=None):
            g = GestorePartita(Scacchiera())
        self.assertFalse(g.motore_disponibile)
        self.assertEqual(g.nuova_partita(MODALITA_BOT, BIANCO), MSG_NON_TROVATO)
        self.assertEqual(g.modalita, MODALITA_LOCALE)
        self.assertEqual(g.poll(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
