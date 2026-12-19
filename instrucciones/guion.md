# El guion: `guion.yaml`

El video entero sale de `guion.yaml`, en la carpeta del video. El programa lo revisa con las mismas comprobaciones que
se describen aquí; si algo no cumple, te devuelve los avisos para que los corrijas. Mira el guion de ejemplo del
estilo en `trabajo/claude/ejemplo.yaml`: tiene la forma exacta que funciona.

## Forma general

```yaml
# Fuentes de las cifras (una línea por dato: qué dice y de dónde sale)
titulo: "…"            # obligatorio; sin la duración del video
descripcion: |-        # obligatorio; capítulos y créditos los agrega el programa
  …
etiquetas: [ … ]       # obligatorio; 10-20 etiquetas en minúsculas
miniatura:             # obligatorio; ver «Miniatura»
  …
personajes:            # aspecto fijo, en inglés; se escribe {nombre} dentro de los prompts
  ciceron: "a middle-aged clean-shaven Roman man with short gray hair and a white toga with one wide purple stripe"
dibujos:               # en inglés, SIN texto dentro. El nombre va en minúsculas, sin tildes ni espacios
  ciceron: {fondo: verde, p: "Portrait from the waist up of {ciceron}, …, cut off at the waist by the bottom edge"}
  senado:  {fondo: crema, tipo: escena, p: "…"}
largo:
  - {t: "Narración, con los números en letras.", plano: escena, im: senado, titulo: "SALVÓ A *ROMA* @salvó", cap: "Capítulo"}
shorts:
  - {titulo: …, descripcion: …, gancho: "3 A 5 PALABRAS", planos: [ … ]}
```

- No escribas `publicar_en`, `lista` ni `sintetico`: este programa no sube videos.
- `fondo` de cada dibujo: uno de los fondos del estilo (el encargo te dice cuáles hay; también los ves en el ejemplo).
- `tipo: suelto` (por defecto) = una figura recortada. `tipo: escena` = dibujo a todo el ancho; en los shorts se dibuja
  otra vez en vertical.
- Otros campos de un dibujo: `ref` (lista de referencias del estilo), `semilla` (fija una sola), `narrador: true`.
- `"TEXTO @frase"` = el texto sale cuando el narrador dice esa frase. `*palabra*` = color de acento. `en: frase` hace
  lo mismo con piezas.
- Presentador: `quien: true` (pose automática) o `narrador/piensa | senala | duda | explica | alerta | sorpresa`.
- `cap: "Capítulo"` en el plano donde empieza cada capítulo del largo (salen en la descripción).

## Si es solo un short

Cuando el encargo dice «Formato: solo un short», el video es un único short vertical y no hay ningún largo. El guion
lleva solo esto:

```yaml
etiquetas: [ … ]
personajes: …          # si hacen falta
dibujos: …
shorts:                # uno solo
  - {titulo: …, descripcion: …, gancho: "3 A 5 PALABRAS", planos: [ … ]}
```

- No escribas `largo`, `miniatura`, ni `titulo` o `descripcion` fuera del short: el título y la descripción son los del
  short.
- No invites a ver un largo: sin `{LARGO}`, sin `refiere_largo` y sin «mira el video completo».
- Vale todo lo demás que se pide de los shorts: el gancho, el misterio que se responde en la penúltima frase y el bucle
  con la primera. Del guion de ejemplo, mira la parte de `shorts`.

## Tipos de plano

| plano | campos |
|---|---|
| escena | `im`, `mover: acercar/alejar/izq/der/fijo`, `foco: [x,y]`, `temblor: frase` |
| versus | `izq`, `der`: `{im, cifra, rotulo, peso, en}` |
| retrato | `im`, `nombre`, `dato`, `lado: izq`, `detras` (escena de fondo) |
| idea | `im`, `pregunta: frase` (nube de pensamiento) |
| medida | `im`, `metros`, `cifra`, `eje: alto`, `comparar: {im, metros, rotulo}` (a escala real) |
| cuenta | `a`, `de`, `en`, `texto`, `prefijo`, `sufijo`, `sin_puntos` (años), `im`, `repite` (N copias) |
| fichas | `fichas: ["626", "717 @frase"]`, `tachar` o `marcar: frase`, `im` (escena detrás) |
| mapa | `centro: [lon,lat]`, `ancho` (grados), `hacia`, `zoom`, `zonas: [{paises: […] o poligono, color, en, rotulo, rotulo_en}]`, `puntos: [{en: [lon,lat], nombre, grande}]`, `flechas: [{de, a, en}]`, `rios`, `fronteras` (solo las de hoy) |
| linea | `desde`, `hasta`, `eventos: [{v, texto, im, fin}]`, `tramo: {de, a, texto, en}`; antes de Cristo = negativo |
| balanza | `izq`, `der`: `{im, rotulo, en}`, `gana: izq/der/igual` |
| archivo | `archivo: "File:… (Commons)"`, `recorte`, `pie` (imagen real enmarcada; el crédito va solo a la descripción) |
| cita | `cita`, `autor`, `im` |
| suma | `piezas: [{im, rotulo, cifra, en}, "+", {…}, "=", {…}]` |
| barras | `barras: [{valor, rotulo, texto, en}]` |
| lista | `puntos`, `desde` |
| libre | solo título y `capas` |

Campos obligatorios: escena, retrato, idea → `im`; medida → `im`, `metros`, `cifra`; cuenta → `a`; versus y
balanza → `izq`, `der`; fichas → `fichas`; mapa → `centro`, `ancho`; linea → `desde`, `hasta`, `eventos`;
archivo → `archivo`; cita → `cita`; suma → `piezas`; barras → `barras`; lista → `puntos`.

