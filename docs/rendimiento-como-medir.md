# Cómo medir el rendimiento

`tools/rendimiento/medir.py` mide varias variantes del pack en Horizon **con el juego abierto una sola vez**: monta
cada variante como una carpeta de pack completa, cambia de una a otra con la recarga en caliente, recorre escenas
fijas y mide ventanas cortas alternadas. Da la mediana, la dispersión y si la diferencia supera el ruido, el desglose
por pasada y el estado de la GPU en cada ventana. Sustituye a `bench3.sh` y `ablacion.sh` (que siguen en
`tools/rendimiento/` por si hace falta repetir una medida antigua tal cual) y al `medir.sh` de las medidas de
Horizon. Los resultados (`docs/rendimiento.md`) siguen yendo a mano a ese documento.

## Órdenes

```sh
# Dos variantes del pack con el cliente de vulpe-pruebas (por defecto: las cuatro escenas, 6 × 5 s por variante)
tools/rendimiento/medir.py corrida --etiqueta sin-volumen \
    --variante actual --variante sin-volumen:OPC_DEPURACION_QUITAR=1u

# Dos packs enteros con un Horizon compilado a mano
tools/rendimiento/medir.py corrida --etiqueta p1b --juego ../trabajo/horizon-medidas/bin/todas/horizon-client \
    --variante base=../trabajo/horizon-medidas/packs/base --variante p1b=../trabajo/horizon-medidas/packs/p1b \
    --escenas bosque,cristal

# Comparar dos corridas (la variante de cada una; por defecto la primera)
tools/rendimiento/medir.py diferencia CORRIDA_A CORRIDA_B --var-a base --var-b base
```

- `--plan` enseña el orden de las ventanas y el tiempo estimado sin abrir nada.
- `--variantes archivo.toml` en vez de `--variante`, para lo que no cabe en una línea (ver §Variantes).
- `--perfil 5` añade por escena y variante una captura `profile --gpu=detail` de 5 s (`perfiles/*.hzperf`), para
  `horizon-perf export --perfetto` (no hay `horizon-perf` compilado en el equipo: hay que construirlo en el árbol de
  Horizon con `cargo build --profile fast -p horizon-perf`, en su propio grupo de memoria y con el juego cerrado).
- `--ajuste CLAVE=VALOR` cambia un ajuste más encima de los del dueño (`graficos:CLAVE`/`options:CLAVE` si la clave
  es nueva). `--sin-detalle`, `--sin-capturas`, `--rondas`, `--segundos`, `--calentamiento`.
- Pruebas de lo que no necesita el juego: `python3 -m unittest discover -s tools/rendimiento/pruebas`.

## Qué sale

En `../trabajo/horizon-medidas/corridas/<fecha>-<etiqueta>/`: `informe.md` (la tabla), `corrida.json` (todo: cada
ventana con sus fotogramas crudos, el desglose, los eventos de recarga, los ajustes escritos y los que el juego dice
usar), `gpu.csv` (nvidia-smi cada 0,5 s), `capturas/<escena>-<variante>.png` (para ver que la variante es la que se
cree), `juego.log` y `variantes/` (las carpetas montadas, para repetir o revisar). `medir.py informe CORRIDA` rehace el
`informe.md` desde el JSON.

La tabla da por escena y variante la **mediana** de las ventanas válidas, su **IQR**, el número de ventanas, la
diferencia con la primera variante y su intervalo al 95 %, el veredicto (`más lento`, `más rápido`, `dentro del
ruido`) y lo **sin atribuir** (GPU media menos la suma de las pasadas con tiempo). Debajo, el reloj, la potencia, la
temperatura y los motivos de freno de la GPU, y el desglose por pasada de `gpu-passes detail`.

## Método

### Cómo se abre el juego

- Con `--juego RUTA`, carpeta de juego propia: `../trabajo/horizon-medidas/juego/` (`--carpeta-juego`), con el mundo
  `VulpePrueba` copiado de `../trabajo/horizon-medidas/saves/`. Se lanza con `--game-dir` y `--home` apuntando a ella
  y `HORIZON_HOME` igual, así que ni la instancia del dueño ni `vulpe-pruebas` se tocan (antes, con `--game` y
  `--resources`, el juego usaba la carpeta desde la que se lanzaba y creaba allí ajustes por defecto).
- `--juego instancia` (por defecto) usa el cliente de la versión de `vulpe-pruebas` (`instances.json` del lanzador)
  con sus mods y su mundo; `--juego RUTA` un binario compilado, con la carpeta de juego propia y sin mods salvo
  `--mods` (copia `horizon-mods.txt`, `horizon-native-mods/` y `config/` de la instancia) (un mod nativo de otra versión sale como «Missing mods»). Si al abrir la pantalla
  no es `playing`, se cierra sin pulsar nada.
