"""
bot_engine.py - Integrazione con Stockfish tramite protocollo UCI
=================================================================
Questo modulo isola tutto ciò che riguarda il motore esterno. Non dipende da
Tkinter né da python-chess: parla UCI direttamente con il processo di Stockfish
usando solo la libreria standard (subprocess, threading, queue).

Contenuto:
  * trova_stockfish() : cerca l'eseguibile (variabile STOCKFISH_PATH, PATH di
                        sistema, cartella del progetto, cartelle comuni);
  * MotoreUCI         : un processo UCI. Metodi BLOCCANTI (da chiamare in un thread);
  * BotAsincrono      : thread di lavoro + code. Riceve richieste dalla GUI e
                        restituisce i risultati senza mai bloccare Tkinter.

Qualunque oggetto con gli stessi metodi di MotoreUCI (avvia, chiudi, imposta_elo,
nuova_partita, miglior_mossa, interrompi, intervallo_elo) può essere usato al suo
posto: è ciò che fanno i test con un motore finto.
"""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple, Union

# Cartelle in cui Stockfish viene spesso installato ma che possono non essere nel PATH
# (es. /usr/games con "apt install stockfish", /opt/homebrew/bin con Homebrew su Mac)
CARTELLE_COMUNI = ("/usr/games", "/usr/local/bin", "/opt/homebrew/bin", "/usr/bin")

MOVETIME_PREDEFINITO_MS = 300


class ErroreMotore(Exception):
    """Problema nella comunicazione con il motore (non trovato, chiuso, timeout...)."""


# --------------------------------------------------------------------------
# Rilevamento automatico dell'eseguibile
# --------------------------------------------------------------------------
def _e_eseguibile(percorso: str) -> bool:
    return os.path.isfile(percorso) and (os.name == "nt" or os.access(percorso, os.X_OK))


def _cerca_in_cartella(cartella: str) -> Optional[str]:
    """Cerca in una cartella un file il cui nome inizia per 'stockfish' (es. stockfish-ubuntu-x86-64-avx2)."""
    if not os.path.isdir(cartella):
        return None
    for nome in sorted(os.listdir(cartella)):
        minuscolo = nome.lower()
        estensione = os.path.splitext(minuscolo)[1]
        if minuscolo.startswith("stockfish") and estensione in ("", ".exe"):
            percorso = os.path.join(cartella, nome)
            if _e_eseguibile(percorso):
                return percorso
    return None


def trova_stockfish(cartella_progetto: Optional[str] = None) -> Optional[str]:
    """
    Cerca Stockfish, in quest'ordine:
      1. variabile d'ambiente STOCKFISH_PATH;
      2. PATH di sistema;
      3. cartella del progetto e relativa sottocartella ./stockfish;
      4. alcune cartelle comuni (/usr/games, /usr/local/bin, ...).
    Restituisce il percorso oppure None se non lo trova.
    """
    da_ambiente = os.environ.get("STOCKFISH_PATH")
    if da_ambiente and _e_eseguibile(da_ambiente):
        return da_ambiente

    nel_path = shutil.which("stockfish")
    if nel_path:
        return nel_path

    base = cartella_progetto or os.path.dirname(os.path.abspath(__file__))
    for cartella in (base, os.path.join(base, "stockfish")):
        trovato = _cerca_in_cartella(cartella)
        if trovato:
            return trovato

    for cartella in CARTELLE_COMUNI:
        candidato = os.path.join(cartella, "stockfish")
        if _e_eseguibile(candidato):
            return candidato
    return None


