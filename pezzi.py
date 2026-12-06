"""
pezzi.py - Logica dei pezzi
===========================
Contiene:
  * le costanti (colori e tipi di pezzo);
  * la classe Pezzo (immutabile) e la classe Mossa;
  * la generazione delle mosse "pseudo-legali" di ogni pezzo.

Una mossa è "pseudo-legale" se rispetta il movimento del pezzo, ma può ancora
lasciare il proprio re sotto scacco. Il filtro finale (mosse legali vere e
proprie) viene fatto nella classe Scacchiera (scacchiera.py).

Convenzione delle coordinate: (riga, colonna)
  riga 0 = ottava traversa (in alto, lato del Nero)
  riga 7 = prima traversa  (in basso, lato del Bianco)
  colonna 0 = colonna "a", colonna 7 = colonna "h"
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

# --------------------------------------------------------------------------
# Costanti
# --------------------------------------------------------------------------
BIANCO = "B"
NERO = "N"

RE = "re"
DONNA = "donna"
TORRE = "torre"
ALFIERE = "alfiere"
CAVALLO = "cavallo"
PEDONE = "pedone"

# Pezzi in cui può promuovere un pedone
PROMOZIONI = (DONNA, TORRE, ALFIERE, CAVALLO)

# Lettera usata dal protocollo UCI per indicare la promozione (es. "a7a8q")
UCI_PROMOZIONI = {DONNA: "q", TORRE: "r", ALFIERE: "b", CAVALLO: "n"}

# Direzioni di movimento (delta_riga, delta_colonna)
DIREZIONI_CAVALLO = [(-2, -1), (-2, 1), (-1, -2), (-1, 2),
                     (1, -2), (1, 2), (2, -1), (2, 1)]
DIREZIONI_DIAGONALI = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
DIREZIONI_RETTE = [(-1, 0), (1, 0), (0, -1), (0, 1)]
DIREZIONI_RE = DIREZIONI_DIAGONALI + DIREZIONI_RETTE

Casella = Tuple[int, int]


def avversario(colore: str) -> str:
    """Restituisce il colore opposto."""
    return NERO if colore == BIANCO else BIANCO


def dentro(riga: int, colonna: int) -> bool:
    """True se la casella è dentro la scacchiera."""
    return 0 <= riga < 8 and 0 <= colonna < 8


def nome_casella(riga: int, colonna: int) -> str:
    """Notazione algebrica di una casella, es. (6, 4) -> 'e2'."""
    return f"{chr(ord('a') + colonna)}{8 - riga}"


# --------------------------------------------------------------------------
# Classi dati
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Pezzo:
    """Un pezzo: colore + tipo. È immutabile, quindi si può condividere."""
    colore: str
    tipo: str


@dataclass(frozen=True)
class Mossa:
    """
    Una mossa sulla scacchiera.
      da, a       : caselle (riga, colonna) di partenza e arrivo
      promozione  : tipo del pezzo scelto se è una promozione, altrimenti None
      arrocco     : True se è un arrocco (la mossa descrive lo spostamento del re)
      en_passant  : True se è una cattura en passant
    """
    da: Casella
    a: Casella
    promozione: Optional[str] = None
    arrocco: bool = False
    en_passant: bool = False

    def uci(self) -> str:
        """
        Mossa in notazione UCI (usata per parlare con Stockfish): es. 'e2e4', 'e1g1'
        (arrocco = mossa del re) o 'a7a8q' (promozione).
        """
        testo = nome_casella(*self.da) + nome_casella(*self.a)
        if self.promozione:
            testo += UCI_PROMOZIONI[self.promozione]
        return testo


# Mappa dal carattere FEN al tipo di pezzo (usata per caricare le posizioni)
FEN_TIPI = {"K": RE, "Q": DONNA, "R": TORRE, "B": ALFIERE, "N": CAVALLO, "P": PEDONE}


# --------------------------------------------------------------------------
# Generazione delle mosse pseudo-legali
# --------------------------------------------------------------------------
def genera_mosse_pseudolegali(sc, riga: int, col: int) -> List[Mossa]:
    """
    Genera le mosse pseudo-legali del pezzo che si trova in (riga, col).
    `sc` è un oggetto Scacchiera (usiamo solo griglia, en_passant, diritti
    e il metodo casella_attaccata).
    """
    pezzo = sc.griglia[riga][col]
    if pezzo is None:
        return []

    if pezzo.tipo == PEDONE:
        return _mosse_pedone(sc, riga, col, pezzo)
    if pezzo.tipo == CAVALLO:
        return _mosse_a_salto(sc, riga, col, pezzo, DIREZIONI_CAVALLO)
    if pezzo.tipo == RE:
        return (_mosse_a_salto(sc, riga, col, pezzo, DIREZIONI_RE)
                + _mosse_arrocco(sc, riga, col, pezzo))
    if pezzo.tipo == TORRE:
        return _mosse_scorrevoli(sc, riga, col, pezzo, DIREZIONI_RETTE)
    if pezzo.tipo == ALFIERE:
        return _mosse_scorrevoli(sc, riga, col, pezzo, DIREZIONI_DIAGONALI)
    if pezzo.tipo == DONNA:
        return _mosse_scorrevoli(sc, riga, col, pezzo, DIREZIONI_RETTE + DIREZIONI_DIAGONALI)
    return []


def _mosse_a_salto(sc, riga, col, pezzo, direzioni) -> List[Mossa]:
    """Pezzi che fanno un solo passo per direzione (cavallo e re)."""
    mosse = []
    for dr, dc in direzioni:
        r, c = riga + dr, col + dc
        if not dentro(r, c):
            continue
        bersaglio = sc.griglia[r][c]
        if bersaglio is None or bersaglio.colore != pezzo.colore:
            mosse.append(Mossa((riga, col), (r, c)))
    return mosse


def _mosse_scorrevoli(sc, riga, col, pezzo, direzioni) -> List[Mossa]:
    """Pezzi che scorrono lungo una linea (torre, alfiere, donna)."""
    mosse = []
    for dr, dc in direzioni:
        r, c = riga + dr, col + dc
        while dentro(r, c):
            bersaglio = sc.griglia[r][c]
            if bersaglio is None:
                mosse.append(Mossa((riga, col), (r, c)))
            else:
                # Se c'è un pezzo avversario lo si può catturare, poi ci si ferma
                if bersaglio.colore != pezzo.colore:
                    mosse.append(Mossa((riga, col), (r, c)))
                break
            r += dr
            c += dc
    return mosse


def _mosse_pedone(sc, riga, col, pezzo) -> List[Mossa]:
    """Avanzamento (singolo/doppio), catture, en passant e promozione."""
    mosse: List[Mossa] = []
    colore = pezzo.colore
    # Il Bianco sale (righe decrescenti), il Nero scende (righe crescenti)
    d = -1 if colore == BIANCO else 1
    riga_partenza = 6 if colore == BIANCO else 1
    riga_promozione = 0 if colore == BIANCO else 7

    def aggiungi(r_dest, c_dest, **extra):
        """Aggiunge la mossa; se arriva all'ultima traversa genera 4 promozioni."""
        if r_dest == riga_promozione:
            for p in PROMOZIONI:
                mosse.append(Mossa((riga, col), (r_dest, c_dest), promozione=p, **extra))
        else:
            mosse.append(Mossa((riga, col), (r_dest, c_dest), **extra))

    # --- Avanzamento ---
    r1 = riga + d
    if dentro(r1, col) and sc.griglia[r1][col] is None:
        aggiungi(r1, col)
        r2 = riga + 2 * d
        if riga == riga_partenza and sc.griglia[r2][col] is None:
            mosse.append(Mossa((riga, col), (r2, col)))

    # --- Catture (diagonali) ed en passant ---
    for dc in (-1, 1):
        c1 = col + dc
        if not dentro(r1, c1):
            continue
        bersaglio = sc.griglia[r1][c1]
        if bersaglio is not None and bersaglio.colore != colore:
            aggiungi(r1, c1)
        elif bersaglio is None and sc.en_passant == (r1, c1):
            mosse.append(Mossa((riga, col), (r1, c1), en_passant=True))

    return mosse


