"""
test_motore.py - Verifica del motore di gioco (senza interfaccia grafica)
=========================================================================
Usa il "perft": conta tutte le sequenze di mosse legali fino a una certa
profondità e confronta il numero con i valori noti pubblicati per posizioni
di riferimento. Se i numeri coincidono, la generazione delle mosse
(arrocco, en passant, promozioni, scacchi...) è corretta.

Contiene anche i test su FEN, notazione UCI (usata con Stockfish) e notazione
algebrica standard (SAN, usata nello storico mosse).

Esecuzione:  python test_motore.py
(I test del bot, con un Stockfish simulato, sono in test_bot.py.)
"""

from pezzi import Mossa
from scacchiera import FEN_INIZIALE, Scacchiera


def perft(sc: Scacchiera, profondita: int) -> int:
    if profondita == 0:
        return 1
    totale = 0
    for m in sc.tutte_le_mosse_legali():
        undo = sc._applica(m)
        totale += perft(sc, profondita - 1)
        sc._annulla(undo)
    return totale


# (nome, FEN, [valori attesi per profondità 1, 2, 3, ...])
POSIZIONI_PERFT = [
    ("Posizione iniziale",
     "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [20, 400, 8902]),
    ("Kiwipete (arrocchi, catture, en passant)",
     "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039, 97862]),
    ("Finale con en passant e scacchi scoperti",
     "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]),
    ("Promozioni e arrocchi misti",
     "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),
    ("Promozione con scacco",
     "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486, 62379]),
]


def test_perft():
    ok = True
    for nome, fen, attesi in POSIZIONI_PERFT:
        sc = Scacchiera()
        sc.carica_fen(fen)
        for prof, atteso in enumerate(attesi, start=1):
            ottenuto = perft(sc, prof)
            esito = "OK " if ottenuto == atteso else "ERR"
            ok &= ottenuto == atteso
            print(f"[{esito}] {nome} - profondità {prof}: {ottenuto} (atteso {atteso})")
    return ok


def gioca_sequenza(sc, mosse_testo):
    """Gioca mosse scritte come 'e2e4' (con eventuale promozione: 'a7a8q')."""
    tipi = {"q": "donna", "r": "torre", "b": "alfiere", "n": "cavallo"}
    for t in mosse_testo:
        da = (8 - int(t[1]), ord(t[0]) - 97)
        a = (8 - int(t[3]), ord(t[2]) - 97)
        promo = tipi[t[4]] if len(t) > 4 else None
        candidate = [m for m in sc.mosse_legali_da(*da) if m.a == a and m.promozione == promo]
        assert candidate, f"Mossa illegale: {t}"
        sc.gioca(candidate[0])


def test_fine_partita():
    ok = True

    def verifica(nome, atteso, ottenuto):
        nonlocal ok
        esito = "OK " if atteso == ottenuto else "ERR"
        ok &= atteso == ottenuto
        print(f"[{esito}] {nome}: {ottenuto} (atteso {atteso})")

    # Matto del barbiere (4 mosse)
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"])
    verifica("Matto del barbiere", "scacco_matto", sc.stato())

    # Stallo classico: Nero (Ka8) non ha mosse, ma non è sotto scacco
    sc = Scacchiera()
    sc.carica_fen("k7/2Q5/1K6/8/8/8/8/8 b - - 0 1")
    verifica("Stallo", "stallo", sc.stato())

    # Re contro re: materiale insufficiente
    sc = Scacchiera()
    sc.carica_fen("8/8/4k3/8/8/3K4/8/8 w - - 0 1")
    verifica("Re contro re", "patta_materiale", sc.stato())

    # Scacco (non matto)
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "f7f6", "d1h5"])
    verifica("Scacco semplice", ("in_corso", True), (sc.stato(), sc.in_scacco()))

    # En passant
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"])
    verifica("En passant: pedone nero catturato", None, sc.griglia[3][3])

    # Arrocco corto
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "e1g1"])
    verifica("Arrocco corto (re in g1, torre in f1)",
             ("re", "torre"), (sc.griglia[7][6].tipo, sc.griglia[7][5].tipo))

    # Promozione + annulla mossa
    sc = Scacchiera()
    sc.carica_fen("7k/P7/8/8/8/8/8/K7 w - - 0 1")
    gioca_sequenza(sc, ["a7a8q"])
    verifica("Promozione a donna", "donna", sc.griglia[0][0].tipo)
    sc.annulla_ultima()
    verifica("Annulla promozione (torna il pedone)", "pedone", sc.griglia[1][0].tipo)

    # Triplice ripetizione (cavalli avanti e indietro)
    sc = Scacchiera()
    gioca_sequenza(sc, ["g1f3", "g8f6", "f3g1", "f6g8"] * 2)
    verifica("Triplice ripetizione", "patta_triplice", sc.stato())
    return ok


def test_notazioni():
    """FEN, notazione UCI e notazione algebrica (SAN) dello storico."""
    ok = True

    def verifica(nome, atteso, ottenuto):
        nonlocal ok
        esito = "OK " if atteso == ottenuto else "ERR"
        ok &= atteso == ottenuto
        print(f"[{esito}] {nome}: {ottenuto} (atteso {atteso})")

    # --- FEN ---
    sc = Scacchiera()
    verifica("FEN iniziale", FEN_INIZIALE, sc.a_fen())
    gioca_sequenza(sc, ["e2e4"])
    verifica("FEN dopo 1.e4", "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
             sc.a_fen())
    gioca_sequenza(sc, ["c7c5", "g1f3", "d7d6", "e1e2"])
    copia = Scacchiera()
    copia.carica_fen(sc.a_fen())
    verifica("FEN -> carica -> FEN (diritti di arrocco persi dal Bianco)",
             sc.a_fen(), copia.a_fen())

    # --- UCI ---
    sc = Scacchiera()
    verifica("UCI: mosse giocate", ["e2e4", "e7e5"], (gioca_sequenza(sc, ["e2e4", "e7e5"]), sc.mosse_uci())[1])
    verifica("UCI -> mossa legale", True, sc.mossa_da_uci("g1f3") is not None)
    verifica("UCI illegale -> None", None, sc.mossa_da_uci("e2e5"))
    verifica("UCI senza senso -> None", None, sc.mossa_da_uci("zz99"))
    sc = Scacchiera()
    sc.carica_fen("7k/P7/8/8/8/8/8/K7 w - - 0 1")
    verifica("UCI promozione 'a7a8q'", "donna", sc.mossa_da_uci("a7a8q").promozione)
    verifica("UCI promozione senza lettera -> None", None, sc.mossa_da_uci("a7a8"))
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"])
    verifica("UCI arrocco è la mossa del re", "e1g1", sc.mossa_da_uci("e1g1").uci())

    # --- SAN ---
    def san(mosse, fen=None):
        sc = Scacchiera()
        if fen:
            sc.carica_fen(fen)
        gioca_sequenza(sc, mosse)
        return sc.lista_san()

    verifica("SAN apertura con arrocco", ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "O-O"],
             san(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "e1g1"]))
    verifica("SAN cattura di pedone", ["e4", "d5", "exd5"], san(["e2e4", "d7d5", "e4d5"]))
    verifica("SAN en passant", ["e4", "a6", "e5", "d5", "exd6"],
             san(["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"]))
    verifica("SAN scacco", ["e4", "f6", "Qh5+"], san(["e2e4", "f7f6", "d1h5"]))
    verifica("SAN scacco matto", ["f3", "e5", "g4", "Qh4#"],
             san(["f2f3", "e7e5", "g2g4", "d8h4"]))
    verifica("SAN promozione con scacco", ["a8=Q+"],
             san(["a7a8q"], "7k/P7/8/8/8/8/8/K7 w - - 0 1"))
    verifica("SAN disambiguazione per colonna", ["Nbd2"],
             san(["b1d2"], "4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1"))
    verifica("SAN disambiguazione per traversa", ["R1a3"],
             san(["a1a3"], "4k3/8/8/R7/8/8/8/R3K3 w - - 0 1"))

    # L'annullamento ripristina anche lo storico delle notazioni
    sc = Scacchiera()
    gioca_sequenza(sc, ["e2e4", "e7e5"])
    sc.annulla_ultima()
    verifica("Annulla aggiorna lo storico SAN", ["e4"], sc.lista_san())
    return ok


if __name__ == "__main__":
    risultato = test_perft() & test_fine_partita() & test_notazioni()
    print("\nTUTTI I TEST SUPERATI ✔" if risultato else "\nCI SONO ERRORI ✘")