- **Cliente de la instancia:** un cliente de una versión instalada por el lanzador ya no arranca directo
  (`horizon-ctl launch --game …` sale con «cannot acquire launcher cache leases»). Con `--juego instancia` se abre con
  `horizon-launcher play --instance vulpe-pruebas --arg --player-dir --arg <carpeta> --arg --home --arg <carpeta>
  --arg --control-socket --arg $XDG_RUNTIME_DIR/vulpe-medir.sock`: la instancia es la carpeta del juego (sus mundos,
  mods y cachés) y la nuestra la del jugador (`options.txt`, `horizon-graphics.txt`, logs), así que sus ajustes no se
  tocan. El lanzador se busca en `HORIZON_LAUNCHER` o en el `Exec` de su entrada del menú. Sin `HORIZON_HOME` para el
  lanzador: con él no encuentra la instancia.
- El pack que ve el juego es `corridas/<…>/pack` (`HORIZON_SHADER_PACK`).

### Ajustes

Se copian los `options.txt` y `horizon-graphics.txt` de `vulpe-pruebas` (los del dueño) antes de cada corrida y se
fija encima: `enableVsync:false`, `pauseOnLostFocus:false`, `inactivityFpsLimit:"minimized"`, `resolutionScale:100`,
`dynamicResolution:false`. El resto (distancia 8, `maxFps:150`, `framePacing:efficient`, `presentMode:auto`, culling
de GPU, LOD 32…) queda como lo tiene el dueño. El informe dice lo escrito y lo que el juego dice usar al abrir
(`options-get` y `status.renderer`: modo de presentación, escala, resolución dinámica, tamaño de la ventana).

### Escenas

`medicion/escenas.py`: **bosque** (170,5 90 166,5, mirando 0/10), **lluvia** (lo mismo con `weather rain`, 20 s de
espera la primera vez), **cristal** (pared flotante de `glass` y `glass_pane` de 41×41 a 10 bloques, terreno detrás),
**cueva** (sala de menas a y −40). Todas a las 6000. Al abrir se congela el mundo con las reglas de 26.3
(`advance_time`, `advance_weather`, `spawn_mobs` a `false`) y se matan las entidades. **Ojo:** el `medir.sh` anterior
usaba `doDaylightCycle`, `doWeatherCycle` y `doMobSpawning`, que en 26.3 ya no existen y fallaban en silencio: la hora
avanzaba durante sus medidas. Antes de cada ventana se reafirman hora, tiempo, posición y mirada, se espera a que no
quede ningún chunk pendiente (dos lecturas seguidas) y se calienta 3 s.

### Variantes

Una variante es el pack base (por defecto `build/vulpe`, montado con `tools/montar.sh`), otro pack entero, archivos
sustituidos o constantes `OPC_*` cambiadas. Cada una se copia entera (los enlaces se resuelven) a
`corridas/<…>/variantes/<nombre>/`. Formato del archivo (rutas relativas a él):

```toml
base = "../../build/vulpe"
[[variante]]
nombre = "actual"
[[variante]]
nombre = "sin-sombras"
opc = { OPC_DEPURACION_QUITAR = "128u" }
[[variante]]
nombre = "otro-manifiesto"
archivos = { "horizon-shaders.toml" = "mi-manifiesto.toml" }
relanzar = false   # true: cambiar a ella o desde ella abre un juego nuevo
```

El juego ve siempre `corridas/<…>/pack`, una carpeta real. Cambiar de variante es copiarla entera a `pack.nuevo` (con
fechas nuevas) e intercambiar las dos carpetas de golpe (`renameat2` con `RENAME_EXCHANGE`): el juego, que mira el
pack dos veces por segundo, nunca ve un pack a medio copiar ni una carpeta que falta. Las fechas nuevas importan: el
juego decide si recargar por una huella de nombres, tamaños y fechas (`fingerprint`, `native_shaders.rs:358`), y dos
variantes iguales copiadas conservando la fecha (la prueba A contra A) no recargaban y acababan relanzando. La herramienta espera la línea `shader pack … in N ms` del log; si sale
`refused`, la variante no vale y la corrida se corta; si en 90 s no recarga, **relanza el juego** con esa variante y
lo anota (`relanzar` en los eventos). El primer montaje de una variante nueva tarda ~8–9 s (compilar); volver a una
ya vista, ~2,4 s (caché de pipelines). Un cambio de manifiesto (`[ray_tracing]`, `coverage`) también recarga en
caliente; la validación de abajo comprueba que da lo mismo que abrir el juego con él.

