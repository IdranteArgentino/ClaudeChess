"""
schermata_menu.py - Schermata iniziale "Nuova partita"
======================================================
Una sola card centrale (la scacchiera resta nascosta) in cui si sceglie:

  * la modalità: "Locale 1 v 1" oppure "Contro Stockfish";
  * solo contro Stockfish: il livello Elo (slider 800-3000 + preset rapidi)
    e il colore con cui giocare (Bianco, Nero, Casuale);
  * il pulsante "Inizia Partita".

Con "Locale 1 v 1" le opzioni del bot sono nascoste e resta solo "Inizia Partita".
La schermata non avvia nulla da sola: quando si preme il pulsante chiama il
callback `su_inizia(configurazione)` ricevuto dall'applicazione.
"""

import tkinter as tk

from partita import (
    COLORE_CASUALE, ELO_MAX, ELO_MIN, ELO_PREDEFINITO, MODALITA_BOT, MODALITA_LOCALE,
    MSG_NON_TROVATO,
)
from pezzi import BIANCO, NERO
from stile import (
    AMBRA, AVORIO, AVORIO_SOFT, BORDO, FONT_PREFERITI, LEGNO, PANNELLO, SECONDARIO,
    SECONDARIO_HOVER, SFONDO, VERDE, VERDE_HOVER, Bottone, Cursore, Segmentato, Tessera,
    mostra, scegli_font,
)

PRESET_ELO = (800, 1200, 1600, 2000, 2500, 3000)
PASSO_ELO = 100


