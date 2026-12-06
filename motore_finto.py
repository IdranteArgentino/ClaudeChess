"""
motore_finto.py - Stockfish simulato per i test
===============================================
MotoreFinto ha la stessa interfaccia di bot_engine.MotoreUCI (avvia, chiudi,
imposta_elo, nuova_partita, miglior_mossa, interrompi, intervallo_elo), ma non usa
nessun processo esterno: sceglie la prima mossa legale in ordine alfabetico UCI.
È deterministico e permette di simulare calcoli lenti, errori e mosse illegali.
"""

import threading

from bot_engine import ErroreMotore
from scacchiera import Scacchiera


class MotoreFinto:
    def __init__(self, intervallo=(1320, 3190), errore=None, mossa_fissa=None,
                 bloccato=False, ignora_stop=False):
        """
        intervallo  : intervallo di UCI_Elo che il finto Stockfish dichiara
        errore      : se impostato, miglior_mossa solleva ErroreMotore con questo testo
        mossa_fissa : se impostata, miglior_mossa restituisce sempre questo testo (anche illegale)
        bloccato    : miglior_mossa resta in attesa finché non si chiama `rilascio.set()`
        ignora_stop : se True `interrompi()` non sblocca il calcolo (motore "lento a rispondere")
        """
        self._intervallo_reale = intervallo
        self.intervallo_elo = None          # noto solo dopo avvia(), come con Stockfish vero
        self.errore = errore
        self.mossa_fissa = mossa_fissa
        self.bloccato = bloccato
        self.ignora_stop = ignora_stop

        self.avviato = False
        self.richieste = []                 # mosse_uci ricevute a ogni miglior_mossa
        self.elo_impostati = []
        self.partite_nuove = 0
        self.iniziato = threading.Event()   # scatta quando parte un calcolo
        self.rilascio = threading.Event()   # sblocca un calcolo "bloccato"
        self._in_calcolo = False

    def avvia(self):
        self.avviato = True
        self.intervallo_elo = self._intervallo_reale

    def chiudi(self):
        self.avviato = False

    def imposta_elo(self, elo):
        minimo, massimo = self._intervallo_reale
        effettivo = max(minimo, min(massimo, elo))
        self.elo_impostati.append(elo)
        return effettivo

    def nuova_partita(self):
        self.partite_nuove += 1

    def miglior_mossa(self, mosse_uci=(), fen=None):
        self.richieste.append(tuple(mosse_uci))
        self.iniziato.set()
        if self.bloccato:
            self._in_calcolo = True
            try:
                self.rilascio.wait(5.0)
            finally:
                self._in_calcolo = False
        if self.errore:
            raise ErroreMotore(self.errore)
        if self.mossa_fissa:
            return self.mossa_fissa

        sc = Scacchiera()
        if fen:
            sc.carica_fen(fen)
        for testo in mosse_uci:
            sc.gioca(sc.mossa_da_uci(testo))
        legali = sorted(m.uci() for m in sc.tutte_le_mosse_legali())
        if not legali:
            raise ErroreMotore("Nessuna mossa legale")
        return legali[0]

    def interrompi(self):
        if self._in_calcolo and not self.ignora_stop:
            self.rilascio.set()
