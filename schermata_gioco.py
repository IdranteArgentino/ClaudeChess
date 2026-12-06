"""
schermata_gioco.py - Schermata di gioco (layout a 2 colonne)
============================================================
  +------------------------------+----------------------+
  |                              |  Intestazione        |  modalità attiva
  |                              |  Banner di stato     |  turno / scacco / matto / stallo
  |        SCACCHIERA            |  Storico mosse       |  due colonne Bianco / Nero
  |                              |  [Annulla | Ruota]   |  contestuale alla modalità
  |                              |  [Ricomincia partita]|
  |                              |  [Torna al menu]     |
  +------------------------------+----------------------+

Modalità ed Elo si scelgono solo nel menu e restano fissi per tutta la partita.
Le regole stanno in scacchiera.py, la logica di partita (bot, annulla) in partita.py:
questa classe disegna lo stato e inoltra i comandi. Il bot calcola in un thread
separato: qui si fa solo polling con after(), quindi la finestra non si blocca mai.
Nessuna finestra popup: avvisi, promozione e conferme sono integrati nella sidebar.
"""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from partita import MODALITA_BOT, MODALITA_LOCALE
from pezzi import BIANCO, NERO, DONNA, TORRE, ALFIERE, CAVALLO, avversario, nome_casella
from stile import (
    AMBRA, AMBRA_HOVER, AVORIO, AVORIO_SOFT, BORDO, CARD, DIM_CASELLA, FONT_MONO,
    FONT_PREFERITI, GLIFI, LARGHEZZA_PANNELLO, LATO_SCACCHIERA, LEGNO, MARGINE, NOMI_COLORE,
    PANNELLO, SECONDARIO, SECONDARIO_HOVER, SFONDO, SFONDO_TESTO, STILI_BANNER, VERDE,
    VERDE_HOVER, Bottone, mostra, scegli_font,
)

# Colori della scacchiera
COL_CHIARA = "#f0d9b5"
COL_SCURA = "#b58863"
COL_ULTIMA_CHIARA = "#cdd26a"    # ultima mossa (casella chiara)
COL_ULTIMA_SCURA = "#aaa23a"     # ultima mossa (casella scura)
COL_SELEZIONE = "#f6f669"
COL_SCACCO = "#e8564f"
COL_MOSSA_VALIDA = "#4f8a4f"

INTERVALLO_POLL_MS = 60          # ogni quanto si controlla se il bot ha risposto
LARGHEZZA_COLONNA_BIANCO = 9       # larghezza (in caratteri) della colonna del Bianco nello storico