# --------------------------------------------------------------------------
# Un processo UCI
# --------------------------------------------------------------------------
class MotoreUCI:
    """
    Wrapper di un motore UCI (Stockfish). I metodi sono bloccanti: vanno chiamati
    da un thread separato (lo fa BotAsincrono). Fa eccezione `interrompi()`, che può
    essere chiamato da qualunque thread per fermare una ricerca in corso.
    """

    def __init__(self, comando: Union[str, Sequence[str]],
                 movetime_ms: int = MOVETIME_PREDEFINITO_MS, timeout: float = 15.0):
        # `comando` può essere un percorso oppure una lista (utile per i test: [python, script])
        self.comando = [comando] if isinstance(comando, str) else list(comando)
        self.movetime_ms = movetime_ms
        self.timeout = timeout
        self.intervallo_elo: Optional[Tuple[int, int]] = None   # (min, max) di UCI_Elo
        self._proc: Optional[subprocess.Popen] = None
        self._righe: "queue.Queue[Optional[str]]" = queue.Queue()
        self._lock_scrittura = threading.Lock()
        self._lock_stato = threading.Lock()
        self._in_ricerca = False

    # --- Ciclo di vita ----------------------------------------------------
    @property
    def avviato(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def avvia(self) -> None:
        """Avvia il processo ed esegue l'handshake UCI. Non fa nulla se è già attivo."""
        if self.avviato:
            return
        self.chiudi()                       # ripulisce un eventuale processo morto
        self._righe = queue.Queue()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            self._proc = subprocess.Popen(
                self.comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                errors="replace", bufsize=1, creationflags=flags)
        except (OSError, ValueError) as exc:
            self._proc = None
            raise ErroreMotore(f"Impossibile avviare Stockfish ({exc}).") from exc

        threading.Thread(target=self._leggi_output, args=(self._proc, self._righe),
                         name="LetturaStockfish", daemon=True).start()
        try:
            self._invia("uci")
            self._leggi_opzioni(self._attendi("uciok", self.timeout))
            self._sincronizza()
        except ErroreMotore:
            self.chiudi()
            raise

    def chiudi(self) -> None:
        """Chiude il processo (prima con 'quit', poi, se serve, con kill)."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    proc.stdin.write("quit\n")
                    proc.stdin.flush()
                except (OSError, ValueError):
                    pass
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.5)
        finally:
            for flusso in (proc.stdin, proc.stdout):
                try:
                    flusso.close()
                except (OSError, ValueError):
                    pass

    # --- Comandi UCI ------------------------------------------------------
    def imposta_elo(self, elo: int) -> int:
        """
        Limita la forza del motore: UCI_LimitStrength = true e UCI_Elo = <elo>.
        Se il valore è fuori dall'intervallo supportato da questo Stockfish viene
        riportato dentro l'intervallo. Restituisce l'Elo effettivamente impostato.
        """
        effettivo = elo
        if self.intervallo_elo:
            minimo, massimo = self.intervallo_elo
            effettivo = max(minimo, min(massimo, elo))
        self._invia("setoption name UCI_LimitStrength value true")
        self._invia(f"setoption name UCI_Elo value {effettivo}")
        self._sincronizza()
        return effettivo

    def nuova_partita(self) -> None:
        self._invia("ucinewgame")
        self._sincronizza()

    def miglior_mossa(self, mosse_uci: Sequence[str] = (), fen: Optional[str] = None) -> str:
        """
        Calcola la mossa migliore ('go movetime ...') e la restituisce in notazione UCI.
        La posizione è descritta con 'position startpos moves ...' oppure, se viene
        passato `fen`, con 'position fen <FEN> moves ...'.
        """
        if not self.avviato:
            raise ErroreMotore("Il motore non è in esecuzione.")
        posizione = f"position fen {fen}" if fen else "position startpos"
        if mosse_uci:
            posizione += " moves " + " ".join(mosse_uci)
        self._invia(posizione)

        with self._lock_stato:
            self._in_ricerca = True
        try:
            self._invia(f"go movetime {self.movetime_ms}")
            righe = self._attendi("bestmove", self.movetime_ms / 1000.0 + self.timeout)
        finally:
            with self._lock_stato:
                self._in_ricerca = False

        parti = righe[-1].split()
        mossa = parti[1] if len(parti) > 1 else ""
        if mossa in ("", "(none)", "0000"):
            raise ErroreMotore("Stockfish non ha trovato nessuna mossa.")
        return mossa

    def interrompi(self) -> None:
        """Ferma la ricerca in corso ('stop'). Sicuro da chiamare da qualunque thread."""
        with self._lock_stato:
            in_ricerca = self._in_ricerca
        if in_ricerca:
            try:
                self._invia("stop")
            except ErroreMotore:
                pass

    # --- Comunicazione di basso livello -----------------------------------
    @staticmethod
    def _leggi_output(proc: subprocess.Popen, righe: "queue.Queue[Optional[str]]") -> None:
        """Thread lettore: mette in coda ogni riga stampata dal motore (None = fine)."""
        try:
            for riga in iter(proc.stdout.readline, ""):
                righe.put(riga.strip())
        except (OSError, ValueError):
            pass
        righe.put(None)

    def _invia(self, comando: str) -> None:
        proc = self._proc
        if proc is None:
            raise ErroreMotore("Il motore non è in esecuzione.")
        with self._lock_scrittura:
            try:
                proc.stdin.write(comando + "\n")
                proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise ErroreMotore(f"Comunicazione con Stockfish interrotta ({exc}).") from exc

    def _attendi(self, prefisso: str, timeout: float):
        """Legge righe finché ne arriva una che inizia per `prefisso`. Le restituisce tutte."""
        fine = time.monotonic() + timeout
        raccolte = []
        while True:
            resto = fine - time.monotonic()
            if resto <= 0:
                raise ErroreMotore(f"Stockfish non risponde (atteso '{prefisso}').")
            try:
                riga = self._righe.get(timeout=resto)
            except queue.Empty:
                raise ErroreMotore(f"Stockfish non risponde (atteso '{prefisso}').") from None
            if riga is None:
                self._righe.put(None)       # il marcatore di fine resta per le letture successive
                raise ErroreMotore("Stockfish si è chiuso inaspettatamente.")
            raccolte.append(riga)
            if riga == prefisso or riga.startswith(prefisso + " "):
                return raccolte

    def _sincronizza(self) -> None:
        self._invia("isready")
        self._attendi("readyok", self.timeout)

    def _leggi_opzioni(self, righe) -> None:
        """Ricava l'intervallo di UCI_Elo supportato da questa versione di Stockfish."""
        for riga in righe:
            if riga.startswith("option name UCI_Elo "):
                trovato = re.search(r"min (\d+) max (\d+)", riga)
                if trovato:
                    self.intervallo_elo = (int(trovato.group(1)), int(trovato.group(2)))


# --------------------------------------------------------------------------
# Esecuzione asincrona (thread di lavoro)
# --------------------------------------------------------------------------
@dataclass
class Richiesta:
    tipo: str                               # "prepara" oppure "muovi"
    token: int
    elo: int
    mosse_uci: Tuple[str, ...] = ()
    fen: Optional[str] = None


@dataclass
class Risultato:
    tipo: str
    token: int
    mossa: Optional[str] = None
    intervallo_elo: Optional[Tuple[int, int]] = None
    errore: Optional[str] = None


class BotAsincrono:
    """
    Un thread di lavoro che esegue le richieste al motore una alla volta.

    La GUI non chiama mai il motore direttamente: mette in coda una richiesta e,
    periodicamente (con root.after), chiama `preleva()` per ritirare i risultati
    già pronti. Così Tkinter non si blocca mai mentre Stockfish pensa, e i widget
    vengono toccati solo dal thread principale.

    Ogni richiesta porta un "token": se nel frattempo la partita è cambiata (Annulla,
    Nuova partita) il token viene invalidato e il risultato vecchio viene scartato.
    """

    def __init__(self, motore):
        self.motore = motore
        self._richieste: "queue.Queue[Optional[Richiesta]]" = queue.Queue()
        self._risultati: "queue.Queue[Risultato]" = queue.Queue()
        self._token_valido = 0
        self._elo_applicato: Optional[int] = None
        self._reset_richiesto = True
        self._thread = threading.Thread(target=self._ciclo, name="BotScacchi", daemon=True)
        self._thread.start()

    # --- API usata dal gestore della partita (thread principale) ----------
    def nuova_partita(self) -> None:
        """La prossima richiesta farà precedere 'ucinewgame'."""
        self._reset_richiesto = True

    def prepara(self, token: int, elo: int) -> None:
        """Avvia il motore e imposta il livello, senza calcolare mosse."""
        self._richieste.put(Richiesta("prepara", token, elo))

    def richiedi_mossa(self, token: int, mosse_uci: Sequence[str], elo: int,
                       fen: Optional[str] = None) -> None:
        self._token_valido = token
        self._richieste.put(Richiesta("muovi", token, elo, tuple(mosse_uci), fen))

    def invalida(self, token: int) -> None:
        """Scarta le richieste in attesa e interrompe l'eventuale ricerca in corso."""
        self._token_valido = token
        try:
            self.motore.interrompi()
        except Exception:
            pass

    def preleva(self):
        """Restituisce (senza bloccare) tutti i risultati pronti."""
        pronti = []
        while True:
            try:
                pronti.append(self._risultati.get_nowait())
            except queue.Empty:
                return pronti

    def chiudi(self, attendi: bool = True) -> None:
        """Ferma il thread e chiude il motore."""
        def _chiudi():
            self._richieste.put(None)
            try:
                self.motore.interrompi()
            except Exception:
                pass
            self._thread.join(timeout=1.5)
            try:
                self.motore.chiudi()
            except Exception:
                pass
        if attendi:
            _chiudi()
        else:
            threading.Thread(target=_chiudi, daemon=True).start()

    # --- Thread di lavoro --------------------------------------------------
    def _ciclo(self) -> None:
        while True:
            richiesta = self._richieste.get()
            if richiesta is None:
                return
            if richiesta.tipo == "muovi" and richiesta.token != self._token_valido:
                continue                    # richiesta ormai obsoleta: non serve calcolarla
            try:
                self._prepara_motore(richiesta.elo)
                mossa = None
                if richiesta.tipo == "muovi":
                    mossa = self.motore.miglior_mossa(richiesta.mosse_uci, richiesta.fen)
                self._risultati.put(Risultato(
                    richiesta.tipo, richiesta.token, mossa=mossa,
                    intervallo_elo=getattr(self.motore, "intervallo_elo", None)))
            except Exception as exc:        # qualunque problema diventa un risultato d'errore
                self._elo_applicato = None  # se il motore viene riavviato va riconfigurato
                self._reset_richiesto = True
                self._risultati.put(Risultato(richiesta.tipo, richiesta.token, errore=str(exc)))

    def _prepara_motore(self, elo: int) -> None:
        self.motore.avvia()
        if self._reset_richiesto:
            self.motore.nuova_partita()
            self._reset_richiesto = False
        if elo != self._elo_applicato:
            self.motore.imposta_elo(elo)
            self._elo_applicato = elo
