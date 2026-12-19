"""Ventana de Windows para elegir una carpeta. Corre en su propio proceso: `python -m app.dialogo`.

Escribe la ruta elegida en la salida (nada si la persona cancela).
"""
import sys


def main() -> int:
    import tkinter
    from tkinter import filedialog
    raiz = tkinter.Tk()
    raiz.withdraw()
    raiz.attributes("-topmost", True)   # si no, queda escondida detrás de la ventana del programa
    ruta = filedialog.askdirectory(parent=raiz, title="Elige la carpeta donde ya tienes los modelos", mustexist=True)
    raiz.destroy()
    if ruta:
        sys.stdout.buffer.write(ruta.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
