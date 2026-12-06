"""
scacchiera.py - Stato della partita e regole
============================================
La classe Scacchiera tiene lo stato completo di una partita:
  * la griglia 8x8 con i pezzi;
  * di chi è il turno, i diritti di arrocco, la casella en passant;
  * lo storico delle mosse (per "annulla" e per la triplice ripetizione).

Si occupa di:
  * eseguire e annullare le mosse;
  * filtrare le mosse pseudo-legali in mosse legali;
  * riconoscere scacco, scacco matto, stallo e altre patte.

Non sa nulla della grafica: l'interfaccia (gui.py) la usa solo tramite i suoi metodi.
"""

from __future__ import annotations

from typing import List, Optional

from pezzi import (
    BIANCO, NERO, RE, DONNA, TORRE, ALFIERE, CAVALLO, PEDONE,
    FEN_TIPI, UCI_PROMOZIONI, DIREZIONI_CAVALLO, DIREZIONI_DIAGONALI, DIREZIONI_RETTE,
    DIREZIONI_RE, Pezzo, Mossa, avversario, dentro, nome_casella,
    genera_mosse_pseudolegali,
)

FEN_INIZIALE = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# Lettere dei pezzi nella notazione algebrica standard (SAN, quella internazionale).
# Per la notazione italiana basta usare: RE "R", DONNA "D", TORRE "T", ALFIERE "A", CAVALLO "C".
LETTERE_SAN = {RE: "K", DONNA: "Q", TORRE: "R", ALFIERE: "B", CAVALLO: "N"}

# Se una torre parte da (o viene catturata su) un angolo, si perde il relativo arrocco
DIRITTI_ANGOLI = {
    (7, 0): (BIANCO, "lungo"), (7, 7): (BIANCO, "corto"),
    (0, 0): (NERO, "lungo"), (0, 7): (NERO, "corto"),
}


