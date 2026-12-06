"""
main.py - Punto di ingresso
===========================
Avvio:  python main.py
Richiede solo Python 3.7+ con Tkinter (incluso nell'installazione standard).
"""

import tkinter as tk

from gui import InterfacciaScacchi


def main() -> None:
    root = tk.Tk()
    root.resizable(False, False)
    InterfacciaScacchi(root)
    root.mainloop()


if __name__ == "__main__":
    main()
