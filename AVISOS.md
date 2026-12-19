# Avisos de terceros

El código de Explicador Studio tiene licencia MIT (ver [LICENSE](LICENSE)). Además usa estas piezas, cada una con su
propia licencia.

## Vienen en este repositorio

| Pieza | Para qué | Licencia |
|---|---|---|
| Oswald, Lilita One, Anton, Montserrat | letras de los estilos | SIL OFL 1.1 (el texto está junto a las letras, en `estilos/*/fonts/OFL.txt`) |
| [Natural Earth](https://www.naturalearthdata.com/) | mapas | dominio público |
| Voces de muestra de los dos estilos | la voz que imita el narrador | creadas para este programa con Qwen3-TTS a partir de una descripción; no son la voz de nadie |
| Dibujos de referencia de los dos estilos | el trazo que siguen los dibujos | de videos de José M. Correa, MIT como el resto |
| [Svelte](https://svelte.dev/) | pantallas del programa | MIT |

La música y los efectos de sonido se generan con código: no hay grabaciones de terceros.

## Se bajan al instalar

No vienen aquí: cada una se baja de su página oficial, sin cambios.

| Pieza | Para qué | Licencia |
|---|---|---|
| [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8) de Black Forest Labs, y sus versiones [GGUF](https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF) de Unsloth | dibujos | Apache 2.0 |
| [Codificador y VAE de FLUX.2](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) de Comfy-Org, y [Qwen3 4B en GGUF](https://huggingface.co/unsloth/Qwen3-4B-GGUF) | dibujos | Apache 2.0 |
| [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) de Alibaba (1.7B y 0.6B) | voz | Apache 2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) y su modelo `small` | revisa la voz | MIT |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | corre el modelo de dibujo; es un programa aparte, sin modificar, al que se le habla por su API | GPL-3.0 |
| [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | carga los modelos comprimidos | Apache 2.0 |
| [PyTorch](https://pytorch.org/) | corre los modelos en la tarjeta | BSD de 3 cláusulas |
| [ROCm](https://repo.radeon.com/rocm/windows/) de AMD (solo con tarjetas AMD) | corre los modelos en la tarjeta | la de AMD en cada paquete |
| [ffmpeg](https://www.gyan.dev/ffmpeg/builds/), versión «essentials» de gyan.dev | arma los videos; es un programa aparte | GPL-3.0 |
| [Playwright](https://playwright.dev/) y Chromium | dibuja cada cuadro del montaje | Apache 2.0 y BSD |
| [uv](https://docs.astral.sh/uv/) y Python | instala y corre el programa | MIT o Apache 2.0, y PSF |
| Las demás bibliotecas de Python | están en [pyproject.toml](pyproject.toml) y en `motores/` | la de cada una |

## Servicios

- **[Claude Code](https://claude.com/claude-code)** de Anthropic. Se usa con tu cuenta y bajo las condiciones de
  Anthropic. No viene incluido ni es parte de este proyecto.
- **[Wikimedia Commons](https://commons.wikimedia.org/)**. Solo se usan fotos de dominio público, CC0 o CC BY. Cada foto
  conserva su licencia, y el crédito queda en la descripción del video: no lo quites.

Este proyecto no está afiliado a ninguna de estas empresas. Las marcas son de sus dueños.
