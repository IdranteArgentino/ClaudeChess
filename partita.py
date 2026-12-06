"""
partita.py - Gestione della partita (2 giocatori locali oppure contro Stockfish)
================================================================================
GestorePartita sta tra l'interfaccia grafica e il motore di gioco:

  gui.py  ->  GestorePartita  ->  Scacchiera (regole)
                    |
                    +----------->  BotAsincrono (bot_engine.py, thread + Stockfish)

Contiene la logica "di partita" che non riguarda né il disegno né le regole:
  * modalità di gioco, colore dell'utente e livello Elo del bot;
  * richiesta della mossa al bot dopo ogni mossa dell'utente;
  * "Annulla mossa" intelligente (una o due semimosse a seconda della situazione);
  * scarto dei calcoli del bot diventati obsoleti;
  * passaggio automatico alla modalità locale se Stockfish smette di funzionare.

Non usa Tkinter: per questo si può testare con un motore finto (vedi test_bot.py).
La GUI chiama `poll()` a intervalli regolari (root.after) per ritirare le mosse del bot.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from pezzi import BIANCO, Mossa
from scacchiera import FEN_INIZIALE, Scacchiera
from bot_engine import BotAsincrono, MotoreUCI, trova_stockfish

MODALITA_LOCALE = "locale"
MODALITA_BOT = "bot"

ELO_MIN = 800
ELO_MAX = 3000
ELO_PREDEFINITO = 1500

# Valore speciale della scelta del colore nel menu: il colore reale viene estratto a caso
COLORE_CASUALE = "casuale"

MSG_NON_TROVATO = ("Stockfish non trovato: copia l'eseguibile nella cartella del programma "
                   "(o in ./stockfish) oppure aggiungilo al PATH.")


class GestorePartita:
    def __init__(self, scacchiera: Scacchiera, fabbrica_motore: Optional[Callable[[], object]] = None):
        """
        `fabbrica_motore` è una funzione che crea l'oggetto motore. Se omessa si cerca
        Stockfish sul sistema (trova_stockfish). I test passano un motore finto.
        """
        self.sc = scacchiera
        if fabbrica_motore is not None:
            self.percorso_motore: Optional[str] = "(motore personalizzato)"
            self._fabbrica = fabbrica_motore
        else:
            self.percorso_motore = trova_stockfish()
            percorso = self.percorso_motore
            self._fabbrica = (lambda: MotoreUCI(percorso)) if percorso else None

        self.modalita = MODALITA_LOCALE
        self.colore_utente = BIANCO
        self.elo = ELO_PREDEFINITO
        self.intervallo_elo: Optional[Tuple[int, int]] = None   # noto dopo l'avvio del motore
        self.bot: Optional[BotAsincrono] = None
        self.bot_pensa = False
        self.stato = self.sc.stato()
        self._token = 0

    # ------------------------------------------------------------------
    # Informazioni
    # ------------------------------------------------------------------
    @property
    def motore_disponibile(self) -> bool:
        return self._fabbrica is not None

    def turno_utente(self) -> bool:
        """True se tocca all'utente (in modalità locale tocca sempre a un umano)."""
        return self.modalita == MODALITA_LOCALE or self.sc.turno == self.colore_utente

    def puo_muovere(self) -> bool:
        """True se la partita è in corso e l'utente può muovere adesso."""
        return self.stato == "in_corso" and self.turno_utente()

    def puo_annullare(self) -> bool:
        """True se c'è una mossa dell'utente da annullare."""
        n = len(self.sc.storico)
        if self.modalita == MODALITA_LOCALE:
            return n > 0
        mosse_utente = (n + 1) // 2 if self.colore_utente == BIANCO else n // 2
        return mosse_utente > 0

    def elo_effettivo(self, elo: Optional[int] = None) -> int:
        """Elo realmente usato dal motore (riportato nell'intervallo che supporta)."""
        elo = self.elo if elo is None else elo
        if self.intervallo_elo:
            minimo, massimo = self.intervallo_elo
            return max(minimo, min(massimo, elo))
        return elo

    # ------------------------------------------------------------------
    # Impostazioni
    # ------------------------------------------------------------------
    def imposta_elo(self, elo: int) -> None:
        """Cambia il livello del bot; vale dalla prossima mossa del motore."""
        self.elo = max(ELO_MIN, min(ELO_MAX, int(elo)))

    # ------------------------------------------------------------------
    # Nuova partita
    # ------------------------------------------------------------------
    def nuova_partita(self, modalita: str = MODALITA_LOCALE, colore_utente: str = BIANCO,
                      elo: Optional[int] = None) -> Optional[str]:
        """
        Inizia una nuova partita. Se si chiede la modalità bot ma Stockfish non è
        disponibile si passa alla modalità locale e si restituisce un messaggio
        di avviso (altrimenti None). Se l'utente gioca col Nero, il bot muove subito.
        """
        self._invalida()
        self.sc.nuova_partita()
        self.bot_pensa = False
        if elo is not None:
            self.imposta_elo(elo)

        avviso = None
        if modalita == MODALITA_BOT:
            if not self.motore_disponibile:
                avviso, modalita = MSG_NON_TROVATO, MODALITA_LOCALE
            elif self.bot is None:
                try:
                    self.bot = BotAsincrono(self._fabbrica())
                except Exception as exc:
                    avviso, modalita = f"Impossibile usare Stockfish ({exc}).", MODALITA_LOCALE

        self.modalita = modalita
        self.colore_utente = colore_utente
        if modalita == MODALITA_BOT:
            self.bot.nuova_partita()
            self._token += 1
            self.bot.prepara(self._token, self.elo)     # avvio e livello in anticipo
        else:
            self._chiudi_bot(attendi=False)

        self.stato = self.sc.stato()
        self._richiedi_bot_se_serve()
        return avviso

    # ------------------------------------------------------------------
    # Mosse
    # ------------------------------------------------------------------
    def gioca_utente(self, mossa: Mossa) -> bool:
        """Esegue la mossa dell'utente; se poi tocca al bot, gli chiede la risposta."""
        if not self.puo_muovere():
            return False
        self.sc.gioca(mossa)
        self.stato = self.sc.stato()
        self._richiedi_bot_se_serve()
        return True

    def annulla(self) -> bool:
        """
        Annulla mossa.
          * Modalità locale: toglie l'ultima semimossa.
          * Contro il bot, turno dell'utente: toglie la coppia (mossa del bot + mossa
            precedente dell'utente), così il bot non rigioca subito la stessa mossa.
          * Contro il bot, turno del bot (sta ancora calcolando, o la partita è finita
            con la mossa dell'utente): toglie solo la mossa dell'utente e scarta il
            calcolo in corso.
        In ogni caso, dopo l'annullamento tocca all'utente e il bot NON viene richiamato.
        """
        if not self.puo_annullare():
            return False
        self._invalida()                    # scarta/interrompe l'eventuale calcolo del bot
        self.bot_pensa = False

        if self.modalita == MODALITA_LOCALE or self.sc.turno != self.colore_utente:
            self.sc.annulla_ultima()
        else:
            self.sc.annulla_ultima()        # mossa del bot
            self.sc.annulla_ultima()        # mossa dell'utente
        self.stato = self.sc.stato()
        return True

    # ------------------------------------------------------------------
    # Bot
    # ------------------------------------------------------------------
    def _richiedi_bot_se_serve(self) -> None:
        if (self.modalita != MODALITA_BOT or self.bot is None or self.stato != "in_corso"
                or self.sc.turno == self.colore_utente):
            self.bot_pensa = False
            return
        self._token += 1
        fen = None if self.sc.fen_iniziale == FEN_INIZIALE else self.sc.fen_iniziale
        self.bot.richiedi_mossa(self._token, self.sc.mosse_uci(), self.elo, fen)
        self.bot_pensa = True

    def _invalida(self) -> None:
        """Rende obsoleto qualunque calcolo del bot ancora in corso o in coda."""
        self._token += 1
        if self.bot is not None:
            self.bot.invalida(self._token)

    def poll(self) -> List[tuple]:
        """
        Ritira i risultati del bot (da chiamare periodicamente dal thread della GUI).
        Restituisce eventi:
          ("mossa_bot", mossa)   il bot ha giocato
          ("info_motore",)       motore pronto (intervallo Elo noto)
          ("errore", testo)      il bot non funziona: si è passati alla modalità locale
        """
        eventi: List[tuple] = []
        if self.bot is None:
            return eventi
        for ris in self.bot.preleva():
            if self.bot is None:            # fallback già avvenuto in questo ciclo
                break
            if ris.tipo == "prepara":
                if ris.errore:
                    eventi.append(self._fallback_locale(ris.errore))
                else:
                    self.intervallo_elo = ris.intervallo_elo
                    eventi.append(("info_motore",))
                continue

            if ris.token != self._token:    # calcolo obsoleto (Annulla, Nuova partita...)
                continue
            self.bot_pensa = False
            if ris.errore:
                eventi.append(self._fallback_locale(ris.errore))
                continue
            mossa = self.sc.mossa_da_uci(ris.mossa)
            if mossa is None:
                eventi.append(self._fallback_locale(
                    f"Stockfish ha risposto con una mossa non valida ({ris.mossa})."))
                continue
            self.sc.gioca(mossa)
            self.stato = self.sc.stato()
            eventi.append(("mossa_bot", mossa))
        return eventi

    def _fallback_locale(self, testo: str) -> tuple:
        """Il motore non funziona: si continua la partita in modalità a 2 giocatori."""
        self._invalida()
        self._chiudi_bot(attendi=False)
        self.modalita = MODALITA_LOCALE
        self.bot_pensa = False
        return ("errore", testo)

    def _chiudi_bot(self, attendi: bool = True) -> None:
        if self.bot is not None:
            self.bot.chiudi(attendi=attendi)
            self.bot = None

    def chiudi(self) -> None:
        """Da chiamare alla chiusura dell'applicazione."""
        self._invalida()
        self._chiudi_bot(attendi=True)
