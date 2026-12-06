"""
stile.py - Palette e widget personalizzati
==========================================
Tutto ciò che definisce l'aspetto dell'applicazione e che è condiviso dalla
schermata del menu e da quella di gioco:

  * palette (antracite, avorio, legno, verde scacchiera) e stili dei banner;
  * Bottone    : pulsante piatto con hover (una Label, così i colori funzionano
                 anche su macOS dove tk.Button li ignora);
  * Segmentato : selettore a segmenti (es. [Bianco | Nero | Casuale]);
  * Cursore    : slider a passi disegnato su Canvas;
  * Tessera    : grande riquadro selezionabile (usato per scegliere la modalità).
"""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from pezzi import BIANCO, NERO, RE, DONNA, TORRE, ALFIERE, CAVALLO, PEDONE

# --------------------------------------------------------------------------
# Dimensioni (la finestra è fissa: scacchiera + pannello laterale)
# --------------------------------------------------------------------------
DIM_CASELLA = 80          # lato di una casella in pixel
MARGINE = 28              # spazio attorno alla scacchiera per le coordinate
LARGHEZZA_PANNELLO = 320
LATO_SCACCHIERA = 8 * DIM_CASELLA + 2 * MARGINE
LARGHEZZA_FINESTRA = LATO_SCACCHIERA + LARGHEZZA_PANNELLO
ALTEZZA_FINESTRA = LATO_SCACCHIERA

# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------
SFONDO = "#262421"           # antracite (sfondo finestra)
PANNELLO = "#2f2c28"         # pannello laterale e card del menu
CARD = "#3a3631"             # riquadri
SFONDO_TESTO = "#2b2926"     # area dello storico mosse
BORDO = "#4d463d"            # bordi sottili
AVORIO = "#f3ead7"           # testo principale
AVORIO_SOFT = "#b9ad96"      # testo secondario
LEGNO = "#b58863"            # filetti decorativi ed evidenziazioni

VERDE = "#5f7d44"            # pulsante principale / selezione attiva
VERDE_HOVER = "#769656"
SECONDARIO = "#4a443c"       # pulsanti secondari
SECONDARIO_HOVER = "#5f574c"
AMBRA = "#d9a441"            # richiesta di conferma e avvisi
AMBRA_HOVER = "#e6b455"
DISABILITATO_SFONDO = "#34302b"
DISABILITATO_TESTO = "#7d7468"

# Stili del banner di stato: nome -> (sfondo, colore d'accento)
STILI_BANNER = {
    "info":   ("#34312d", "#8fb36a"),   # partita in corso (verde)
    "scacco": ("#4a3a1e", "#e0a526"),   # scacco (ambra)
    "matto":  ("#4d2522", "#ee6a62"),   # scacco matto (rosso)
    "stallo": ("#3a3150", "#b3a2ee"),   # stallo (viola)
    "patta":  ("#2f3b45", "#7fb0d4"),   # altre patte (azzurro)
    "errore": ("#4a2b2b", "#e08a82"),   # avvisi temporanei (rosato)
}

# Glifi Unicode "pieni": i due colori si distinguono col colore del testo
GLIFI = {RE: "\u265A", DONNA: "\u265B", TORRE: "\u265C",
         ALFIERE: "\u265D", CAVALLO: "\u265E", PEDONE: "\u265F"}

NOMI_COLORE = {BIANCO: "Bianco", NERO: "Nero"}

# Font che contengono i simboli degli scacchi / font a spaziatura fissa
FONT_PREFERITI = ["Segoe UI Symbol", "Apple Symbols", "DejaVu Sans", "Noto Sans Symbols2",
                  "Arial Unicode MS", "FreeSerif", "Symbola"]
FONT_MONO = ["Consolas", "Menlo", "DejaVu Sans Mono", "Courier New", "Courier"]


# --------------------------------------------------------------------------
# Funzioni di utilità
# --------------------------------------------------------------------------
def scegli_font(preferiti, predefinito: str) -> str:
    """Sceglie il primo font installato tra quelli indicati."""
    disponibili = set(tkfont.families())
    for nome in preferiti:
        if nome in disponibili:
            return nome
    return predefinito


def mostra(widget, visibile: bool, **opzioni) -> None:
    """Mostra/nasconde un widget gestito da pack (senza riordinarlo se è già visibile)."""
    e_visibile = widget.winfo_manager() == "pack"
    if visibile and not e_visibile:
        widget.pack(**opzioni)
    elif not visibile and e_visibile:
        widget.pack_forget()


def configura_stile_ttk(root) -> None:
    """Stile scuro per la barra di scorrimento dello storico (tema 'clam')."""
    try:
        stile = ttk.Style(root)
        stile.theme_use("clam")
        stile.configure("Scacchi.Vertical.TScrollbar", background=SECONDARIO_HOVER,
                        troughcolor=SFONDO_TESTO, bordercolor=SFONDO_TESTO,
                        lightcolor=SECONDARIO_HOVER, darkcolor=SECONDARIO_HOVER,
                        arrowcolor=AVORIO, gripcount=0, relief="flat")
        stile.map("Scacchi.Vertical.TScrollbar",
                  background=[("active", LEGNO), ("pressed", LEGNO)])
    except tk.TclError:
        pass                        # si userà l'aspetto predefinito del sistema