### Orden de las ventanas

Por escena, `rondas` bloques con todas las variantes, uno al derecho y el siguiente al revés: A B B A A B… (con tres,
A B C C B A…). Cada variante queda a los dos lados de las otras, así la deriva (calor, el juego asentándose) se
reparte en vez de leerse como diferencia, y cada cambio de variante sirve para dos ventanas. La escena siguiente
empieza por la variante con la que acabó la anterior. Al llegar a cada escena (y tras cada relanzamiento) se mide una
ventana que se tira: la primera salía ~0,4 ms más lenta, y como siempre es de la misma variante sesgaría la
comparación.

### Estadística

La medida de cada ventana es la **GPU media por fotograma** de `bench SEGUNDOS raw` (consultas de tiempo de la GPU;
los fps no sirven, van topados por `maxFps` y el ritmo). Se resume con mediana e IQR (cuartiles con interpolación
lineal). La diferencia es la de medianas, B − A, con un intervalo de bootstrap al 95 % (4000 remuestreos, semilla
fija: el mismo JSON da el mismo informe). Es «dentro del ruido» si el intervalo contiene el 0. Con 6 ventanas por
lado el intervalo es grueso a propósito: mejor decir «no se distingue» que inventar una diferencia.

### Fotogramas que alternan

Con el pack, el tiempo de GPU por fotograma **alterna** uno corto y uno largo (bosque: 12,2 / 25,8 ms, con
`frame_ms` 30,8 / 16,5 en contrafase). La media (19 ms) coincide con la ocupación de la GPU (~80 % de 23,6 ms a
42 fps), pero la mediana por fotograma (`p50`) cae en uno de los dos modos y salta de 12 a 25 entre corridas. Por
eso la herramienta usa la media de la ventana (y guarda la media por pares enteros, `gpu_pares`), nunca el `p50`. Sin
el sombreado del terreno (`OPC_DEPURACION_QUITAR = 512u`) la alternancia casi desaparece (8,8 / 10,3). No se
averiguó la causa en el código de Horizon (probablemente fotogramas solapados en la GPU con marcas al principio del
codificador); el promedio no se ve afectado.

### Reloj de la GPU

`nvidia-smi --query-gpu=timestamp,clocks.gr,clocks.mem,power.draw,temperature.gpu,clocks_event_reasons.active,
utilization.gpu,pstate -lms 500` corre toda la corrida. Una ventana se **descarta** si en ella aparece un freno
térmico o de hardware (`0x8`, `0x20`, `0x40`, `0x80`) o si su reloj mediano queda más de un 8 % por debajo de la
mediana de la corrida; también si va a menos de 15 fps (sin foco). El tope de potencia por software (`0x4`) es lo
normal en este portátil a plena carga y solo se anota. Antes de cada ventana se da el foco a Horizon (niri).

### Desglose por pasada

Al acabar las ventanas de una escena, por variante: `gpu-passes detail`, 3 s, `bench 4`, y de vuelta a `on`. Da la
mediana de 15 fotogramas de cada pasada del motor y del pack, las partes de las pasadas del mundo y sus contadores
(fragmentos por píxel). En `detail` el motor marca tiempos dentro de las pasadas y la parte «sky» de «World» se solapa
con la pasada del cielo del pack (los dos ~1,4 ms en el bosque): no sumarlas. Lo **sin atribuir** se calcula con las
ventanas en modo `on`.

## Validación (2026-11-27)

Corridas en `../trabajo/horizon-medidas/corridas/` (RTX 3050 Ti Laptop, ventana 1830×1040, ajustes de arriba).

**A contra A** (`instancia-a-contra-a`: cliente de `vulpe-pruebas`, el pack actual dos veces, 6 × 5 s): ninguna
escena sale del ruido. Ruido medido (IQR de las ventanas; intervalo de B − A):

| escena | A | A2 | B − A | IC 95 % |
|---|---|---|---|---|
| bosque | 19,33 (0,05) | 19,32 (0,03) | −0,01 | −0,08 … 0,03 |
| cristal | 25,86 (0,04) | 25,84 (0,03) | −0,02 | −0,06 … 0,03 |
| cueva | 21,96 (0,07) | 22,02 (0,14) | +0,06 | −0,10 … 0,11 |
| lluvia | 21,72 (0,24) | 21,86 (0,28) | +0,14 | −0,23 … 0,33 |

