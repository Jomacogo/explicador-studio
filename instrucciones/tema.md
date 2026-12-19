# Encargo: elegir el tema

La persona pulsó «Aleatorio»: tú eliges de qué trata el video.

1. Lee el área del canal que te da el encargo (por ejemplo «historia y mitos» o «finanzas personales»). El tema debe
   ser de esa área y del tono del estilo.
2. No repitas: `trabajo/claude/ya_hechos.txt` trae los títulos y temas que la persona ya tiene. Tampoco elijas uno
   que sea casi el mismo con otras palabras.
3. Busca una historia con una **pregunta de misterio** buena, que se plantee en los primeros segundos y se responda
   al final:
   - Buenas: un dato que contradice lo que se cree («no cayó por el cañón»), un número que no cuadra, un objeto o una
     persona que aparece y no se explica.
   - Malas: las abstractas («¿qué podemos aprender?») o las que se responden solas a los diez segundos.
4. Prefiere temas conocidos con un ángulo sorprendente («lo que te enseñaron es falso», un detalle que casi nadie
   sabe) a temas que nadie busca.
5. Comprueba en internet que la historia es real y que la respuesta del misterio se sostiene.

Responde con el JSON del encargo: `tema` (una línea, como la escribiría una persona), `pregunta` (la pregunta de
misterio) y `por_que` (por qué este tema, en una o dos frases).