# --------------------------------------------------------------------------
# Widget personalizzati
# --------------------------------------------------------------------------
class Bottone(tk.Label):
    """Pulsante piatto con effetto hover, stato disabilitato e stile temporaneo."""

    def __init__(self, master, testo, comando, sfondo, sfondo_hover, colore_testo=AVORIO,
                 dimensione=12, pad_x=14, pad_y=10):
        super().__init__(master, text=testo, bg=sfondo, fg=colore_testo,
                         font=("Helvetica", dimensione, "bold"), padx=pad_x, pady=pad_y,
                         cursor="hand2", bd=0, highlightthickness=1,
                         highlightbackground=BORDO, highlightcolor=BORDO)
        self._comando = comando
        self._sfondo = sfondo
        self._hover = sfondo_hover
        self._colore_testo = colore_testo
        self._originale = (sfondo, sfondo_hover, testo, colore_testo)
        self._abilitato = True
        self.bind("<Enter>", lambda e: self._colora(self._hover))
        self.bind("<Leave>", lambda e: self._colora(self._sfondo))
        self.bind("<ButtonPress-1>", lambda e: self._colora(self._sfondo))
        self.bind("<ButtonRelease-1>", self._rilascia)

    def _colora(self, colore):
        if self._abilitato:
            self.config(bg=colore)

    def _rilascia(self, evento):
        if not self._abilitato:
            return
        dentro = 0 <= evento.x < self.winfo_width() and 0 <= evento.y < self.winfo_height()
        self._colora(self._hover if dentro else self._sfondo)
        if dentro:                      # il comando parte solo se si rilascia sul pulsante
            self._comando()

    def imposta_stile(self, sfondo, sfondo_hover, testo=None, colore_testo=None):
        """Cambia colori ed eventualmente testo del pulsante."""
        self._sfondo, self._hover = sfondo, sfondo_hover
        if colore_testo is not None:
            self._colore_testo = colore_testo
        if testo is not None:
            self.config(text=testo)
        if self._abilitato:
            self.config(bg=sfondo, fg=self._colore_testo)

    def ripristina_stile(self):
        """Torna all'aspetto che il pulsante aveva alla creazione."""
        sfondo, hover, testo, colore_testo = self._originale
        self.imposta_stile(sfondo, hover, testo, colore_testo)

    def abilita(self, abilitato: bool):
        """Abilita o disabilita il pulsante (disabilitato = attenuato e inerte)."""
        self._abilitato = abilitato
        if abilitato:
            self.config(bg=self._sfondo, fg=self._colore_testo, cursor="hand2")
        else:
            self.config(bg=DISABILITATO_SFONDO, fg=DISABILITATO_TESTO, cursor="arrow")


class Segmentato(tk.Frame):
    """Selettore a segmenti (es. [Bianco | Nero | Casuale]) con effetto hover."""

    def __init__(self, master, opzioni, valore, comando, comando_disabilitato=None):
        super().__init__(master, bg=BORDO, bd=0, highlightthickness=0)
        self._comando = comando
        self._comando_disabilitato = comando_disabilitato
        self._valore = valore
        self._disabilitati = set()
        self._segmenti = {}
        for i, (val, testo) in enumerate(opzioni):
            etichetta = tk.Label(self, text=testo, font=("Helvetica", 10, "bold"),
                                 padx=8, pady=7, cursor="hand2", bd=0)
            etichetta.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 1, 0))
            self.grid_columnconfigure(i, weight=1, uniform="seg")
            etichetta.bind("<Button-1>", lambda e, v=val: self._clic(v))
            etichetta.bind("<Enter>", lambda e, v=val: self._hover(v, True))
            etichetta.bind("<Leave>", lambda e, v=val: self._hover(v, False))
            self._segmenti[val] = etichetta
        self._ridisegna()

    def _ridisegna(self):
        for val, etichetta in self._segmenti.items():
            if val in self._disabilitati:
                etichetta.config(bg=DISABILITATO_SFONDO, fg=DISABILITATO_TESTO)
            elif val == self._valore:
                etichetta.config(bg=VERDE, fg="#ffffff", cursor="arrow")
            else:
                etichetta.config(bg=SECONDARIO, fg=AVORIO, cursor="hand2")

    def _hover(self, valore, dentro):
        if valore != self._valore and valore not in self._disabilitati:
            self._segmenti[valore].config(bg=SECONDARIO_HOVER if dentro else SECONDARIO)

    def _clic(self, valore):
        if valore in self._disabilitati:
            if self._comando_disabilitato:
                self._comando_disabilitato(valore)
            return
        if valore == self._valore:
            return
        self.imposta(valore)
        self._comando(valore)

    def imposta(self, valore):
        """Seleziona un segmento senza richiamare il comando."""
        self._valore = valore
        self._ridisegna()

    def abilita(self, valore, abilitato: bool):
        if abilitato:
            self._disabilitati.discard(valore)
        else:
            self._disabilitati.add(valore)
        self._ridisegna()