Dentro de una corrida se distinguen ~0,1 ms en bosque, cristal y cueva y ~0,3 ms con lluvia (las partículas varían).
Una ventana de la cueva se descartó sola (freno térmico de hardware). **Entre corridas** (otra sesión del juego) la
misma variante se movió hasta 0,3 ms (base en el bosque: 19,53 y 19,80): el modo `diferencia` sirve para cambios
grandes; lo fino, dentro de la misma corrida.

**Comparación conocida** (`todas-base-vs-p1b`, binario `todas`, `packs/base` contra `packs/p1b`, `coverage = "pack"`
global sin `[ray_tracing]`; antes, con `medir.sh` y relanzando, 3 rondas de 20 s):

| escena | antes base → p1b | ahora base → p1b | ahora B − A (IC 95 %) |
|---|---|---|---|
| bosque | 19,47 → 18,00 (−1,47) | 19,53 → 18,34 | −1,19 (−1,28 … −1,15) |
| cristal | 25,60 → 23,24 (−2,36) | 25,15 → 22,99 | −2,16 (−2,25 … −2,10) |
| cueva | 22,07 → 21,04 (−1,03) | 21,46 → 20,54 | −0,92 (−1,02 … −0,88) |
| lluvia | — | 22,63 → 21,13 | −1,50 (−1,77 … −1,37) |

Coincide en signo y en tamaño a ~0,1–0,3 ms; las diferencias de ahora son algo menores. Que el cambio de manifiesto
recargado en caliente mide lo mismo que abrir el juego con él se comprobó con `todas-p1b-primero` (p1b al abrir, base
recargada): p1b 18,43 en el bosque y 23,03 en el cristal, frente a 18,34 y 22,99 recargado. No se averiguó de dónde
salen los 0,3 ms del bosque frente a antes; candidato: `medir.sh` no congelaba la hora (sus `gamerule` fallaban) y el
sol se movía durante sus medidas. Esas dos corridas se hicieron con la versión de la herramienta anterior a la
ventana que se tira al llegar y al intercambio de carpetas (entonces era un enlace simbólico, que para packs
distintos también recargaba).

**Tiempo:** una comparación de dos variantes en las cuatro escenas tarda **10 min** (602 y 605 s: 48 ventanas de
5 s, desglose `detail` y capturas incluidos; el juego se abre una vez, 5–6 s con la caché caliente, y cada cambio de
variante recarga en 2–2,5 s, 8–9 s la primera vez). Antes, `medir.sh` abría el juego por variante: ~2 min 40 s por
variante y ronda (`logs/rondas.log`), así que dos variantes con 3 rondas de 20 s eran ~16 min (y 2 rondas ~11 min),
con 2–3 medidas por lado, sin dispersión ni desglose fiable, sin hora congelada y sin control del reloj de la GPU.

## Lo que no se ve en `gpu-passes`: el terreno del pack

En el bosque, de ~19,5 ms de GPU solo ~8 ms están en alguna pasada; los ~11 restantes son **el terreno sólido
dibujado con el material del pack**. Comprobado en el juego (2026-11-27, binario `todas`): quitar el sombreado del
terreno (`OPC_DEPURACION_QUITAR = 512u`) baja la GPU media de 19,0 a 9,5 ms sin mover la suma de las pasadas
(motor 1,9–3,4, pack 5,4 en las dos), y con `detail` ninguna pasada tiene los fragmentos del terreno (World: 2
vértices, 0 fragmentos; World after copy: solo el terreno translúcido).

En el código de Horizon (`5ef7734`, `crates/horizon-client-render/src/gfx.rs`): un pack cuyo material llama a
`set_surface` (este, en `nucleo/superficie/datos.wgsl` y los adaptadores) dibuja el terreno sólido en pasadas
propias (`surface`, `gfx.rs:9639-9641`), abiertas por `surface_pass` (`gfx.rs:632-673`), que no pide
`timestamp_writes`, y envueltas con `CountedPass::plain` (closure `terrain_pass`, `gfx.rs:9807-9815`; `plain` en
`gfx/pack_timing.rs:1076-1084` deja `owner: None`, así que los `stage("solid terrain")` de `gfx.rs:9924` y `9991`
y los `"solid terrain phase 2"` de `9954`, `10037` y `10114` no marcan nada). Se usan en `gfx.rs:9833` (fase 1) y `9941`, `10019`, `10097` (fase 2 tras
la prueba de oclusión). La pasada «World» se cierra antes (`gfx.rs:9831-9834`). Sin ese cambio en Horizon, el coste
del terreno solo se ve por diferencia (ablación con `OPC_DEPURACION_QUITAR`).
