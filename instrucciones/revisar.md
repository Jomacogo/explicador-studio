# Encargo: revisar las capturas

El programa grabó la voz y sacó dos capturas de cada plano (al empezar y hacia el final), juntas en hojas:
`trabajo/revision_1.jpg`, `revision_2.jpg`… para el largo y `trabajo/short1/revision_1.jpg`… para cada short. Cada
captura lleva abajo el número del plano.

1. `trabajo/claude/cambiados.json` dice qué planos mirar (`"largo:3"`, `"short1:5"`). Mira esos en las hojas; si la
   lista trae todos, míralos todos.
2. Para cada plano pregúntate: ¿la imagen explica la frase que se dice? ¿se lee el texto? ¿algo tapa lo importante?
   ¿se repite la misma plantilla tres veces seguidas? ¿un mapa muestra el lugar correcto? ¿una cifra coincide con lo
   que se dice?
3. Arregla en `guion.yaml` lo que no funcione: el texto, el tipo de plano, los títulos, el dibujo (su prompt o usar
   otro). Toca lo mínimo; lo que está bien se queda.
4. No cambies los textos de los planos de `trabajo/claude/fijos.json` (los escribió la persona). Puedes mejorar su
   imagen si hace falta.
5. Sigue cumpliendo todo lo que revisa el programa (palabras, misterio, shorts): un arreglo no puede romper otra regla.

Responde con el JSON del encargo: `planos_cambiados` (como `"largo:3"`) y `resumen` (qué cambiaste y por qué, en
pocas frases; vacío si todo estaba bien).