class Cursore(tk.Canvas):
    """Slider a passi disegnato sul Canvas (stesso aspetto su tutti i sistemi)."""

    def __init__(self, master, minimo, massimo, passo, valore, comando,
                 larghezza=150, altezza=26, sfondo=CARD):
        super().__init__(master, width=larghezza, height=altezza, bg=sfondo,
                         highlightthickness=0, cursor="hand2")
        self._min, self._max, self._passo = minimo, massimo, passo
        self._valore = valore
        self._comando = comando
        self._larghezza, self._altezza = larghezza, altezza
        self.bind("<Button-1>", self._muovi)
        self.bind("<B1-Motion>", self._muovi)
        self.bind("<Configure>", lambda e: self._disegna())
        self._disegna()

    def _muovi(self, evento):
        margine = 12
        w = self.winfo_width()
        if w < 30:
            w = self._larghezza
        frazione = min(1.0, max(0.0, (evento.x - margine) / float(w - 2 * margine)))
        passi = round(frazione * (self._max - self._min) / self._passo)
        valore = self._min + passi * self._passo
        if valore != self._valore:
            self._valore = valore
            self._disegna()
            self._comando(valore)

    def imposta(self, valore):
        """Sposta il cursore senza richiamare il comando."""
        self._valore = valore
        self._disegna()

    def _disegna(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 30:
            w = self._larghezza
        margine, y = 12, self._altezza // 2
        x0, x1 = margine, w - margine
        x = x0 + (self._valore - self._min) / float(self._max - self._min) * (x1 - x0)
        self.create_line(x0, y, x1, y, width=6, fill=SECONDARIO_HOVER, capstyle="round")
        self.create_line(x0, y, x, y, width=6, fill=VERDE_HOVER, capstyle="round")
        self.create_oval(x - 10, y - 10, x + 10, y + 10, fill=AVORIO, outline=VERDE, width=2)


class Tessera(tk.Frame):
    """
    Grande riquadro selezionabile con simbolo, titolo e descrizione.
    Il bordo (2 px) è ottenuto con un Frame esterno colorato: legno se selezionata.
    """

    def __init__(self, master, valore, simbolo, titolo, descrizione, comando,
                 font_simbolo=("Helvetica", 26)):
        super().__init__(master, bg=BORDO, bd=0, highlightthickness=0, padx=2, pady=2)
        self.valore = valore
        self._comando = comando
        self._selezionata = False
        self._abilitata = True
        self._corpo = tk.Frame(self, bg=SECONDARIO, padx=12, pady=14, cursor="hand2")
        self._corpo.pack(fill="both", expand=True)
        self._lbl_simbolo = tk.Label(self._corpo, text=simbolo, font=font_simbolo)
        self._lbl_simbolo.pack()
        self._lbl_titolo = tk.Label(self._corpo, text=titolo, font=("Helvetica", 13, "bold"))
        self._lbl_titolo.pack(pady=(4, 2))
        self._lbl_descrizione = tk.Label(self._corpo, text=descrizione, font=("Helvetica", 9),
                                         justify="center")
        self._lbl_descrizione.pack()
        for widget in (self._corpo, self._lbl_simbolo, self._lbl_titolo, self._lbl_descrizione):
            widget.bind("<Button-1>", lambda e: self._clic())
            widget.bind("<Enter>", lambda e: self._ridisegna(hover=True))
            widget.bind("<Leave>", lambda e: self._ridisegna(hover=False))
        self._ridisegna()

    def _ridisegna(self, hover=False):
        if not self._abilitata:
            sfondo, testo, soft, bordo = DISABILITATO_SFONDO, DISABILITATO_TESTO, DISABILITATO_TESTO, BORDO
        elif self._selezionata:
            sfondo, testo, soft, bordo = VERDE, "#ffffff", "#e3ecd8", LEGNO
        else:
            sfondo = SECONDARIO_HOVER if hover else SECONDARIO
            testo, soft, bordo = AVORIO, AVORIO_SOFT, BORDO
        self.config(bg=bordo)
        self._corpo.config(bg=sfondo, cursor="hand2" if self._abilitata else "arrow")
        self._lbl_simbolo.config(bg=sfondo, fg=testo)
        self._lbl_titolo.config(bg=sfondo, fg=testo)
        self._lbl_descrizione.config(bg=sfondo, fg=soft)

    def _clic(self):
        if self._abilitata:
            self._comando(self.valore)

    def imposta_selezionata(self, selezionata: bool):
        self._selezionata = selezionata
        self._ridisegna()

    def abilita(self, abilitata: bool):
        self._abilitata = abilitata
        self._ridisegna()
