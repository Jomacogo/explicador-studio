# Explicador Studio

Haz videos explicativos en tu propio PC: tú pones el tema y el programa escribe el guion con Claude, hace los dibujos,
narra con una voz natural y monta el video largo, los shorts y la miniatura. Es gratis y de código abierto.

![Crear un video](docs/fotos/crear.png)

## Qué corre en tu PC y qué usa internet

**En tu PC, sin enviar nada:** los dibujos (FLUX.2 klein), la voz (Qwen3-TTS), la revisión de la voz (Whisper), los
mapas, la música, el montaje y la ventana del programa. Tus videos se quedan en tu disco.

**Usa internet:**

- **Claude**, con tu propia cuenta. Escribe el guion, escoge los dibujos y revisa las capturas. Recibe el tema, el guion
  y las imágenes del video en el que trabaja. También puedes hacer un video sin Claude, con un guion tuyo.
- **Las fotos de archivo** de Wikimedia Commons, cuando el guion las pide. Se apagan en Ajustes.
- **Instalar**: el programa, los motores y los modelos se bajan una sola vez.

El programa no tiene telemetría, no pide claves y no sube videos a ningún lado: los subes tú.

## Requisitos

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10/11 de 64 bits (Windows 11 con AMD) | Windows 11 |
| Tarjeta gráfica | NVIDIA GTX 16 o RTX 20 en adelante con 4 GB, o una AMD compatible | NVIDIA con 8 GB o más |
| Memoria RAM | 16 GB | 16 GB o más |
| Disco | 30 GB libres | 60 GB libres, en un SSD |
| Claude | Claude Code con un plan de Claude (solo para lo automático) | |

El programa mira tu tarjeta y te recomienda un nivel. Puedes cambiarlo en Ajustes:

| Memoria de la tarjeta | Dibujos | Voz | Estado |
|---|---|---|---|
| 8 GB o más, NVIDIA | Completa | Grande | Probado en una RTX 4060 Ti de 8 GB |
| 6 o 7 GB, NVIDIA | Media: el mismo modelo, comprimido | Pequeña | Funcionó limitando a 6 GB esa misma RTX 4060 Ti; **sin probar** en una tarjeta de 6 GB |
| 4 o 5 GB, NVIDIA | Liviana: más comprimido, una opción por dibujo y hasta 15 dibujos por video | Pequeña | Funcionó limitando a 4 GB esa misma RTX 4060 Ti; **sin probar** en una tarjeta de 4 GB |
| AMD (RX 9000 y las RX 7000 que soporta ROCm) | Según su memoria | Según su memoria | **sin probar** |

Todavía no funciona sin tarjeta gráfica, con gráficos integrados, con tarjetas Intel ni en Mac.

## Instalar

Abre PowerShell (búscalo en el menú Inicio), pega esto y dale Enter:

```powershell
irm https://raw.githubusercontent.com/Jomacogo/explicador-studio/main/instalar.ps1 | iex
```

No pide permisos de administrador. Si quieres leer antes lo que hace, está en [instalar.ps1](instalar.ps1):