En cualquier plano: `titulo` (uno o varios), `titulo_abajo`, `tam`, `fondo`, `sello: {texto, x, y}`, `nota` (la fuente
del dato), `tachar: {en, x, y}`, `circulo: {en, x, y, r}`, `flecha: {de, a, en}`, `dice: {texto, x, y, cola}`,
`capas: [{im, x, y, ancho, alto, entra, mueve, en}]`, `sonido: "hierro @frase"` y `misterio`. Posiciones de 0 a 1.
Sonidos: aire, golpe, pop, tic, hierro, monedas, campana, crujido, rodar, agua, viento, multitud, trueno, fuego.

Los planos `archivo` usan imágenes reales de Wikimedia Commons: solo dominio público, CC0 o CC BY. Pon el nombre exacto
del archivo (`File:…`) después de comprobar en internet que existe y su licencia. Úsalos en ~1 de cada 3 planos cuando
aporten (un documento, un retrato de época, un lugar real); si no aportan, mejor un dibujo.

## Misterio

Cada video plantea al principio UNA pregunta concreta y la responde al final. Nunca se dice que hay que esperar (ver
las reglas comunes). Se marca en el plano:

- `misterio: abre` (uno solo), `misterio: recuerda` y `misterio: responde` (uno solo).
- **Largo:** `abre` antes de los 35 s, con la pregunta en pantalla (`titulo` con «?», p. ej. «¿QUÉ HIZO CAER LA
  CIUDAD? @frase»). Al menos 2 `recuerda` en el medio, que la nombren sin cerrarla («y aun así, tampoco fue eso lo
  que la hizo caer»); conviene repetir el mismo título. `responde` en el último 20 %. La respuesta debe sorprender y
  no poder adivinarse al principio.
- **Short:** `abre` en los primeros 8 s (la 1.ª o 2.ª frase); `responde` = la penúltima frase, justo antes del bucle
  con la primera. La pregunta para comentar va en la descripción.

## Lo que revisa el programa (cúmplelo desde el principio)

**Largo**
- Las palabras de la narración dentro del rango que pide el encargo (el ritmo real es de unas 145 palabras por minuto).
- Ningún plano de más de 17 palabras (parte la frase en dos) y de media 3–4,8 s por plano.
- Como mucho un 30 % de planos sin texto ni marca: que el dibujo EXPLIQUE la frase.
- Apertura en frío: el primer plano ya está en plena acción, sin saludos ni presentación.

**Cada short** (es otro video, vertical, de 40–55 s)
- 14–24 planos y 80–130 palabras en total.
- La 1.ª frase cuenta TODO el contraste en 9–20 palabras; el 1.er plano lleva ≤ 7 palabras (≤ 2 s) y la frase sigue en
  el 2.º. Nada de «Hay una…» ni «¿Sabías…?».
- La 2.ª frase sube la tensión: nunca solo un nombre, una fecha o un lugar («Se llamaba…», «Era el año…»).
- La penúltima frase responde el misterio y la última hace bucle con la primera. La última nunca pide suscribirse ni
  ver el video completo.
- `gancho`: el texto del primer fotograma, de 3 a 5 palabras.
- La `descripcion` lleva una pregunta para comentar. Si el short invita a ver el largo, pon `{LARGO}` en la
  descripción y `refiere_largo: true`.

**Títulos:** sin nombres propios que nadie conoce (mejor lo que hizo la persona que su nombre), sin la duración y con
la palabra fuerte en MAYÚSCULAS como en el ejemplo.

## Reglas que funcionaron

1. Un plano cada 3–4,8 s en el largo y cada 2–3 s en los shorts. Corte seco.
2. La imagen **explica** la frase: si se habla de ocho metros, se miden; si son dos bandos, se enfrentan.
3. Cada cifra lleva su fuente en un comentario del guion, y en `nota` si es discutida.
4. La gente que toca algo raro va mejor como dibujo aparte (`capas`).
5. En los prompts, nunca nombres de personas reales de hoy ni de artistas.
6. Varía de plantilla: no repitas la misma tres veces seguidas.
7. Los números se escriben en letras en la narración (la voz los lee mejor).

## Prompts de los dibujos: lo que falló y cómo se arregló

- Casas y objetos a los que les salen brazos: «Architecture drawing of …, empty scene without people, without faces,
  without arms, without legs».
- «villain» le puso corona a un conspirador: describe a la persona (pelo, barba, ropa, «bare head»), no su papel.
- «aplastado bajo los sacos» lo dibujaba delante: pide posturas simples (lleva la montaña de sacos en la espalda).
- Objeto importante en la mano: di «big»; si no, sale minúsculo.
- Nunca personas montadas a caballo en la miniatura: el modelo funde persona y animal. De pie, «full body, human».
- Sin texto dentro del dibujo: los rótulos los pone el programa.

## Miniatura

```yaml
miniatura:
  texto: ["7.000", "VS 80.000"]      # 1 o 2 líneas cortas, grandes
  acento: "LA ÚLTIMA NOCHE"          # una franja de pocas palabras
  fondo: "…"                         # escena en inglés, sin texto
  personajes: ["…, full body, human", "…"]   # 1 o 2, en inglés
  principal: 1
```

El programa dibuja 3 variantes; después se elige la mejor. Ninguna palabra de la miniatura repite el título.
