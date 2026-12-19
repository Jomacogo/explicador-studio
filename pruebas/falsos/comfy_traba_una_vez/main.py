"""ComfyUI de mentira que se traba al arrancar la primera vez (como pasó en la prueba real) y responde la segunda."""
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

marca = Path(os.environ["COMFY_FALSO_MARCA"])
print("cargando nodos")  # sin flush: si la salida no va sin búfer, esta línea se pierde al cerrarlo
if not marca.exists():
    marca.write_text("1")
    time.sleep(120)
    sys.exit(0)


class Manejador(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Manejador).serve_forever()