def _mosse_arrocco(sc, riga, col, pezzo) -> List[Mossa]:
    """
    Arrocco corto e lungo. Condizioni verificate:
      - re e torre non si sono mai mossi (diritti di arrocco);
      - caselle tra re e torre libere;
      - il re non è sotto scacco, non attraversa e non finisce su caselle attaccate.
    """
    colore = pezzo.colore
    riga_base = 7 if colore == BIANCO else 0
    if (riga, col) != (riga_base, 4):
        return []

    avv = avversario(colore)
    if sc.casella_attaccata(riga_base, 4, avv):   # non si arrocca sotto scacco
        return []

    g = sc.griglia
    torre = Pezzo(colore, TORRE)
    mosse = []

    # Arrocco corto (lato di re): re in g1/g8, torre in f1/f8
    if ((colore, "corto") in sc.diritti and g[riga_base][7] == torre
            and g[riga_base][5] is None and g[riga_base][6] is None
            and not sc.casella_attaccata(riga_base, 5, avv)
            and not sc.casella_attaccata(riga_base, 6, avv)):
        mosse.append(Mossa((riga_base, 4), (riga_base, 6), arrocco=True))

    # Arrocco lungo (lato di donna): re in c1/c8, torre in d1/d8
    if ((colore, "lungo") in sc.diritti and g[riga_base][0] == torre
            and g[riga_base][1] is None and g[riga_base][2] is None
            and g[riga_base][3] is None
            and not sc.casella_attaccata(riga_base, 3, avv)
            and not sc.casella_attaccata(riga_base, 2, avv)):
        mosse.append(Mossa((riga_base, 4), (riga_base, 2), arrocco=True))

    return mosse
