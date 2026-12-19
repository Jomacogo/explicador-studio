"""ComfyUI de mentira que anota si tiene consola y si se ve, y luego responde.

Sin consola (DETACHED_PROCESS), cada programa de consola que abra ComfyUI saca su propia ventana negra; con una
consola oculta (CREATE_NO_WINDOW), sus hijos la heredan y no se ve nada.
"""
import ctypes
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
hwnd = k32.GetConsoleWindow()  # con CREATE_NO_WINDOW hay consola pero sin ventana: GetConsoleCP dice si la hay
Path(os.environ["COMFY_FALSO_MARCA"]).write_text(
    json.dumps({"consola": k32.GetConsoleCP() != 0, "visible": bool(hwnd and u32.IsWindowVisible(hwnd))}), "utf-8")


class Manejador(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Manejador).serve_forever()