class SchermataMenu(tk.Frame):
    def __init__(self, master, partita, su_inizia):
        super().__init__(master, bg=SFONDO)
        self.partita = partita
        self._su_inizia = su_inizia

        # Scelte correnti (restano memorizzate quando si torna al menu)
        self.modalita = MODALITA_LOCALE
        self.colore = BIANCO
        self.elo = ELO_PREDEFINITO
        self._messaggio = None              # avviso ricevuto dall'applicazione

        famiglia = scegli_font(FONT_PREFERITI, "TkDefaultFont")

        # --- Card centrale ---
        card = tk.Frame(self, bg=PANNELLO, highlightthickness=1, highlightbackground=BORDO,
                        highlightcolor=BORDO, padx=36, pady=28)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="SCACCHI", font=("Georgia", 30, "bold"),
                 fg=AVORIO, bg=PANNELLO).pack()
        tk.Frame(card, bg=LEGNO, height=2).pack(fill="x", pady=(6, 8))
        tk.Label(card, text="Nuova partita", font=("Helvetica", 12),
                 fg=AVORIO_SOFT, bg=PANNELLO).pack()

        # --- Scelta della modalità ---
        self._sezione(card, "MODALITÀ").pack(fill="x", pady=(20, 0))
        self.riga_tessere = tk.Frame(card, bg=PANNELLO)
        self.riga_tessere.pack(fill="x", pady=(6, 0))
        self.riga_tessere.grid_columnconfigure(0, weight=1, uniform="tessere")
        self.riga_tessere.grid_columnconfigure(1, weight=1, uniform="tessere")
        self.tessera_locale = Tessera(
            self.riga_tessere, MODALITA_LOCALE, "\u2659 \u265F", "Locale 1 v 1",
            "Due giocatori\nsullo stesso schermo", self._scegli_modalita,
            font_simbolo=(famiglia, 26))
        self.tessera_locale.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.tessera_bot = Tessera(
            self.riga_tessere, MODALITA_BOT, "\u265E", "Contro Stockfish",
            "Sfida il motore\nscacchistico", self._scegli_modalita,
            font_simbolo=(famiglia, 26))
        self.tessera_bot.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        # --- Opzioni di Stockfish (visibili solo con "Contro Stockfish") ---
        self.blocco_bot = tk.Frame(card, bg=PANNELLO)
        riga_elo = tk.Frame(self.blocco_bot, bg=PANNELLO)
        riga_elo.pack(fill="x", pady=(18, 0))
        self._sezione(riga_elo, "LIVELLO DI STOCKFISH").pack(side="left")
        self.lbl_elo = tk.Label(riga_elo, text=f"{self.elo} Elo", font=("Helvetica", 15, "bold"),
                                fg=AVORIO, bg=PANNELLO)
        self.lbl_elo.pack(side="right")
        self.cursore_elo = Cursore(self.blocco_bot, ELO_MIN, ELO_MAX, PASSO_ELO, self.elo,
                                   self._cambia_elo, larghezza=380, altezza=30, sfondo=PANNELLO)
        self.cursore_elo.pack(fill="x", pady=(6, 0))

        riga_preset = tk.Frame(self.blocco_bot, bg=PANNELLO)
        riga_preset.pack(fill="x", pady=(4, 0))
        self._chip = {}
        for i, valore in enumerate(PRESET_ELO):
            riga_preset.grid_columnconfigure(i, weight=1, uniform="preset")
            chip = Bottone(riga_preset, str(valore), lambda v=valore: self._cambia_elo(v),
                           SECONDARIO, SECONDARIO_HOVER, dimensione=10, pad_x=2, pad_y=5)
            chip.grid(row=0, column=i, sticky="ew", padx=2)
            self._chip[valore] = chip
        tk.Label(self.blocco_bot, text="Alcune versioni di Stockfish non scendono sotto circa "
                 "1320 Elo: in quel caso viene usato il livello minimo supportato.",
                 font=("Helvetica", 9), fg=AVORIO_SOFT, bg=PANNELLO, justify="left",
                 anchor="w", wraplength=380).pack(fill="x", pady=(8, 0))

        self._sezione(self.blocco_bot, "GIOCHI CON").pack(fill="x", pady=(16, 0))
        self.seg_colore = Segmentato(
            self.blocco_bot, [(BIANCO, "Bianco"), (NERO, "Nero"), (COLORE_CASUALE, "Casuale")],
            self.colore, self._cambia_colore)
        self.seg_colore.pack(fill="x", pady=(6, 0))

        # --- Avviso (Stockfish non trovato...) e pulsante finale ---
        self.lbl_avviso = tk.Label(card, font=("Helvetica", 10), fg=AMBRA, bg=PANNELLO,
                                   justify="left", anchor="w", wraplength=400)
        self.btn_inizia = Bottone(card, "Inizia Partita", self._inizia, VERDE, VERDE_HOVER,
                                  colore_testo="#ffffff", dimensione=14, pad_y=12)
        self.btn_inizia.pack(fill="x", pady=(24, 0))

        self._aggiorna_chip()
        self._aggiorna_vista()

    # ------------------------------------------------------------------
    # Costruzione
    # ------------------------------------------------------------------
    @staticmethod
    def _sezione(parent, testo):
        return tk.Label(parent, text=testo, font=("Helvetica", 9, "bold"),
                        fg=AVORIO_SOFT, bg=PANNELLO, anchor="w")

    # ------------------------------------------------------------------
    # Scelte dell'utente
    # ------------------------------------------------------------------
    def _scegli_modalita(self, valore: str) -> None:
        if valore == MODALITA_BOT and not self.partita.motore_disponibile:
            return                          # l'avviso "Stockfish non trovato" è già visibile
        self.modalita = valore
        self._aggiorna_vista()

    def _cambia_elo(self, valore: int) -> None:
        self.elo = valore
        self.lbl_elo.config(text=f"{valore} Elo")
        self.cursore_elo.imposta(valore)
        self._aggiorna_chip()

    def _cambia_colore(self, valore: str) -> None:
        self.colore = valore

    def _inizia(self) -> None:
        self._su_inizia({"modalita": self.modalita, "colore": self.colore, "elo": self.elo})

    # ------------------------------------------------------------------
    # Aspetto dinamico
    # ------------------------------------------------------------------
    def _aggiorna_chip(self) -> None:
        for valore, chip in self._chip.items():
            if valore == self.elo:
                chip.imposta_stile(VERDE, VERDE_HOVER, colore_testo="#ffffff")
            else:
                chip.imposta_stile(SECONDARIO, SECONDARIO_HOVER, colore_testo=AVORIO)

    def _aggiorna_vista(self) -> None:
        """Mostra o nasconde le opzioni del bot e l'avviso, in base alle scelte correnti."""
        self.tessera_locale.imposta_selezionata(self.modalita == MODALITA_LOCALE)
        self.tessera_bot.imposta_selezionata(self.modalita == MODALITA_BOT)
        self.tessera_bot.abilita(self.partita.motore_disponibile)
        mostra(self.blocco_bot, self.modalita == MODALITA_BOT,
               fill="x", after=self.riga_tessere)

        messaggi = []
        if not self.partita.motore_disponibile:
            messaggi.append(MSG_NON_TROVATO)
        if self._messaggio and self._messaggio not in messaggi:
            messaggi.append(self._messaggio)
        if messaggi:
            self.lbl_avviso.config(text="\n".join(messaggi))
        mostra(self.lbl_avviso, bool(messaggi), fill="x", pady=(16, 0), before=self.btn_inizia)

    def rimostra(self, avviso=None) -> None:
        """Da chiamare ogni volta che si torna al menu (opzionalmente con un avviso)."""
        self._messaggio = avviso
        if not self.partita.motore_disponibile:
            self.modalita = MODALITA_LOCALE
        self._aggiorna_vista()
