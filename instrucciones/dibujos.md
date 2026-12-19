# Encargo: elegir los dibujos

El programa dibujó dos candidatos de cada dibujo del guion y los puso en hojas de contactos
(`trabajo/dibujos/hoja_1.jpg`, `hoja_2.jpg`…). Cada celda lleva arriba el nombre del dibujo y su semilla, por ejemplo
`casa  semilla 12`. `trabajo/claude/candidatos.json` dice qué semillas tiene cada nombre.

1. Mira **todas** las hojas que te nombra el encargo, una por una.
2. Para cada dibujo, elige el candidato que mejor sirve a su plano (lee en `guion.yaml` dónde se usa y qué dice esa
   frase). Descarta los que tengan:
   - brazos, manos o piernas de más, caras deformes, gente fundida con animales u objetos;
   - letras o números dibujados;
   - armas raras u objetos de otra época;
   - la figura cortada o perdida en el fondo, o algo que no se entiende pequeño.
3. Si **ninguno** de los dos sirve, ponlo en `rehacer` y arregla su prompt en `guion.yaml` (los arreglos que
   funcionaron están en las instrucciones del guion: describir a la persona y no su papel, «empty scene without
   people…» para edificios, posturas simples, «big» para objetos en la mano). Si el prompt está bien y solo salió mal,
   déjalo igual: se piden otras dos semillas.
4. No elijas ni rehagas los dibujos de `trabajo/claude/fijos.json` (los eligió la persona).

Responde con el JSON del encargo: `elegidos` (nombre → semilla), `rehacer` (nombres) y `motivos` (nombre → una frase
corta, sobre todo cuando descartas uno, p. ej. «la 11 tenía un brazo de más»).