1. Revisa tu Windows y el espacio libre.
2. Baja el programa a `%LOCALAPPDATA%\ExplicadorStudio`.
3. Le pone su propio Python con [uv](https://docs.astral.sh/uv/), sin tocar el que tengas.
4. Baja ffmpeg y un Chromium para el montaje, e instala Claude Code si no lo tienes.
5. Crea los accesos directos del escritorio y del menú Inicio, y abre el programa.

¿Poco espacio en C:? Antes del comando escribe dónde lo quieres:

```powershell
$env:EXPLICADOR_INSTALAR_EN = 'D:\ExplicadorStudio'
```

## Volver a abrirlo

El comando es solo para instalar. Después, ábrelo como cualquier programa:

- **En el escritorio:** doble clic en «Explicador Studio».
- **En el menú Inicio:** escribe «Explicador Studio» y dale Enter.

Si cierras la ventana mientras hace un video, el trabajo sigue: ábrelo otra vez y vuelves a verlo. Para apagarlo del todo
usa «Salir», abajo a la izquierda.

¿Borraste los accesos directos? Corre otra vez el comando de instalar: los vuelve a crear y conserva los modelos y los
videos. Si lo tenías en otra unidad, escribe antes la línea de `EXPLICADOR_INSTALAR_EN`.

**Para actualizar**, ciérralo con «Salir» y corre el mismo comando. También conserva los modelos y los videos.

## La primera vez

En **Componentes** ves tu tarjeta, el nivel recomendado y lo que falta. Dale a «Instalar» en el motor de dibujo y en el de
voz; son varios GB, y si se corta la descarga sigue donde iba. Si ya usas ComfyUI con FLUX.2 klein, escoge «Ya tengo los
modelos» y señala su carpeta: solo los lee.

Ahí mismo inicias sesión en Claude con tu cuenta.

![Componentes](docs/fotos/componentes.png)

## Hacer un video

**Con Claude.** Escribe un tema, o deja que Claude lo escoja, y dale a «Hacer el video con Claude». Él escribe el
guion, escoge los dibujos, revisa las capturas y corrige lo que ve mal. Al final puedes pedirle cambios con tus palabras.

![Claude haciendo un video](docs/fotos/con-claude.png)

**Paso a paso.** Pega tu guion o parte del ejemplo de cada estilo, escoge tú los dibujos, escucha la voz y monta.

![Elegir los dibujos](docs/fotos/dibujos.png)

Tú decides qué sale, según tu cuota de Claude y tu equipo:

- un video largo con 0 a 3 shorts;
- solo un short;
- shorts nuevos sacados de un largo que ya terminaste, desde la Biblioteca.

Trae dos estilos: **Fronteras** (historia y mapas) y **Código** (ideas y filosofía).

## Biblioteca

Todos tus videos en un solo lugar, sin buscar carpetas: se ven ahí mismo, con botones para abrir cada uno o su carpeta,
y con el título, la descripción y las etiquetas listos para copiar en YouTube.

![Biblioteca](docs/fotos/biblioteca.png)

## Cuánto tarda

Tiempos **aproximados**, medidos el 18 de diciembre de 2026 en un PC con RTX 4060 Ti de 8 GB y 16 GB de RAM. En Media y
Liviana se limitó la memoria de esa misma tarjeta; con una tarjeta menos potente tardará más.

| | Completa | Media | Liviana |
|---|---|---|---|
| Muestra de 1 minuto + 1 short | unos 35 min | unos 35 min | unos 30 min |
| Solo un short | unos 25 min | — | — |
| Sacar un short de un largo ya hecho | unos 12 min | — | — |
| Video de 7–8 minutos + 2 shorts (estimado, sin medir) | 1 h 40 min | 2 h 5 min | 1 h 45 min |

Tu PC hace casi todo el trabajo: puedes dejarlo corriendo y volver cuando termine. Antes de empezar, el programa te dice
cuánto calcula para tu equipo. Ve mejor con otros programas cerrados, sobre todo si tienes 16 GB de RAM.

## Ajustes y desinstalar

En **Ajustes** cambias la voz, la calidad de los dibujos, lo que se propone en cada video nuevo y las fotos de archivo.

![Ajustes](docs/fotos/ajustes.png)

«Desinstalar» borra el programa, los motores, los modelos que bajó y los accesos directos. **Tus videos no se tocan.**

## Preguntas frecuentes

**¿Es seguro pegar un comando con `irm … | iex`?** Ese comando baja un texto y lo ejecuta, así que hazlo solo con páginas
en las que confíes. Aquí puedes leer antes [instalar.ps1](instalar.ps1) y todo el código. Si tu antivirus lo bloquea,
descarga ese archivo y córrelo tú:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

**¿Mis videos se suben a algún lado?** No. Se guardan en `Videos\Explicador Studio` y los subes tú. Si tu carpeta Videos
está dentro de OneDrive, OneDrive sí la copia a su nube: quítala en la configuración de OneDrive si no lo quieres.

**¿Cuánto gasta de Claude?** Usa la cuota de tu plan, no una clave de pago por uso. Si se acaba, el trabajo queda en
pausa y sigue solo cuando vuelve, con el programa abierto.

**¿Funciona con AMD?** Está preparado para las tarjetas que AMD soporta con ROCm en Windows 11, pero está **sin probar**.
Si tienes una, cuéntame cómo te fue en [Issues](https://github.com/Jomacogo/explicador-studio/issues).

**¿Puedo usar los videos en mi canal?** Sí. Revisa siempre los datos del guion antes de publicar: Claude busca fuentes,
pero se puede equivocar. Si el video lleva fotos de Wikimedia Commons, deja los créditos que el programa pone en la
descripción.

## Créditos y licencia

Hecho por José M. Correa (Jomacogo).

El código tiene licencia [MIT](LICENSE). Los modelos y programas de terceros tienen la suya: están en
[AVISOS.md](AVISOS.md).
