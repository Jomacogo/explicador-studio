"""Baja modelos de Hugging Face. Corre en el entorno del motor de voz (ahí está huggingface_hub).

  <motores/voz/.venv>/python bajar_modelos.py '[["Qwen/Qwen3-TTS-…", "<revisión>"], …]'

La carpeta es la de HF_HOME. Si se cortó antes, sigue donde quedó.
"""
import json
import os
import sys
from pathlib import Path

from huggingface_hub import snapshot_download


def main():
    for repo, revision in json.loads(sys.argv[1]):
        snapshot_download(repo, revision=revision)
        # «main» apunta a lo que se bajó: así se carga sin internet y siempre la misma versión
        ref = Path(os.environ["HF_HOME"]) / "hub" / ("models--" + repo.replace("/", "--")) / "refs" / "main"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text(revision)


if __name__ == "__main__":
    main()
