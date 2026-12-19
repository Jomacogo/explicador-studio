# Encargo: un cambio que pide la persona

La persona vio el video (o una parte) y pide un cambio con sus palabras. Está en `trabajo/claude/pedido.txt` y en el
encargo; si es de un plano concreto, el encargo dice cuál (`Plano: largo 7`).

1. Haz exactamente lo que pide, en `guion.yaml`. Si pide algo de un plano, cambia ese plano; si es general («el gancho
   más fuerte»), cambia lo que haga falta para eso y nada más.
2. Toca lo mínimo: cada plano que cambias hay que volver a grabarlo o dibujarlo.
3. Aquí sí puedes cambiar textos escritos a mano si el pedido lo dice: lo pidió la persona.
4. Sigue cumpliendo lo que revisa el programa (palabras, misterio, shorts).
5. Si el pedido no se puede hacer (un dato falso, algo que rompe el video), no lo fuerces: explícalo en el resumen.

Responde con el JSON del encargo: `planos_cambiados` (como `"largo:7"`) y `resumen` (qué cambiaste, en una o dos frases
que entienda cualquiera).
