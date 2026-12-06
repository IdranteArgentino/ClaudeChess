"""
gui.py - Applicazione: alterna la schermata iniziale e quella di gioco
======================================================================
InterfacciaScacchi crea la finestra (dimensione fissa: scacchiera + sidebar), il
GestorePartita (regole + bot) e le due schermate, e passa dall'una all'altra:

    SchermataMenu  --[Inizia Partita]-->  SchermataGioco
    SchermataMenu  <--[Torna al menu]---  SchermataGioco

  stile.py            palette e widget personalizzati (condivisi)
  schermata_menu.py   card centrale "Nuova partita"
  schermata_gioco.py  scacchiera + sidebar a 2 colonne
"""

import random
import tkinter as tk

from partita import COLORE_CASUALE, MODALITA_BOT, GestorePartita
from pezzi import BIANCO, NERO
from scacchiera import Scacchiera
from schermata_gioco import SchermataGioco
from schermata_menu import SchermataMenu
from stile import ALTEZZA_FINESTRA, LARGHEZZA_FINESTRA, SFONDO, configura_stile_ttk


class InterfacciaScacchi:
    def __init__(self, root: tk.Tk, partita: GestorePartita = None, scelta_casuale=random.choice):
        """
        partita        : GestorePartita da usare (di default se ne crea uno, che cerca Stockfish)
        scelta_casuale : funzione che sceglie un elemento da una coppia; serve a estrarre il
                         colore quando nel menu si sceglie "Casuale" (sostituibile nei test)
        """
        self.root = root
        self._scelta_casuale = scelta_casuale
        root.title("Scacchi")
        root.configure(bg=SFONDO)
        configura_stile_ttk(root)

        self.partita = partita if partita is not None else GestorePartita(Scacchiera())

        # Contenitore a dimensione fissa: le due schermate si alternano al suo interno,
        # quindi la finestra non cambia misura passando dal menu alla partita
        self.contenitore = tk.Frame(root, width=LARGHEZZA_FINESTRA, height=ALTEZZA_FINESTRA,
                                    bg=SFONDO)
        self.contenitore.pack()
        self.contenitore.pack_propagate(False)

        self.schermata_menu = SchermataMenu(self.contenitore, self.partita, self._inizia)
        self.schermata_gioco = SchermataGioco(self.contenitore, self.partita, self._mostra_menu)

        self._mostra_menu()
        root.protocol("WM_DELETE_WINDOW", self._alla_chiusura)

    # ------------------------------------------------------------------
    # Navigazione tra le schermate
    # ------------------------------------------------------------------
    def _mostra_menu(self, avviso=None) -> None:
        self.schermata_gioco.pack_forget()
        self.schermata_menu.rimostra(avviso)
        self.schermata_menu.pack(fill="both", expand=True)

    def _inizia(self, impostazioni: dict) -> None:
        """Il menu ha premuto 'Inizia Partita': risolve il colore e mostra la scacchiera."""
        colore = impostazioni["colore"]
        if impostazioni["modalita"] != MODALITA_BOT:
            colore = BIANCO                 # in locale la scelta del colore non conta
        elif colore == COLORE_CASUALE:
            colore = self._scelta_casuale((BIANCO, NERO))
        self.schermata_menu.pack_forget()
        self.schermata_gioco.pack(fill="both", expand=True)
        avviso = self.schermata_gioco.avvia({**impostazioni, "colore": colore})
        if avviso:                          # es. Stockfish non disponibile: si resta nel menu
            self._mostra_menu(avviso)

    # ------------------------------------------------------------------
    # Chiusura
    # ------------------------------------------------------------------
    def _alla_chiusura(self) -> None:
        """Chiude in modo pulito il thread e il processo di Stockfish."""
        self.schermata_gioco.annulla_timer()
        self.partita.chiudi()
        self.root.destroy()