class SchermataGioco(tk.Frame):
    def __init__(self, master, partita, su_menu):
        """
        partita : GestorePartita già creato dall'applicazione
        su_menu : funzione chiamata per tornare alla schermata iniziale
                  (accetta un eventuale testo di avviso da mostrare nel menu)
        """
        super().__init__(master, bg=SFONDO)
        self.partita = partita
        self.sc = partita.sc
        self._su_menu = su_menu

        self.impostazioni = {"modalita": MODALITA_LOCALE, "colore": BIANCO, "elo": 1500}
        self.selezionata = None         # casella (riga, col) del pezzo selezionato
        self.mosse_selezionata = []     # mosse legali del pezzo selezionato
        self.capovolta = False          # True = scacchiera vista dal lato del Nero
        self.promo_candidate = None     # mosse tra cui scegliere durante una promozione
        self.avviso_base = ("info", "", "", None)   # banner "di fondo" (stato della partita)

        self._timer_avviso = None       # messaggio temporaneo nel banner
        self._timer_conferma = None     # scadenza della richiesta di conferma
        self._timer_poll = None         # polling del bot
        self._pulsante_in_conferma = None

        # Font: dimensione negativa = pixel
        famiglia = scegli_font(FONT_PREFERITI, "TkDefaultFont")
        self.font_pezzi = tkfont.Font(family=famiglia, size=-int(DIM_CASELLA * 0.78))
        self.font_scelta = tkfont.Font(family=famiglia, size=-38)
        self.font_coord = tkfont.Font(family="Helvetica", size=-13, weight="bold")
        self.font_storico = tkfont.Font(family=scegli_font(FONT_MONO, "TkFixedFont"), size=-14)

        # --- Sidebar (a destra, larghezza fissa) e colonna della scacchiera (a sinistra) ---
        self.pannello = tk.Frame(self, bg=PANNELLO, width=LARGHEZZA_PANNELLO)
        self.pannello.pack(side="right", fill="y")
        self.pannello.pack_propagate(False)
        colonna = tk.Frame(self, bg=SFONDO)
        colonna.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(colonna, width=LATO_SCACCHIERA, height=LATO_SCACCHIERA,
                                highlightthickness=0, bg=SFONDO)
        self.canvas.place(relx=0.5, rely=0.5, anchor="center")      # scacchiera centrata
        self.canvas.bind("<Button-1>", self._al_click)

        self._costruisci_sidebar()

    # ------------------------------------------------------------------
    # Costruzione della sidebar
    # ------------------------------------------------------------------
    def _card(self, parent, pad_x=14, pad_y=12) -> tk.Frame:
        """Riquadro con sfondo scuro e bordo sottile."""
        return tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDO,
                        highlightcolor=BORDO, padx=pad_x, pady=pad_y)

    def _costruisci_sidebar(self) -> None:
        interno = tk.Frame(self.pannello, bg=PANNELLO)
        interno.pack(fill="both", expand=True, padx=18, pady=16)

        # --- Pulsanti di controllo: impacchettati per primi e ancorati in basso, così
        #     restano sempre visibili anche se lo spazio verticale scarseggia ---
        controlli = tk.Frame(interno, bg=PANNELLO)
        controlli.pack(side="bottom", fill="x", pady=(8, 0))
        self.zona_azione = tk.Frame(controlli, bg=PANNELLO)
        self.zona_azione.pack(fill="x")
        self.btn_annulla = Bottone(self.zona_azione, "Annulla mossa", self.annulla,
                                   SECONDARIO, SECONDARIO_HOVER, dimensione=11, pad_y=9)
        self.btn_ruota = Bottone(self.zona_azione, "Ruota scacchiera", self.ruota,
                                 SECONDARIO, SECONDARIO_HOVER, dimensione=11, pad_y=9)
        self.btn_ricomincia = Bottone(controlli, "Ricomincia partita", self.ricomincia,
                                      VERDE, VERDE_HOVER, colore_testo="#ffffff",
                                      dimensione=11, pad_y=9)
        self.btn_ricomincia.pack(fill="x", pady=(8, 0))
        self.btn_menu = Bottone(controlli, "Torna al menu / Cambia modalità", self.torna_al_menu,
                                PANNELLO, SECONDARIO, dimensione=10, pad_y=8)
        self.btn_menu.pack(fill="x", pady=(8, 0))

        # --- a) Intestazione con la modalità attiva ---
        testata = self._card(interno, pad_y=10)
        testata.pack(fill="x", pady=(0, 10))
        tk.Label(testata, text="MODALITÀ", font=("Helvetica", 9, "bold"),
                 fg=AVORIO_SOFT, bg=CARD, anchor="w").pack(fill="x")
        self.lbl_modalita = tk.Label(testata, font=("Helvetica", 15, "bold"), fg=AVORIO,
                                     bg=CARD, anchor="w")
        self.lbl_modalita.pack(fill="x", pady=(2, 0))
        self.lbl_dettaglio_modalita = tk.Label(testata, font=("Helvetica", 10), fg=AVORIO_SOFT,
                                               bg=CARD, anchor="w", justify="left", wraplength=250)
        self.lbl_dettaglio_modalita.pack(fill="x", pady=(2, 0))

        # --- b) Banner di stato (altezza fissa: il layout non "salta") ---
        self.banner = tk.Frame(interno, bg=CARD, height=104, highlightthickness=1,
                               highlightbackground=BORDO, highlightcolor=BORDO)
        self.banner.pack(fill="x", pady=(0, 10))
        self.banner.pack_propagate(False)
        self.banner_striscia = tk.Frame(self.banner, width=6)
        self.banner_striscia.pack(side="left", fill="y")
        self.banner_corpo = tk.Frame(self.banner)
        self.banner_corpo.pack(side="left", fill="both", expand=True)
        riga_titolo = tk.Frame(self.banner_corpo)
        riga_titolo.pack(fill="x", padx=12, pady=(10, 2))
        self.riga_titolo = riga_titolo
        self.disco = tk.Canvas(riga_titolo, width=24, height=24, highlightthickness=0)
        self.lbl_banner_titolo = tk.Label(riga_titolo, font=("Helvetica", 14, "bold"),
                                          anchor="w", justify="left")
        self.lbl_banner_titolo.pack(side="left", padx=(0, 0))
        self.lbl_banner_dettaglio = tk.Label(self.banner_corpo, font=("Helvetica", 10),
                                             fg=AVORIO, anchor="nw", justify="left",
                                             wraplength=240)
        self.lbl_banner_dettaglio.pack(fill="x", padx=12)

        # --- c) Storico delle mosse (due colonne) ---
        self.card_storico = self._card(interno, pad_y=10)
        self.card_storico.pack(fill="both", expand=True)
        tk.Label(self.card_storico, text="MOSSE", font=("Helvetica", 9, "bold"),
                 fg=AVORIO_SOFT, bg=CARD, anchor="w").pack(fill="x")
        corpo = tk.Frame(self.card_storico, bg=SFONDO_TESTO, highlightthickness=1,
                         highlightbackground=BORDO, highlightcolor=BORDO)
        corpo.pack(fill="both", expand=True, pady=(6, 0))
        intestazione = "N.".rjust(4) + " " + "Bianco".ljust(LARGHEZZA_COLONNA_BIANCO) + "Nero"
        self.lbl_intest_storico = tk.Label(corpo, text=intestazione, font=self.font_storico,
                                           fg=LEGNO, bg=CARD, anchor="w", padx=8, pady=3)
        self.lbl_intest_storico.pack(side="top", fill="x")
        self.scroll_storico = ttk.Scrollbar(corpo, orient="vertical",
                                            style="Scacchi.Vertical.TScrollbar")
        self.scroll_storico.pack(side="right", fill="y")
        self.txt_storico = tk.Text(corpo, height=3, width=10, wrap="none", state="disabled",
                                   bg=SFONDO_TESTO, fg=AVORIO, bd=0, relief="flat",
                                   highlightthickness=0, padx=8, pady=6, cursor="arrow",
                                   takefocus=0, font=self.font_storico, selectbackground=LEGNO,
                                   yscrollcommand=self.scroll_storico.set)
        self.txt_storico.pack(side="left", fill="both", expand=True)
        self.scroll_storico.config(command=self.txt_storico.yview)
        self.txt_storico.tag_configure("num", foreground=AVORIO_SOFT)
        self.txt_storico.tag_configure("ultima", background=LEGNO, foreground="#1c1a17")
        self.txt_storico.tag_configure("vuoto", foreground=AVORIO_SOFT)

        # --- Riquadro promozione (nascosto finché non serve) ---
        self.card_promo = self._card(interno)
        tk.Label(self.card_promo, text="PROMOZIONE", font=("Helvetica", 9, "bold"),
                 fg=AVORIO_SOFT, bg=CARD, anchor="w").pack(fill="x")
        tk.Label(self.card_promo, text="Scegli il nuovo pezzo", font=("Helvetica", 11),
                 fg=AVORIO, bg=CARD, anchor="w").pack(fill="x", pady=(2, 8))
        riga_promo = tk.Frame(self.card_promo, bg=CARD)
        riga_promo.pack(fill="x")
        self.promo_canvas = {}
        tipi = (DONNA, TORRE, ALFIERE, CAVALLO)
        for i, tipo in enumerate(tipi):
            cv = tk.Canvas(riga_promo, width=54, height=54, bg=COL_CHIARA,
                           highlightthickness=1, highlightbackground=BORDO, cursor="hand2")
            cv.pack(side="left", padx=(0, 8 if i < len(tipi) - 1 else 0))
            cv.bind("<Button-1>", lambda e, t=tipo: self._scegli_promozione(t))
            cv.bind("<Enter>", lambda e, c=cv: c.config(bg="#fff3c4"))
            cv.bind("<Leave>", lambda e, c=cv: c.config(bg=COL_CHIARA))
            self.promo_canvas[tipo] = cv
        Bottone(self.card_promo, "Annulla", self._annulla_promozione,
                SECONDARIO, SECONDARIO_HOVER, pad_y=8).pack(fill="x", pady=(10, 0))

    # ------------------------------------------------------------------
    # Avvio e arresto della partita
    # ------------------------------------------------------------------
    @property
    def stato(self) -> str:
        return self.partita.stato

    @property
    def partita_finita(self) -> bool:
        return self.stato != "in_corso"

    def avvia(self, impostazioni: dict):
        """
        Avvia una partita con le impostazioni del menu:
        {"modalita": ..., "colore": BIANCO/NERO (già risolto), "elo": ...}.
        Restituisce un testo di avviso se contro Stockfish non si è potuto partire.
        """
        self.impostazioni = dict(impostazioni)
        avviso = self._partenza()
        if avviso:
            self.ferma()
        return avviso

    def _partenza(self):
        """Inizia (o ricomincia) la partita con le impostazioni correnti."""
        self._chiudi_promozione()
        self._annulla_conferma()
        self._annulla_timer_avviso()
        i = self.impostazioni
        avviso = self.partita.nuova_partita(i["modalita"], i["colore"], i["elo"])
        self.selezionata = None
        self.mosse_selezionata = []
        # Contro il bot la scacchiera è orientata verso il colore dell'utente
        self.capovolta = (self.partita.modalita == MODALITA_BOT
                          and self.partita.colore_utente == NERO)
        self._aggiorna_intestazione()
        self._aggiorna_controlli()
        self._aggiorna_stato()
        self.ridisegna()
        self._aggiorna_storico()
        self._avvia_poll()
        return avviso

    def ferma(self) -> None:
        """Interrompe la partita (e il bot) e rimette tutto a riposo, in vista del menu."""
        self.annulla_timer()
        self._chiudi_promozione()
        self.selezionata = None
        self.mosse_selezionata = []
        self.partita.nuova_partita(MODALITA_LOCALE, BIANCO)

    def annulla_timer(self) -> None:
        """Cancella tutti i timer pendenti (polling, avvisi, conferme)."""
        self._annulla_timer_poll()
        self._annulla_timer_avviso()
        self._annulla_conferma()

    # ------------------------------------------------------------------
    # Disegno della scacchiera
    # ------------------------------------------------------------------
    def _origine(self, riga: int, col: int):
        """Angolo in alto a sinistra (in pixel) della casella (riga, col)."""
        r_vis = 7 - riga if self.capovolta else riga
        c_vis = 7 - col if self.capovolta else col
        return MARGINE + c_vis * DIM_CASELLA, MARGINE + r_vis * DIM_CASELLA

    def _pixel_a_casella(self, x: int, y: int):
        """Converte un click (pixel) nella casella (riga, col), o None se fuori."""
        c_vis = (x - MARGINE) // DIM_CASELLA
        r_vis = (y - MARGINE) // DIM_CASELLA
        if not (0 <= r_vis < 8 and 0 <= c_vis < 8):
            return None
        if self.capovolta:
            return 7 - r_vis, 7 - c_vis
        return r_vis, c_vis

    def ridisegna(self) -> None:
        cv = self.canvas
        cv.delete("all")
        ultima = self.sc.ultima_mossa()
        pos_re_scacco = self.sc.pos_re[self.sc.turno] if self.sc.in_scacco() else None

        # 1) Caselle
        for r in range(8):
            for c in range(8):
                x, y = self._origine(r, c)
                chiara = (r + c) % 2 == 0
                colore = COL_CHIARA if chiara else COL_SCURA
                if ultima and (r, c) in (ultima.da, ultima.a):
                    colore = COL_ULTIMA_CHIARA if chiara else COL_ULTIMA_SCURA
                if self.selezionata == (r, c):
                    colore = COL_SELEZIONE
                if pos_re_scacco == (r, c):
                    colore = COL_SCACCO
                cv.create_rectangle(x, y, x + DIM_CASELLA, y + DIM_CASELLA,
                                    fill=colore, outline=colore)

        # 2) Pezzi
        for r in range(8):
            for c in range(8):
                pezzo = self.sc.griglia[r][c]
                if pezzo is not None:
                    x, y = self._origine(r, c)
                    self._disegna_glifo(GLIFI[pezzo.tipo], pezzo.colore,
                                        x + DIM_CASELLA / 2, y + DIM_CASELLA / 2, self.font_pezzi)

        # 3) Caselle valide del pezzo selezionato
        for casella in {m.a for m in self.mosse_selezionata}:
            r, c = casella
            x, y = self._origine(r, c)
            cx, cy = x + DIM_CASELLA / 2, y + DIM_CASELLA / 2
            e_cattura = self.sc.griglia[r][c] is not None or any(
                m.a == casella and m.en_passant for m in self.mosse_selezionata)
            if e_cattura:   # anello attorno alla casella
                cv.create_oval(x + 4, y + 4, x + DIM_CASELLA - 4, y + DIM_CASELLA - 4,
                               outline=COL_MOSSA_VALIDA, width=5)
            else:           # pallino al centro
                raggio = DIM_CASELLA * 0.15
                cv.create_oval(cx - raggio, cy - raggio, cx + raggio, cy + raggio,
                               fill=COL_MOSSA_VALIDA, outline="")

        # 4) Coordinate (lettere sotto, numeri a sinistra)
        for i in range(8):
            colonna = 7 - i if self.capovolta else i
            traversa = i + 1 if self.capovolta else 8 - i
            cv.create_text(MARGINE + i * DIM_CASELLA + DIM_CASELLA / 2,
                           MARGINE + 8 * DIM_CASELLA + MARGINE / 2,
                           text=chr(ord("a") + colonna), fill=AVORIO_SOFT, font=self.font_coord)
            cv.create_text(MARGINE / 2, MARGINE + i * DIM_CASELLA + DIM_CASELLA / 2,
                           text=str(traversa), fill=AVORIO_SOFT, font=self.font_coord)

    def _disegna_glifo(self, glifo, colore, cx, cy, font, canvas=None, spessore=2.0) -> None:
        """
        Disegna un pezzo Unicode. I glifi sono "pieni": il Bianco ha riempimento
        bianco e contorno nero, il Nero ha riempimento nero. Il contorno si ottiene
        disegnando il testo più volte leggermente spostato.
        """
        cv = canvas or self.canvas
        if colore == BIANCO:
            s = spessore
            d = s * 0.75
            for dx, dy in ((-s, 0), (s, 0), (0, -s), (0, s),
                           (-d, -d), (d, -d), (-d, d), (d, d)):
                cv.create_text(cx + dx, cy + dy, text=glifo, font=font, fill="#1a1a1a")
            cv.create_text(cx, cy, text=glifo, font=font, fill="#ffffff")
        else:
            cv.create_text(cx, cy, text=glifo, font=font, fill="#111111")

    # ------------------------------------------------------------------
    # Interazione con la scacchiera
    # ------------------------------------------------------------------
    def _al_click(self, evento) -> None:
        if self.partita_finita:
            return
        if self.promo_candidate is not None:
            self._avviso_temporaneo("Scegli un pezzo",
                                    "Completa la promozione dal riquadro a destra.")
            return
        if not self.partita.puo_muovere():      # contro il bot: tocca a Stockfish
            return
        casella = self._pixel_a_casella(evento.x, evento.y)
        if casella is None:
            return
        r, c = casella
        pezzo = self.sc.griglia[r][c]

        # Se un pezzo è selezionato e si clicca su una casella valida: muovi
        if self.selezionata is not None:
            candidate = [m for m in self.mosse_selezionata if m.a == casella]
            if candidate:
                self._esegui(candidate)
                return

        # Selezione di un proprio pezzo
        if pezzo is not None and pezzo.colore == self.sc.turno:
            self.selezionata = casella
            self.mosse_selezionata = self.sc.mosse_legali_da(r, c)
            self.ridisegna()
            if self.mosse_selezionata:
                self._ripristina_banner()
            else:
                self._avviso_temporaneo("Nessuna mossa",
                                        "Questo pezzo non ha mosse legali al momento.")
            return

        # Click su una casella non valida con un pezzo selezionato
        if self.selezionata is not None:
            self._avviso_temporaneo(
                "Mossa non valida",
                f"Il pezzo in {nome_casella(*self.selezionata)} non può andare in "
                f"{nome_casella(r, c)}.")
            return

        # Click su un pezzo avversario senza selezione
        if pezzo is not None:
            self._avviso_temporaneo("Non è il tuo turno",
                                    f"Adesso muove il {NOMI_COLORE[self.sc.turno]}.")

    def _esegui(self, candidate) -> None:
        """Esegue la mossa; se sono più candidate (promozione) chiede il pezzo."""
        if len(candidate) > 1:
            self._apri_promozione(candidate)
        else:
            self._gioca(candidate[0])

    def _gioca(self, mossa) -> None:
        self._annulla_conferma()
        self.partita.gioca_utente(mossa)        # se poi tocca al bot, parte il suo calcolo
        self.selezionata = None
        self.mosse_selezionata = []
        self._aggiorna_stato()
        self.ridisegna()
        self._aggiorna_storico()

    # ------------------------------------------------------------------
    # Promozione (riquadro integrato nella sidebar)
    # ------------------------------------------------------------------
    def _apri_promozione(self, candidate) -> None:
        self.promo_candidate = candidate
        colore = self.sc.turno
        for tipo, cv in self.promo_canvas.items():
            cv.delete("all")
            self._disegna_glifo(GLIFI[tipo], colore, 27, 29, self.font_scelta,
                                canvas=cv, spessore=1.3)
        self._ripristina_banner()
        self.card_promo.pack(fill="x", pady=(0, 10), after=self.banner)

    def _chiudi_promozione(self) -> None:
        if self.promo_candidate is not None:
            self.card_promo.pack_forget()
            self.promo_candidate = None

    def _scegli_promozione(self, tipo: str) -> None:
        if self.promo_candidate is None:
            return
        mossa = next(m for m in self.promo_candidate if m.promozione == tipo)
        self._chiudi_promozione()
        self._gioca(mossa)

    def _annulla_promozione(self) -> None:
        """Rinuncia alla promozione: il pedone resta selezionato."""
        self._chiudi_promozione()
        self.ridisegna()

    # ------------------------------------------------------------------
    # Bot: polling dei risultati del thread di Stockfish
    # ------------------------------------------------------------------
    def _avvia_poll(self) -> None:
        if self._timer_poll is None:
            self._timer_poll = self.after(INTERVALLO_POLL_MS, self._ciclo_poll)

    def _annulla_timer_poll(self) -> None:
        if self._timer_poll is not None:
            self.after_cancel(self._timer_poll)
            self._timer_poll = None

    def _ciclo_poll(self) -> None:
        self._timer_poll = None
        try:
            self.poll()
        finally:
            self._avvia_poll()

    def poll(self) -> None:
        """Ritira le mosse già calcolate dal bot (non blocca mai)."""
        for evento in self.partita.poll():
            self._gestisci_evento(evento)

    def _gestisci_evento(self, evento) -> None:
        tipo = evento[0]
        if tipo == "mossa_bot":
            self.selezionata = None
            self.mosse_selezionata = []
            self._aggiorna_stato()
            self.ridisegna()
            self._aggiorna_storico()
        elif tipo == "info_motore":
            self._aggiorna_intestazione()           # ora si conosce l'Elo realmente usato
        elif tipo == "errore":
            # Il motore non funziona: la partita continua in modalità a 2 giocatori
            self._aggiorna_intestazione()
            self._aggiorna_controlli()
            self._aggiorna_stato()
            self.ridisegna()
            self._avviso_temporaneo("Stockfish non risponde",
                                    f"{evento[1]} Si continua in 2 giocatori.", durata_ms=7000)

    # ------------------------------------------------------------------
    # Intestazione, controlli contestuali, banner e storico
    # ------------------------------------------------------------------
    def _aggiorna_intestazione(self) -> None:
        p = self.partita
        i = self.impostazioni
        if i["modalita"] == MODALITA_BOT and p.modalita == MODALITA_BOT:
            testo = f"vs Stockfish - Elo {p.elo}"
            effettivo = p.elo_effettivo()
            if effettivo != p.elo:
                testo += f" (usato {effettivo})"
            dettaglio = f"Giochi con il {NOMI_COLORE[p.colore_utente]}"
        elif i["modalita"] == MODALITA_BOT:
            testo = "Locale 1 v 1"
            dettaglio = "Stockfish non è più disponibile: si gioca in due."
        else:
            testo = "Locale 1 v 1"
            dettaglio = "Due giocatori sullo stesso schermo"
        self.lbl_modalita.config(text=testo)
        self.lbl_dettaglio_modalita.config(text=dettaglio)

    def _aggiorna_controlli(self) -> None:
        """Mostra Annulla mossa in entrambe le modalità e Ruota solo in locale."""
        contro_bot = self.partita.modalita == MODALITA_BOT
        mostra(self.btn_annulla, True, fill="x")
        mostra(self.btn_ruota, not contro_bot, fill="x")

    def _mostra_banner(self, stile: str, titolo: str, dettaglio: str, disco=None) -> None:
        sfondo, accento = STILI_BANNER[stile]
        self.banner.config(bg=sfondo)
        self.banner_striscia.config(bg=accento)
        self.banner_corpo.config(bg=sfondo)
        self.riga_titolo.config(bg=sfondo)
        self.lbl_banner_titolo.config(text=titolo, bg=sfondo, fg=accento)
        self.lbl_banner_dettaglio.config(text=dettaglio, bg=sfondo)
        # Dischetto del colore a cui tocca muovere
        self.disco.config(bg=sfondo)
        self.disco.delete("all")
        if disco == BIANCO:
            self.disco.create_oval(3, 3, 21, 21, fill="#fafafa", outline="#1a1a1a", width=2)
        elif disco == NERO:
            self.disco.create_oval(3, 3, 21, 21, fill="#151515", outline="#d8d8d8", width=2)
        mostra(self.disco, disco is not None, side="left", padx=(0, 8),
               before=self.lbl_banner_titolo)

    def _annulla_timer_avviso(self) -> None:
        if self._timer_avviso is not None:
            self.after_cancel(self._timer_avviso)
            self._timer_avviso = None

    def _ripristina_banner(self) -> None:
        """Torna al banner "di fondo" che descrive lo stato della partita."""
        self._annulla_timer_avviso()
        self._mostra_banner(*self.avviso_base)

    def _avviso_temporaneo(self, titolo: str, dettaglio: str, durata_ms: int = 2600) -> None:
        """Mostra un avviso che scompare da solo dopo qualche secondo."""
        self._annulla_timer_avviso()
        self._mostra_banner("errore", titolo, dettaglio)
        self._timer_avviso = self.after(durata_ms, self._ripristina_banner)

    def _aggiorna_stato(self) -> None:
        """Aggiorna banner e pulsanti a partire dallo stato della partita."""
        p = self.partita
        stato = p.stato
        turno = self.sc.turno
        nome_turno = NOMI_COLORE[turno]
        contro_bot = p.modalita == MODALITA_BOT

        if stato == "in_corso":
            if p.bot_pensa:
                self.avviso_base = ("info", "Stockfish sta pensando…",
                                    f"Livello {p.elo} Elo. Tocca al {nome_turno}.", turno)
            elif self.sc.in_scacco():
                chi = "Tocca a te." if contro_bot else f"Tocca al {nome_turno}."
                self.avviso_base = ("scacco", "Scacco!",
                                    f"Il re del {nome_turno} è sotto scacco. {chi}", turno)
            elif contro_bot:
                self.avviso_base = ("info", "Tocca a te",
                                    f"Giochi con il {NOMI_COLORE[p.colore_utente]}: "
                                    "seleziona un pezzo.", turno)
            else:
                self.avviso_base = ("info", f"Tocca al {nome_turno}",
                                    "Seleziona un pezzo per vedere le mosse valide.", turno)
        elif stato == "scacco_matto":
            vincitore = avversario(turno)
            if contro_bot:
                esito = "Hai vinto!" if vincitore == p.colore_utente else "Ha vinto Stockfish."
            else:
                esito = f"Vince il {NOMI_COLORE[vincitore]}."
            self.avviso_base = ("matto", "Scacco matto!",
                                f"{esito} Ricomincia o torna al menu.", None)
        elif stato == "stallo":
            self.avviso_base = ("stallo", "Stallo",
                                f"Il {nome_turno} non ha mosse legali e non è sotto scacco: "
                                "partita patta.", None)
        elif stato == "patta_materiale":
            self.avviso_base = ("patta", "Patta",
                                "Materiale insufficiente per dare scacco matto.", None)
        elif stato == "patta_50_mosse":
            self.avviso_base = ("patta", "Patta",
                                "Regola delle 50 mosse: nessuna cattura né mossa di pedone.", None)
        else:
            self.avviso_base = ("patta", "Patta",
                                "Triplice ripetizione della stessa posizione.", None)
        self._ripristina_banner()
        self.btn_annulla.abilita(p.puo_annullare())

    def _aggiorna_storico(self) -> None:
        """Riscrive la lista delle mosse (notazione algebrica, 2 colonne) e scorre in fondo."""
        mosse = self.sc.lista_san()
        t = self.txt_storico
        t.config(state="normal")
        t.delete("1.0", "end")
        if not mosse:
            t.insert("end", "Nessuna mossa ancora", ("vuoto",))
        ultima = len(mosse) - 1
        for i in range(0, len(mosse), 2):
            if i:
                t.insert("end", "\n")
            t.insert("end", f"{i // 2 + 1:>3}. ", ("num",))
            for k in (i, i + 1):
                if k >= len(mosse):
                    break
                t.insert("end", mosse[k], ("ultima",) if k == ultima else ())
                if k == i:                                          # colonna del Nero
                    t.insert("end", " " * max(1, LARGHEZZA_COLONNA_BIANCO - len(mosse[k])))
        t.see("end")                                                # scroll all'ultima mossa
        t.config(state="disabled")

    # ------------------------------------------------------------------
    # Pulsanti
    # ------------------------------------------------------------------
    def _annulla_conferma(self) -> None:
        """Annulla la richiesta di conferma e ripristina l'aspetto del pulsante."""
        if self._timer_conferma is not None:
            self.after_cancel(self._timer_conferma)
            self._timer_conferma = None
        if self._pulsante_in_conferma is not None:
            self._pulsante_in_conferma.ripristina_stile()
            self._pulsante_in_conferma = None

    def _con_conferma(self, pulsante, azione, testo_conferma: str) -> None:
        """
        Se la partita è in corso serve un secondo click di conferma (il pulsante diventa
        ambra per 3 secondi, niente popup). Se non c'è nulla da perdere si esegue subito.
        """
        in_corso = bool(self.sc.storico) and not self.partita_finita
        if in_corso and self._pulsante_in_conferma is not pulsante:
            self._annulla_conferma()
            self._pulsante_in_conferma = pulsante
            pulsante.imposta_stile(AMBRA, AMBRA_HOVER, testo_conferma, "#2b2418")
            self._timer_conferma = self.after(3000, self._annulla_conferma)
            return
        self._annulla_conferma()
        azione()

    def ricomincia(self) -> None:
        """Ricomincia con le stesse impostazioni (modalità, colore, Elo)."""
        self._con_conferma(self.btn_ricomincia, self._riavvia, "Confermi? Clicca ancora")

    def _riavvia(self) -> None:
        avviso = self._partenza()
        if avviso:
            self.ferma()
            self._su_menu(avviso)

    def torna_al_menu(self) -> None:
        """Chiude la partita e torna alla schermata iniziale."""
        self._con_conferma(self.btn_menu, self._esci_al_menu, "Confermi? Esci dalla partita")

    def _esci_al_menu(self) -> None:
        self.ferma()
        self._su_menu()

    def annulla(self) -> None:
        """Annulla l'ultima mossa, o la coppia contro Stockfish."""
        self._chiudi_promozione()
        self._annulla_conferma()
        if self.partita.annulla():
            self.selezionata = None
            self.mosse_selezionata = []
            self._aggiorna_stato()
            self.ridisegna()
            self._aggiorna_storico()

    def ruota(self) -> None:
        """Solo in modalità locale: capovolge scacchiera e pezzi."""
        if self.partita.modalita == MODALITA_BOT:
            return
        self.capovolta = not self.capovolta
        self.ridisegna()