class Scacchiera:
    def __init__(self):
        self.nuova_partita()

    # ------------------------------------------------------------------
    # Inizializzazione / caricamento posizioni
    # ------------------------------------------------------------------
    def nuova_partita(self) -> None:
        """Riporta la scacchiera alla posizione iniziale."""
        self.carica_fen(FEN_INIZIALE)

    def carica_fen(self, fen: str) -> None:
        """Carica una posizione dalla notazione FEN (utile anche per i test)."""
        parti = fen.split()
        self.griglia: List[List[Optional[Pezzo]]] = [[None] * 8 for _ in range(8)]
        for r, riga in enumerate(parti[0].split("/")):
            c = 0
            for ch in riga:
                if ch.isdigit():
                    c += int(ch)            # caselle vuote consecutive
                else:
                    colore = BIANCO if ch.isupper() else NERO
                    self.griglia[r][c] = Pezzo(colore, FEN_TIPI[ch.upper()])
                    c += 1

        self.turno = BIANCO if parti[1] == "w" else NERO

        mappa_diritti = {"K": (BIANCO, "corto"), "Q": (BIANCO, "lungo"),
                         "k": (NERO, "corto"), "q": (NERO, "lungo")}
        self.diritti = frozenset(mappa_diritti[ch] for ch in parti[2] if ch in mappa_diritti)

        self.en_passant = None
        if parti[3] != "-":
            self.en_passant = (8 - int(parti[3][1]), ord(parti[3][0]) - ord("a"))

        self.semimosse = int(parti[4]) if len(parti) > 4 else 0   # per la regola delle 50 mosse
        self.numero_mossa = int(parti[5]) if len(parti) > 5 else 1

        # Posizione dei due re (aggiornata a ogni mossa: evita di cercarli ogni volta)
        self.pos_re = {}
        for r in range(8):
            for c in range(8):
                p = self.griglia[r][c]
                if p is not None and p.tipo == RE:
                    self.pos_re[p.colore] = (r, c)

        self.fen_iniziale = fen                  # serve per comunicare la posizione a Stockfish
        self.storico = []                        # lista di (mossa, undo, notazione SAN)
        self.storia_chiavi = [self._chiave()]    # per la triplice ripetizione

    # ------------------------------------------------------------------
    # Attacchi e scacco
    # ------------------------------------------------------------------
    def casella_attaccata(self, riga: int, col: int, da_colore: str) -> bool:
        """True se la casella (riga, col) è attaccata da un pezzo di `da_colore`."""
        g = self.griglia

        # Pedoni: un pedone Bianco (che sale) attacca le due diagonali davanti a sé,
        # quindi sta una riga "sotto" la casella attaccata (e viceversa per il Nero).
        d = -1 if da_colore == BIANCO else 1
        for dc in (-1, 1):
            r, c = riga - d, col + dc
            if dentro(r, c) and g[r][c] == Pezzo(da_colore, PEDONE):
                return True

        # Cavalli
        cavallo = Pezzo(da_colore, CAVALLO)
        for dr, dc in DIREZIONI_CAVALLO:
            r, c = riga + dr, col + dc
            if dentro(r, c) and g[r][c] == cavallo:
                return True

        # Re avversario (caselle adiacenti)
        re = Pezzo(da_colore, RE)
        for dr, dc in DIREZIONI_RE:
            r, c = riga + dr, col + dc
            if dentro(r, c) and g[r][c] == re:
                return True

        # Linee rette (torre/donna) e diagonali (alfiere/donna): il primo pezzo
        # incontrato in ogni direzione decide se la casella è attaccata.
        for direzioni, tipo in ((DIREZIONI_RETTE, TORRE), (DIREZIONI_DIAGONALI, ALFIERE)):
            for dr, dc in direzioni:
                r, c = riga + dr, col + dc
                while dentro(r, c):
                    p = g[r][c]
                    if p is not None:
                        if p.colore == da_colore and p.tipo in (tipo, DONNA):
                            return True
                        break
                    r += dr
                    c += dc
        return False

    def in_scacco(self, colore: Optional[str] = None) -> bool:
        """True se il re del colore indicato (default: chi ha il turno) è sotto scacco."""
        colore = colore or self.turno
        pos = self.pos_re.get(colore)
        return pos is not None and self.casella_attaccata(pos[0], pos[1], avversario(colore))

    # ------------------------------------------------------------------
    # Esecuzione / annullamento a basso livello (usate anche per i controlli)
    # ------------------------------------------------------------------
    def _applica(self, m: Mossa):
        """
        Esegue la mossa sulla griglia e restituisce le informazioni per annullarla.
        Non tocca lo storico: serve a provare le mosse senza "sporcare" la partita.
        """
        g = self.griglia
        (r0, c0), (r1, c1) = m.da, m.a
        pezzo = g[r0][c0]
        stato_prec = (self.diritti, self.en_passant, self.semimosse,
                      dict(self.pos_re), self.turno, self.numero_mossa)
        modifiche = []   # (riga, col, vecchio_valore) per poter ripristinare

        def scrivi(r, c, valore):
            modifiche.append((r, c, g[r][c]))
            g[r][c] = valore

        catturato = g[r1][c1]
        if m.en_passant:
            # Il pedone catturato si trova sulla riga di partenza, colonna di arrivo
            catturato = g[r0][c1]
            scrivi(r0, c1, None)

        # Spostamento (con eventuale promozione)
        scrivi(r1, c1, Pezzo(pezzo.colore, m.promozione) if m.promozione else pezzo)
        scrivi(r0, c0, None)

        # Arrocco: sposta anche la torre
        if m.arrocco:
            if c1 == 6:   # corto
                scrivi(r0, 5, g[r0][7])
                scrivi(r0, 7, None)
            else:         # lungo
                scrivi(r0, 3, g[r0][0])
                scrivi(r0, 0, None)

        # Aggiorna i diritti di arrocco
        diritti = set(self.diritti)
        if pezzo.tipo == RE:
            diritti.discard((pezzo.colore, "corto"))
            diritti.discard((pezzo.colore, "lungo"))
            self.pos_re[pezzo.colore] = (r1, c1)
        for casella in (m.da, m.a):
            if casella in DIRITTI_ANGOLI:
                diritti.discard(DIRITTI_ANGOLI[casella])
        self.diritti = frozenset(diritti)

        # Casella en passant (solo dopo un doppio passo di pedone)
        if pezzo.tipo == PEDONE and abs(r1 - r0) == 2:
            self.en_passant = ((r0 + r1) // 2, c0)
        else:
            self.en_passant = None

        # Contatore delle 50 mosse: si azzera con mosse di pedone o catture
        if pezzo.tipo == PEDONE or catturato is not None:
            self.semimosse = 0
        else:
            self.semimosse += 1

        if self.turno == NERO:
            self.numero_mossa += 1
        self.turno = avversario(self.turno)
        return modifiche, stato_prec

    def _annulla(self, undo) -> None:
        """Ripristina esattamente lo stato precedente a _applica."""
        modifiche, stato_prec = undo
        for r, c, vecchio in reversed(modifiche):
            self.griglia[r][c] = vecchio
        (self.diritti, self.en_passant, self.semimosse,
         self.pos_re, self.turno, self.numero_mossa) = stato_prec

    # ------------------------------------------------------------------
    # Mosse legali
    # ------------------------------------------------------------------
    def mosse_legali_da(self, riga: int, col: int) -> List[Mossa]:
        """Mosse legali del pezzo in (riga, col), solo se è il suo turno."""
        pezzo = self.griglia[riga][col]
        if pezzo is None or pezzo.colore != self.turno:
            return []
        legali = []
        for m in genera_mosse_pseudolegali(self, riga, col):
            undo = self._applica(m)
            # La mossa è legale se, dopo averla fatta, il nostro re non è sotto attacco
            pos = self.pos_re[pezzo.colore]
            if not self.casella_attaccata(pos[0], pos[1], avversario(pezzo.colore)):
                legali.append(m)
            self._annulla(undo)
        return legali

    def tutte_le_mosse_legali(self) -> List[Mossa]:
        """Tutte le mosse legali per il giocatore di turno."""
        mosse = []
        for r in range(8):
            for c in range(8):
                p = self.griglia[r][c]
                if p is not None and p.colore == self.turno:
                    mosse.extend(self.mosse_legali_da(r, c))
        return mosse

    # ------------------------------------------------------------------
    # Gioco vero e proprio (con storico)
    # ------------------------------------------------------------------
    def gioca(self, m: Mossa) -> None:
        """
        Esegue una mossa (già verificata come legale) e la registra nello storico,
        insieme alla sua notazione algebrica (SAN).
        """
        san = self._san_senza_suffisso(m)       # va calcolata PRIMA di muovere (disambiguazione)
        undo = self._applica(m)
        if self.in_scacco():                    # ora tocca all'avversario
            san += "#" if not self.tutte_le_mosse_legali() else "+"
        self.storico.append((m, undo, san))
        self.storia_chiavi.append(self._chiave())

    def annulla_ultima(self) -> Optional[Mossa]:
        """Annulla l'ultima mossa giocata. Restituisce la mossa o None se non ce ne sono."""
        if not self.storico:
            return None
        m, undo, _ = self.storico.pop()
        self.storia_chiavi.pop()
        self._annulla(undo)
        return m

    def ultima_mossa(self) -> Optional[Mossa]:
        return self.storico[-1][0] if self.storico else None

    # ------------------------------------------------------------------
    # Interscambio con l'esterno: FEN, notazione UCI, notazione SAN
    # ------------------------------------------------------------------
    def a_fen(self) -> str:
        """Posizione corrente in notazione FEN."""
        lettere = {tipo: lettera for lettera, tipo in FEN_TIPI.items()}
        righe = []
        for riga in self.griglia:
            testo, vuote = "", 0
            for p in riga:
                if p is None:
                    vuote += 1
                    continue
                if vuote:
                    testo += str(vuote)
                    vuote = 0
                lettera = lettere[p.tipo]
                testo += lettera if p.colore == BIANCO else lettera.lower()
            righe.append(testo + (str(vuote) if vuote else ""))

        diritti = ""
        for (colore, lato), simbolo in (((BIANCO, "corto"), "K"), ((BIANCO, "lungo"), "Q"),
                                        ((NERO, "corto"), "k"), ((NERO, "lungo"), "q")):
            if (colore, lato) in self.diritti:
                diritti += simbolo
        ep = nome_casella(*self.en_passant) if self.en_passant else "-"
        return (f"{'/'.join(righe)} {'w' if self.turno == BIANCO else 'b'} "
                f"{diritti or '-'} {ep} {self.semimosse} {self.numero_mossa}")

    def mosse_uci(self) -> List[str]:
        """Mosse giocate finora in notazione UCI (es. ['e2e4', 'e7e5'])."""
        return [m.uci() for m, _, _ in self.storico]

    def lista_san(self) -> List[str]:
        """Mosse giocate finora in notazione algebrica standard (es. ['e4', 'e5', 'Nf3'])."""
        return [san for _, _, san in self.storico]

    def mossa_da_uci(self, testo: str) -> Optional[Mossa]:
        """
        Converte una mossa UCI (es. 'e2e4', 'a7a8q') nella corrispondente mossa LEGALE
        della posizione corrente. Restituisce None se il testo non è valido o la mossa
        non è legale: così una risposta sbagliata del motore non rovina mai la partita.
        """
        testo = (testo or "").strip().lower()
        if len(testo) not in (4, 5):
            return None
        try:
            c0, r0 = ord(testo[0]) - 97, 8 - int(testo[1])
            c1, r1 = ord(testo[2]) - 97, 8 - int(testo[3])
        except ValueError:
            return None
        if not (dentro(r0, c0) and dentro(r1, c1)):
            return None
        promozione = None
        if len(testo) == 5:
            promozione = next((t for t, l in UCI_PROMOZIONI.items() if l == testo[4]), None)
            if promozione is None:
                return None
        for m in self.mosse_legali_da(r0, c0):
            if m.a == (r1, c1) and m.promozione == promozione:
                return m
        return None

    def _san_senza_suffisso(self, m: Mossa) -> str:
        """Notazione SAN della mossa (senza '+' / '#'), da calcolare prima di eseguirla."""
        (r0, c0), (r1, c1) = m.da, m.a
        pezzo = self.griglia[r0][c0]
        if m.arrocco:
            return "O-O" if c1 == 6 else "O-O-O"

        cattura = self.griglia[r1][c1] is not None or m.en_passant
        destinazione = nome_casella(r1, c1)

        if pezzo.tipo == PEDONE:
            testo = (chr(97 + c0) + "x" if cattura else "") + destinazione
            if m.promozione:
                testo += "=" + LETTERE_SAN[m.promozione]
            return testo

        testo = LETTERE_SAN[pezzo.tipo]
        # Disambiguazione: altri pezzi uguali che potrebbero andare nella stessa casella
        altri = []
        for r in range(8):
            for c in range(8):
                if (r, c) != m.da and self.griglia[r][c] == pezzo:
                    if any(x.a == m.a for x in self.mosse_legali_da(r, c)):
                        altri.append((r, c))
        if altri:
            if all(c != c0 for _, c in altri):
                testo += chr(97 + c0)                 # basta la colonna
            elif all(r != r0 for r, _ in altri):
                testo += str(8 - r0)                  # basta la traversa
            else:
                testo += nome_casella(r0, c0)         # servono entrambe
        return testo + ("x" if cattura else "") + destinazione

    # ------------------------------------------------------------------
    # Stato della partita
    # ------------------------------------------------------------------
    def stato(self) -> str:
        """
        Restituisce uno tra:
          'in_corso', 'scacco_matto', 'stallo',
          'patta_materiale', 'patta_50_mosse', 'patta_triplice'
        """
        if not self.tutte_le_mosse_legali():
            return "scacco_matto" if self.in_scacco() else "stallo"
        if self._materiale_insufficiente():
            return "patta_materiale"
        if self.semimosse >= 100:            # 100 semimosse = 50 mosse per giocatore
            return "patta_50_mosse"
        if self.storia_chiavi.count(self._chiave()) >= 3:
            return "patta_triplice"
        return "in_corso"

    def _materiale_insufficiente(self) -> bool:
        """Patta per materiale insufficiente (re contro re, re+pezzo minore, alfieri stesso colore)."""
        altri = []
        for r in range(8):
            for c in range(8):
                p = self.griglia[r][c]
                if p is not None and p.tipo != RE:
                    altri.append((p, r, c))
        if not altri:
            return True
        if len(altri) == 1 and altri[0][0].tipo in (ALFIERE, CAVALLO):
            return True
        if all(p.tipo == ALFIERE for p, _, _ in altri):
            # Tutti alfieri sullo stesso colore di casella -> nessuno scacco matto possibile
            return len({(r + c) % 2 for _, r, c in altri}) == 1
        return False

    def _ep_catturabile(self) -> bool:
        """True se il giocatore di turno può davvero catturare en passant."""
        if self.en_passant is None:
            return False
        r_ep, c_ep = self.en_passant
        d = -1 if self.turno == BIANCO else 1
        mio_pedone = Pezzo(self.turno, PEDONE)
        for dc in (-1, 1):
            r, c = r_ep - d, c_ep + dc
            if dentro(r, c) and self.griglia[r][c] == mio_pedone:
                return True
        return False

    def _chiave(self):
        """Identificativo della posizione (per la triplice ripetizione)."""
        ep = self.en_passant if self._ep_catturabile() else None
        return (tuple(tuple(riga) for riga in self.griglia), self.turno, self.diritti, ep)
