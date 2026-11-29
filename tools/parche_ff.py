#!/usr/bin/env python3
"""
Parches de este fork sobre el SDK (ReXGlue v0.10.0).

    python tools/parche_ff.py            aplicar
    python tools/parche_ff.py --estado
    python tools/parche_ff.py --revertir

Como los demas parche_*.py: sustitucion de texto exacta, bloque a bloque. Un
bloque solo se aplica si su anclaje aparece UNA vez; si ya esta puesto lo dice
y no toca nada; --revertir deja el texto original. Los bloques se generan
desde el diff del SDK parcheado (con contexto hasta que el anclaje es unico),
por eso llevan nombres de fichero y numero y no de funcion.

QUE LLEVA (el porque esta en los comentarios PARCHE LOCAL del propio codigo)
==========

include/rex/platform/fpscr.h
    Excepciones de coma flotante SIEMPRE enmascaradas. Sin esto el juego muere
    con 0xC000008F (STATUS_FLOAT_INEXACT_RESULT) antes del menu. Es una
    cabecera que el codigo generado incluye inline: tras aplicarlo hay que
    recompilar el SDK Y el juego.

src/graphics/graphics_system.cpp
    guest_vblank_rate: cada cuanto recibe el juego un vblank, con o sin vsync
    (como framerate_limit en Xenia Canary).

src/graphics/command_processor.cpp
    frame_pacing_fps: los flips salen a un ritmo exacto (30 o 60) medido con
    un reloj preciso. Con guest_vblank_rate alto el juego no pierde ranuras
    de vblank y el ritmo lo marca esto: 33,1-33,5 ms por fotograma a 30.
    WAIT_REG_MEM: espera activa los 2 primeros ms; antes, con vsync, cada
    vuelta dormia wait/0x100 ms.
    El reloj de ese ritmo va enganchado al refresco real del monitor
    (DwmGetCompositionTimingInfo): un "120 Hz" midio 120,2429 Hz y con un reloj
    propio de 60,000 fps habia un tiron cada 8,3 s.
    Ese enganche solo con vsync (frame_pacing_display_lock = 1): con
    G-Sync/FreeSync el refresco que da el compositor sigue a nuestros propios
    presents y engancharse a el meneaba el reloj medio refresco cada segundo.
    log_guest_fps: fps, abstand minimo/maximo y fotogramas lentos en el log.

include/rex/graphics/d3d12/command_processor.h
src/graphics/d3d12/command_processor.cpp
    ZPD (occlusion queries) como contador continuo, la idea de Xenia Edge
    (3d233a5): la Xenos no tiene consultas con principio y fin, cada
    EVENT_WRITE_ZPD vuelca un contador de muestras que no para y el D3D del
    juego resta dos volcados. MEDIDO: ~370 eventos/s conduciendo y ninguno
    casaba con el modelo anterior (principio y fin en la misma direccion):
    todo acababa en "1000 muestras visibles" y el sol se veia a traves de los
    edificios. Ahora cada evento cierra el intervalo desde el anterior, lo
    mide en la GPU del host (partido en segmentos si cruza submissions) y
    escribe el contador en orden cuando la GPU lo tiene.
    Con log_guest_fps, cuentas cada 10 s ([occlusion]).

    Renderer nativo (--native_renderer del juego, app/src/native): IssueSwap
    pregunta al ejecutable (NfsmwNativeFrame, exportada) por el ultimo
    fotograma que dibujo el renderer nativo, una textura y un fence
    compartidos con este device (handles NT, se abren una vez), espera al
    fence en la cola y usa esa textura en vez del front buffer emulado. Rampa
    de gamma y FXAA igual que siempre. MEDIDO: en freeroam la ventana del
    juego muestra la imagen nativa, 591 de 597 fotogramas dibujados a 60 fps.
src/graphics/command_processor.cpp
    Y mientras el renderer nativo entrega fotogramas (NfsmwNativeSkipEmulation
    del ejecutable), ExecutePacketType3Draw no dibuja ni resuelve nada: el
    resto del flujo de comandos (registros, fences, swaps) sigue igual. Los
    resolves pequenos que lee la CPU los escribe el renderer nativo en la
    memoria del guest. MEDIDO sin limite de fps en freeroam: emulacion 148
    fps; nativo 263-271 fps del juego, 177 dibujados.
    Tampoco se cargan shaders entonces: IM_LOAD e IM_LOAD_IMMEDIATE no
    hashean ni buscan el microcode (solo lo usan los draws emulados, y llegan
    miles por fotograma); se guarda la ultima carga de cada tipo (el
    microcode en linea se copia, el anillo se reutiliza) y se carga en el
    primer draw que vuelva a ejecutar la emulacion (native_renderer_skip_
    emulation apagado, o con gpu_capture_frame). NfsmwNativeSkipEmulation se
    consulta en cada draw y en cada carga de shader; en el ejecutable ya no
    bloquea un mutex sino que lee un atomico (antes, solo los draws, ~5300
    bloqueos por fotograma con los tiles). MEASURED 2026-10-03: the GPU
    thread busy 25.7 -> 22.0 %, the mutex gone, fps unchanged (the game
    thread sets them); docs/NATIVE_RENDERER.md, "What the GPU emulation still
    does".
src/graphics/d3d12/command_processor.cpp
    Igual para EVENT_WRITE_ZPD: con el renderer nativo solo se escribe el
    registro del evento. Las muestras de las occlusion queries (sol y
    destellos) las cuenta el renderer nativo y las escribe el juego; los draws
    emulados saltados solo escribirian ceros encima.
    E IssueSwap solo pide el front buffer emulado al cache de texturas
    (RequestSwapTexture) si no hay fotograma nativo; antes se pedia siempre,
    antes de preguntar por el nativo. IssueSwap tells the game whether it
    could open the native frame (NfsmwNativeFrameShown): only then are the
    emulated draws skipped (another adapter or Vulkan cannot open it). While
    the native renderer draws, the host occlusion query chain stops (its
    segments piled up one per swap before).
src/graphics/pipeline/shader/translator_disasm.cpp
    El desensamblado de un vertex fetch con un formato sin nombre lo escribe
    como numero: fmt lanza una excepcion con un puntero de texto nulo.
src/audio/xma_context.cpp, include/rex/audio/xma/context.h
    El buffer de salida de un stream nuevo (primera pasada tras el clear del
    contexto) empieza en silencio. NFS Most Wanted reutiliza sus 256 contextos
    en rueda y lanza un sonido antes de darle buffers de entrada: esa pasada
    no escribe nada e invalida la salida (el juego lo necesita), y el juego
    lee bloques que el decodificador aun no ha escrito. La primera vez son
    ceros; tras dar la vuelta eran el sonido anterior (motor) delante de los
    clics del menu. MEDIDO: 20 de 20 clics limpios, 45 ms, con la rueda dada.
src/kernel/xam/xam_input.cpp
    XamInputGetState pasa cada estado del mando (botones, gatillos, sticks) por
    NfsmwInputFilter del ejecutable si existe: con la camara libre del juego
    (app/src/freecam.cpp) la camara se queda la entrada y el juego no recibe
    nada mientras tanto.
src/ui/window_sdl.cpp
    Una ventana que no cabe en la pantalla (1920x1080 logicos al 225 % son
    4320x2430 pixeles en una de 3840x2160) se abre a lo sumo al 90 % del area
    util, con la misma proporcion. Antes quedaba centrada con los bordes (y el
    HUD del juego) fuera de la pantalla: solo se veia el 89 % central.

    Tambien: cuando el procesador de comandos se queda esperando se entregan
    los informes pendientes esperando a la GPU, para que un guest que espera
    un resultado no se quede colgado.

src/kernel/xboxkrnl/xboxkrnl_video.cpp
    Con log_guest_fps, el ritmo de VdSwap visto desde el guest (diagnostico).

include/rex/ui/presenter.h
src/ui/presenter.cpp
    present_ui_with_guest_frames: un present por fotograma del juego. La
    notificacion de logros es un dialogo de ImGui registrado siempre, y con
    cualquier dialogo el hilo de UI repintaba en cada vblank ADEMAS de en cada
    fotograma: MEDIDO 180 presents/s para 60 imagenes en un monitor de 120 Hz.
    Eso deja a G-Sync/FreeSync fuera de rango (tearing aunque este activo) y
    con vsync reparte las imagenes entre refrescos a trompicones. Ahora la UI
    se repinta con las imagenes del juego y solo vuelve a su ritmo propio si
    el juego deja de entregar durante 100 ms (cargas).
    Va DESPUES de parche_presentador.py: el bloque de d3d12_presenter.cpp se
    ancla en su Present.

src/ui/d3d12/d3d12_presenter.cpp
    Con log_guest_fps, presents por segundo en el log ([present]).

src/graphics/pipeline/texture/cache.cpp
    Con log_guest_fps, estado del cache de texturas cada 10 s ([texturas]:
    cuantas, MB, creadas, descartadas) y dos apartados mas en el desglose de
    los fotogramas lentos (crear textura, subir memoria). MEDIDO conduciendo:
    los tirones que quedaban eran "texturas 9,5-12,8 ms" en un solo
    fotograma. Los limites por defecto (384/768 MB) los sube el lanzador.

include/rex/graphics/d3d12/texture_cache.h
src/graphics/d3d12/texture_cache.cpp
    d3d12_texture_heaps: las texturas se colocan en heaps compartidos de
    64 MB (CreatePlacedResource) en vez de un CreateCommittedResource cada
    una. MEDIDO: 0,30-0,37 ms por textura antes, 0,04-0,05 ms despues;
    conduciendo llegaban 50-60 texturas nuevas en un fotograma (11 ms).
    El cache nunca descartaba nada: el coste era solo crear.
    Y log_frame_breakdown: el desglose por apartados cuesta 2-3 ms por
    fotograma con 7000 draws, asi que ya no va con log_guest_fps solo.

include/rex/graphics/frame_pacer.h  (fichero nuevo, tools/sdk_nuevos/)
src/kernel/xboxkrnl/xboxkrnl_video.cpp
src/graphics/command_processor.cpp
    LATENCIA. frame_pacing_at_guest: el ritmo se marca en VdSwap, en el hilo
    del juego, como en la Xbox, y no justo antes de presentar. Antes el
    juego se adelantaba y el anillo guardaba ~3 fotogramas. VdSwap anade al
    paquete XE_SWAP el momento de la entrega y el de la suelta. MEDIDO en el
    menu, desde el VdSwap hasta la salida: 49,8 ms antes, 19,1 ms ahora.
    frame_pacing_smooth_max_ms: cada fotograma se presenta a la misma
    distancia de su suelta (el maximo reciente, ~2,5 ms), porque sin eso los
    presents iban cada 14,9-19,1 ms; con eso 16,3-17,1 como antes.
    frame_pacing_low_latency (la idea de Reflex): VdSwap no suelta al juego
    hasta que el fotograma anterior ha salido (el plugin de GPU exporta
    rex_gpu_last_output_vdswap_ticks). A 120 fps en escenas cargadas la
    emulacion de la GPU es el cuello de botella y los fotogramas volvian a
    esperar 15-21 ms en el anillo. MEDIDO sin limite de fps en el menu, del
    inicio del fotograma a la salida: 6,0 ms sin esto, 3,1 ms con esto, los
    mismos 652 fps.
    frame_pacing_adaptive: si la escena no llega al objetivo, el ritmo apunta
    al percentil 90 de lo que cuestan de verdad los ultimos 90 fotogramas.
    MEDIDO con CapFrameX a 120 fps en la ciudad: 75-117 fps alternando
    fotogramas de 8 y 15 ms. En el menu con objetivo 1000: 262 fps con
    intervalos de 3,3-4,3 ms.

src/ui/d3d12/d3d12_presenter.cpp
    frame_times_dir / frame_times_recording: una fila por present (momento
    del present y, de las estadisticas de DXGI, cuando llego a la pantalla),
    un CSV por grabacion; la app lo alterna con F10. PresentMon necesita
    permisos de administrador y el de FrameView sale sin decir nada.

include/rex/graphics/shared_memory.h
src/graphics/shared_memory.cpp
    gpu_hot_pages: paginas que el juego reescribe en cada fotograma dejan de
    estar protegidas tras 3 fallos de escritura; cada peticion las compara
    con una copia (memcmp de 4 KB) y solo las sube si cambiaron. Las que
    tienen texturas vigiladas o datos escritos por la GPU nunca pasan a
    calientes. MEDIDO con el perfilador (tools/cpuprof) en el hilo
    "GPU Commands" conduciendo: NtProtectVirtualMemory 15,1 % -> 1,0 %.
    RequestRanges y el filtro reutilizan vectores en vez de reservar uno por
    draw (RtlAllocateHeap 2,1 %).

src/graphics/command_processor.cpp
src/graphics/d3d12/command_processor.cpp
    Paquetes Type0 de varios registros seguidos van por
    WriteRegisterRangeFromRing, y WriteRegistersFromMem parte los rangos
    mezclados en tramos: registros normales con una copia, constantes por su
    camino rapido y solo los especiales (SCRATCH, COHER_STATUS_HOST, DC_LUT,
    ...) uno a uno. MEDIDO: WriteRegister 10,4 % -> 0,6 % del hilo; conduciendo
    a 120 fps ~90 -> 95-110 fps (CapFrameX, sin contar la pantalla de carga).

src/graphics/d3d12/command_processor.cpp
    readback_resolve_max_kb: con readback_resolve = "fast" cada resolve se
    copiaba de vuelta a la memoria del guest en cada fotograma. MEDIDO
    conduciendo: 3,6 GB/s, el memcpy era el 16,6 % del hilo "GPU Commands"
    (perfilador con pilas). El juego solo lee en la CPU los pequenos (16 y
    60 KB); los grandes (hasta 10 MB) son render targets que lee la GPU. La
    app pone 64 en nfsmw.toml. Con log_guest_fps, [resolve readback] cada
    10 s: direcciones, tamanos y MB copiados u omitidos.

src/graphics/shared_memory.cpp
    gpu_invalidation_widening_kb (256 = como antes) para acotar cuanto
    invalida un fallo de escritura, y en [shared memory] los fallos y las
    paginas que invalidan. MEDIDO: ~700 fallos/s, 64 paginas cada uno; se
    queda en 256. La app pone clear_memory_page_state = false en
    nfsmw.toml: con true cada fotograma volvia a subir todo lo que habia
    subido la CPU (5 veces mas paginas).

src/graphics/command_processor.cpp
src/graphics/d3d12/command_processor.cpp
    gpu_register_block_writes (true): interruptor de los registros en bloque,
    para descartarlos al buscar fallos (false = camino original).
    gpu_capture_frame=N: en cada draw del fotograma N (contado por XE_SWAP)
    vuelca el fichero de registros a capture_cp_N.bin, tambien los que una
    viz query mata, y por draw la direccion, tamano y hash del microcode
    del VS y PS activos (IM_LOAD). Para comparar con el lado del juego (render_capture.cpp,
    docs/NATIVE_RENDERER.md, tools/renderprobe/compare_capture.py).
    Y en capture_ucode_N.bin el microcode de cada shader que ejecuto un draw,
    una vez por hash: la biblioteca D3D parchea los vertex shaders para la
    declaracion de vertices en memoria temporal (08BFF000 en el fotograma
    de prueba, tres programas distintos en el mismo sitio), asi que el lado
    del juego no siempre sabe que corre. tools/replay/assign_shaders.py lo
    asigna a cada draw del juego. MEDIDO: 60 shaders; con ellos la sombra
    del coche sale en el replay.

src/audio/audio_system.cpp
src/audio/sdl/sdl_audio_driver.cpp
src/audio/xma_decoder.cpp
    DIAGNOSTICO de los efectos de sonido cortados (menus, radio de la
    policia; pasaba igual con todos los cambios de rendimiento apagados).
    [audio] cada 10 s si falta algo: trozos que el dispositivo relleno con
    silencio, callbacks del juego lentos, esperas al lock global. MEDIDO: el
    dispositivo nunca se queda sin datos y los callbacks tardan <0,5 ms.
    [xma] cada 10 s: contextos del juego (256, reservados al arrancar),
    cuantos tienen salida o entrada valida, pasadas del decodificador.
    audio_dump_file: vuelca cada frame que entrega el guest (6 x 256 floats
    big-endian) y en <fichero>.ts el QPC de cada uno, antes de audio_mute:
    para medir sonidos sin escucharlos.

include/rex/audio/sdl/sdl_audio_driver.h
src/audio/sdl/sdl_audio_driver.cpp
    Sin dispositivo de audio (la salida por defecto es una tele HDMI
    apagada): antes el juego moria al arrancar con un acceso invalido del
    guest en el hilo de audio ("No default audio device available"). Ahora
    un hilo consume los frames al ritmo del dispositivo (256 muestras a
    48 kHz) y los tira: el juego sigue, mudo. MEDIDO: arranca con "no audio
    device: running without sound output" en el log y el hilo de audio del
    juego recibe sus callbacks (1697 en 10 s).

src/audio/xma_context.cpp
    FROM THE NFS CARBON RECOMPILATION (tested 2026-10-12, see CHANGELOG.md):
    xma_canary_fixes (true): the XMA decoder fixes Xenia Canary made to
    XmaContextNew, which this SDK's decoder is derived from (09dbe2cd3,
    505697f98, 7e98ae6de, 6bef1fbed, 7015473a7, aee0871dd). The first one
    names this game: starved on input, the output write offset goes back to
    the read offset and the buffer is invalidated, because NFS Most Wanted
    and Carbon use the write offset as a stall detector. That is what
    parche_desatasco.py forces from outside after 250 ms, so with these on
    its warning should not appear any more (it stays as the safety net).
    One difference from Canary, on purpose: a starved pass whose offsets are
    already equal still invalidates the buffer, as this SDK always did
    (Canary leaves it valid); the silent-buffer note above says this game
    needs that when it kicks a reused context before giving it input.
    Also: a frame is drained completely before the work loop ends, the
    buffer is only reported full when the ring is full, the packet walk
    follows a sub-stream's own skip chain, and a frame whose header crosses
    a packet boundary is counted instead of stepped over. false = the
    decoder as it was, for A/B. Measured 2026-10-12 with the cut-sound
    reproduction (tools/audiodiag): clicks that played were clean (45 ms)
    with the fixes on and off, and no [desatasco] warning appeared in
    either run. With the fixes on, one run missed 6 of 20 pause menu
    clicks; with them off, none were missing. Not repeated yet. The user
    played with the fixes on and noticed nothing wrong.
    2026-11-29: the cause of those missing clicks. A pass that starts
    without input still delivers the rest of the frame it was in
    (Consume), but the fixes branch then always set write = read and
    invalidated the buffer, which threw those blocks away. Now only a pass
    that wrote nothing is the stall signal. MEASURED with the fixes on: 20
    of 20 clicks, all 45 ms, in two runs of the reproduction.

include/rex/system/function_dispatcher.h
src/system/function_dispatcher.cpp
    FROM THE NFS CARBON RECOMPILATION: interrupt_global_lock (false). Guest interrupt callbacks (vblank, PM4_INTERRUPT) are
    serialized among themselves but no longer run holding the global lock,
    which made the audio callbacks ([audio] "waits on the global lock"),
    write-watch faults and kernel object refcounts wait for them. What the
    callback reaches that needs the lock takes it itself. true = as before.
    Checked 2026-10-12: the guest disables interrupts (mtmsrd r13 = the
    global lock in the generated code) in 428 places, and every one only
    wraps an lwarx/stwcx. pair (an interlocked operation). The recompiled
    stwcx. is a host compare-and-swap, so the lock adds nothing to them.
    2026-11-29: the setting is read once (it takes effect on restart).
    Switched while running, one dispatch held only the interrupt mutex and
    the next only the global lock, so two callbacks could run together.

src/core/cvar.cpp
    FROM THE NFS CARBON RECOMPILATION: a cvar value from the command line or
    the config goes back to the pending values when its plugin unloads. The
    gpu_backend fallback (parche_backend.py) loads the GPU plugin twice; the
    first, failed load unloaded it, and its settings came back at their
    defaults on the second.
    2026-11-29: RegisterFlag builds the pending values map before the first
    registrar finishes, so it is destroyed after every registrar (built
    lazily, a registrar destroyed at exit wrote into a destroyed map).
    String values are written as valid TOML (TomlString: \\ and " escaped).
    They were written raw, so the launcher's Windows paths ("D:\\NFSMW...",
    an invalid \\N escape) made nfsmw.toml unreadable: LoadConfig drops a
    file that fails to parse, and the player's file had been ignored since
    2026-10-02.

src/audio/xma_decoder.cpp
    2026-11-29: the [xma] statistics take no snapshot of idle contexts (2 x
    64 bytes copied and byte-swapped for all 320 contexts on every worker
    pass before).

src/graphics/d3d12/command_processor.cpp
    2026-11-29, native renderer frame, version 2. After the swap that read
    the native frame is submitted, a second shared fence (done_fence) is
    signalled with the frame's value; the native renderer's queue waits for
    it before drawing into that shared texture again (3 of them in turn).
    Before, a renderer 3 frames ahead could overwrite a texture this queue
    had not read yet. done_ready tells the app the done fence is open here,
    so it only waits for signals that will come. A frame that cannot be
    opened on this device (another adapter) is not asked for again: every
    request waited up to 50 ms while the emulation drew anyway. MEASURED
    (uncapped, same drive, native_renderer_wait_reader true / false): 355 /
    335 fps, within the spread.

src/ui/d3d12/d3d12_presenter.cpp
    2026-11-29, a frame stuck in the swap chain queue. With V-Sync and the
    game paced at the refresh rate (the player's 120 fps at 120 Hz), a
    frame queued at startup or after a hitch stays queued for good: every
    image waits a whole refresh before Present returns. MEASURED, same
    settings: one start in two had image -> Present 8.1 ms (instead of
    0.27) and frame start -> output 14.5 ms (instead of 10.8). When that
    wait stays above 60 % of the present interval for 120 presents, one
    frame is not presented and the queue drains ("[present] a frame was
    stuck in the queue" in the log). MEASURED after: 4 of 4 starts end at
    0.25-0.31 / 10.6-10.7 ms; two of them drained once at startup.
    Later that day: 30 % instead of 60 %. A queued frame makes Present wait
    until the next vblank, so the wait depends on where in the refresh the
    image is ready: MEASURED stuck at 15-39 % (image ready late in the
    refresh), not stuck 3-6 %. It now drains 3-5 times per start, all in
    menus and loads (with 60 % those stayed queued until a load), never
    while driving. And every 30 presents the swap chain's frame statistics
    give the pacer the vblank the display really scans out on
    (rex::graphics::ScanoutVblankTicks).

src/kernel/xboxkrnl/xboxkrnl_video.cpp, src/graphics/command_processor.cpp,
include/rex/graphics/command_processor.h, d3d12/command_processor.h/.cpp,
include/rex/graphics/frame_pacer.h (new file)
    2026-11-29, the pacing wait after the hand-off (frame_pacing_after_swap,
    on by default). VdSwap waited for the frame's turn before the game could
    kick the frame's commands to the GPU, so every frame carried a whole
    period from its input read to the screen. Now VdSwap only notes the
    wait, and the game's executable calls rex_pace_after_swap (exported by
    rexruntime) when its D3D Swap returns: the frame goes out at once and
    the game starts the next one on the paced clock. Only once the game is
    seen calling it; otherwise VdSwap waits as before.
    With the display lock the frame is to be READY mid-refresh: the GPU
    plugin measures how long a frame takes from its start to the output
    (rex_gpu_pacing_lead_ticks, the 95th percentile of 120, +0.3 ms) and the
    pacer starts each frame that long before half the refresh, anchored on
    the scanout's vblank (the compositor's qpcVBlank was 2.5 ms off it in
    one start of three). With V-Sync at the refresh rate the swap chain has
    two steady states, nothing queued or one frame queued for good, and near
    the refresh boundary a little jitter tips it into the second. MEASURED
    (120 fps at 120 Hz, the player's settings, frame start -> scanout from
    the frame statistics): old pacing 22.3-23.0 ms; new pacing with the
    phase fixed at 25 % 22.9 ms (ready right at the vblank), ready 0.4-3.2
    ms before the vblank 24.2-26.4 ms (stuck); automatic: 18.5-18.9 ms in 8
    of 8 starts, Present at 53-54 % of the refresh, 0 repeated refreshes in
    3000, present interval p1-p99 8.07-8.61 ms.
    The low-latency wait (frame_pacing_low_latency: the game starts the next
    frame only once the previous one is out) moved there too, also with no
    frame rate target, so that the finished frame's last kick no longer
    waits with the game. MEASURED uncapped, V-Sync off, driving, two runs
    each: 377-386 fps and 4.8-4.9 ms frame start -> output before, 377-387
    fps and 4.7-4.8 ms after: the same within the spread (a first "652 fps"
    was the menu: another program's error dialog took the keys' focus).
    With the frame rate target it rarely waits at all. With no pacing the frame
    start in the latency line is now when the call after the Swap returned
    (it was VdSwap's own time, which left the game's frame out).
    frame_pacing_adaptive measured its demand from the previous release,
    which with the waits after the hand-off lies before the previous frame's
    own wait: the demand was the whole paced period, and the period grew 2 %
    a frame up to its 50 ms cap. MEASURED: 20 fps with adaptive pacing on
    (the launcher's default). The call after the Swap now measures it, from
    the frame's start to the end of its low-latency wait. MEASURED after, at
    2160p and render scale 2: 116.0 fps with G-Sync and 120.0 with V-Sync,
    present interval sd 0.09 / 0.10 ms, no repeated refresh.
    With G-Sync / FreeSync the smoothing targets the slowest frame of the
    window up to the median + frame_pacing_smooth_max_ms, not the 95th
    percentile. There every present shows when it comes, and the 5 % of
    frames over the target went out late with the next one early. The player
    saw it in races as the camera jerking briefly now and then; the log showed
    presents 4-14 ms apart in many 10 s windows at 116 fps, the frames taking
    6.7-11 ms. The V-Sync grid hides it, with its 4 ms either way. The
    [latency] line now counts the frames later than the previous frame's
    target. MEASURED driving in circles: 5-7 per 10 s, by 0.3-1.3 ms at most,
    present interval sd 0.10 ms, 0.2-0.5 ms more latency. (Not the cause of the
    jerks the player saw; that was the next one.)
    frame_pacer.h PacingFps: with G-Sync / FreeSync, frame_pacing_vrr_multiple
    rounds the paced rate down to a multiple of the game's simulation rate.
    The NFSMW app sets it to 60, so the rate is 60 fps at 120 Hz and 120 at 144
    Hz. NFSMW simulates in fixed 1/60 s steps (app freecam.cpp, [sim] line),
    and a frame without a step shows the previous pose again. MEASURED at 116
    fps: 40 of 600 steps per 10 s stayed one frame and 560 two, the jerks the
    player saw in fast races; at 120 fps with V-Sync all 600 stayed two. The
    app also keeps the game's step accumulator away from the step boundaries
    (at a boundary the clock's jitter moved steps between frames).
    The smoothing (frame_pacing_smooth_max_ms) now targets the 95th
    percentile instead of the maximum of the last 120 frames (one hitch held
    the target up for 120 frames), pads after the native renderer's wait
    (its part was not evened out before), and the setting caps the wait,
    not the target: measured from the frame's start the target is the
    frame's own 5-7 ms, over the 6 ms cap. MEASURED with G-Sync at 116 fps:
    present interval sd 0.71 ms with the capped target, 0.14 after (old
    pacing 0.19), frame start -> output 6.4 ms (old 12.0).
    frame_pacer.h, also from that review: the refresh count rounds up (2 %
    tolerance) under the display lock, so an adaptive 80-119 fps no longer
    becomes 120 at 120 Hz; without the lock a late frame restarts the clock
    from now (counted from the missed slot, the next interval came out
    shorter than the panel's minimum at the G-Sync cap); the final spin uses
    YieldProcessor instead of SwitchToThread, and over_ms is measured after
    it.

src/ui/d3d12/d3d12_presenter.cpp, include/rex/ui/d3d12/d3d12_presenter.h,
src/ui/d3d12/d3d12_immediate_drawer.cpp, src/ui/shaders/hdr_output.hlsl and its
bytecode (new files)
    2026-11-29, HDR output (hdr_output, hdr_paper_white_nits, hdr_peak_nits).
    The game's picture is SDR. With hdr_output, on a display in HDR mode
    (IDXGIOutput6::GetDesc1 color space G2084, i.e. Windows HDR on), the swap
    chain is FP16 scRGB:
    - the picture and the UI are drawn as before, into two SDR textures (the
      UI over transparent black);
    - a last pass (hdr_output.hlsl, compiled with the Windows SDK's fxc)
      linearizes the picture (gamma 2.2) and puts SDR white at the paper
      white;
    - it stretches the highlights by luminance (paper white * Y + (peak -
      paper white) * Y^6) up to the peak, so the hue stays;
    - it lays the UI over the picture at the paper white, never stretched.
    Paper white and peak apply live. Peak 0 means the display's own, as
    Windows reports it, at most 1000 nits. On a display not in HDR mode the
    output stays SDR, and the log says so.
    The immediate drawer's alpha now blends as a + d (1 - a) instead of a + d.
    It is the UI coverage the HDR pass blends with; the SDR swap chain
    ignores alpha.
    MEASURED on the player's TV (1499 nits peak, Windows HDR on), from the
    HDR desktop (Desktop Duplication FP16), paper white 200, peak 1000:
    - the brightest pixel was 1000 nits;
    - 1 % of the picture was over 600 nits: sun reflections on the car, the
      sky, sunlit edges;
    - the HUD and the Esc menu stayed at the paper white;
    - SDR before: at most 240 nits (Windows' SDR brightness).
    Alternating SDR / HDR runs: frame start -> output 6.6 / 6.6-6.7 ms, the
    renderer 2.3 / 2.3 ms, present interval sd 0.11 / 0.09 ms. No cost.

src/system/mmio_handler.cpp
    FROM THE NFS CARBON RECOMPILATION: on a write fault the write-watch
    callback runs first and the race check (QueryProtect) only for faults it
    does not recognize. On Linux QueryProtect parses /proc/self/maps per
    fault; on Windows it is a VirtualQuery and this changes little.

CMakeLists.txt
    Release builds on Windows get line tables (-gline-tables-only) and a
    PDB (/DEBUG, with /OPT:REF and /OPT:ICF kept), so build/nfsmw_crash.log
    names the SDK's functions and lines. Without them a crash in
    XamContentCreate (2026-10-12) showed only the nearest exports, all of
    them unrelated. The DLLs come out the same size; line tables do not
    change the code.

Este fichero lo genera tools/generar_parche_ff.py: la linea base es el SDK
de git con los demas parche_*.py aplicados en el orden de CONSTRUIR.bat.
"""

import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BLOQUES = [
    ('include/rex/platform/fpscr.h',
     'platform/fpscr.h #1',
     '\n  static inline void setcsr(u32 csr) noexcept { simde_mm_setcsr(csr); }\n\n',
     '\n  // PARCHE LOCAL - FP exceptions always masked. A guest context whose csr was\n  // never seeded by InitHost (csr == 0) would otherwise unmask every x87/SSE\n  // exception on the first enableFlushMode(), and the next inexact divss\n  // kills the process with STATUS_FLOAT_INEXACT_RESULT (0xC000008F).\n  static inline void setcsr(u32 csr) noexcept { simde_mm_setcsr(csr | ExceptionMask); }\n\n'),
    ('src/graphics/graphics_system.cpp',
     'graphics/graphics_system.cpp #1',
     '    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\n',
     '    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\n// PARCHE LOCAL - ritmo del vblank del guest\n//\n// Lo mismo que framerate_limit en Xenia Canary: alli ese cvar no limita los\n// fps del host, fija cada cuanto se le da un vblank al juego. Un juego que\n// presenta cada 2 vblanks -30 fps en una Xbox a 60 Hz- va a 60 fps con 120.\n// 0 = la frecuencia del modo de video, como siempre.\nREXCVAR_DEFINE_INT32(guest_vblank_rate, 0, "GPU",\n                     "Guest vblank rate in Hz (0 = video mode refresh rate with vsync, "\n                     "1000 without). A game locked to 30 fps waits two vblanks per frame, so "\n                     "120 makes it run at up to 60 fps. Same as framerate_limit in Xenia Canary.")\n    .range(0, 1000)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\n'),
    ('src/graphics/graphics_system.cpp',
     'graphics/graphics_system.cpp #2',
     '        uint64_t guest_tick_frequency = chrono::Clock::guest_tick_frequency();\n        uint64_t vsync_interval_ticks =\n            std::max(uint64_t(1), uint64_t(double(guest_tick_frequency) / refresh_rate_hz));\n        uint64_t no_vsync_interval_ticks = std::max(uint64_t(1), guest_tick_frequency / 1000);\n',
     '        uint64_t guest_tick_frequency = chrono::Clock::guest_tick_frequency();\n        uint64_t no_vsync_interval_ticks = std::max(uint64_t(1), guest_tick_frequency / 1000);\n'),
    ('src/graphics/graphics_system.cpp',
     'graphics/graphics_system.cpp #3',
     '          uint64_t current_time = chrono::Clock::QueryGuestTickCount();\n          uint64_t interval_ticks =\n              REXCVAR_GET(vsync) ? vsync_interval_ticks : no_vsync_interval_ticks;\n          while (current_time - last_frame_time >= interval_ticks) {\n',
     '          uint64_t current_time = chrono::Clock::QueryGuestTickCount();\n          // Se relee en cada vuelta: guest_vblank_rate se puede cambiar en marcha.\n          int32_t vblank_rate = REXCVAR_GET(guest_vblank_rate);\n          double vblank_hz = vblank_rate > 0 ? double(vblank_rate) : refresh_rate_hz;\n          uint64_t vsync_interval_ticks =\n              std::max(uint64_t(1), uint64_t(double(guest_tick_frequency) / vblank_hz));\n          // Con guest_vblank_rate puesto manda el, haya vsync o no: asi el ritmo del\n          // juego y la sincronizacion con el monitor se eligen por separado.\n          uint64_t interval_ticks = vblank_rate > 0 ? vsync_interval_ticks\n                                    : REXCVAR_GET(vsync) ? vsync_interval_ticks\n                                                         : no_vsync_interval_ticks;\n          while (current_time - last_frame_time >= interval_ticks) {\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #1',
     '#include <algorithm>\n#include <cinttypes>\n',
     '#include <algorithm>\n#include <cstdio>\n#include <string>\n#include <cinttypes>\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #2',
     '#include <rex/graphics/flags.h>\n#include <rex/graphics/graphics_system.h>\n',
     '#include <rex/graphics/flags.h>\n#include <rex/graphics/frame_pacer.h>  // PARCHE LOCAL\n#include <rex/graphics/graphics_system.h>\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #3',
     '\nREXCVAR_DEFINE_BOOL(vsync, true, "GPU", "Enable vertical sync");\n\n',
     '\n#if defined(_WIN32)\n#ifndef NOMINMAX\n#define NOMINMAX\n#endif\n#ifndef WIN32_LEAN_AND_MEAN\n#define WIN32_LEAN_AND_MEAN\n#endif\n#include <windows.h>\n#include <dwmapi.h>  // solo el tipo DWM_TIMING_INFO; la funcion se busca en tiempo de ejecucion\n#endif\n\nREXCVAR_DEFINE_BOOL(vsync, true, "GPU", "Enable vertical sync");\n\nREXCVAR_DEFINE_BOOL(log_frame_breakdown, false, "GPU",\n                    "With log_guest_fps: split every late frame by stage (shaders, textures, ...). "\n                    "Costs a few ms per frame in scenes with thousands of draws.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\nREXCVAR_DEFINE_BOOL(log_guest_fps, false, "GPU",\n                    "Log how many frames per second the game presents, every 10 seconds");\n\n// PARCHE LOCAL - ritmo de los flips\nREXCVAR_DEFINE_INT32(frame_pacing_fps, 0, "GPU",\n                     "Present guest frames at an exact, even rate (e.g. 30 or 60). Combine with "\n                     "a fast guest_vblank_rate so the game never misses a vblank slot. 0 = off.")\n    .range(0, 1000)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_INT32(frame_pacing_phase, 25, "GPU",\n                     "Where in the display refresh the paced flips land, in percent after the "\n                     "vblank.")\n    .range(0, 99)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_pacing_after_swap, true, "GPU",\n                    "With frame_pacing_at_guest: the game waits for its turn after it has "\n                    "handed the finished frame to the GPU, not before (the frame goes out "\n                    "a wait earlier; the game\'s frames still start on the paced clock). "\n                    "Needs the game\'s executable to call rex_pace_after_swap; false = wait "\n                    "in VdSwap, as before 2026-11-29")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_INT32(frame_pacing_smooth_max_ms, 6, "GPU",\n                     "With frame_pacing_at_guest: present every frame the same time after the "\n                     "game releases it (the slowest recent one), for even frame times, holding "\n                     "a frame back at most this many ms. 0 = present as soon as possible.")\n    .range(0, 16)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_pacing_adaptive, true, "GPU",\n                    "With frame_pacing_at_guest: when a scene cannot hold the target, pace at "\n                    "what it can hold evenly (the 90th percentile of recent frames) instead of "\n                    "letting frames alternate between fast and slow.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_pacing_low_latency, true, "GPU",\n                    "With frame_pacing_at_guest: the game may only start a new frame once the "\n                    "previous one has been output, so it reads the controller as late as "\n                    "possible (like NVIDIA Reflex). Matters when the GPU emulation is the "\n                    "bottleneck, e.g. at 120 fps in busy scenes.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_pacing_at_guest, true, "GPU",\n                    "Apply frame_pacing_fps where the game hands over a frame (VdSwap), as the "\n                    "console did, instead of before presenting, so the game cannot queue "\n                    "frames ahead (lower input latency, see [latency] in the log).")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_pacing_vrr, false, "GPU",\n                    "G-Sync / FreeSync: keep the frame rate just under the display\'s refresh "\n                    "rate (116 fps at 120 Hz, also with frame_pacing_fps 0) and present with "\n                    "vsync, without the display lock: no tearing and no frames waiting for a "\n                    "refresh. Only for displays with variable refresh.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_INT32(frame_pacing_vrr_multiple, 0, "GPU",\n                     "With frame_pacing_vrr: pace at a multiple of this rate (the game\'s own "\n                     "simulation rate, e.g. 60), so every simulation step stays on screen "\n                     "equally long. 0 = off.")\n    .range(0, 1000)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_INT32(frame_pacing_display_lock, 1, "GPU",\n                     "Lock the paced flips to the display refresh reported by the compositor: "\n                     "0 = never, 1 = only with vsync, 2 = always. With G-Sync/FreeSync the "\n                     "reported refresh follows our own presents, so locking to it makes jitter.")\n    .range(0, 2)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #4',
     'REXCVAR_DEFINE_BOOL(occlusion_query_enable, true, "GPU", "Enable host occlusion query handling")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n',
     'REXCVAR_DEFINE_BOOL(occlusion_query_enable, true, "GPU", "Enable host occlusion query handling")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\n// PARCHE LOCAL - render capture, GPU side (docs/NATIVE_RENDERER.md in the\n// NFSMW fork): the register file at every draw of one frame.\nREXCVAR_DEFINE_INT32(gpu_capture_frame, 0, "GPU",\n                     "Write the register file at every draw of this frame (frame = XE_SWAP "\n                     "packets processed) to capture_cp_<frame>.bin; 0 = off")\n    .range(0, 1 << 30);\nnamespace rex::graphics {\nstatic void CaptureSwap();\n}  // namespace rex::graphics\n\n// PARCHE LOCAL - see ExecutePacketType0.\nREXCVAR_DEFINE_BOOL(gpu_register_block_writes, true, "GPU",\n                    "Write runs of consecutive GPU registers from Type-0 packets as one block "\n                    "(false: one virtual WriteRegister call per register, the original path)")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #5',
     '\n}  // namespace\n\n',
     '\n// PARCHE LOCAL - desglose de los fotogramas lentos (con log_guest_fps)\n//\n// Todo en ticks del reloj de host y solo desde el hilo del procesador de\n// comandos, asi que no hace falta sincronizar. Se pone a cero en cada flip.\n// kFrameDiagBuckets tiene que coincidir con el backend (d3d12/command_processor.cpp)\n// y con pipeline/texture/cache.cpp (10 y 11, dentro de "texturas").\nconstexpr int kFrameDiagBuckets = 12;\nstruct FrameDiag {\n  uint64_t idle = 0;         // sin comandos del juego (el juego no llega)\n  uint64_t wait_reg = 0;     // WAIT_REG_MEM sin cumplirse\n  uint32_t wait_reg_n = 0;\n  uint64_t gpu_wait = 0;     // esperando a la GPU del host (occlusion)\n  uint32_t gpu_wait_n = 0;\n  // Apartados del trabajo del procesador de comandos (backend D3D12).\n  uint64_t bucket[kFrameDiagBuckets] = {};\n  uint32_t bucket_n[kFrameDiagBuckets] = {};\n} g_frame_diag;\nbool g_frame_diag_enabled = false;  // apartados (log_frame_breakdown)\nbool g_frame_stats_enabled = false;  // estadisticas baratas (log_guest_fps)\n\nconst char* const kFrameDiagBucketNames[kFrameDiagBuckets] = {\n    "shader", "primitives", "render targets", "pipeline", "textures",\n    "bindings", "vertex buffers", "resolve", "GPU wait", "submit",\n    "of which texture creation", "of which memory upload"};\n\n}  // namespace\n\nvoid FrameDiagAddGpuWait(uint64_t ticks) {\n  g_frame_diag.gpu_wait += ticks;\n  ++g_frame_diag.gpu_wait_n;\n}\n\nbool FrameDiagEnabled() { return g_frame_diag_enabled; }\nbool FrameStatsEnabled() { return g_frame_stats_enabled; }\n\nvoid FrameDiagAddBucket(int bucket, uint64_t ticks) {\n  g_frame_diag.bucket[bucket] += ticks;\n  ++g_frame_diag.bucket_n[bucket];\n}\n\n// PARCHE LOCAL - fotogramas en cola (frame_pacing_max_queued). Momento del\n// VdSwap del ultimo fotograma que ya salio hacia el presentador. VdSwap (otro\n// DLL, el runtime) lo lee por GetProcAddress y espera a que el anterior haya\n// salido antes de dejar al juego empezar el siguiente: asi el juego lee el\n// mando lo mas tarde posible, como hace Reflex.\nnamespace {\nstd::atomic<uint64_t> g_last_output_vdswap_ticks{0};\n// How long a frame takes from its start to the output (the 95th percentile of\n// the last 120, +0,3 ms, not capped by frame_pacing_smooth_max_ms), in host\n// ticks; 0 not measured yet. With frame_pacing_after_swap the pacer starts\n// each frame this long before the point of the refresh it should be ready at.\nstd::atomic<uint64_t> g_pacing_lead_ticks{0};\n// Frames the smoothing could not hold to its target (ready after it), since the\n// last [latency] line, and by how much at most. GPU thread only.\nuint32_t g_smooth_late_frames = 0;\ndouble g_smooth_late_max_ms = 0.0;\n}  // namespace\n\n}  // namespace rex::graphics\n\nextern "C" __declspec(dllexport) uint64_t rex_gpu_last_output_vdswap_ticks() {\n  return rex::graphics::g_last_output_vdswap_ticks.load(std::memory_order_acquire);\n}\n\nextern "C" __declspec(dllexport) uint64_t rex_gpu_pacing_lead_ticks() {\n  return rex::graphics::g_pacing_lead_ticks.load(std::memory_order_relaxed);\n}\n\nnamespace rex::graphics {\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #6',
     '      PrepareForWait();\n      uint32_t loop_count = 0;\n',
     '      PrepareForWait();\n      const uint64_t idle_start = rex::chrono::Clock::QueryHostTickCount();\n      uint32_t loop_count = 0;\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #7',
     '               (write_ptr_index == 0xBAADF00D || read_ptr_index_ == write_ptr_index));\n      ReturnFromWait();\n',
     '               (write_ptr_index == 0xBAADF00D || read_ptr_index_ == write_ptr_index));\n      g_frame_diag.idle += rex::chrono::Clock::QueryHostTickCount() - idle_start;\n      ReturnFromWait();\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #8',
     '  uint32_t write_one_reg = (packet >> 15) & 0x1;\n  for (uint32_t m = 0; m < count; m++) {\n',
     '  uint32_t write_one_reg = (packet >> 15) & 0x1;\n  // PARCHE LOCAL - consecutive registers as one block, so the backend can use\n  // its bulk paths (see D3D12CommandProcessor::WriteRegistersFromMem).\n  if (!write_one_reg && count > 1 && REXCVAR_GET(gpu_register_block_writes)) {\n    WriteRegisterRangeFromRing(reader, base_index, count);\n    return true;\n  }\n  for (uint32_t m = 0; m < count; m++) {\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #9',
     '\nbool CommandProcessor::ExecutePacketType3_XE_SWAP(memory::RingBuffer* reader, uint32_t packet,\n                                                  uint32_t count) {\n  SCOPE_profile_cpu_f("gpu");\n\n',
     '\n// PARCHE LOCAL - frame smoothing, see smooth_release_ticks_ in the header.\nvoid CommandProcessor::WaitSmoothTarget() {\n  const uint64_t release_ticks = smooth_release_ticks_;\n  smooth_release_ticks_ = 0;  // once per swap\n  if (!release_ticks) {\n    return;\n  }\n  const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n  const uint64_t now = rex::chrono::Clock::QueryHostTickCount();\n  static uint64_t tails[120] = {};\n  static uint32_t tail_index = 0;\n  const uint64_t tail = now > release_ticks ? now - release_ticks : 0;\n  if (tail < freq / 10) {  // ignorar cargas y pausas\n    tails[tail_index++ % 120] = tail;\n  }\n  // The 95th percentile of the window, not its maximum (2026-11-29): one\n  // hitch of 6 ms or more held the target at smooth_max for 120 frames, up to\n  // 6 ms more latency on every frame for a second. The few slower frames go\n  // out when they are ready.\n  uint64_t sorted[120];\n  std::copy(std::begin(tails), std::end(tails), sorted);\n  std::sort(std::begin(sorted), std::end(sorted));\n  uint64_t target_tail = sorted[120 * 95 / 100];\n  target_tail += freq * 3 / 10000;  // +0,3 ms\n  g_pacing_lead_ticks.store(tail_index >= 120 ? target_tail : 0, std::memory_order_relaxed);\n  if (smooth_max_ms_ <= 0) {\n    return;  // measured for the pacer only\n  }\n  // With G-Sync / FreeSync the display shows every present when it comes, so a\n  // frame over the target goes out late and the next one early: a visible jerk.\n  // MEASURED in races (2026-11-29, 116 fps): presents 4-14 ms apart in many 10 s\n  // windows, the frames taking 6.7-11 ms. The V-Sync grid hides that, it has 4\n  // ms either way. There the target covers every frame the cap can still even\n  // out: the slowest one up to the median + frame_pacing_smooth_max_ms (a\n  // hitch beyond that is left out, it would only make every frame wait).\n  const uint64_t cap_ticks = freq * uint64_t(smooth_max_ms_) / 1000;\n  if (REXCVAR_GET(frame_pacing_vrr)) {\n    const uint64_t limit = sorted[60] + cap_ticks;\n    for (int i = 119; i >= 0; --i) {\n      if (sorted[i] <= limit) {\n        target_tail = std::max(target_tail, sorted[i] + freq * 3 / 10000);\n        break;\n      }\n    }\n  }\n  // For the [latency] line: frames ready after the previous frame\'s target\n  // (they go out late against the schedule the frames before them kept).\n  static uint64_t previous_target_tail = 0;\n  if (previous_target_tail && tail > previous_target_tail) {\n    ++g_smooth_late_frames;\n    g_smooth_late_max_ms = std::max(\n        g_smooth_late_max_ms, double(tail - previous_target_tail) * 1000.0 / double(freq));\n  }\n  previous_target_tail = target_tail;\n  smooth_last_target_ms_ = double(target_tail) * 1000.0 / double(freq);\n  // frame_pacing_smooth_max_ms caps the wait, not the target (2026-11-29):\n  // with frame_pacing_after_swap the release is the frame\'s start, and the\n  // frame\'s own 5-7 ms were over a 6 ms target, so nothing was evened out\n  // (MEASURED with G-Sync at 116 fps: presents 6.6-10.5 ms apart, p1-p99).\n  // Before the hand-off moved, the tail was 2-3 ms and both caps the same.\n  uint64_t target = release_ticks + target_tail;\n  target = std::min(target, now + cap_ticks);\n  if (now < target) {\n    smooth_last_wait_ms_ = double(target - now) * 1000.0 / double(freq);\n    if (smooth_last_wait_ms_ > 1.5) {\n      rex::thread::Sleep(std::chrono::milliseconds(int(smooth_last_wait_ms_ - 1.0)));\n    }\n    while (rex::chrono::Clock::QueryHostTickCount() < target) {\n#if defined(_WIN32)\n      YieldProcessor();  // no SwitchToThread: the time slice could go elsewhere\n#else\n      rex::thread::MaybeYield();\n#endif\n    }\n  }\n}\n\nbool CommandProcessor::ExecutePacketType3_XE_SWAP(memory::RingBuffer* reader, uint32_t packet,\n                                                  uint32_t count) {\n  SCOPE_profile_cpu_f("gpu");\n  CaptureSwap();\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #10',
     '  uint32_t frontbuffer_height = reader->ReadAndSwap<uint32_t>();\n  reader->AdvanceRead((count - 4) * sizeof(uint32_t));\n\n  IssueSwap(frontbuffer_ptr, frontbuffer_width, frontbuffer_height);\n\n',
     '  uint32_t frontbuffer_height = reader->ReadAndSwap<uint32_t>();\n  // PARCHE LOCAL - latencia: VdSwap anade el momento en que el juego entrego\n  // el fotograma (xboxkrnl_video.cpp).\n  // Y, con 8 palabras, el momento en que se solto tras la espera del ritmo.\n  uint64_t vdswap_ticks = 0, release_ticks = 0;\n  uint32_t extra_read = 4;\n  if (count >= 6) {\n    const uint32_t ticks_lo = reader->ReadAndSwap<uint32_t>();\n    const uint32_t ticks_hi = reader->ReadAndSwap<uint32_t>();\n    vdswap_ticks = uint64_t(ticks_lo) | (uint64_t(ticks_hi) << 32);\n    extra_read = 6;\n  }\n  if (count >= 8) {\n    const uint32_t ticks_lo = reader->ReadAndSwap<uint32_t>();\n    const uint32_t ticks_hi = reader->ReadAndSwap<uint32_t>();\n    release_ticks = uint64_t(ticks_lo) | (uint64_t(ticks_hi) << 32);\n    extra_read = 8;\n  }\n  reader->AdvanceRead((count - extra_read) * sizeof(uint32_t));\n\n  // PARCHE LOCAL - ritmo de los flips (frame_pacing_fps)\n  //\n  // Con vblank de 60 Hz el juego coloca cada flip en una "ranura" de vblank, y\n  // si llega tarde por un pelo pierde la ranura entera: los flips salian cada\n  // 16,6, 33 o 50 ms en vez de cada 33 -el tiron que se veia a "30 fps"-. La\n  // forma buena es darle vblanks rapidos (guest_vblank_rate alto, no pierde\n  // ninguna) y marcar el ritmo aqui con un reloj preciso: un flip cada\n  // 1/frame_pacing_fps segundos, contando desde el flip PREVISTO y no desde el\n  // real, para que un retraso suelto no desplace a todos los demas.\n  //\n  // MEDIDO en el menu (vblank 1000 Hz, sin vsync): 30 fps con flips cada\n  // 33,1-33,5 ms, 60 fps con 16,4-16,9 ms. Con vsync del host encima vuelve a\n  // haber dos relojes y temblor de un refresco del monitor.\n  //\n  // Y el reloj va enganchado al del monitor. Un monitor "de 120 Hz" midio\n  // 120,2429 Hz: con un reloj propio de 60,000 fps cada 8,3 s sobraba o\n  // faltaba un refresco, y se veia como un tiron periodico. Asi que, en\n  // Windows, el periodo es un multiplo exacto del refresco real que da el\n  // compositor (DwmGetCompositionTimingInfo, en unidades de QPC como nuestro\n  // reloj) y la fase queda a un cuarto de refresco despues de un vblank, lejos\n  // del borde entre dos refrescos.\n  //\n  // PERO solo con vsync (frame_pacing_display_lock = 1). Con G-Sync/FreeSync\n  // el "vblank" que da el compositor es el de nuestro propio present, y\n  // recolocar la fase sobre el cada segundo desplazaba el reloj hasta medio\n  // refresco. MEDIDO conduciendo sin vsync con G-Sync: 59,8 fps y flips de\n  // 12,4 a 20,8 ms (16,7 +- 4,2 = medio refresco a 120 Hz).\n  //\n  // Desde que el ritmo va en el hilo del juego (frame_pacing_at_guest, en\n  // VdSwap) aqui solo se aplica si ese ajuste esta apagado. El codigo del\n  // ritmo vive en rex/graphics/frame_pacer.h para los dos sitios.\n  double diag_late_ms = 0.0, diag_sleep_ms = 0.0, diag_over_ms = 0.0, diag_period_ms = 0.0;\n  bool diag_reset = false;\n  if (const double pacing_fps =\n          REXCVAR_GET(frame_pacing_at_guest)\n              ? 0.0\n              : PacingFps(REXCVAR_GET(frame_pacing_fps), REXCVAR_GET(frame_pacing_vrr));\n      pacing_fps > 0.0) {\n    const int32_t display_lock = REXCVAR_GET(frame_pacing_display_lock);\n    const FramePacerTiming t =\n        PaceFrame(pacing_fps,\n                  !REXCVAR_GET(frame_pacing_vrr) &&\n                      (display_lock == 2 || (display_lock == 1 && REXCVAR_GET(vsync))),\n                  REXCVAR_GET(frame_pacing_phase));\n    diag_late_ms = t.late_ms;\n    diag_sleep_ms = t.sleep_ms;\n    diag_over_ms = t.over_ms;\n    diag_period_ms = t.period_ms;\n    diag_reset = t.reset;\n  }\n\n  // PARCHE LOCAL - suavizado con el ritmo en el juego. El fotograma sale del\n  // VdSwap a un ritmo exacto, pero al procesador de comandos todavia le queda\n  // el final del fotograma, y eso varia: MEDIDO en el menu, presents cada\n  // 14,9-18,6 ms en vez de 16,2-17,0. Asi que cada fotograma se presenta a la\n  // misma distancia de su suelta: el maximo de ese resto en los ultimos 120\n  // fotogramas (+0,3 ms), con un tope de frame_pacing_smooth_max_ms. Se\n  // cambia algo de latencia (la diferencia entre ese maximo y el resto de\n  // cada fotograma) por intervalos regulares.\n  double smooth_target_ms = 0.0, smooth_wait_ms = 0.0;\n  smooth_release_ticks_ = 0;\n  smooth_last_target_ms_ = smooth_last_wait_ms_ = 0.0;\n  // Paced at all (a target, or the G-Sync / FreeSync cap at Unlimited).\n  // Also with the smoothing off: the lead the pacer needs is measured there.\n  if (release_ticks && REXCVAR_GET(frame_pacing_at_guest) &&\n      PacingFps(REXCVAR_GET(frame_pacing_fps), REXCVAR_GET(frame_pacing_vrr)) > 0.0) {\n    smooth_release_ticks_ = release_ticks;\n    smooth_max_ms_ = std::max(0, REXCVAR_GET(frame_pacing_smooth_max_ms));\n  }\n  // A backend that waits for the native frame inside IssueSwap pads after\n  // that wait (2026-11-29: the native renderer\'s part came after the padding\n  // and was not evened out); the others here.\n  if (!SmoothsInIssueSwap()) {\n    WaitSmoothTarget();\n  }\n\n  const uint64_t swap_start = rex::chrono::Clock::QueryHostTickCount();\n  IssueSwap(frontbuffer_ptr, frontbuffer_width, frontbuffer_height);\n  smooth_release_ticks_ = 0;\n  smooth_target_ms = smooth_last_target_ms_;\n  smooth_wait_ms = smooth_last_wait_ms_;\n  const uint64_t swap_end = rex::chrono::Clock::QueryHostTickCount();\n  if (vdswap_ticks) {\n    g_last_output_vdswap_ticks.store(vdswap_ticks, std::memory_order_release);\n  }\n\n  // PARCHE LOCAL - desglose de los fotogramas lentos\n  //\n  // Cada fotograma que llega tarde al ritmo (o, sin ritmo, que tarda mas de\n  // 25 ms) deja una linea con en que se fue el tiempo desde el flip anterior.\n  // Las esperas a la GPU de occlusion dentro de un WAIT_REG_MEM cuentan en los\n  // dos apartados.\n  if (REXCVAR_GET(log_guest_fps)) {\n    static uint64_t prev_swap_end = 0;\n    static uint64_t window_start = 0;\n    static uint32_t lines = 0, suppressed = 0;\n    const double f = 1000.0 / double(rex::chrono::Clock::QueryHostTickFrequency());\n\n    // PARCHE LOCAL - latencia: desde que el juego entrega el fotograma\n    // (VdSwap) hasta que sale hacia el presentador (IssueSwap), y cuanto de\n    // eso es la espera del ritmo. Cada 10 s: minimo, media y maximo.\n    {\n      static uint64_t lat_window = 0;\n      static uint32_t lat_n = 0;\n      static double lat_sum = 0.0, lat_min = 1e9, lat_max = 0.0, pace_sum = 0.0;\n      static double rel_sum = 0.0, smooth_sum = 0.0;\n      static uint32_t rel_n = 0;\n      // Desde que el juego empezo este fotograma (la suelta del anterior, que\n      // es cuando lee el mando) hasta que sale: la latencia de entrada que\n      // depende de nosotros.\n      static uint64_t prev_release = 0;\n      static double input_sum = 0.0, input_max = 0.0;\n      static uint32_t input_n = 0;\n      // With the wait after the hand-off (frame_pacing_after_swap) the packet\n      // carries this frame\'s own start; before, the release after VdSwap\'s\n      // wait, which is where the next frame starts.\n      const uint64_t frame_start =\n          REXCVAR_GET(frame_pacing_after_swap) && REXCVAR_GET(frame_pacing_at_guest)\n              ? release_ticks\n              : prev_release;\n      if (frame_start && release_ticks && swap_end > frame_start) {\n        const double input_ms = double(swap_end - frame_start) * f;\n        if (input_ms < 1000.0) {\n          input_sum += input_ms;\n          input_max = std::max(input_max, input_ms);\n          ++input_n;\n        }\n      }\n      prev_release = release_ticks;\n      if (release_ticks && swap_end > release_ticks) {\n        const double rel_ms = double(swap_end - release_ticks) * f;\n        if (rel_ms < 1000.0) {\n          rel_sum += rel_ms;\n          smooth_sum += smooth_target_ms;\n          ++rel_n;\n        }\n      }\n      if (vdswap_ticks && swap_end > vdswap_ticks) {\n        const double lat_ms = double(swap_end - vdswap_ticks) * f;\n        if (lat_ms < 1000.0) {\n          ++lat_n;\n          lat_sum += lat_ms;\n          lat_min = std::min(lat_min, lat_ms);\n          lat_max = std::max(lat_max, lat_ms);\n          pace_sum += diag_sleep_ms;\n        }\n      }\n      if (!lat_window) {\n        lat_window = swap_end;\n      } else if (swap_end - lat_window >= rex::chrono::Clock::QueryHostTickFrequency() * 10) {\n        if (lat_n) {\n          REXGPU_INFO(\n              "[latency] VdSwap -> output {:.1f} ms avg ({:.1f}-{:.1f}) | pacing wait "\n              "here {:.1f} ms | release -> output {:.1f} ms (smoothed to {:.1f}, {} frames "\n              "later than that, by {:.1f} ms at most) | frame start -> output {:.1f} ms avg, "\n              "{:.1f} max",\n              lat_sum / lat_n, lat_min, lat_max, pace_sum / lat_n,\n              rel_n ? rel_sum / rel_n : 0.0, rel_n ? smooth_sum / rel_n : 0.0,\n              g_smooth_late_frames, g_smooth_late_max_ms,\n              input_n ? input_sum / input_n : 0.0, input_max);\n        }\n        g_smooth_late_frames = 0;\n        g_smooth_late_max_ms = 0.0;\n        lat_window = swap_end;\n        lat_n = 0;\n        rel_n = 0;\n        input_n = 0;\n        input_sum = input_max = 0.0;\n        rel_sum = smooth_sum = 0.0;\n        lat_sum = pace_sum = 0.0;\n        lat_min = 1e9;\n        lat_max = 0.0;\n      }\n    }\n    if (prev_swap_end) {\n      const double frame_ms = double(swap_start - prev_swap_end) * f;\n      const bool slow = diag_period_ms > 0.0 ? diag_late_ms > 2.0 : frame_ms > 25.0;\n      if (!window_start || swap_end - window_start >\n                               rex::chrono::Clock::QueryHostTickFrequency() * 10) {\n        if (suppressed) {\n          REXGPU_INFO("[slow frame] ... and {} more not logged", suppressed);\n        }\n        window_start = swap_end;\n        lines = suppressed = 0;\n      }\n      if (slow && !diag_reset) {\n        if (lines < 30) {\n          ++lines;\n          const double idle = double(g_frame_diag.idle) * f;\n          const double wait_reg = double(g_frame_diag.wait_reg) * f;\n          const double gpu_wait = double(g_frame_diag.gpu_wait) * f;\n          const double work = frame_ms - diag_sleep_ms - idle - wait_reg;\n          REXGPU_INFO(\n              "[slow frame] {:.1f} ms, late {:.1f} | no game commands {:.1f} | "\n              "WAIT_REG_MEM {:.1f} ({}x) | GPU occlusion {:.1f} ({}x) | swap {:.1f} | "\n              "pacer slept {:.1f} +{:.1f} | rest (CP working) {:.1f}",\n              frame_ms, diag_late_ms, idle, g_frame_diag.wait_reg_n ? wait_reg : 0.0,\n              g_frame_diag.wait_reg_n, gpu_wait, g_frame_diag.gpu_wait_n,\n              double(swap_end - swap_start) * f, diag_sleep_ms, diag_over_ms, work);\n          // Y el trabajo, por apartados (solo los de mas de 0,3 ms).\n          std::string partes;\n          for (int i = 0; i < kFrameDiagBuckets; ++i) {\n            const double ms = double(g_frame_diag.bucket[i]) * f;\n            if (ms >= 0.3) {\n              partes += fmt::format(" | {} {:.1f} ({}x)", kFrameDiagBucketNames[i], ms,\n                                    g_frame_diag.bucket_n[i]);\n            }\n          }\n          if (g_frame_diag_enabled) {\n            REXGPU_INFO("[slow frame]   work:{}", partes.empty() ? " (nothing measurable)" : partes);\n          }\n        } else {\n          ++suppressed;\n        }\n      }\n    }\n    prev_swap_end = swap_end;\n  }\n  g_frame_diag = FrameDiag{};\n  g_frame_stats_enabled = REXCVAR_GET(log_guest_fps);\n  g_frame_diag_enabled = g_frame_stats_enabled && REXCVAR_GET(log_frame_breakdown);\n\n  // PARCHE LOCAL - fps del guest en el log\n  //\n  // Cuantas veces presenta el juego por segundo, medido aqui y no en el host:\n  // es lo unico que dice si guest_vblank_rate cambio de verdad el ritmo del\n  // juego. Una linea cada 10 s, solo con log_guest_fps.\n  if (REXCVAR_GET(log_guest_fps)) {\n    static uint64_t window_start = 0;\n    static uint64_t last_swap = 0;\n    static uint32_t swaps = 0;\n    // La media dice poco de un tiron: se apuntan tambien el abstand minimo y\n    // maximo entre fotogramas y cuantos pasaron de 25 y de 50 ms.\n    static double min_ms = 1e9, max_ms = 0.0;\n    static uint32_t over25 = 0, over50 = 0;\n    const uint64_t now = rex::chrono::Clock::QueryHostTickCount();\n    const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n    if (!window_start) {\n      window_start = now;\n    }\n    if (last_swap) {\n      const double ms = double(now - last_swap) * 1000.0 / double(freq);\n      min_ms = std::min(min_ms, ms);\n      max_ms = std::max(max_ms, ms);\n      over25 += ms > 25.0;\n      over50 += ms > 50.0;\n    }\n    last_swap = now;\n    ++swaps;\n    if (now - window_start >= freq * 10) {\n      REXGPU_INFO("[guest fps] {:.1f} swaps/s | frame {:.1f}-{:.1f} ms | >25ms {} | >50ms {}",\n                  swaps * double(freq) / double(now - window_start), min_ms, max_ms, over25,\n                  over50);\n      window_start = now;\n      swaps = 0;\n      min_ms = 1e9;\n      max_ms = 0.0;\n      over25 = over50 = 0;\n    }\n  }\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #11',
     '  bool is_memory = (wait_info & 0x10) != 0;\n\n  bool matched = false;\n  do {\n',
     '  bool is_memory = (wait_info & 0x10) != 0;\n\n  const uint64_t wait_start = rex::chrono::Clock::QueryHostTickCount();\n  bool matched = false;\n  do {\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #12',
     '        PrepareForWait();\n        if (!REXCVAR_GET(vsync)) {\n          // User wants it fast and dangerous.\n          rex::thread::MaybeYield();\n        } else {\n          rex::thread::Sleep(std::chrono::milliseconds(wait / 0x100));\n        }\n',
     '        PrepareForWait();\n        // PARCHE LOCAL - espera activa los 2 primeros ms, y solo despues\n        // dormir 1 ms por vuelta.\n        //\n        // Antes, con vsync, cada vuelta dormia wait/0x100 ms (y el Sleep de\n        // Windows redondea a 15,6 ms si nadie sube la resolucion del reloj).\n        // NFS Most Wanted hace muchas de estas esperas por fotograma y casi\n        // todas se resuelven en microsegundos: la suma de dormidas le costaba\n        // mas de un periodo de vblank por fotograma. MEDIDO: con vsync, 30 fps\n        // y flips cada 16/33/50 ms; sin vsync -que aqui solo cedia el hilo-,\n        // cientos de fps y flips regulares.\n        const double waited_ms =\n            double(rex::chrono::Clock::QueryHostTickCount() - wait_start) * 1000.0 /\n            double(rex::chrono::Clock::QueryHostTickFrequency());\n        if (!REXCVAR_GET(vsync) || waited_ms < 2.0) {\n          rex::thread::MaybeYield();\n        } else {\n          rex::thread::Sleep(std::chrono::milliseconds(1));\n        }\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #13',
     '  } while (!matched);\n\n',
     '  } while (!matched);\n\n  if (const uint64_t waited = rex::chrono::Clock::QueryHostTickCount() - wait_start;\n      waited > rex::chrono::Clock::QueryHostTickFrequency() / 10000) {  // > 0,1 ms\n    g_frame_diag.wait_reg += waited;\n    ++g_frame_diag.wait_reg_n;\n  }\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #14',
     '\nbool CommandProcessor::ExecutePacketType3Draw(memory::RingBuffer* reader, uint32_t packet,\n',
     '\n// PARCHE LOCAL - render capture (gpu_capture_frame). Same register order as\n// kShadowGroups in the app\'s render_capture.cpp: the ranges the guest D3D\n// device keeps a shadow of. Record: u32 \'DRAW\', u32 sequence, u32 prim type,\n// u32 index count, u32 source select, u32 indexed, u32 DMA base, u32 killed by\n// a viz query (not drawn), then vertex and pixel shader: u32 guest address of\n// the last IM_LOAD, u32 microcode dwords, u64 microcode hash; u32 count, count\n// values.\nnamespace {\nstruct CaptureRange {\n  uint32_t first, count;\n};\nconstexpr CaptureRange kCaptureRanges[] = {\n    {0x2000, 16}, {0x2100, 21}, {0x2180, 5},     {0x2200, 12},  {0x2280, 21}, {0x2300, 38},\n    {0x2380, 8},  {0x4000, 1024}, {0x4400, 1024}, {0x4800, 192}, {0x4900, 40},\n};\nuint64_t g_capture_swaps = 0;\n// Guest address of the last IM_LOAD per shader type (0 vertex, 1 pixel).\nuint32_t g_capture_shader_address[2] = {};\nFILE* g_capture_file = nullptr;\nuint64_t g_capture_file_frame = 0;\nuint32_t g_capture_sequence = 0;\n// capture_ucode_N.bin: every shader the draws of the frame ran, once:\n// u32 \'UCOD\', u32 hash low, u32 hash high, u32 dwords, big-endian microcode.\n// The game side cannot always tell (the library patches and links shaders\n// into scratch memory); the replay takes them from here.\nFILE* g_capture_ucode_file = nullptr;\nstd::vector<uint64_t> g_capture_ucode_written;\n\nvoid CaptureMicrocode(const Shader* shader) {\n  if (!shader || !g_capture_ucode_file) {\n    return;\n  }\n  const uint64_t hash = shader->ucode_data_hash();\n  if (std::find(g_capture_ucode_written.begin(), g_capture_ucode_written.end(), hash) !=\n      g_capture_ucode_written.end()) {\n    return;\n  }\n  g_capture_ucode_written.push_back(hash);\n  const uint32_t header[4] = {0x444F4355, uint32_t(hash), uint32_t(hash >> 32),\n                              uint32_t(shader->ucode_dword_count())};\n  std::fwrite(header, sizeof(header), 1, g_capture_ucode_file);\n  for (uint32_t dword : shader->ucode_data()) {\n    const uint32_t big = rex::byte_swap(dword);\n    std::fwrite(&big, sizeof(big), 1, g_capture_ucode_file);\n  }\n}\n}  // namespace\n\nstatic void CaptureSwap() {\n  ++g_capture_swaps;\n  if (g_capture_file && g_capture_swaps > g_capture_file_frame) {\n    std::fclose(g_capture_file);\n    g_capture_file = nullptr;\n    if (g_capture_ucode_file) {\n      std::fclose(g_capture_ucode_file);\n      g_capture_ucode_file = nullptr;\n    }\n    REXGPU_INFO("[render capture] GPU side: frame {} done, {} draws, {} shaders",\n                g_capture_file_frame, g_capture_sequence, g_capture_ucode_written.size());\n  }\n}\n\nstatic void CaptureDraw(const RegisterFile& regs, uint32_t prim_type, uint32_t num_indices,\n                        uint32_t source_select, bool indexed, uint32_t dma_base,\n                        bool killed_by_viz_query, const Shader* vs, const Shader* ps) {\n  const int32_t target = REXCVAR_GET(gpu_capture_frame);\n  if (target <= 0 || g_capture_swaps != uint64_t(target)) {\n    return;\n  }\n  if (!g_capture_file) {\n    const std::string path = "capture_cp_" + std::to_string(g_capture_swaps) + ".bin";\n    g_capture_file = std::fopen(path.c_str(), "wb");\n    g_capture_file_frame = g_capture_swaps;\n    g_capture_sequence = 0;\n    REXGPU_INFO("[render capture] GPU side: writing frame {} to {}", g_capture_swaps, path);\n    if (!g_capture_file) {\n      return;\n    }\n    g_capture_ucode_file =\n        std::fopen(("capture_ucode_" + std::to_string(g_capture_swaps) + ".bin").c_str(), "wb");\n    g_capture_ucode_written.clear();\n  }\n  CaptureMicrocode(vs);\n  CaptureMicrocode(ps);\n  const uint64_t vs_hash = vs ? vs->ucode_data_hash() : 0;\n  const uint64_t ps_hash = ps ? ps->ucode_data_hash() : 0;\n  uint32_t header[17] = {0x57415244,\n                         g_capture_sequence++,\n                         prim_type,\n                         num_indices,\n                         source_select,\n                         indexed ? 1u : 0u,\n                         dma_base,\n                         killed_by_viz_query ? 1u : 0u,\n                         g_capture_shader_address[0],\n                         vs ? uint32_t(vs->ucode_dword_count()) : 0u,\n                         uint32_t(vs_hash),\n                         uint32_t(vs_hash >> 32),\n                         g_capture_shader_address[1],\n                         ps ? uint32_t(ps->ucode_dword_count()) : 0u,\n                         uint32_t(ps_hash),\n                         uint32_t(ps_hash >> 32),\n                         0};\n  uint32_t n = 0;\n  for (const CaptureRange& r : kCaptureRanges) {\n    n += r.count;\n  }\n  header[16] = n;\n  std::fwrite(header, sizeof(header), 1, g_capture_file);\n  for (const CaptureRange& r : kCaptureRanges) {\n    std::fwrite(regs.values + r.first, sizeof(uint32_t), r.count, g_capture_file);\n  }\n}\n\n// PARCHE LOCAL - native renderer (NFSMW app/src/native/parallel.cpp): whether\n// the game draws its frames itself and shows them (IssueSwap takes its\n// picture). The executable exports NfsmwNativeSkipEmulation, looked up once;\n// the call is an atomic load and runs for every draw packet and shader load.\nstatic bool NativeRendererDraws() {\n#if defined(_WIN32)\n  using NativeSkipFunction = bool (*)();\n  static const NativeSkipFunction native_skip = reinterpret_cast<NativeSkipFunction>(\n      GetProcAddress(GetModuleHandleW(nullptr), "NfsmwNativeSkipEmulation"));\n  return native_skip && native_skip();\n#else\n  return false;\n#endif\n}\n\n// PARCHE LOCAL - shader loads while the native renderer draws: only the\n// emulated draws use the active shaders, so IM_LOAD and IM_LOAD_IMMEDIATE do\n// not hash and look the microcode up then (thousands of loads a frame). The\n// last load per type is kept and loaded at the first draw the emulation runs\n// again (native_renderer_skip_emulation switched off, or a render capture).\n// Microcode inline in the command buffer is copied, since the ring is reused.\nnamespace {\nstruct DeferredShaderLoad {\n  bool pending = false;\n  bool immediate = false;\n  uint32_t address = 0;\n  uint32_t dword_count = 0;\n  std::vector<uint32_t> microcode;\n};\nDeferredShaderLoad g_deferred_shader_loads[2];\n}  // namespace\n\nbool CommandProcessor::ExecutePacketType3Draw(memory::RingBuffer* reader, uint32_t packet,\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #15',
     '  if (draw_succeeded) {\n    auto viz_query = register_file_->Get<reg::PA_SC_VIZ_QUERY>();\n    if (!(viz_query.viz_query_ena && viz_query.kill_pix_post_hi_z)) {\n',
     '  if (draw_succeeded) {\n    const bool native_draws = NativeRendererDraws();\n    if (!native_draws || REXCVAR_GET(gpu_capture_frame) > 0) {\n      // PARCHE LOCAL - the shader loads deferred while the native renderer\n      // drew (g_deferred_shader_loads above).\n      for (uint32_t type = 0; type < 2; ++type) {\n        DeferredShaderLoad& load = g_deferred_shader_loads[type];\n        if (!load.pending) {\n          continue;\n        }\n        load.pending = false;\n        const uint32_t* microcode = load.immediate\n                                        ? load.microcode.data()\n                                        : memory_->TranslatePhysical<uint32_t*>(load.address);\n        Shader* shader =\n            LoadShader(xenos::ShaderType(type), load.address, microcode, load.dword_count);\n        if (type == uint32_t(xenos::ShaderType::kVertex)) {\n          active_vertex_shader_ = shader;\n        } else {\n          active_pixel_shader_ = shader;\n        }\n      }\n    }\n    {\n      auto capture_viz = register_file_->Get<reg::PA_SC_VIZ_QUERY>();\n      CaptureDraw(*register_file_, uint32_t(vgt_draw_initiator.prim_type),\n                  vgt_draw_initiator.num_indices, uint32_t(vgt_draw_initiator.source_select),\n                  is_indexed, is_indexed ? index_buffer_info.guest_base : 0,\n                  capture_viz.viz_query_ena && capture_viz.kill_pix_post_hi_z,\n                  active_vertex_shader_, active_pixel_shader_);\n    }\n    auto viz_query = register_file_->Get<reg::PA_SC_VIZ_QUERY>();\n    // PARCHE LOCAL - native renderer (NFSMW app/src/native/parallel.cpp):\n    // while the game draws its frames itself and shows them (IssueSwap takes\n    // its picture), the emulated draws and resolves are skipped. The rest of\n    // the command stream (registers, fences, swaps) runs as before.\n    if (native_draws) {\n      return true;\n    }\n    if (!(viz_query.viz_query_ena && viz_query.kill_pix_post_hi_z)) {\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #16',
     '  assert_true(start == 0);\n\n',
     '  assert_true(start == 0);\n  if (uint32_t(shader_type) < 2) {\n    g_capture_shader_address[uint32_t(shader_type)] = addr;\n    // PARCHE LOCAL - while the native renderer draws, only remember the load\n    // (g_deferred_shader_loads).\n    DeferredShaderLoad& load = g_deferred_shader_loads[uint32_t(shader_type)];\n    load.pending = NativeRendererDraws();\n    if (load.pending) {\n      load.immediate = false;\n      load.address = addr;\n      load.dword_count = size_dwords;\n      return true;\n    }\n  }\n\n'),
    ('src/graphics/command_processor.cpp',
     'graphics/command_processor.cpp #17',
     '  assert_true(count - 2 >= size_dwords);\n  auto shader = LoadShader(shader_type, uint32_t(reader->read_ptr()),\n',
     '  assert_true(count - 2 >= size_dwords);\n  if (uint32_t(shader_type) < 2) {\n    // PARCHE LOCAL - while the native renderer draws, only keep a copy of the\n    // microcode (g_deferred_shader_loads); the ring is reused.\n    DeferredShaderLoad& load = g_deferred_shader_loads[uint32_t(shader_type)];\n    load.pending = NativeRendererDraws();\n    if (load.pending) {\n      const uint32_t* microcode = reinterpret_cast<const uint32_t*>(reader->read_ptr());\n      load.immediate = true;\n      load.address = uint32_t(reader->read_ptr());\n      load.dword_count = size_dwords;\n      load.microcode.assign(microcode, microcode + size_dwords);\n      reader->AdvanceRead(size_dwords * sizeof(uint32_t));\n      return true;\n    }\n  }\n  auto shader = LoadShader(shader_type, uint32_t(reader->read_ptr()),\n'),
    ('include/rex/graphics/command_processor.h',
     'graphics/command_processor.h #1',
     '                         uint32_t frontbuffer_height) = 0;\n\n',
     "                         uint32_t frontbuffer_height) = 0;\n\n  // PARCHE LOCAL - frame smoothing (frame_pacing_smooth_max_ms): the host\n  // tick the frame being swapped should go out at, set before IssueSwap. A\n  // backend that first waits for the game's native frame inside IssueSwap\n  // pads after that wait (SmoothsInIssueSwap), so the smoothing also evens\n  // out the native renderer's part; the others are padded before IssueSwap.\n  // The swapped frame's release (0 = no smoothing for it) and the limit;\n  // WaitSmoothTarget measures the time since the release there, keeps the\n  // 95th percentile of the last 120 and pads to it, once per swap.\n  uint64_t smooth_release_ticks_ = 0;\n  int32_t smooth_max_ms_ = 0;\n  double smooth_last_target_ms_ = 0.0, smooth_last_wait_ms_ = 0.0;\n  virtual bool SmoothsInIssueSwap() const { return false; }\n  void WaitSmoothTarget();\n\n"),
    ('include/rex/graphics/d3d12/command_processor.h',
     'd3d12/command_processor.h #1',
     '                 uint32_t frontbuffer_height) override;\n\n  void OnPrimaryBufferEnd() override;\n\n',
     '                 uint32_t frontbuffer_height) override;\n  // PARCHE LOCAL - IssueSwap pads after waiting for the native frame.\n  bool SmoothsInIssueSwap() const override { return true; }\n\n  void OnPrimaryBufferEnd() override;\n\n  // PARCHE LOCAL - occlusion queries diferidas: al quedarse sin comandos, o\n  // cuando el guest espera un registro, se entregan los resultados pendientes.\n  void PrepareForWait() override;\n\n'),
    ('include/rex/graphics/d3d12/command_processor.h',
     'd3d12/command_processor.h #2',
     '  void ShutdownOcclusionQueryResources();\n  bool BeginGuestOcclusionQuery(uint32_t sample_count_address);\n  bool EndGuestOcclusionQuery(uint32_t sample_count_address,\n                              xenos::xe_gpu_depth_sample_counts* sample_counts);\n  bool AcquireOcclusionQueryIndex(uint32_t& host_index_out);\n  void DisableHostOcclusionQueries();\n  uint64_t NormalizeOcclusionSamples(uint64_t samples) const;\n',
     '  void ShutdownOcclusionQueryResources();\n  bool AcquireOcclusionQueryIndex(uint32_t& host_index_out);\n  void DisableHostOcclusionQueries();\n  // PARCHE LOCAL - ZPD como contador continuo.\n  void ZpdOpenSegment();\n  void ZpdCloseSegment();\n  void ProcessPendingOcclusionQueries(bool wait);\n  uint64_t NormalizeOcclusionSamples(uint64_t samples) const;\n'),
    ('include/rex/graphics/d3d12/command_processor.h',
     'd3d12/command_processor.h #3',
     '  } active_occlusion_query_;\n  struct VertexBufferState {\n',
     '  } active_occlusion_query_;\n  // PARCHE LOCAL - ZPD como contador continuo (la idea de Xenia Edge,\n  // 3d233a5 "Rewrite ZPD as a running sample counter").\n  //\n  // La Xenos no tiene consultas con principio y fin: tiene un contador de\n  // muestras que no para, y cada EVENT_WRITE_ZPD vuelca su valor en\n  // RB_SAMPLE_COUNT_ADDR; el D3D del juego resta dos volcados. Aqui cada\n  // evento cierra el intervalo medido desde el anterior, pone en cola su\n  // informe y abre el siguiente. Un intervalo puede partirse en varios\n  // segmentos si termina una submission por medio (una consulta de D3D12 no\n  // puede cruzar listas de comandos).\n  struct ZpdSegment {\n    uint32_t host_index = 0;\n    uint64_t submission = 0;\n  };\n  struct ZpdReport {\n    uint32_t address = 0;\n    std::vector<ZpdSegment> segments;\n  };\n  std::vector<ZpdSegment> zpd_interval_segments_;\n  std::deque<ZpdReport> zpd_reports_;\n  bool zpd_segment_reopen_ = false;\n  uint32_t zpd_counter_ = 0;\n  struct VertexBufferState {\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #1',
     '#include <sstream>\n#include <utility>\n',
     '#include <sstream>\n#include <string>\n#include <unordered_map>\n#include <utility>\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #2',
     '\nREXCVAR_DEFINE_BOOL(d3d12_submit_on_primary_buffer_end, true, "GPU/D3D12",\n                    "Submit command list when PM4 primary buffer ends")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\n',
     '\n// graphics/command_processor.cpp\nREXCVAR_DECLARE(bool, gpu_register_block_writes);\n\n// PARCHE LOCAL - resolve readback only for small resolves.\nREXCVAR_DEFINE_INT32(readback_resolve_max_kb, 0, "GPU",\n                     "With readback_resolve, copy only resolves up to this many KB back to guest "\n                     "memory (0 = all). Large resolves are render targets the GPU samples, the "\n                     "CPU reads small ones (like the average brightness for exposure).")\n    .range(0, 1 << 20)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\nREXCVAR_DEFINE_BOOL(d3d12_submit_on_primary_buffer_end, true, "GPU/D3D12",\n                    "Submit command list when PM4 primary buffer ends")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\nnamespace rex::graphics {\n// PARCHE LOCAL - desglose de los fotogramas lentos (graphics/command_processor.cpp).\nvoid FrameDiagAddGpuWait(uint64_t ticks);\nbool FrameDiagEnabled();\nvoid FrameDiagAddBucket(int bucket, uint64_t ticks);\nbool FrameStatsEnabled();\n}  // namespace rex::graphics\n\nnamespace {\n// Mismo orden que kFrameDiagBucketNames en graphics/command_processor.cpp.\nenum DiagBucket {\n  kDiagShader,\n  kDiagPrimitive,\n  kDiagRenderTargets,\n  kDiagPipeline,\n  kDiagTextures,\n  kDiagBindings,\n  kDiagVertexBuffers,\n  kDiagResolve,\n  kDiagGpuWait,\n  kDiagSubmit,\n};\n// Mide el ambito y lo suma al apartado; sin log_guest_fps no cuesta nada.\nclass DiagScope {\n public:\n  explicit DiagScope(DiagBucket bucket)\n      : bucket_(bucket),\n        start_(rex::graphics::FrameDiagEnabled() ? rex::chrono::Clock::QueryHostTickCount() : 0) {}\n  ~DiagScope() {\n    if (start_) {\n      rex::graphics::FrameDiagAddBucket(bucket_,\n                                        rex::chrono::Clock::QueryHostTickCount() - start_);\n    }\n  }\n  DiagScope(const DiagScope&) = delete;\n  DiagScope& operator=(const DiagScope&) = delete;\n\n private:\n  DiagBucket bucket_;\n  uint64_t start_;\n};\n}  // namespace\n\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #3',
     '\nbool D3D12CommandProcessor::ExecutePacketType3_EVENT_WRITE_ZPD(memory::RingBuffer* reader,\n                                                               uint32_t packet, uint32_t count) {\n  if (!REXCVAR_GET(occlusion_query_enable) || !occlusion_query_resources_available_) {\n    return CommandProcessor::ExecutePacketType3_EVENT_WRITE_ZPD(reader, packet, count);\n  }\n\n  const uint32_t kQueryFinished = rex::byte_swap(0xFFFFFEED);\n  assert_true(count == 1);\n',
     '\n// PARCHE LOCAL - cuentas de occlusion queries para el log (con log_guest_fps).\nnamespace {\nstruct OcclusionStats {\n  uint32_t events = 0, no_resources = 0, reports = 0, delivered = 0, waited = 0;\n  uint64_t delta_max = 0;\n  std::chrono::steady_clock::time_point window{};\n} g_occlusion_stats;\n\nvoid LogOcclusionStats(bool resources, size_t pending) {\n  auto& s = g_occlusion_stats;\n  const auto now = std::chrono::steady_clock::now();\n  if (s.window == std::chrono::steady_clock::time_point{}) {\n    s.window = now;\n  }\n  if (now - s.window < std::chrono::seconds(10)) {\n    return;\n  }\n  if (rex::cvar::GetFlagInfo("log_guest_fps") && rex::cvar::Query<bool>("log_guest_fps")) {\n    REXGPU_INFO(\n        "[occlusion] events {} | no resources {} | reports {} | delivered {} | waited {} "\n        "| queued {} | max samples per interval {} | resources {}",\n        s.events, s.no_resources, s.reports, s.delivered, s.waited, pending, s.delta_max,\n        resources ? "yes" : "no");\n  }\n  s = {};\n  s.window = now;\n}\n}  // namespace\n\n// PARCHE LOCAL - ZPD como contador continuo (ver ZpdReport en la cabecera).\n//\n// MEDIDO en NFS Most Wanted, conduciendo: ~370 eventos por segundo, y NINGUNO\n// casaba con el modelo anterior de "consulta con principio y fin en la misma\n// direccion": el volcado de antes y el de despues van a direcciones distintas.\n// Todos acababan en el valor falso de "1000 muestras visibles", y el sol y sus\n// destellos se veian a traves de edificios y puentes.\nbool D3D12CommandProcessor::ExecutePacketType3_EVENT_WRITE_ZPD(memory::RingBuffer* reader,\n                                                               uint32_t packet, uint32_t count) {\n  // PARCHE LOCAL - native renderer (NFSMW app/src/native/parallel.cpp): the\n  // game\'s own renderer counts the samples and writes the reports; the\n  // skipped emulated draws would only write zeros over them.\n  using NativeSkipFunction = bool (*)();\n  static const NativeSkipFunction native_skip = reinterpret_cast<NativeSkipFunction>(\n      GetProcAddress(GetModuleHandleW(nullptr), "NfsmwNativeSkipEmulation"));\n  if (native_skip && native_skip()) {\n    uint32_t initiator = reader->ReadAndSwap<uint32_t>();\n    WriteRegister(XE_GPU_REG_VGT_EVENT_INITIATOR, initiator & 0x3F);\n    // No host queries meanwhile: the last emulated interval was reopened at\n    // every submission (every swap) and its segments piled up unread, one per\n    // swap, for the whole session.\n    zpd_segment_reopen_ = false;\n    zpd_interval_segments_.clear();\n    return true;\n  }\n  ++g_occlusion_stats.events;\n  LogOcclusionStats(occlusion_query_resources_available_, zpd_reports_.size());\n  if (!REXCVAR_GET(occlusion_query_enable) || !occlusion_query_resources_available_) {\n    ++g_occlusion_stats.no_resources;\n    return CommandProcessor::ExecutePacketType3_EVENT_WRITE_ZPD(reader, packet, count);\n  }\n\n  assert_true(count == 1);\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #4',
     '\n  uint32_t sample_count_addr = register_file_->values[XE_GPU_REG_RB_SAMPLE_COUNT_ADDR];\n  auto* sample_counts =\n      memory_->TranslatePhysical<xenos::xe_gpu_depth_sample_counts*>(sample_count_addr);\n  if (!sample_counts) {\n    DisableHostOcclusionQueries();\n    return true;\n  }\n\n  auto write_fallback_result = [sample_counts, kQueryFinished]() -> bool {\n    auto fake_sample_count = REXCVAR_GET(query_occlusion_fake_sample_count);\n    if (fake_sample_count < 0) {\n      return true;\n    }\n    bool is_end_via_z_pass =\n        sample_counts->ZPass_A == kQueryFinished || sample_counts->ZPass_B == kQueryFinished;\n    bool is_end_via_z_fail =\n        sample_counts->ZFail_A == kQueryFinished || sample_counts->ZFail_B == kQueryFinished;\n    std::memset(sample_counts, 0, sizeof(xenos::xe_gpu_depth_sample_counts));\n    if (is_end_via_z_pass || is_end_via_z_fail) {\n      sample_counts->ZPass_A = fake_sample_count;\n      sample_counts->Total_A = fake_sample_count;\n    }\n    return true;\n  };\n\n  bool is_end_via_z_pass =\n      sample_counts->ZPass_A == kQueryFinished || sample_counts->ZPass_B == kQueryFinished;\n  bool is_end_via_z_fail =\n      sample_counts->ZFail_A == kQueryFinished || sample_counts->ZFail_B == kQueryFinished;\n  bool is_end = is_end_via_z_pass || is_end_via_z_fail;\n\n  if (!is_end) {\n    if (active_occlusion_query_.valid &&\n        active_occlusion_query_.sample_count_address != sample_count_addr) {\n      DisableHostOcclusionQueries();\n      return write_fallback_result();\n    }\n    if (!BeginGuestOcclusionQuery(sample_count_addr)) {\n      return write_fallback_result();\n    }\n    return true;\n  }\n\n  if (!active_occlusion_query_.valid ||\n      active_occlusion_query_.sample_count_address != sample_count_addr) {\n    DisableHostOcclusionQueries();\n    return write_fallback_result();\n  }\n\n  if (!EndGuestOcclusionQuery(sample_count_addr, sample_counts)) {\n    return write_fallback_result();\n  }\n\n  return true;\n',
     '\n  // Cerrar el intervalo medido desde el evento anterior, encolar su informe y\n  // abrir el siguiente.\n  ZpdCloseSegment();\n  ZpdReport report;\n  report.address = register_file_->values[XE_GPU_REG_RB_SAMPLE_COUNT_ADDR];\n  report.segments = std::move(zpd_interval_segments_);\n  zpd_interval_segments_.clear();\n  zpd_reports_.push_back(std::move(report));\n  ++g_occlusion_stats.reports;\n  ZpdOpenSegment();\n\n  ProcessPendingOcclusionQueries(false);\n  return true;\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #5',
     '\n  CommandProcessor::WriteRegistersFromMem(start_index, base, num_registers);\n}\n',
     '\n  if (!REXCVAR_GET(gpu_register_block_writes)) {\n    CommandProcessor::WriteRegistersFromMem(start_index, base, num_registers);\n    return;\n  }\n  // PARCHE LOCAL - mixed ranges in pieces. Type-0 packets (ExecutePacketType0)\n  // now come here as a whole block too; before, every register went through\n  // the virtual WriteRegister (MEASURED: ~13 % of the GPU thread in the city).\n  // Each piece gets exactly the handling a single write would: constant\n  // ranges their fast paths above, registers with side effects in\n  // CommandProcessor::WriteRegister (scratch writeback, COHER, gamma LUT,\n  // out of range) one by one, and every other register a plain copy.\n  enum class Kind { kPlain, kFloat, kBoolLoop, kFetch, kSingle };\n  auto kind_of = [](uint32_t i) {\n    if (i >= RegisterFile::kRegisterCount) return Kind::kSingle;\n    if (i >= XE_GPU_REG_SHADER_CONSTANT_000_X && i <= XE_GPU_REG_SHADER_CONSTANT_511_W)\n      return Kind::kFloat;\n    if (i >= XE_GPU_REG_SHADER_CONSTANT_FETCH_00_0 && i <= XE_GPU_REG_SHADER_CONSTANT_FETCH_31_5)\n      return Kind::kFetch;\n    if (i >= XE_GPU_REG_SHADER_CONSTANT_BOOL_000_031 && i <= XE_GPU_REG_SHADER_CONSTANT_LOOP_31)\n      return Kind::kBoolLoop;\n    if (i >= XE_GPU_REG_SCRATCH_REG0 && i <= XE_GPU_REG_SCRATCH_REG7) return Kind::kSingle;\n    switch (i) {\n      case XE_GPU_REG_COHER_STATUS_HOST:\n      case XE_GPU_REG_DC_LUT_RW_INDEX:\n      case XE_GPU_REG_DC_LUT_SEQ_COLOR:\n      case XE_GPU_REG_DC_LUT_PWL_DATA:\n      case XE_GPU_REG_DC_LUT_30_COLOR:\n        return Kind::kSingle;\n      default:\n        return Kind::kPlain;\n    }\n  };\n  uint32_t offset = 0;\n  while (offset < num_registers) {\n    const uint32_t first = start_index + offset;\n    const Kind kind = kind_of(first);\n    uint32_t count = 1;\n    if (kind != Kind::kSingle) {\n      while (offset + count < num_registers && kind_of(first + count) == kind) {\n        ++count;\n      }\n    }\n    switch (kind) {\n      case Kind::kPlain:\n        memory::copy_and_swap(register_file_->values + first, base + offset, count);\n        break;\n      case Kind::kSingle:\n        WriteRegister(first, memory::load_and_swap<uint32_t>(base + offset));\n        break;\n      default:\n        // A pure constant range: one of the fast paths above.\n        WriteRegistersFromMem(first, base + offset, count);\n        break;\n    }\n    offset += count;\n  }\n}\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #6',
     '  uint32_t frontbuffer_width_unscaled = 0, frontbuffer_height_unscaled = 0;\n  ID3D12Resource* swap_texture_resource =\n      texture_cache_->RequestSwapTexture(swap_texture_srv_desc, frontbuffer_format,\n                                         &frontbuffer_width_unscaled, &frontbuffer_height_unscaled);\n  if (!swap_texture_resource) {\n',
     '  uint32_t frontbuffer_width_unscaled = 0, frontbuffer_height_unscaled = 0;\n  ID3D12Resource* swap_texture_resource = nullptr;\n  // PARCHE LOCAL - native renderer (NFSMW app/src/native/parallel.cpp): if the\n  // game draws its frames itself with --native_renderer, show its picture\n  // instead of the emulated front buffer. The game exports NfsmwNativeFrame,\n  // which gives a texture and a fence shared with this device (NT handles,\n  // opened once); the queue waits for the frame before the swap pass reads\n  // it. Gamma ramp and FXAA stay as they are. The emulated front buffer is\n  // only requested from the texture cache when there is no native frame.\n  //\n  // Version 2 (2026-11-29): the renderer cycles through 3 shared textures.\n  // After this swap\'s work is submitted, a second shared fence (done_fence) is\n  // signalled with the frame\'s value, and the renderer\'s queue waits for it\n  // before it draws into that texture again; before, a renderer 3 frames\n  // ahead could overwrite a texture this queue had not read yet. done_ready\n  // says the done fence of the last call is open here, so the renderer only\n  // waits for signals that will come. A frame that cannot be opened on this\n  // device (another adapter) is not asked for again: each request waited up to\n  // 50 ms for the renderer while the emulation drew everything anyway.\n  struct NativeDoneSignal {\n    D3D12CommandProcessor* processor = nullptr;\n    ID3D12Fence* fence = nullptr;\n    uint64_t value = 0;\n    ~NativeDoneSignal() {\n      if (processor && fence && value) {\n        processor->GetD3D12Provider().GetDirectQueue()->Signal(fence, value);\n      }\n    }\n  } native_done;\n  {\n    struct NativeFrameInfo {\n      void* texture;\n      void* fence;\n      uint64_t fence_value;\n      uint32_t width, height;\n      uint32_t version;\n      uint32_t done_ready;\n      void* done_fence;\n      uint64_t done_value;\n    };\n    using NativeFrameFunction = bool (*)(NativeFrameInfo*);\n    static const NativeFrameFunction native_frame = reinterpret_cast<NativeFrameFunction>(\n        GetProcAddress(GetModuleHandleW(nullptr), "NfsmwNativeFrame"));\n    static std::unordered_map<void*, Microsoft::WRL::ComPtr<ID3D12Resource>> native_textures;\n    static std::unordered_map<void*, Microsoft::WRL::ComPtr<ID3D12Fence>> native_fences;\n    // Whether the frame could be opened on this device: the game only skips\n    // the emulated draws once it could (another adapter, d3d12_adapter, cannot\n    // open it, and the window would keep the last emulated frame).\n    using NativeShownFunction = void (*)(bool);\n    static const NativeShownFunction native_shown = reinterpret_cast<NativeShownFunction>(\n        GetProcAddress(GetModuleHandleW(nullptr), "NfsmwNativeFrameShown"));\n    static Microsoft::WRL::ComPtr<ID3D12Fence> native_done_fence;\n    static void* native_done_handle = nullptr;\n    static bool native_unusable = false;\n    NativeFrameInfo native = {};\n    native.version = 2;\n    native.done_ready = native_done_fence ? 1 : 0;\n    if (native_frame && !native_unusable && native_frame(&native)) {\n      ID3D12Device* device = GetD3D12Provider().GetDevice();\n      auto& texture = native_textures[native.texture];\n      auto& fence = native_fences[native.fence];\n      if (!texture) {\n        device->OpenSharedHandle(native.texture, IID_PPV_ARGS(&texture));\n      }\n      if (!fence) {\n        device->OpenSharedHandle(native.fence, IID_PPV_ARGS(&fence));\n      }\n      if (native.done_fence && native.done_fence != native_done_handle) {\n        native_done_handle = native.done_fence;\n        native_done_fence.Reset();\n        device->OpenSharedHandle(native.done_fence, IID_PPV_ARGS(&native_done_fence));\n      }\n      if (native_shown) {\n        native_shown(texture && fence);\n      }\n      // Signalled even when the frame cannot be used: the renderer may be\n      // waiting for this value.\n      if (native_done_fence && native.done_value) {\n        native_done.processor = this;\n        native_done.fence = native_done_fence.Get();\n        native_done.value = native.done_value;\n      }\n      if (!texture || !fence) {\n        native_unusable = true;\n        REXGPU_ERROR("[native renderer] its frame cannot be opened on this device (texture "\n                     "{}, fence {}): the emulation goes on drawing, and the native frame "\n                     "is not asked for again",\n                     texture ? "ok" : "failed", fence ? "ok" : "failed");\n      }\n      if (texture && fence) {\n        GetD3D12Provider().GetDirectQueue()->Wait(fence.Get(), native.fence_value);\n        swap_texture_resource = texture.Get();\n        swap_texture_srv_desc = {};\n        swap_texture_srv_desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;\n        swap_texture_srv_desc.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;\n        swap_texture_srv_desc.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;\n        swap_texture_srv_desc.Texture2D.MipLevels = 1;\n        frontbuffer_format = xenos::TextureFormat::k_8_8_8_8;\n        frontbuffer_width_unscaled = native.width;\n        frontbuffer_height_unscaled = native.height;\n        // All of it: the native renderer may draw at a multiple of the guest\'s\n        // size, and the swap packet\'s size would crop it.\n        frontbuffer_width = native.width;\n        frontbuffer_height = native.height;\n        static bool logged = false;\n        if (!logged) {\n          logged = true;\n          REXGPU_INFO("[native renderer] the game\'s window shows the native picture ({}x{})",\n                      native.width, native.height);\n        }\n      }\n    }\n  }\n  // PARCHE LOCAL - frame smoothing after the wait for the native frame (see\n  // CommandProcessor::WaitSmoothTarget).\n  WaitSmoothTarget();\n  if (!swap_texture_resource) {\n    swap_texture_resource =\n        texture_cache_->RequestSwapTexture(swap_texture_srv_desc, frontbuffer_format,\n                                           &frontbuffer_width_unscaled, &frontbuffer_height_unscaled);\n  }\n  if (!swap_texture_resource) {\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #7',
     '    // Special copy handling.\n    return IssueCopy();\n',
     '    // Special copy handling.\n    DiagScope diag_scope(kDiagResolve);\n    return IssueCopy();\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #8',
     '  }\n  pipeline_cache_->AnalyzeShaderUcode(*vertex_shader);\n  bool memexport_used_vertex = vertex_shader->memexport_eM_written() != 0;\n',
     '  }\n  {\n    DiagScope diag_scope(kDiagShader);\n    pipeline_cache_->AnalyzeShaderUcode(*vertex_shader);\n  }\n  bool memexport_used_vertex = vertex_shader->memexport_eM_written() != 0;\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #9',
     '      if (pixel_shader) {\n        pipeline_cache_->AnalyzeShaderUcode(*pixel_shader);\n        if (!draw_util::IsPixelShaderNeededWithRasterization(*pixel_shader, regs)) {\n',
     '      if (pixel_shader) {\n        {\n          DiagScope diag_scope(kDiagShader);\n          pipeline_cache_->AnalyzeShaderUcode(*pixel_shader);\n        }\n        if (!draw_util::IsPixelShaderNeededWithRasterization(*pixel_shader, regs)) {\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #10',
     '  PrimitiveProcessor::ProcessingResult primitive_processing_result;\n  if (!primitive_processor_->Process(primitive_processing_result)) {\n    return false;\n  }\n',
     '  PrimitiveProcessor::ProcessingResult primitive_processing_result;\n  {\n    DiagScope diag_scope(kDiagPrimitive);\n    if (!primitive_processor_->Process(primitive_processing_result)) {\n      return false;\n    }\n  }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #11',
     '                   : 0;\n  if (!render_target_cache_->Update(is_rasterization_done, normalized_depth_control,\n                                    normalized_color_mask, *vertex_shader)) {\n    return false;\n  }\n',
     '                   : 0;\n  {\n    DiagScope diag_scope(kDiagRenderTargets);\n    if (!render_target_cache_->Update(is_rasterization_done, normalized_depth_control,\n                                      normalized_color_mask, *vertex_shader)) {\n      return false;\n    }\n  }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #12',
     '  ID3D12RootSignature* root_signature;\n  if (!pipeline_cache_->ConfigurePipeline(\n          vertex_shader_translation, pixel_shader_translation, primitive_processing_result,\n          normalized_depth_control, normalized_color_mask, bound_depth_and_color_render_target_bits,\n          bound_depth_and_color_render_target_formats, &pipeline_handle, &root_signature)) {\n    return false;\n  }\n',
     '  ID3D12RootSignature* root_signature;\n  {\n    DiagScope diag_scope(kDiagPipeline);\n    if (!pipeline_cache_->ConfigurePipeline(\n            vertex_shader_translation, pixel_shader_translation, primitive_processing_result,\n            normalized_depth_control, normalized_color_mask, bound_depth_and_color_render_target_bits,\n            bound_depth_and_color_render_target_formats, &pipeline_handle, &root_signature)) {\n      return false;\n    }\n  }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #13',
     '      (pixel_shader != nullptr ? pixel_shader->GetUsedTextureMaskAfterTranslation() : 0);\n  texture_cache_->RequestTextures(used_texture_mask);\n\n',
     '      (pixel_shader != nullptr ? pixel_shader->GetUsedTextureMaskAfterTranslation() : 0);\n  {\n    DiagScope diag_scope(kDiagTextures);\n    texture_cache_->RequestTextures(used_texture_mask);\n  }\n\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #14',
     '  // Update constant buffers, descriptors and root parameters.\n  if (!UpdateBindings(vertex_shader, pixel_shader, root_signature, memexport_used)) {\n    return false;\n  }\n',
     '  // Update constant buffers, descriptors and root parameters.\n  {\n    DiagScope diag_scope(kDiagBindings);\n    if (!UpdateBindings(vertex_shader, pixel_shader, root_signature, memexport_used)) {\n      return false;\n    }\n  }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #15',
     '      }\n      if (!shared_memory_->RequestRange(vfetch_constant.address << 2, vfetch_constant.size << 2)) {\n',
     '      }\n      DiagScope diag_scope(kDiagVertexBuffers);\n      if (!shared_memory_->RequestRange(vfetch_constant.address << 2, vfetch_constant.size << 2)) {\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #16',
     '\n  bool is_scaled = texture_cache_->IsDrawResolutionScaled();\n',
     '\n  // PARCHE LOCAL - readback_resolve_max_kb, and with log_guest_fps what is\n  // read back every 10 s ([resolve readback]). MEASURED with the sampling\n  // profiler while driving: the memcpy below was 16.6 % of the GPU thread\n  // with every resolve copied back every frame.\n  const int32_t readback_max_kb = REXCVAR_GET(readback_resolve_max_kb);\n  const bool readback_skip =\n      readback_max_kb > 0 && written_length > uint32_t(readback_max_kb) * 1024u;\n  if (FrameStatsEnabled()) {\n    struct ResolveStat {\n      uint32_t address, length, count;\n    };\n    static std::unordered_map<uint64_t, ResolveStat> resolve_stats;\n    static uint64_t resolve_stats_last_log = 0;\n    ResolveStat& stat = resolve_stats[MakeReadbackResolveKey(written_address, written_length)];\n    stat.address = written_address;\n    stat.length = written_length;\n    ++stat.count;\n    const uint64_t now = rex::chrono::Clock::QueryHostTickCount();\n    const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n    if (!resolve_stats_last_log) {\n      resolve_stats_last_log = now;\n    } else if (now - resolve_stats_last_log >= freq * 10) {\n      std::vector<ResolveStat> sorted;\n      uint64_t copied = 0, skipped = 0;\n      for (const auto& [key, value] : resolve_stats) {\n        sorted.push_back(value);\n        (readback_max_kb > 0 && value.length > uint32_t(readback_max_kb) * 1024u ? skipped\n                                                                                  : copied) +=\n            uint64_t(value.length) * value.count;\n      }\n      std::sort(sorted.begin(), sorted.end(), [](const ResolveStat& a, const ResolveStat& b) {\n        return uint64_t(a.length) * a.count > uint64_t(b.length) * b.count;\n      });\n      std::string top;\n      for (size_t i = 0; i < sorted.size() && i < 16; ++i) {\n        top += fmt::format(" {:08X}:{}KBx{}", sorted[i].address, sorted[i].length >> 10,\n                           sorted[i].count);\n      }\n      REXGPU_INFO(\n          "[resolve readback] {} resolves in 10 s, {} MB copied back, {} MB skipped "\n          "(readback_resolve_max_kb {}) | biggest (address:size x count):{}",\n          sorted.size(), copied >> 20, skipped >> 20, readback_max_kb, top);\n      resolve_stats.clear();\n      resolve_stats_last_log = now;\n    }\n  }\n  if (readback_skip) {\n    return true;\n  }\n\n  bool is_scaled = texture_cache_->IsDrawResolutionScaled();\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #17',
     '      PROFILE_CMD_BUFFER_STALL();\n      WaitForSingleObject(fence_completion_event_, INFINITE);\n',
     '      PROFILE_CMD_BUFFER_STALL();\n      DiagScope diag_scope(kDiagGpuWait);\n      WaitForSingleObject(fence_completion_event_, INFINITE);\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #18',
     '    texture_cache_->BeginSubmission(submission_current_);\n  }\n',
     '    texture_cache_->BeginSubmission(submission_current_);\n\n    // PARCHE LOCAL - ZPD como contador continuo: seguir midiendo el intervalo\n    // que la submission anterior dejo partido.\n    // Not while the native renderer counts the samples (NFSMW\n    // NfsmwNativeSkipEmulation): the chain would run on without draws.\n    using NativeSkipFunction = bool (*)();\n    static const NativeSkipFunction native_skip = reinterpret_cast<NativeSkipFunction>(\n        GetProcAddress(GetModuleHandleW(nullptr), "NfsmwNativeSkipEmulation"));\n    if (zpd_segment_reopen_ && native_skip && native_skip()) {\n      zpd_segment_reopen_ = false;\n      zpd_interval_segments_.clear();\n    }\n    if (zpd_segment_reopen_ && !active_occlusion_query_.valid && occlusion_query_heap_ &&\n        occlusion_query_resources_available_) {\n      zpd_segment_reopen_ = false;\n      uint32_t host_index = 0;\n      if (AcquireOcclusionQueryIndex(host_index)) {\n        deferred_command_list_.D3DBeginQuery(occlusion_query_heap_.Get(),\n                                             D3D12_QUERY_TYPE_OCCLUSION, host_index);\n        active_occlusion_query_.host_index = host_index;\n        active_occlusion_query_.valid = true;\n      }\n    }\n  }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #19',
     'bool D3D12CommandProcessor::EndSubmission(bool is_swap) {\n  const ui::d3d12::D3D12Provider& provider = GetD3D12Provider();\n',
     'bool D3D12CommandProcessor::EndSubmission(bool is_swap) {\n  DiagScope diag_scope(kDiagSubmit);\n  const ui::d3d12::D3D12Provider& provider = GetD3D12Provider();\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #20',
     '\n    if (active_occlusion_query_.valid && occlusion_query_heap_) {\n      deferred_command_list_.D3DEndQuery(occlusion_query_heap_.Get(), D3D12_QUERY_TYPE_OCCLUSION,\n                                         active_occlusion_query_.host_index);\n      active_occlusion_query_ = {};\n    }\n',
     '\n    // PARCHE LOCAL - ZPD como contador continuo: el intervalo en curso se\n    // parte aqui y sigue midiendo en la proxima submission.\n    if (active_occlusion_query_.valid) {\n      ZpdCloseSegment();\n      zpd_segment_reopen_ = true;\n    }\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #21',
     '  DisableHostOcclusionQueries();\n\n',
     '  DisableHostOcclusionQueries();\n  zpd_reports_.clear();\n  zpd_interval_segments_.clear();\n\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #22',
     '  }\n  occlusion_query_cursor_ = 0;\n',
     '  }\n  zpd_segment_reopen_ = false;\n  zpd_interval_segments_.clear();\n  occlusion_query_cursor_ = 0;\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #23',
     '\nbool D3D12CommandProcessor::BeginGuestOcclusionQuery(uint32_t sample_count_address) {\n  if (!REXCVAR_GET(occlusion_query_enable) || !occlusion_query_resources_available_) {\n    return false;\n  }\n  if (active_occlusion_query_.valid) {\n    REXGPU_WARN(\n        "D3D12CommandProcessor: Occlusion query begin issued while another query is active");\n    DisableHostOcclusionQueries();\n    return false;\n  }\n\n  uint32_t host_index = 0;\n  if (!AcquireOcclusionQueryIndex(host_index)) {\n    return false;\n  }\n  if (!BeginSubmission(true)) {\n    return false;\n  }\n\n  deferred_command_list_.D3DBeginQuery(occlusion_query_heap_.Get(), D3D12_QUERY_TYPE_OCCLUSION,\n                                       host_index);\n  active_occlusion_query_.sample_count_address = sample_count_address;\n  active_occlusion_query_.host_index = host_index;\n  active_occlusion_query_.valid = true;\n  return true;\n}\n\nbool D3D12CommandProcessor::EndGuestOcclusionQuery(\n    uint32_t sample_count_address, xenos::xe_gpu_depth_sample_counts* sample_counts) {\n  if (!REXCVAR_GET(occlusion_query_enable) || !occlusion_query_resources_available_ ||\n      !active_occlusion_query_.valid || !occlusion_query_heap_ || !occlusion_query_readback_) {\n    return false;\n  }\n\n  uint32_t host_index = active_occlusion_query_.host_index;\n  active_occlusion_query_ = {};\n\n  if (!BeginSubmission(true)) {\n    return false;\n  }\n\n  deferred_command_list_.D3DEndQuery(occlusion_query_heap_.Get(), D3D12_QUERY_TYPE_OCCLUSION,\n',
     '\n// PARCHE LOCAL - ZPD como contador continuo: abre un segmento de medida en la\n// submission actual (una consulta de D3D12 no puede cruzar listas de comandos).\nvoid D3D12CommandProcessor::ZpdOpenSegment() {\n  zpd_segment_reopen_ = false;\n  if (active_occlusion_query_.valid || !occlusion_query_resources_available_ ||\n      !occlusion_query_heap_) {\n    return;\n  }\n  uint32_t host_index = 0;\n  if (!AcquireOcclusionQueryIndex(host_index) || !BeginSubmission(true)) {\n    return;\n  }\n  deferred_command_list_.D3DBeginQuery(occlusion_query_heap_.Get(), D3D12_QUERY_TYPE_OCCLUSION,\n                                       host_index);\n  active_occlusion_query_.host_index = host_index;\n  active_occlusion_query_.valid = true;\n}\n\n// Cierra el segmento abierto y lo apunta en el intervalo en curso. La\n// resolucion va en la misma submission, asi que el resultado esta en el\n// readback en cuanto esa submission termina en la GPU.\nvoid D3D12CommandProcessor::ZpdCloseSegment() {\n  if (!active_occlusion_query_.valid || !occlusion_query_heap_ || !occlusion_query_readback_) {\n    active_occlusion_query_ = {};\n    return;\n  }\n  const uint32_t host_index = active_occlusion_query_.host_index;\n  active_occlusion_query_ = {};\n  deferred_command_list_.D3DEndQuery(occlusion_query_heap_.Get(), D3D12_QUERY_TYPE_OCCLUSION,\n'),
    ('src/graphics/d3d12/command_processor.cpp',
     'd3d12/command_processor.cpp #24',
     '      occlusion_query_readback_.Get(), sizeof(uint64_t) * host_index);\n\n  if (!EndSubmission(false)) {\n    return false;\n  }\n\n  uint64_t query_submission = submission_current_ ? submission_current_ - 1 : 0;\n  CheckSubmissionFence(query_submission);\n  if (submission_completed_ < query_submission) {\n    return false;\n  }\n  if (!occlusion_query_readback_mapping_) {\n    return false;\n  }\n\n  uint64_t samples = occlusion_query_readback_mapping_[host_index];\n  samples = NormalizeOcclusionSamples(samples);\n  WriteGuestOcclusionResult(sample_counts, samples);\n  return true;\n}\n',
     '      occlusion_query_readback_.Get(), sizeof(uint64_t) * host_index);\n  ZpdSegment segment;\n  segment.host_index = host_index;\n  segment.submission = submission_current_;\n  zpd_interval_segments_.push_back(segment);\n}\n\n// Entrega los informes en orden: cada uno lleva el valor del contador continuo\n// tras sumar las muestras de su intervalo. El D3D del juego resta dos\n// informes; aqui solo hace falta que el contador avance como el de la Xenos.\nvoid D3D12CommandProcessor::ProcessPendingOcclusionQueries(bool wait) {\n  if (zpd_reports_.empty()) {\n    return;\n  }\n  CheckSubmissionFence(0);\n  while (!zpd_reports_.empty()) {\n    ZpdReport& report = zpd_reports_.front();\n    uint64_t needed = 0;\n    for (const ZpdSegment& segment : report.segments) {\n      needed = std::max(needed, segment.submission);\n    }\n    if (!report.segments.empty() && submission_completed_ < needed) {\n      if (!wait) {\n        break;\n      }\n      const uint64_t wait_start = rex::chrono::Clock::QueryHostTickCount();\n      CheckSubmissionFence(needed);\n      FrameDiagAddGpuWait(rex::chrono::Clock::QueryHostTickCount() - wait_start);\n      if (submission_completed_ < needed) {\n        break;\n      }\n      ++g_occlusion_stats.waited;\n    }\n    uint64_t delta = 0;\n    if (occlusion_query_readback_mapping_) {\n      for (const ZpdSegment& segment : report.segments) {\n        delta += occlusion_query_readback_mapping_[segment.host_index];\n      }\n    }\n    delta = NormalizeOcclusionSamples(delta);\n    zpd_counter_ += uint32_t(delta);\n    g_occlusion_stats.delta_max = std::max(g_occlusion_stats.delta_max, delta);\n    ++g_occlusion_stats.delivered;\n    auto* sample_counts =\n        memory_->TranslatePhysical<xenos::xe_gpu_depth_sample_counts*>(report.address);\n    WriteGuestOcclusionResult(sample_counts, zpd_counter_);\n    zpd_reports_.pop_front();\n  }\n}\n\nvoid D3D12CommandProcessor::PrepareForWait() {\n  CommandProcessor::PrepareForWait();\n  // El guest se queda esperando -sin comandos nuevos o en un WAIT_REG_MEM-:\n  // puede que este esperando justo uno de estos resultados, asi que se espera\n  // a la GPU y se entregan todos.\n  ProcessPendingOcclusionQueries(true);\n}\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #1',
     '\n#include <rex/cvar.h>\n#include <rex/graphics/pipeline/texture/info.h>\n',
     '\n#include <rex/chrono/clock.h>\n#include <rex/cvar.h>\n#include <rex/graphics/frame_pacer.h>  // PARCHE LOCAL\n#include <rex/graphics/pipeline/texture/info.h>\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #2',
     '\nvoid VdSwap_entry(mapped_void buffer_ptr,      // ptr into primary ringbuffer\n',
     '\n// PARCHE LOCAL - the pacing wait after the hand-off (see rex_pace_after_swap\n// below). VdSwap and the call after the Swap run on the game\'s D3D thread.\nnamespace {\nstruct PendingPace {\n  double fps = 0.0;\n  bool display_lock = false;\n  int32_t phase = 0;\n  bool valid = false;\n};\nPendingPace g_pending_pace;\nbool g_after_swap_called = false;    // the game called rex_pace_after_swap last frame\nuint64_t g_game_start_ticks = 0;     // when the game was let go for its current frame\n\n// Only once the game\'s executable is known to call rex_pace_after_swap after\n// every Swap (it did for the previous frame); otherwise VdSwap paces as before.\nbool DeferPacing() {\n  static const bool cvar = rex::cvar::GetFlagInfo("frame_pacing_after_swap") != nullptr;\n  return cvar && g_after_swap_called && rex::cvar::Query<bool>("frame_pacing_after_swap");\n}\n\n// The low-latency wait after the hand-off: the VdSwap time of the frame that\n// must have gone out first; 0 none.\nuint64_t g_pending_output_ticks = 0;\n// frame_pacing_adaptive with the waits after the hand-off: what the last\n// frame really took, from its start to the end of its low-latency wait (ms);\n// -1 none.\ndouble g_after_swap_demand_ms = -1.0;\n\n// frame_pacing_low_latency: waits (up to 100 ms) until the frame handed over\n// at swap_ticks has gone out to the presenter. The GPU plugin (another DLL)\n// publishes the VdSwap time of the last frame out\n// (rex_gpu_last_output_vdswap_ticks).\nvoid WaitForOutput(uint64_t swap_ticks) {\n#if defined(_WIN32)\n  using LastOutputFn = uint64_t (*)();\n  static const LastOutputFn last_output = [] {\n    HMODULE gpu = GetModuleHandleW(L"rexgpu-xenos.dll");\n    return gpu ? reinterpret_cast<LastOutputFn>(\n                     GetProcAddress(gpu, "rex_gpu_last_output_vdswap_ticks"))\n               : nullptr;\n  }();\n  if (!last_output || last_output() >= swap_ticks) {\n    return;\n  }\n  const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n  const uint64_t wait_start = rex::chrono::Clock::QueryHostTickCount();\n  const uint64_t deadline = wait_start + freq / 10;\n  uint64_t now = wait_start;\n  while (last_output() < swap_ticks && now < deadline) {\n    // Los primeros 2 ms cediendo el hilo; despues, a trozos de 1 ms.\n    if (now - wait_start < freq / 500) {\n      rex::thread::MaybeYield();\n    } else {\n      rex::thread::Sleep(std::chrono::milliseconds(1));\n    }\n    now = rex::chrono::Clock::QueryHostTickCount();\n  }\n#else\n  (void)swap_ticks;\n#endif\n}\n\n// How long a frame takes from its start to the output, as the GPU plugin\n// measures it (rex_gpu_pacing_lead_ticks, another DLL); 0 not known yet.\nuint64_t PacingLeadTicks() {\n#if defined(_WIN32)\n  using LeadFn = uint64_t (*)();\n  static const LeadFn lead = [] {\n    HMODULE gpu = GetModuleHandleW(L"rexgpu-xenos.dll");\n    return gpu ? reinterpret_cast<LeadFn>(GetProcAddress(gpu, "rex_gpu_pacing_lead_ticks"))\n               : nullptr;\n  }();\n  return lead ? lead() : 0;\n#else\n  return 0;\n#endif\n}\n\n// With the wait after the hand-off and the display lock, where in the refresh\n// the finished frame should be (percent after the vblank); the frame starts\n// the measured lead before that. With V-Sync at the refresh rate the swap chain\n// has two steady states: no frame queued, or one queued for good, every image\n// a refresh later. Near the refresh boundary a little jitter tips it into the\n// second. MEASURED 2026-11-29, 120 fps at 120 Hz, frame start -> scanout\n// (frame_pacing_phase fixed, so the finished frame landed wherever the lead\n// put it): ready right after the vblank 22.9 ms, 2.7 ms after 20.2, 3.9 ms\n// after 18.9; ready 0.4-3.2 ms before the vblank: one frame queued for good,\n// 24.2-26.4 ms (the old pacing: 22.3). Half the refresh keeps about 4 ms\n// either way, and a queued frame then blocks Present for about half the\n// interval, which the drain in the presenter catches.\nconstexpr int32_t kAfterSwapReadyPercent = 50;\n}  // namespace\n\nvoid VdSwap_entry(mapped_void buffer_ptr,      // ptr into primary ringbuffer\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #3',
     '                  mapped_u32 height) {\n  // All of these parameters are REQUIRED.\n',
     '                  mapped_u32 height) {\n  // PARCHE LOCAL - latencia: momento en que el juego entrega el fotograma,\n  // antes de cualquier espera del ritmo.\n  const uint64_t swap_ticks = rex::chrono::Clock::QueryHostTickCount();\n\n  // PARCHE LOCAL - ritmo de VdSwap visto desde el guest (diagnostico, con\n  // log_guest_fps). Compararlo con el del procesador de comandos dice si los\n  // tirones los mete el juego o los mete la emulacion de la GPU.\n  static bool log_fps = rex::cvar::GetFlagInfo("log_guest_fps") != nullptr;\n  if (log_fps && rex::cvar::Query<bool>("log_guest_fps")) {\n    using clk = std::chrono::steady_clock;\n    static clk::time_point window_start{}, last{};\n    static uint32_t swaps = 0, over25 = 0, over50 = 0;\n    static double min_ms = 1e9, max_ms = 0.0;\n    const auto now = clk::now();\n    if (window_start == clk::time_point{}) window_start = now;\n    if (last != clk::time_point{}) {\n      const double ms = std::chrono::duration<double, std::milli>(now - last).count();\n      min_ms = std::min(min_ms, ms);\n      max_ms = std::max(max_ms, ms);\n      over25 += ms > 25.0;\n      over50 += ms > 50.0;\n    }\n    last = now;\n    ++swaps;\n    const double win = std::chrono::duration<double>(now - window_start).count();\n    if (win >= 10.0) {\n      REXKRNL_INFO("[VdSwap fps] {:.1f} swaps/s | frame {:.1f}-{:.1f} ms | >25ms {} | >50ms {}",\n                   swaps / win, min_ms, max_ms, over25, over50);\n      window_start = now;\n      swaps = over25 = over50 = 0;\n      min_ms = 1e9;\n      max_ms = 0.0;\n    }\n  }\n\n  // All of these parameters are REQUIRED.\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #4',
     '\n  dwords[offset++] = xenos::MakePacketType3(xenos::PM4_XE_SWAP, 4);\n  dwords[offset++] = rex::graphics::xenos::kSwapSignature;\n',
     '\n  // PARCHE LOCAL - latencia: cuatro palabras mas (reloj de host): el momento\n  // del VdSwap y el momento en que se suelta el fotograma tras la espera del\n  // ritmo (se rellena abajo; el procesador de comandos no lee el paquete hasta\n  // que el juego avanza el puntero de escritura, despues de volver de aqui).\n  // Con ellas el log dice cuanto tarda un fotograma ya entregado en llegar a\n  // la pantalla ([latencia]) y el procesador de comandos presenta cada\n  // fotograma a la misma distancia de su suelta.\n  dwords[offset++] = xenos::MakePacketType3(xenos::PM4_XE_SWAP, 8);\n  dwords[offset++] = rex::graphics::xenos::kSwapSignature;\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #5',
     '  dwords[offset++] = *height;\n\n',
     '  dwords[offset++] = *height;\n  dwords[offset++] = uint32_t(swap_ticks);\n  dwords[offset++] = uint32_t(swap_ticks >> 32);\n  const uint32_t release_offset = offset;\n  dwords[offset++] = uint32_t(swap_ticks);\n  dwords[offset++] = uint32_t(swap_ticks >> 32);\n\n'),
    ('src/kernel/xboxkrnl/xboxkrnl_video.cpp',
     'xboxkrnl/xboxkrnl_video.cpp #6',
     '    dwords[i] = xenos::MakePacketType2();\n  }\n}\n\n',
     '    dwords[i] = xenos::MakePacketType2();\n  }\n\n  // PARCHE LOCAL - ritmo en el hilo del juego (frame_pacing_at_guest).\n  //\n  // El juego espera aqui su turno, como en la Xbox, donde el D3D del juego\n  // se bloqueaba al entregar el fotograma. Si el ritmo se marca en el\n  // procesador de comandos, el juego se adelanta y el anillo guarda ~3\n  // fotogramas: MEDIDO 49,8 ms desde este VdSwap hasta la salida. Los\n  // ajustes son del plugin de GPU (otro DLL): se leen por nombre.\n  static const bool pacing_cvars = rex::cvar::GetFlagInfo("frame_pacing_at_guest") != nullptr &&\n                                   rex::cvar::GetFlagInfo("frame_pacing_fps") != nullptr;\n  const bool pace_here = pacing_cvars && rex::cvar::Query<bool>("frame_pacing_at_guest");\n\n  // PARCHE LOCAL - baja latencia (frame_pacing_low_latency), la idea de\n  // Reflex: el juego no empieza el fotograma siguiente -y con el, la lectura\n  // del mando- hasta que el anterior ha salido hacia el presentador. Cuando\n  // el cuello de botella es la emulacion de la GPU (120 fps en escenas\n  // cargadas) el juego si no se adelanta y los fotogramas esperan en el\n  // anillo: MEDIDO 15-21 ms desde la suelta hasta la salida en vez de ~3.\n  // El plugin de GPU publica el VdSwap del ultimo fotograma que salio\n  // (rex_gpu_last_output_vdswap_ticks); tope de 100 ms por si acaso.\n  // With the wait after the hand-off (frame_pacing_after_swap) it waits there\n  // too, after this frame\'s commands are kicked (2026-11-29): here the\n  // finished frame waited with the game for the previous one.\n  const bool defer = DeferPacing();  // the waits go after the hand-off\n  static uint64_t prev_swap_ticks = 0;\n  static const bool low_latency_cvar =\n      rex::cvar::GetFlagInfo("frame_pacing_low_latency") != nullptr;\n  g_pending_output_ticks = 0;\n  if (low_latency_cvar && prev_swap_ticks && rex::cvar::Query<bool>("frame_pacing_low_latency")) {\n    if (defer) {\n      g_pending_output_ticks = prev_swap_ticks;\n    } else {\n      WaitForOutput(prev_swap_ticks);\n    }\n  }\n  prev_swap_ticks = swap_ticks;\n\n  // PARCHE LOCAL - ritmo adaptativo (frame_pacing_adaptive).\n  //\n  // Si la escena no llega al objetivo, el ritmo no tiene nada que esperar y\n  // cada fotograma sale cuando esta: MEDIDO con CapFrameX a 120 fps en la\n  // ciudad, 75-117 fps con fotogramas de 8 a 15 ms alternando (desviacion\n  // 1,7 ms), porque la emulacion de la GPU no da mas. Aqui se mide lo que\n  // cuesta de verdad cada fotograma -desde la suelta del anterior hasta que\n  // este esta listo, incluida la espera de baja latencia, que es la que\n  // refleja a la emulacion de la GPU- y el ritmo apunta al percentil 90 de\n  // los ultimos 90 (+2 %), nunca por debajo del objetivo. Sube enseguida si\n  // la escena se complica y baja despacio (0,05 ms por fotograma) para no\n  // oscilar.\n  static uint64_t prev_release_ticks = 0;\n  static double demand_ms[90] = {};\n  static uint32_t demand_n = 0;\n  static double adaptive_ms = 0.0;\n  static double paced_sum_ms = 0.0;\n  static uint32_t paced_n = 0;\n  if (pace_here) {\n    const int32_t fps = rex::cvar::Query<int32_t>("frame_pacing_fps");\n    // G-Sync / FreeSync: under the refresh rate, also with no target.\n    const bool vrr = rex::graphics::VrrMode();\n    const double pacing_fps = rex::graphics::PacingFps(fps, vrr);\n    // A new target (the menu, or the G-Sync / FreeSync cap switched on):\n    // the adaptive period starts again from it.\n    static double adaptive_target_ms = 0.0;\n    if (pacing_fps <= 0.0) {\n      adaptive_target_ms = 0.0;\n    }\n    if (pacing_fps > 0.0) {\n      const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n      const double target_ms = 1000.0 / pacing_fps;\n      if (std::abs(target_ms - adaptive_target_ms) > 0.01) {\n        adaptive_target_ms = target_ms;\n        adaptive_ms = 0.0;\n      }\n      double period_ms = target_ms;\n      static const bool adaptive_cvar = rex::cvar::GetFlagInfo("frame_pacing_adaptive") != nullptr;\n      if (adaptive_cvar && rex::cvar::Query<bool>("frame_pacing_adaptive")) {\n        // With the waits after the hand-off the previous release is before the\n        // previous frame\'s own wait: measured from there, the demand was the\n        // whole paced period and the period grew 2 % a frame up to 50 ms (20\n        // fps, MEASURED 2026-11-29). There the call after the Swap measures\n        // it: from the frame\'s start to the end of its low-latency wait.\n        double demand = -1.0;\n        if (defer) {\n          demand = g_after_swap_demand_ms;\n          g_after_swap_demand_ms = -1.0;\n        } else if (prev_release_ticks) {\n          const uint64_t ready = rex::chrono::Clock::QueryHostTickCount();\n          demand = double(ready - prev_release_ticks) * 1000.0 / double(freq);\n        }\n        if (demand >= 0.0 && demand < 100.0) {  // loads and pauses do not count\n          demand_ms[demand_n++ % 90] = demand;\n        }\n        const uint32_t n = std::min<uint32_t>(demand_n, 90);\n        if (n >= 30) {\n          double sorted[90];\n          std::copy(demand_ms, demand_ms + n, sorted);\n          std::sort(sorted, sorted + n);\n          const double wanted = std::max(target_ms, sorted[n * 9 / 10] * 1.02);\n          adaptive_ms = (adaptive_ms <= 0.0 || wanted > adaptive_ms)\n                            ? wanted\n                            : std::max(wanted, adaptive_ms - 0.05);\n          period_ms = std::min(adaptive_ms, 50.0);\n        }\n      }\n      paced_sum_ms += period_ms;\n      ++paced_n;\n      // Every 10 s with log_guest_fps: the rate actually paced at.\n      static uint64_t pace_log_ticks = 0;\n      const uint64_t now_ticks = rex::chrono::Clock::QueryHostTickCount();\n      if (!pace_log_ticks) {\n        pace_log_ticks = now_ticks;\n      } else if (now_ticks - pace_log_ticks >= freq * 10) {\n        if (rex::cvar::Query<bool>("log_guest_fps")) {\n          REXKRNL_INFO("[pacing] paced at {:.1f} fps on average (target {:.0f} fps{}{})",\n                       1000.0 * paced_n / paced_sum_ms, pacing_fps,\n                       pacing_fps != double(fps) ? ", G-Sync / FreeSync cap" : "",\n                       adaptive_ms > target_ms + 0.01 ? ", adaptive" : "");\n        }\n        pace_log_ticks = now_ticks;\n        paced_sum_ms = 0.0;\n        paced_n = 0;\n      }\n      // Not locked to the display with variable refresh: its refresh follows\n      // our presents, and the lock rounds 116 fps up to 120.\n      const int32_t lock = rex::cvar::Query<int32_t>("frame_pacing_display_lock");\n      const bool vsync = rex::cvar::Query<bool>("vsync");\n      const bool display_lock = !vrr && (lock == 2 || (lock == 1 && vsync));\n      const int32_t phase = rex::cvar::Query<int32_t>("frame_pacing_phase");\n      if (defer) {\n        g_pending_pace = {1000.0 / period_ms, display_lock, phase, true};\n      } else {\n        g_pending_pace.valid = false;\n        rex::graphics::PaceFrame(1000.0 / period_ms, display_lock, phase);\n        g_game_start_ticks = rex::chrono::Clock::QueryHostTickCount();\n      }\n    } else {\n      g_pending_pace.valid = false;\n    }\n  } else {\n    g_pending_pace.valid = false;\n  }\n  g_after_swap_called = false;\n\n  // The frame\'s start: where the game was let go for it (with the waits after\n  // the hand-off, when the previous frame\'s call after the Swap returned, also\n  // with no pacing; otherwise now, after the waits here).\n  const uint64_t now_ticks = rex::chrono::Clock::QueryHostTickCount();\n  const uint64_t release_ticks = (defer && g_game_start_ticks) ? g_game_start_ticks : now_ticks;\n  if (!defer) {\n    g_game_start_ticks = now_ticks;\n  }\n  prev_release_ticks = release_ticks;\n  dwords[release_offset] = uint32_t(release_ticks);\n  dwords[release_offset + 1] = uint32_t(release_ticks >> 32);\n}\n\n// PARCHE LOCAL - the pacing wait after the hand-off (frame_pacing_after_swap,\n// 2026-11-29). Called by the game\'s executable when its D3D Swap returns,\n// that is after VdSwap and after the kick that hands the frame\'s commands to\n// the GPU. Waiting in VdSwap held the finished frame back for the whole wait:\n// its commands were only kicked afterwards, so the time from the input read\n// to the screen was a whole period plus the pipeline. Waiting here, the frame\n// goes out at once and the game starts the next one on the paced clock, as\n// before.\nextern "C" __declspec(dllexport) void rex_pace_after_swap() {\n  g_after_swap_called = true;\n  if (g_pending_output_ticks) {\n    WaitForOutput(g_pending_output_ticks);  // frame_pacing_low_latency\n    g_pending_output_ticks = 0;\n  }\n  if (g_game_start_ticks) {  // for frame_pacing_adaptive\n    g_after_swap_demand_ms =\n        double(rex::chrono::Clock::QueryHostTickCount() - g_game_start_ticks) * 1000.0 /\n        double(rex::chrono::Clock::QueryHostTickFrequency());\n  }\n  if (g_pending_pace.valid) {\n    // Locked to the display: the frame is to be ready mid-refresh, not to\n    // start at frame_pacing_phase (that is where the old pacing let it go).\n    const uint64_t lead = g_pending_pace.display_lock ? PacingLeadTicks() : 0;\n    rex::graphics::PaceFrame(g_pending_pace.fps, g_pending_pace.display_lock,\n                             lead ? kAfterSwapReadyPercent : g_pending_pace.phase, lead);\n    g_pending_pace.valid = false;\n  }\n  g_game_start_ticks = rex::chrono::Clock::QueryHostTickCount();\n}\n\n'),
    ('include/rex/ui/presenter.h',
     'ui/presenter.h #1',
     ' protected:\n  enum class PaintResult {\n',
     ' protected:\n  // PARCHE LOCAL - momento (steady_clock, ns) de la ultima imagen del guest.\n  int64_t GetGuestOutputLastRefreshNs() const {\n    return guest_output_last_refresh_ns_.load(std::memory_order_relaxed);\n  }\n\n  enum class PaintResult {\n'),
    ('include/rex/ui/presenter.h',
     'ui/presenter.h #2',
     '  bool guest_output_active_last_refresh_ = false;\n\n',
     '  bool guest_output_active_last_refresh_ = false;\n  // PARCHE LOCAL - un present por fotograma del guest. Momento (steady_clock,\n  // en ms) del ultimo RefreshGuestOutput; mientras el guest siga entregando\n  // imagenes, la UI se repinta con ellas y no por su cuenta en cada vblank.\n  std::atomic<int64_t> guest_output_last_refresh_ms_{0};\n  // Lo mismo en ns, para medir la latencia hasta el Present ([present]).\n  std::atomic<int64_t> guest_output_last_refresh_ns_{0};\n  // La UI queria repintarse pero se dejo para el siguiente fotograma del guest.\n  std::atomic<bool> ui_paint_deferred_{false};\n  bool IsGuestOutputFlowing() const;\n\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #1',
     '#include <cctype>\n#include <utility>\n',
     '#include <cctype>\n#include <chrono>\n#include <utility>\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #2',
     '                    "Allow presentation from non-UI thread");\n\n',
     '                    "Allow presentation from non-UI thread");\n\n// PARCHE LOCAL - un present por fotograma del guest\n// Con cualquier dialogo de ImGui registrado (y la notificacion de logros lo\n// esta siempre) el hilo de UI repintaba en cada vblank del monitor ademas de en\n// cada fotograma del guest: 120-300 presents por segundo para 60 imagenes. Eso\n// saca a G-Sync/FreeSync de su rango (tearing) y, con vsync, reparte las\n// imagenes del guest entre refrescos de forma irregular (tirones).\nREXCVAR_DEFINE_BOOL(present_ui_with_guest_frames, true, "UI/Presenter",\n                    "While the game delivers frames, repaint the UI only "\n                    "with them (one present per game frame)");\n\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #3',
     '    if (request_ui_paint_after_current_ui_thread_paint_ && !ui_drawers_.empty()) {\n      request_repaint_at_tick = true;\n    }\n',
     '    if (request_ui_paint_after_current_ui_thread_paint_ && !ui_drawers_.empty()) {\n      if (IsGuestOutputFlowing()) {\n        // El siguiente fotograma del guest repinta la UI; si no llega, el hilo\n        // de ticks lo pide en cuanto el guest deje de entregar.\n        ui_paint_deferred_.store(true, std::memory_order_relaxed);\n      } else {\n        request_repaint_at_tick = true;\n      }\n    }\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #4',
     '    guest_output_mailbox_writable_ = (3 - last_acquired - guest_output_mailbox_writable_) % 3;\n  }\n',
     '    guest_output_mailbox_writable_ = (3 - last_acquired - guest_output_mailbox_writable_) % 3;\n  }\n\n  {\n    const auto refresh_now = std::chrono::steady_clock::now().time_since_epoch();\n    guest_output_last_refresh_ms_.store(\n        std::chrono::duration_cast<std::chrono::milliseconds>(refresh_now).count(),\n        std::memory_order_relaxed);\n    guest_output_last_refresh_ns_.store(\n        std::chrono::duration_cast<std::chrono::nanoseconds>(refresh_now).count(),\n        std::memory_order_relaxed);\n  }\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #5',
     "  if (!ui_drawers_.empty() && paint_mode_ != PaintMode::kNone) {\n    // The window must be present, otherwise the conditions wouldn't have been\n",
     "  if (!ui_drawers_.empty() && paint_mode_ != PaintMode::kNone) {\n    if (IsGuestOutputFlowing()) {\n      ui_paint_deferred_.store(true, std::memory_order_relaxed);\n      return;\n    }\n    // The window must be present, otherwise the conditions wouldn't have been\n"),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #6',
     '    window_->RequestPaint();\n  }\n}\n\n',
     '    window_->RequestPaint();\n  }\n}\n\nbool Presenter::IsGuestOutputFlowing() const {\n  if (!REXCVAR_GET(present_ui_with_guest_frames)) {\n    return false;\n  }\n  // Hasta 100 ms sin imagen nueva se sigue considerando que el guest entrega\n  // (cubre 10 fps); pasado eso la UI vuelve a repintarse sola en cada vblank\n  // para que un menu siga vivo aunque el juego este cargando.\n  const int64_t ultimo = guest_output_last_refresh_ms_.load(std::memory_order_relaxed);\n  if (ultimo == 0) {\n    return false;\n  }\n  const int64_t ahora = std::chrono::duration_cast<std::chrono::milliseconds>(\n                            std::chrono::steady_clock::now().time_since_epoch())\n                            .count();\n  return ahora - ultimo < 100;\n}\n\n'),
    ('src/ui/presenter.cpp',
     'ui/presenter.cpp #7',
     '    dxgi_ui_tick_signal_condition_.notify_all();\n  }\n',
     '    dxgi_ui_tick_signal_condition_.notify_all();\n    // PARCHE LOCAL - un present por fotograma del guest: si la UI aplazo su\n    // repintado esperando al guest y este ha dejado de entregar imagenes, se\n    // pide aqui. Sin el mutex de ticks tomado, porque RefreshGuestOutput toma\n    // primero paint_mode_mutex_ y luego el de ticks.\n    if (ui_paint_deferred_.load(std::memory_order_relaxed) && !IsGuestOutputFlowing()) {\n      dxgi_ui_tick_lock.unlock();\n      {\n        std::lock_guard<std::mutex> paint_mode_lock(paint_mode_mutex_);\n        if (paint_mode_ == PaintMode::kUIThreadOnRequest &&\n            ui_paint_deferred_.exchange(false, std::memory_order_relaxed)) {\n          RequestPaintOrConnectionRecoveryViaWindow(false);\n        }\n      }\n      dxgi_ui_tick_lock.lock();\n    }\n  }\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #1',
     '#include <climits>\n#include <cmath>\n',
     '#include <climits>\n#include <cstdio>      // PARCHE LOCAL - frame times\n#include <ctime>       // PARCHE LOCAL - frame times\n#include <filesystem>  // PARCHE LOCAL - frame times\n#include <string>      // PARCHE LOCAL - frame times\n#include <cmath>\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #2',
     '#include <rex/cvar.h>\n#include <rex/logging.h>\n',
     '#include <rex/cvar.h>\n#include <rex/graphics/frame_pacer.h>  // PARCHE LOCAL - ScanoutVblankTicks\n#include <dxgi1_6.h>                   // PARCHE LOCAL - IDXGIOutput6 (HDR output)\n#include <rex/logging.h>\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #3',
     '// tocaba el SyncInterval del Present. Este es nuevo.\nREXCVAR_DEFINE_INT32(max_fps, 0, "UI/Present",\n                     "Frames per second limit (0 = unlimited)")\n    .range(0, 1000);\n\n',
     '// tocaba el SyncInterval del Present. Este es nuevo.\n// PARCHE LOCAL - frame time recording. With frame_times_dir set, every\n// recording (frame_times_recording, toggled with F10 by the app) becomes\n// frametimes_<date>_<time>.csv there: one row per present with the present time\n// and, from DXGI\'s frame statistics, when the frame actually reached the\n// display. tools/analyze_frametimes.py turns it into numbers and a chart.\n// Measured this way because PresentMon needs admin rights and the build that\n// ships with FrameView exits silently even with them.\nREXCVAR_DEFINE_STRING(frame_times_dir, "", "UI/Present",\n                      "Folder for frame time recordings (F10 in game). Empty = off.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_BOOL(frame_times_recording, false, "UI/Present",\n                    "Record one CSV row per present into frame_times_dir.")\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\nREXCVAR_DEFINE_INT32(max_fps, 0, "UI/Present",\n                     "Frames per second limit (0 = unlimited)")\n    .range(0, 1000);\n\n// PARCHE LOCAL - HDR output (2026-11-29). The game\'s picture is SDR; with\n// hdr_output, on a display in HDR mode (Windows HDR on), it goes out as scRGB:\n// SDR white at hdr_paper_white_nits, the highlights stretched smoothly up to\n// hdr_peak_nits (src/ui/shaders/hdr_output.hlsl). The UI stays at the paper\n// white. On a display not in HDR mode it stays SDR (logged).\nREXCVAR_DEFINE_BOOL(hdr_output, false, "UI/Present",\n                    "HDR output on a display in HDR mode (Windows HDR on).")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\nREXCVAR_DEFINE_INT32(hdr_paper_white_nits, 200, "UI/Present",\n                     "HDR: brightness of SDR white (the picture\'s white, the UI), in nits.")\n    .range(80, 1000)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\nREXCVAR_DEFINE_INT32(hdr_peak_nits, 0, "UI/Present",\n                     "HDR: brightness of the brightest highlights, in nits. 0 = the display\'s "\n                     "own peak as Windows reports it (at most 1000).")\n    .range(0, 10000)\n    .lifecycle(rex::cvar::Lifecycle::kHotReload);\n\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #4',
     '#include "ui/shaders/bytecode/d3d12_5_1/guest_output_triangle_strip_rect_vs.h"\n}  // namespace shaders\n\n',
     '#include "ui/shaders/bytecode/d3d12_5_1/guest_output_triangle_strip_rect_vs.h"\n// PARCHE LOCAL - HDR output (fxc, see hdr_output.hlsl).\n#include "ui/shaders/bytecode/d3d12_5_1/hdr_output_ps.h"\n#include "ui/shaders/bytecode/d3d12_5_1/hdr_output_vs.h"\n}  // namespace shaders\n\nnamespace {\n\n// PARCHE LOCAL - frame time recording (see frame_times_dir). Only the present\n// thread calls this, so the state needs no locking.\nvoid RecordFrameTime(IDXGISwapChain3* swap_chain, bool vsync) {\n  static FILE* file = nullptr;\n  static std::string path;\n  static uint32_t rows = 0;\n  static LARGE_INTEGER freq = [] {\n    LARGE_INTEGER f;\n    QueryPerformanceFrequency(&f);\n    return f;\n  }();\n\n  const bool want = rex::cvar::GetFlagInfo("frame_times_recording") != nullptr &&\n                    rex::cvar::Query<bool>("frame_times_recording") &&\n                    !rex::cvar::Query<std::string>("frame_times_dir").empty();\n  if (!want) {\n    if (file) {\n      std::fclose(file);\n      file = nullptr;\n      REXLOG_INFO("[frametimes] recording stopped: {} frames in {}", rows, path);\n    }\n    return;\n  }\n  if (!file) {\n    const std::filesystem::path dir = rex::cvar::Query<std::string>("frame_times_dir");\n    std::error_code ec;\n    std::filesystem::create_directories(dir, ec);\n    const std::time_t now = std::time(nullptr);\n    std::tm local = {};\n    localtime_s(&local, &now);\n    char name[64];\n    std::strftime(name, sizeof(name), "frametimes_%Y%m%d_%H%M%S.csv", &local);\n    path = (dir / name).string();\n    file = std::fopen(path.c_str(), "w");\n    if (!file) {\n      REXLOG_WARN("[frametimes] cannot write {}; recording off", path);\n      rex::cvar::SetFlagByName("frame_times_recording", "false");\n      return;\n    }\n    std::setvbuf(file, nullptr, _IOFBF, 1 << 16);\n    std::fputs("present,present_ms,displayed_present,display_ms,target_fps,vsync\\n", file);\n    rows = 0;\n    REXLOG_INFO("[frametimes] recording to {}", path);\n  }\n\n  LARGE_INTEGER now;\n  QueryPerformanceCounter(&now);\n  UINT present = 0;\n  swap_chain->GetLastPresentCount(&present);\n  // The latest present that reached the display, and when (the vblank or, with\n  // VRR, the refresh it was scanned out on). Not always available: then 0.\n  DXGI_FRAME_STATISTICS stats = {};\n  const bool have_stats = SUCCEEDED(swap_chain->GetFrameStatistics(&stats));\n  const int32_t target =\n      rex::cvar::GetFlagInfo("frame_pacing_fps") ? rex::cvar::Query<int32_t>("frame_pacing_fps")\n                                                 : 0;\n  std::fprintf(file, "%u,%.4f,%u,%.4f,%d,%d\\n", present,\n               double(now.QuadPart) * 1000.0 / double(freq.QuadPart),\n               have_stats ? stats.PresentCount : 0u,\n               have_stats ? double(stats.SyncQPCTime.QuadPart) * 1000.0 / double(freq.QuadPart)\n                          : 0.0,\n               target, vsync ? 1 : 0);\n  if (++rows % 120 == 0) {\n    std::fflush(file);\n  }\n}\n\n}  // namespace\n\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #5',
     '    Surface::TypeIndex surface_type = new_surface.GetType();\n    DXGI_SWAP_CHAIN_DESC1 swap_chain_desc;\n    swap_chain_desc.Width = UINT(new_swap_chain_width);\n    swap_chain_desc.Height = UINT(new_swap_chain_height);\n    swap_chain_desc.Format = kSwapChainFormat;\n    swap_chain_desc.Stereo = FALSE;\n',
     '    Surface::TypeIndex surface_type = new_surface.GetType();\n    // PARCHE LOCAL - HDR output: scRGB only on a display in HDR mode.\n    bool hdr = false;\n#if WINAPI_FAMILY_PARTITION(WINAPI_PARTITION_DESKTOP | WINAPI_PARTITION_GAMES)\n    if (REXCVAR_GET(hdr_output) && surface_type == Surface::kTypeIndex_Win32Hwnd) {\n      float max_nits = 0.0f;\n      hdr = QueryDisplayHdr(static_cast<const Win32HwndSurface&>(new_surface).hwnd(), max_nits);\n      hdr_display_max_nits_ = max_nits;\n      if (!hdr) {\n        REXLOG_WARN(\n            "[hdr] hdr_output is on, but the display is not in HDR mode (Windows HDR "\n            "off): SDR output");\n      }\n    }\n#endif\n    DXGI_SWAP_CHAIN_DESC1 swap_chain_desc;\n    swap_chain_desc.Width = UINT(new_swap_chain_width);\n    swap_chain_desc.Height = UINT(new_swap_chain_height);\n    swap_chain_desc.Format = hdr ? kHdrSwapChainFormat : kSwapChainFormat;\n    swap_chain_desc.Stereo = FALSE;\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #6',
     '        (swap_chain_desc.Flags & DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING) != 0;\n    for (uint32_t i = 0; i < PaintContext::kSwapChainBufferCount; ++i) {\n',
     '        (swap_chain_desc.Flags & DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING) != 0;\n    // PARCHE LOCAL - HDR output: scRGB is the default color space of an FP16\n    // swap chain, set anyway.\n    paint_context_.hdr_active = hdr;\n    paint_context_.swap_chain_format = swap_chain_desc.Format;\n    if (hdr) {\n      UINT color_space_support = 0;\n      if (FAILED(paint_context_.swap_chain->CheckColorSpaceSupport(\n              DXGI_COLOR_SPACE_RGB_FULL_G10_NONE_P709, &color_space_support)) ||\n          !(color_space_support & DXGI_SWAP_CHAIN_COLOR_SPACE_SUPPORT_FLAG_PRESENT) ||\n          FAILED(paint_context_.swap_chain->SetColorSpace1(\n              DXGI_COLOR_SPACE_RGB_FULL_G10_NONE_P709))) {\n        REXLOG_WARN("[hdr] could not set the scRGB color space; the FP16 default is scRGB");\n      }\n      REXLOG_INFO(\n          "[hdr] HDR output: scRGB swap chain, display peak {:.0f} nits, paper white {} nits, "\n          "peak {} nits",\n          hdr_display_max_nits_, REXCVAR_GET(hdr_paper_white_nits), REXCVAR_GET(hdr_peak_nits));\n    }\n    for (uint32_t i = 0; i < PaintContext::kSwapChainBufferCount; ++i) {\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #7',
     '        return SurfacePaintConnectResult::kFailure;\n      }\n    }\n  }\n\n  ID3D12Device* device = provider_.GetDevice();\n',
     "        return SurfacePaintConnectResult::kFailure;\n      }\n    }\n  }\n\n  // PARCHE LOCAL - HDR output: the SDR picture and UI textures at the swap\n  // chain's size (any usage of the old ones has been awaited above).\n  if (paint_context_.hdr_active &&\n      !CreateHdrTargets(paint_context_.swap_chain_width, paint_context_.swap_chain_height)) {\n    paint_context_.DestroySwapChain();\n    return SurfacePaintConnectResult::kFailure;\n  }\n\n  ID3D12Device* device = provider_.GetDevice();\n"),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #8',
     '    ID3D12Resource* swap_chain_buffer = paint_context_.swap_chain_buffers[i].Get();\n    rtv_desc.Format = kSwapChainFormat;\n    device->CreateRenderTargetView(\n',
     '    ID3D12Resource* swap_chain_buffer = paint_context_.swap_chain_buffers[i].Get();\n    rtv_desc.Format = paint_context_.swap_chain_format;\n    device->CreateRenderTargetView(\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #9',
     '  swap_chain_width = 0;\n}\n',
     '  swap_chain_width = 0;\n  hdr_scene.Reset();\n  hdr_ui.Reset();\n  hdr_active = false;\n  swap_chain_format = kSwapChainFormat;\n}\n\n// PARCHE LOCAL - HDR output (hdr_output).\nbool D3D12Presenter::QueryDisplayHdr(HWND hwnd, float& max_luminance_out) const {\n  max_luminance_out = 0.0f;\n  const HMONITOR monitor = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);\n  Microsoft::WRL::ComPtr<IDXGIFactory1> factory;\n  if (!monitor || FAILED(provider_.GetDXGIFactory()->QueryInterface(IID_PPV_ARGS(&factory)))) {\n    return false;\n  }\n  // Every adapter: the window\'s display may hang on another one than the\n  // rendering GPU.\n  Microsoft::WRL::ComPtr<IDXGIAdapter1> adapter;\n  for (UINT a = 0; factory->EnumAdapters1(a, &adapter) != DXGI_ERROR_NOT_FOUND; ++a) {\n    Microsoft::WRL::ComPtr<IDXGIOutput> output;\n    for (UINT o = 0; adapter->EnumOutputs(o, &output) != DXGI_ERROR_NOT_FOUND; ++o) {\n      Microsoft::WRL::ComPtr<IDXGIOutput6> output6;\n      DXGI_OUTPUT_DESC1 desc;\n      if (SUCCEEDED(output.As(&output6)) && SUCCEEDED(output6->GetDesc1(&desc)) &&\n          desc.Monitor == monitor) {\n        max_luminance_out = desc.MaxLuminance;\n        return desc.ColorSpace == DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020;\n      }\n    }\n  }\n  return false;\n}\n\nbool D3D12Presenter::CreateHdrTargets(uint32_t width, uint32_t height) {\n  ID3D12Device* device = provider_.GetDevice();\n  D3D12_RESOURCE_DESC desc = {};\n  desc.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;\n  desc.Width = width;\n  desc.Height = height;\n  desc.DepthOrArraySize = 1;\n  desc.MipLevels = 1;\n  desc.Format = kSwapChainFormat;\n  desc.SampleDesc.Count = 1;\n  desc.Layout = D3D12_TEXTURE_LAYOUT_UNKNOWN;\n  desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;\n  Microsoft::WRL::ComPtr<ID3D12Resource>* targets[] = {&paint_context_.hdr_scene,\n                                                       &paint_context_.hdr_ui};\n  const D3D12_CPU_DESCRIPTOR_HANDLE rtv_heap_start =\n      paint_context_.rtv_heap->GetCPUDescriptorHandleForHeapStart();\n  const D3D12_CPU_DESCRIPTOR_HANDLE view_heap_start =\n      paint_context_.view_heap->GetCPUDescriptorHandleForHeapStart();\n  for (uint32_t i = 0; i < 2; ++i) {\n    targets[i]->Reset();\n    if (FAILED(device->CreateCommittedResource(\n            &util::kHeapPropertiesDefault, provider_.GetHeapFlagCreateNotZeroed(), &desc,\n            D3D12_RESOURCE_STATE_COMMON, nullptr, IID_PPV_ARGS(targets[i]->GetAddressOf())))) {\n      REXLOG_ERROR("[hdr] could not create the {}x{} HDR picture / UI textures", width, height);\n      return false;\n    }\n    D3D12_RENDER_TARGET_VIEW_DESC rtv_desc = {};\n    rtv_desc.Format = kSwapChainFormat;\n    rtv_desc.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2D;\n    device->CreateRenderTargetView(\n        targets[i]->Get(), &rtv_desc,\n        provider_.OffsetRTVDescriptor(rtv_heap_start, PaintContext::kRTVIndexHdrScene + i));\n    D3D12_SHADER_RESOURCE_VIEW_DESC srv_desc = {};\n    srv_desc.Format = kSwapChainFormat;\n    srv_desc.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;\n    srv_desc.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;\n    srv_desc.Texture2D.MipLevels = 1;\n    device->CreateShaderResourceView(\n        targets[i]->Get(), &srv_desc,\n        provider_.OffsetViewDescriptor(view_heap_start, PaintContext::kViewIndexHdrSceneSrv + i));\n  }\n  return true;\n}\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #10',
     '  ID3D12Resource* back_buffer = paint_context_.swap_chain_buffers[back_buffer_index].Get();\n  bool back_buffer_acquired = false;\n',
     '  ID3D12Resource* back_buffer = paint_context_.swap_chain_buffers[back_buffer_index].Get();\n  // PARCHE LOCAL - HDR output: everything below draws the picture into the SDR\n  // picture texture instead (in COMMON, which is PRESENT, while not in use),\n  // the UI into the UI texture, and the HDR pass at the end writes the swap\n  // chain buffer.\n  const bool hdr = paint_context_.hdr_active;\n  ID3D12Resource* const swap_chain_back_buffer = back_buffer;\n  const D3D12_CPU_DESCRIPTOR_HANDLE swap_chain_back_buffer_rtv = back_buffer_rtv;\n  if (hdr) {\n    back_buffer = paint_context_.hdr_scene.Get();\n    back_buffer_rtv = provider_.OffsetRTVDescriptor(rtv_heap_start, PaintContext::kRTVIndexHdrScene);\n  }\n  bool back_buffer_acquired = false;\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #11',
     '  }\n\n  if (execute_ui_drawers) {\n    // Draw the UI.\n',
     '  }\n\n  // PARCHE LOCAL - HDR output: the UI goes to its own texture, over\n  // transparent black (also cleared without UI drawers: the HDR pass reads it).\n  const auto transition = [](ID3D12Resource* resource, D3D12_RESOURCE_STATES before,\n                             D3D12_RESOURCE_STATES after) {\n    D3D12_RESOURCE_BARRIER barrier;\n    barrier.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;\n    barrier.Flags = D3D12_RESOURCE_BARRIER_FLAG_NONE;\n    barrier.Transition.pResource = resource;\n    barrier.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;\n    barrier.Transition.StateBefore = before;\n    barrier.Transition.StateAfter = after;\n    return barrier;\n  };\n  if (hdr) {\n    const D3D12_RESOURCE_BARRIER barrier = transition(\n        paint_context_.hdr_ui.Get(), D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_STATE_RENDER_TARGET);\n    command_list->ResourceBarrier(1, &barrier);\n    const D3D12_CPU_DESCRIPTOR_HANDLE ui_rtv =\n        provider_.OffsetRTVDescriptor(rtv_heap_start, PaintContext::kRTVIndexHdrUi);\n    const float kTransparent[] = {0.0f, 0.0f, 0.0f, 0.0f};\n    command_list->ClearRenderTargetView(ui_rtv, kTransparent, 0, nullptr);\n    command_list->OMSetRenderTargets(1, &ui_rtv, TRUE, nullptr);\n    back_buffer_bound = true;\n  }\n\n  if (execute_ui_drawers) {\n    // Draw the UI.\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #12',
     '\n  // End drawing to the back buffer.\n  D3D12_RESOURCE_BARRIER barrier_rtv_to_present;\n  barrier_rtv_to_present.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;\n  barrier_rtv_to_present.Flags = D3D12_RESOURCE_BARRIER_FLAG_NONE;\n  barrier_rtv_to_present.Transition.pResource = back_buffer;\n  barrier_rtv_to_present.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;\n  barrier_rtv_to_present.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;\n  barrier_rtv_to_present.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;\n  command_list->ResourceBarrier(1, &barrier_rtv_to_present);\n\n',
     "\n  if (hdr) {\n    // PARCHE LOCAL - HDR output: picture and UI into the scRGB swap chain\n    // buffer (hdr_output.hlsl).\n    D3D12_RESOURCE_BARRIER barriers[3] = {\n        transition(back_buffer, D3D12_RESOURCE_STATE_RENDER_TARGET,\n                   D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE),\n        transition(paint_context_.hdr_ui.Get(), D3D12_RESOURCE_STATE_RENDER_TARGET,\n                   D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE),\n        transition(swap_chain_back_buffer, D3D12_RESOURCE_STATE_PRESENT,\n                   D3D12_RESOURCE_STATE_RENDER_TARGET),\n    };\n    command_list->ResourceBarrier(3, barriers);\n    ID3D12DescriptorHeap* view_heap = paint_context_.view_heap.Get();\n    command_list->SetDescriptorHeaps(1, &view_heap);\n    command_list->OMSetRenderTargets(1, &swap_chain_back_buffer_rtv, TRUE, nullptr);\n    D3D12_VIEWPORT viewport = {0.0f, 0.0f, float(paint_context_.swap_chain_width),\n                               float(paint_context_.swap_chain_height), 0.0f, 1.0f};\n    command_list->RSSetViewports(1, &viewport);\n    D3D12_RECT scissor = {0, 0, LONG(paint_context_.swap_chain_width),\n                          LONG(paint_context_.swap_chain_height)};\n    command_list->RSSetScissorRects(1, &scissor);\n    command_list->SetPipelineState(hdr_pipeline_.Get());\n    command_list->SetGraphicsRootSignature(hdr_root_signature_.Get());\n    command_list->SetGraphicsRootDescriptorTable(\n        0, provider_.OffsetViewDescriptor(view_heap->GetGPUDescriptorHandleForHeapStart(),\n                                          PaintContext::kViewIndexHdrSceneSrv));\n    // scRGB: 1.0 = 80 nits. Peak 0: the display's own, at most 1000 nits.\n    const float paper_white = float(REXCVAR_GET(hdr_paper_white_nits));\n    float peak = float(REXCVAR_GET(hdr_peak_nits));\n    if (peak <= 0.0f) {\n      peak = hdr_display_max_nits_ > 0.0f ? std::min(hdr_display_max_nits_, 1000.0f) : 1000.0f;\n    }\n    const float constants[4] = {paper_white / 80.0f, std::max(peak, paper_white) / 80.0f,\n                                paper_white / 80.0f, 6.0f};\n    command_list->SetGraphicsRoot32BitConstants(1, 4, constants, 0);\n    command_list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);\n    command_list->DrawInstanced(3, 1, 0, 0);\n    D3D12_RESOURCE_BARRIER barriers_after[3] = {\n        transition(swap_chain_back_buffer, D3D12_RESOURCE_STATE_RENDER_TARGET,\n                   D3D12_RESOURCE_STATE_PRESENT),\n        transition(back_buffer, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE,\n                   D3D12_RESOURCE_STATE_COMMON),\n        transition(paint_context_.hdr_ui.Get(), D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE,\n                   D3D12_RESOURCE_STATE_COMMON),\n    };\n    command_list->ResourceBarrier(3, barriers_after);\n  } else {\n    // End drawing to the back buffer.\n    D3D12_RESOURCE_BARRIER barrier_rtv_to_present;\n    barrier_rtv_to_present.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;\n    barrier_rtv_to_present.Flags = D3D12_RESOURCE_BARRIER_FLAG_NONE;\n    barrier_rtv_to_present.Transition.pResource = back_buffer;\n    barrier_rtv_to_present.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;\n    barrier_rtv_to_present.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;\n    barrier_rtv_to_present.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;\n    command_list->ResourceBarrier(1, &barrier_rtv_to_present);\n  }\n\n"),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #13',
     '    con_vsync = rex::cvar::Query<bool>("vsync");\n  }\n\n  UINT sync_interval = 0;\n',
     '    con_vsync = rex::cvar::Query<bool>("vsync");\n  }\n  // G-Sync / FreeSync (frame_pacing_vrr): the pacer keeps the rate under the\n  // refresh rate and V-Sync catches what is left (a frame a hair early waits\n  // instead of tearing); in the variable range it adds no latency.\n  static const bool vrr_cvar = rex::cvar::GetFlagInfo("frame_pacing_vrr") != nullptr;\n  if (vrr_cvar && rex::cvar::Query<bool>("frame_pacing_vrr")) {\n    con_vsync = true;\n  }\n\n  UINT sync_interval = 0;\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #14',
     '\n  HRESULT present_result = paint_context_.swap_chain->Present(sync_interval, present_flags);\n  // Even if presentation has failed, work might have been enqueued anyway\n',
     '\n  // PARCHE LOCAL - a frame stuck in the queue (2026-11-29). With V-Sync and\n  // the game paced at the refresh rate, a frame left queued in the swap chain\n  // at startup (or after a hitch) stays queued for good, since frames arrive\n  // exactly as fast as they are shown: every image then waits a whole refresh\n  // before Present returns. MEASURED, same settings (120 fps, 120 Hz), one\n  // start in two: image -> Present 8.1 ms instead of 0.27, frame start ->\n  // output 14.5 ms instead of 10.8. When the wait stays above 30 % of the\n  // present interval for 120 presents, one frame is not presented: the queue\n  // drains and stays empty. A repeated frame once, instead of a frame of\n  // latency for the whole session. 30 %, not 60 % (2026-11-29): a queued frame\n  // makes Present wait until the next vblank, so the wait depends on where in\n  // the refresh the image is ready; MEASURED with the wait after the hand-off,\n  // stuck at 15-39 % (image ready late in the refresh), not stuck 3-6 %.\n  // With the 30 % it also catches what the menus\' transitions leave queued\n  // (MEASURED: 3-5 per start, all in menus and loads, none while driving;\n  // with 60 % those stayed queued, a refresh more latency, until a load).\n  using DrainClock = std::chrono::steady_clock;\n  static double drain_age_ema = 0.0, drain_interval_ema = 0.0;\n  static uint32_t drain_samples = 0;\n  static DrainClock::time_point drain_previous{};\n  bool skip_present = false;\n  if (con_vsync && drain_samples >= 120 && drain_interval_ema > 0.0 &&\n      drain_interval_ema < 20.0 && drain_age_ema > 0.3 * drain_interval_ema) {\n    skip_present = true;\n    REXLOG_INFO("[present] a frame was stuck in the queue (each image waited {:.1f} of {:.1f} "\n                "ms): one frame not presented to drain it",\n                drain_age_ema, drain_interval_ema);\n    drain_samples = 0;\n    drain_age_ema = drain_interval_ema = 0.0;\n  }\n  HRESULT present_result =\n      skip_present ? S_FALSE : paint_context_.swap_chain->Present(sync_interval, present_flags);\n  if (!skip_present) {\n    const auto now = DrainClock::now();\n    if (const int64_t refreshed_ns = GetGuestOutputLastRefreshNs(); refreshed_ns > 0) {\n      const double age =\n          double(std::chrono::duration_cast<std::chrono::nanoseconds>(now.time_since_epoch())\n                     .count() -\n                 refreshed_ns) /\n          1e6;\n      const double interval =\n          drain_previous.time_since_epoch().count()\n              ? std::chrono::duration<double, std::milli>(now - drain_previous).count()\n              : 0.0;\n      if (age >= 0.0 && age < 100.0 && interval > 0.0 && interval < 100.0) {\n        const double a = drain_samples ? 0.05 : 1.0;\n        drain_age_ema += a * (age - drain_age_ema);\n        drain_interval_ema += a * (interval - drain_interval_ema);\n        ++drain_samples;\n      }\n    }\n    drain_previous = now;\n  }\n  // PARCHE LOCAL - the vblank the display really scans out on, for the\n  // pacer\'s display lock (rex::graphics::ScanoutVblankTicks), every 30\n  // presents with V-Sync.\n  if (con_vsync && !skip_present) {\n    static uint32_t scanout_presents = 0;\n    if (++scanout_presents >= 30) {\n      scanout_presents = 0;\n      DXGI_FRAME_STATISTICS stats = {};\n      if (SUCCEEDED(paint_context_.swap_chain->GetFrameStatistics(&stats)) &&\n          stats.SyncQPCTime.QuadPart > 0) {\n        rex::graphics::ScanoutVblankTicks().store(uint64_t(stats.SyncQPCTime.QuadPart),\n                                                  std::memory_order_relaxed);\n      }\n    }\n  }\n  // PARCHE LOCAL - frame times, one CSV row per present (frame_times_dir, F10).\n  if (!skip_present) {\n    RecordFrameTime(paint_context_.swap_chain.Get(), con_vsync);\n  }\n  // PARCHE LOCAL - presents por segundo en el log (con log_guest_fps), para\n  // comprobar que hay uno por fotograma del guest.\n  {\n    static bool consultado = false;\n    static bool registrar = false;\n    if (!consultado) {\n      consultado = true;\n      registrar = rex::cvar::GetFlagInfo("log_guest_fps") != nullptr &&\n                  rex::cvar::Query<bool>("log_guest_fps");\n    }\n    if (registrar) {\n      using Reloj = std::chrono::steady_clock;\n      static Reloj::time_point inicio = Reloj::now();\n      static Reloj::time_point previo = inicio;\n      static uint32_t cuenta = 0;\n      static double min_ms = 1e9, max_ms = 0.0;\n      static double edad_sum = 0.0, edad_max = 0.0;\n      static uint32_t edad_n = 0;\n      const auto ahora = Reloj::now();\n      // Latencia: cuanto lleva esperando la imagen del guest (desde\n      // RefreshGuestOutput) cuando vuelve el Present.\n      if (const int64_t refresco_ns = GetGuestOutputLastRefreshNs(); refresco_ns > 0) {\n        const double edad =\n            double(std::chrono::duration_cast<std::chrono::nanoseconds>(ahora.time_since_epoch())\n                       .count() -\n                   refresco_ns) /\n            1e6;\n        if (edad >= 0.0 && edad < 1000.0) {\n          edad_sum += edad;\n          edad_max = std::max(edad_max, edad);\n          ++edad_n;\n        }\n      }\n      if (cuenta != 0) {\n        const double ms = std::chrono::duration<double, std::milli>(ahora - previo).count();\n        min_ms = std::min(min_ms, ms);\n        max_ms = std::max(max_ms, ms);\n      }\n      previo = ahora;\n      ++cuenta;\n      const double transcurrido = std::chrono::duration<double>(ahora - inicio).count();\n      if (transcurrido >= 10.0) {\n        REXLOG_INFO(\n            "[present] {:.1f}/s | interval {:.1f}-{:.1f} ms | vsync {} | image -> Present "\n            "{:.2f} ms avg, {:.2f} max",\n            cuenta / transcurrido, min_ms, max_ms, con_vsync, edad_n ? edad_sum / edad_n : 0.0,\n            edad_max);\n        edad_sum = edad_max = 0.0;\n        edad_n = 0;\n        inicio = ahora;\n        cuenta = 0;\n        min_ms = 1e9;\n        max_ms = 0.0;\n      }\n    }\n  }\n  // Even if presentation has failed, work might have been enqueued anyway\n'),
    ('src/ui/d3d12/d3d12_presenter.cpp',
     'd3d12/d3d12_presenter.cpp #15',
     '\n  // Initialize connection-independent parts of the painting context.\n',
     '\n  // PARCHE LOCAL - HDR output pass: picture and UI (t0, t1, one table) and four\n  // constants (b0) to the scRGB swap chain buffer, one triangle from the vertex\n  // index.\n  {\n    D3D12_DESCRIPTOR_RANGE hdr_range = {};\n    hdr_range.RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;\n    hdr_range.NumDescriptors = 2;\n    D3D12_ROOT_PARAMETER hdr_parameters[2] = {};\n    hdr_parameters[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;\n    hdr_parameters[0].DescriptorTable.NumDescriptorRanges = 1;\n    hdr_parameters[0].DescriptorTable.pDescriptorRanges = &hdr_range;\n    hdr_parameters[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;\n    hdr_parameters[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;\n    hdr_parameters[1].Constants.Num32BitValues = 4;\n    hdr_parameters[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;\n    D3D12_ROOT_SIGNATURE_DESC hdr_root_signature_desc = {};\n    hdr_root_signature_desc.NumParameters = 2;\n    hdr_root_signature_desc.pParameters = hdr_parameters;\n    ID3D12RootSignature* hdr_root_signature =\n        util::CreateRootSignature(provider_, hdr_root_signature_desc);\n    if (!hdr_root_signature) {\n      REXLOG_ERROR("D3D12Presenter: Failed to create the HDR output root signature");\n      return false;\n    }\n    *hdr_root_signature_.ReleaseAndGetAddressOf() = hdr_root_signature;\n    D3D12_GRAPHICS_PIPELINE_STATE_DESC hdr_pipeline_desc = {};\n    hdr_pipeline_desc.pRootSignature = hdr_root_signature_.Get();\n    hdr_pipeline_desc.VS.pShaderBytecode = shaders::hdr_output_vs;\n    hdr_pipeline_desc.VS.BytecodeLength = sizeof(shaders::hdr_output_vs);\n    hdr_pipeline_desc.PS.pShaderBytecode = shaders::hdr_output_ps;\n    hdr_pipeline_desc.PS.BytecodeLength = sizeof(shaders::hdr_output_ps);\n    hdr_pipeline_desc.BlendState.RenderTarget[0].RenderTargetWriteMask =\n        D3D12_COLOR_WRITE_ENABLE_ALL;\n    hdr_pipeline_desc.SampleMask = UINT_MAX;\n    hdr_pipeline_desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;\n    hdr_pipeline_desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;\n    hdr_pipeline_desc.RasterizerState.DepthClipEnable = TRUE;\n    hdr_pipeline_desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;\n    hdr_pipeline_desc.NumRenderTargets = 1;\n    hdr_pipeline_desc.RTVFormats[0] = kHdrSwapChainFormat;\n    hdr_pipeline_desc.SampleDesc.Count = 1;\n    if (FAILED(device->CreateGraphicsPipelineState(&hdr_pipeline_desc,\n                                                   IID_PPV_ARGS(&hdr_pipeline_)))) {\n      REXLOG_ERROR("D3D12Presenter: Failed to create the HDR output pipeline");\n      return false;\n    }\n  }\n\n  // Initialize connection-independent parts of the painting context.\n'),
    ('include/rex/ui/d3d12/d3d12_presenter.h',
     'd3d12/d3d12_presenter.h #1',
     '\n      kRTVCount = kRTVIndexGuestOutputIntermediate0 + kGuestOutputMailboxSize - 1,\n    };\n',
     '\n      // PARCHE LOCAL - HDR output: the SDR picture and the SDR UI\n      // (connection-specific, like the swap chain buffers).\n      kRTVIndexHdrScene = kRTVIndexGuestOutputIntermediate0 + kGuestOutputMailboxSize - 1,\n      kRTVIndexHdrUi,\n\n      kRTVCount,\n    };\n'),
    ('include/rex/ui/d3d12/d3d12_presenter.h',
     'd3d12/d3d12_presenter.h #2',
     '\n      kViewCount = kViewIndexGuestOutputIntermediate0Srv + kMaxGuestOutputPaintEffects - 1,\n    };\n',
     '\n      // PARCHE LOCAL - HDR output: the picture and the UI, in this order (one\n      // descriptor table).\n      kViewIndexHdrSceneSrv = kViewIndexGuestOutputIntermediate0Srv + kMaxGuestOutputPaintEffects - 1,\n      kViewIndexHdrUiSrv,\n\n      kViewCount,\n    };\n'),
    ('include/rex/ui/d3d12/d3d12_presenter.h',
     'd3d12/d3d12_presenter.h #3',
     '    std::array<Microsoft::WRL::ComPtr<ID3D12Resource>, kSwapChainBufferCount> swap_chain_buffers;\n  };\n\n',
     '    std::array<Microsoft::WRL::ComPtr<ID3D12Resource>, kSwapChainBufferCount> swap_chain_buffers;\n\n    // PARCHE LOCAL - HDR output (hdr_output): the swap chain is scRGB\n    // (kHdrSwapChainFormat) and the picture and the UI are drawn into these\n    // two kSwapChainFormat textures first (D3D12_RESOURCE_STATE_COMMON while\n    // not in use), then written to the swap chain by the HDR pass.\n    bool hdr_active = false;\n    DXGI_FORMAT swap_chain_format = kSwapChainFormat;\n    Microsoft::WRL::ComPtr<ID3D12Resource> hdr_scene;\n    Microsoft::WRL::ComPtr<ID3D12Resource> hdr_ui;\n  };\n\n  // PARCHE LOCAL - HDR output: scRGB, linear BT.709, 1.0 = 80 nits.\n  static constexpr DXGI_FORMAT kHdrSwapChainFormat = DXGI_FORMAT_R16G16B16A16_FLOAT;\n  // Whether the display showing the window is in HDR mode (Windows HDR on),\n  // and its peak luminance in nits (0 unknown).\n  bool QueryDisplayHdr(HWND hwnd, float& max_luminance_out) const;\n  bool CreateHdrTargets(uint32_t width, uint32_t height);\n\n'),
    ('include/rex/ui/d3d12/d3d12_presenter.h',
     'd3d12/d3d12_presenter.h #4',
     '\n  // The first is the refresher submission tracker fence value at which the\n',
     "\n  // PARCHE LOCAL - HDR output pass (hdr_output.hlsl).\n  Microsoft::WRL::ComPtr<ID3D12RootSignature> hdr_root_signature_;\n  Microsoft::WRL::ComPtr<ID3D12PipelineState> hdr_pipeline_;\n  // The display's peak luminance in nits as Windows reports it (0 unknown).\n  float hdr_display_max_nits_ = 0.0f;\n\n  // The first is the refresher submission tracker fence value at which the\n"),
    ('src/ui/d3d12/d3d12_immediate_drawer.cpp',
     'd3d12/d3d12_immediate_drawer.cpp #1',
     '  pipeline_blend_desc.SrcBlendAlpha = D3D12_BLEND_ONE;\n  pipeline_blend_desc.DestBlendAlpha = D3D12_BLEND_ONE;\n  pipeline_blend_desc.BlendOpAlpha = D3D12_BLEND_OP_ADD;\n',
     '  pipeline_blend_desc.SrcBlendAlpha = D3D12_BLEND_ONE;\n  // PARCHE LOCAL - HDR output: the UI is drawn over transparent black and its\n  // alpha is the coverage the HDR pass blends with: a + d (1 - a), not a + d\n  // (stacked translucent panels hid the picture). The swap chain ignores alpha.\n  pipeline_blend_desc.DestBlendAlpha = D3D12_BLEND_INV_SRC_ALPHA;\n  pipeline_blend_desc.BlendOpAlpha = D3D12_BLEND_OP_ADD;\n'),
    ('src/graphics/pipeline/texture/cache.cpp',
     'texture/cache.cpp #1',
     '#include <rex/math.h>\n\n',
     '#include <rex/math.h>\n\n// PARCHE LOCAL - desglose de los fotogramas lentos y estado del cache de\n// texturas (graphics/command_processor.cpp).\nnamespace rex::graphics {\nbool FrameDiagEnabled();\nbool FrameStatsEnabled();\nvoid FrameDiagAddBucket(int bucket, uint64_t ticks);\n}  // namespace rex::graphics\n\nnamespace {\nconstexpr int kDiagTextureCreate = 10;\nconstexpr int kDiagTextureUpload = 11;\nstruct TextureDiagScope {\n  explicit TextureDiagScope(int bucket)\n      : bucket_(bucket),\n        start_(rex::graphics::FrameDiagEnabled() ? rex::chrono::Clock::QueryHostTickCount() : 0) {}\n  ~TextureDiagScope() {\n    if (start_) {\n      rex::graphics::FrameDiagAddBucket(bucket_,\n                                        rex::chrono::Clock::QueryHostTickCount() - start_);\n    }\n  }\n  int bucket_;\n  uint64_t start_;\n};\nuint32_t g_textures_created = 0;\nuint32_t g_textures_destroyed = 0;\nuint64_t g_textures_create_ticks = 0;\n}  // namespace\n\n'),
    ('src/graphics/pipeline/texture/cache.cpp',
     'texture/cache.cpp #2',
     '      textures_.erase(found_texture_it);\n      // `texture` is invalid now.\n',
     '      textures_.erase(found_texture_it);\n      ++g_textures_destroyed;\n      // `texture` is invalid now.\n'),
    ('src/graphics/pipeline/texture/cache.cpp',
     'texture/cache.cpp #3',
     '    COUNT_profile_set("gpu/texture_cache/textures", textures_.size());\n  }\n',
     '    COUNT_profile_set("gpu/texture_cache/textures", textures_.size());\n  }\n\n  // PARCHE LOCAL - estado del cache cada 10 s (con log_guest_fps): si\n  // "descartadas" sube mientras se conduce, las texturas se tiran por los\n  // limites de memoria y luego hay que volver a crearlas (tirones).\n  if (rex::graphics::FrameStatsEnabled()) {\n    static uint64_t last_log = 0;\n    if (!last_log) {\n      last_log = current_time;\n    } else if (current_time - last_log >= 10000) {\n      last_log = current_time;\n      const double create_ms = double(g_textures_create_ticks) * 1000.0 /\n                               double(rex::chrono::Clock::QueryHostTickFrequency());\n      REXGPU_INFO(\n          "[textures] {} cached, {} MB (limits {}/{} MB) | created {} in {:.1f} ms ({:.3f} ms each) | "\n          "discarded {}",\n          textures_.size(), textures_total_host_memory_usage_ >> 20, limit_soft_mb, limit_hard_mb,\n          g_textures_created, create_ms, g_textures_created ? create_ms / g_textures_created : 0.0,\n          g_textures_destroyed);\n      g_textures_create_ticks = 0;\n      g_textures_created = 0;\n      g_textures_destroyed = 0;\n    }\n  }\n'),
    ('src/graphics/pipeline/texture/cache.cpp',
     'texture/cache.cpp #4',
     '    }\n    batched_shared_memory_request_succeeded = shared_memory().RequestRanges(\n',
     '    }\n    TextureDiagScope diag_scope(kDiagTextureUpload);\n    batched_shared_memory_request_succeeded = shared_memory().RequestRanges(\n'),
    ('src/graphics/pipeline/texture/cache.cpp',
     'texture/cache.cpp #5',
     '  {\n    std::unique_ptr<Texture> new_texture = CreateTexture(key);\n    if (!new_texture) {\n',
     '  {\n    TextureDiagScope diag_scope(kDiagTextureCreate);\n    const uint64_t create_start = rex::chrono::Clock::QueryHostTickCount();\n    std::unique_ptr<Texture> new_texture = CreateTexture(key);\n    g_textures_create_ticks += rex::chrono::Clock::QueryHostTickCount() - create_start;\n    ++g_textures_created;\n    if (!new_texture) {\n'),
    ('include/rex/graphics/d3d12/texture_cache.h',
     'd3d12/texture_cache.h #1',
     '#include <functional>\n#include <memory>\n',
     '#include <functional>\n#include <map>\n#include <memory>\n'),
    ('include/rex/graphics/d3d12/texture_cache.h',
     'd3d12/texture_cache.h #2',
     '    }\n\n   private:\n    Microsoft::WRL::ComPtr<ID3D12Resource> resource_;\n    D3D12_RESOURCE_STATES resource_state_;\n',
     '    }\n\n    // PARCHE LOCAL - hueco del heap compartido donde vive la textura, si vive\n    // en uno (se devuelve al destruirla).\n    void SetHeapPlacement(uint32_t heap_index, uint64_t offset, uint64_t size) {\n      heap_index_ = heap_index;\n      heap_offset_ = offset;\n      heap_size_ = size;\n    }\n\n   private:\n    uint32_t heap_index_ = UINT32_MAX;\n    uint64_t heap_offset_ = 0;\n    uint64_t heap_size_ = 0;\n    Microsoft::WRL::ComPtr<ID3D12Resource> resource_;\n    D3D12_RESOURCE_STATES resource_state_;\n'),
    ('include/rex/graphics/d3d12/texture_cache.h',
     'd3d12/texture_cache.h #3',
     '  uint64_t scaled_resolve_current_range_length_scaled_;\n};\n',
     '  uint64_t scaled_resolve_current_range_length_scaled_;\n\n  // PARCHE LOCAL - texturas en heaps compartidos (d3d12_texture_heaps).\n  // CreateCommittedResource crea un heap por textura y cuesta ~0,2 ms: con el\n  // streaming de la ciudad llegaban 50-60 texturas nuevas en un fotograma y\n  // eso era un tiron de 10-12 ms. Aqui se reservan heaps grandes y cada\n  // textura se coloca en un hueco (CreatePlacedResource). Declarado al final\n  // para que los heaps se destruyan despues de las texturas.\n  static constexpr uint64_t kTextureHeapSize = uint64_t(64) << 20;\n  struct TextureHeap {\n    Microsoft::WRL::ComPtr<ID3D12Heap> heap;\n    // Huecos libres: desplazamiento -> tamano.\n    std::map<uint64_t, uint64_t> free_blocks;\n  };\n  std::vector<TextureHeap> texture_heaps_;\n  bool texture_heaps_failed_ = false;\n  bool AddTextureHeap();\n  bool AllocateTextureHeapBlock(uint64_t size, uint64_t alignment, uint32_t& heap_index_out,\n                                uint64_t& offset_out);\n  // La llama ~D3D12Texture (clase anidada, tiene acceso).\n  void FreeTextureHeapBlock(uint32_t heap_index, uint64_t offset, uint64_t size);\n};\n'),
    ('src/graphics/d3d12/texture_cache.cpp',
     'd3d12/texture_cache.cpp #1',
     '#include <rex/ui/d3d12/d3d12_util.h>\n\n',
     '#include <rex/ui/d3d12/d3d12_util.h>\n#include <rex/cvar.h>\n\n// PARCHE LOCAL - texturas en heaps compartidos (ver texture_cache.h).\nREXCVAR_DEFINE_BOOL(d3d12_texture_heaps, true, "GPU/D3D12",\n                    "Place textures in shared 64 MB heaps instead of one committed resource "\n                    "each (creating many textures at once no longer hitches)")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\n'),
    ('src/graphics/d3d12/texture_cache.cpp',
     'd3d12/texture_cache.cpp #2',
     '    d3d12_texture_cache.ReleaseTextureDescriptor(descriptor_pair.second);\n  }\n}\n\n',
     '    d3d12_texture_cache.ReleaseTextureDescriptor(descriptor_pair.second);\n  }\n  // PARCHE LOCAL - devolver el hueco del heap compartido. Las texturas solo se\n  // destruyen cuando la GPU ya no las usa (CompletedSubmissionUpdated) o al\n  // vaciar el cache, asi que el hueco se puede reutilizar.\n  if (heap_index_ != UINT32_MAX) {\n    resource_.Reset();\n    d3d12_texture_cache.FreeTextureHeapBlock(heap_index_, heap_offset_, heap_size_);\n  }\n}\n\nbool D3D12TextureCache::AddTextureHeap() {\n  const ui::d3d12::D3D12Provider& provider = command_processor_.GetD3D12Provider();\n  D3D12_HEAP_DESC heap_desc = {};\n  heap_desc.SizeInBytes = kTextureHeapSize;\n  heap_desc.Properties = ui::d3d12::util::kHeapPropertiesDefault;\n  heap_desc.Alignment = D3D12_DEFAULT_RESOURCE_PLACEMENT_ALIGNMENT;\n  heap_desc.Flags =\n      D3D12_HEAP_FLAG_ALLOW_ONLY_NON_RT_DS_TEXTURES | provider.GetHeapFlagCreateNotZeroed();\n  TextureHeap texture_heap;\n  if (FAILED(provider.GetDevice()->CreateHeap(&heap_desc, IID_PPV_ARGS(&texture_heap.heap)))) {\n    REXGPU_WARN("[textures] could not create a {} MB heap; one resource per texture from now on",\n                kTextureHeapSize >> 20);\n    texture_heaps_failed_ = true;\n    return false;\n  }\n  texture_heap.free_blocks.emplace(0, kTextureHeapSize);\n  texture_heaps_.push_back(std::move(texture_heap));\n  return true;\n}\n\nbool D3D12TextureCache::AllocateTextureHeapBlock(uint64_t size, uint64_t alignment,\n                                                 uint32_t& heap_index_out, uint64_t& offset_out) {\n  if (texture_heaps_failed_ || size == 0 || size > kTextureHeapSize / 2) {\n    return false;\n  }\n  if (texture_heaps_.empty()) {\n    // Unos cuantos de golpe, que la primera textura llega en la pantalla de\n    // carga y asi no hay que crear heaps mientras se conduce.\n    for (int i = 0; i < 4; ++i) {\n      if (!AddTextureHeap()) {\n        break;\n      }\n    }\n  }\n  for (int attempt = 0; attempt < 2; ++attempt) {\n    for (uint32_t i = 0; i < uint32_t(texture_heaps_.size()); ++i) {\n      auto& free_blocks = texture_heaps_[i].free_blocks;\n      for (auto it = free_blocks.begin(); it != free_blocks.end(); ++it) {\n        const uint64_t block_start = it->first;\n        const uint64_t block_end = it->first + it->second;\n        const uint64_t aligned = (block_start + alignment - 1) / alignment * alignment;\n        if (aligned + size > block_end) {\n          continue;\n        }\n        free_blocks.erase(it);\n        if (aligned > block_start) {\n          free_blocks.emplace(block_start, aligned - block_start);\n        }\n        if (aligned + size < block_end) {\n          free_blocks.emplace(aligned + size, block_end - (aligned + size));\n        }\n        heap_index_out = i;\n        offset_out = aligned;\n        return true;\n      }\n    }\n    if (attempt == 0 && !AddTextureHeap()) {\n      return false;\n    }\n  }\n  return false;\n}\n\nvoid D3D12TextureCache::FreeTextureHeapBlock(uint32_t heap_index, uint64_t offset,\n                                             uint64_t size) {\n  if (heap_index >= texture_heaps_.size()) {\n    return;\n  }\n  auto& free_blocks = texture_heaps_[heap_index].free_blocks;\n  auto it = free_blocks.emplace(offset, size).first;\n  // Juntar con el hueco siguiente y con el anterior.\n  auto next = std::next(it);\n  if (next != free_blocks.end() && it->first + it->second == next->first) {\n    it->second += next->second;\n    free_blocks.erase(next);\n  }\n  if (it != free_blocks.begin()) {\n    auto prev = std::prev(it);\n    if (prev->first + prev->second == it->first) {\n      prev->second += it->second;\n      free_blocks.erase(it);\n    }\n  }\n}\n\n'),
    ('src/graphics/d3d12/texture_cache.cpp',
     'd3d12/texture_cache.cpp #3',
     '  Microsoft::WRL::ComPtr<ID3D12Resource> resource;\n  if (FAILED(device->CreateCommittedResource(&ui::d3d12::util::kHeapPropertiesDefault,\n',
     '  Microsoft::WRL::ComPtr<ID3D12Resource> resource;\n  // PARCHE LOCAL - primero en un heap compartido; si no cabe o falla, como\n  // antes. Alineacion pequena (4 KB) cuando el driver la acepta.\n  if (REXCVAR_GET(d3d12_texture_heaps)) {\n    D3D12_RESOURCE_DESC placed_desc = desc;\n    placed_desc.Alignment = D3D12_SMALL_RESOURCE_PLACEMENT_ALIGNMENT;\n    D3D12_RESOURCE_ALLOCATION_INFO info = device->GetResourceAllocationInfo(0, 1, &placed_desc);\n    if (info.Alignment != D3D12_SMALL_RESOURCE_PLACEMENT_ALIGNMENT) {\n      placed_desc.Alignment = 0;\n      info = device->GetResourceAllocationInfo(0, 1, &placed_desc);\n    }\n    uint32_t heap_index;\n    uint64_t heap_offset;\n    if (info.SizeInBytes != UINT64_MAX &&\n        AllocateTextureHeapBlock(info.SizeInBytes, info.Alignment, heap_index, heap_offset)) {\n      if (SUCCEEDED(device->CreatePlacedResource(texture_heaps_[heap_index].heap.Get(),\n                                                 heap_offset, &placed_desc, resource_state,\n                                                 nullptr, IID_PPV_ARGS(&resource)))) {\n        auto texture = std::unique_ptr<D3D12Texture>(\n            new D3D12Texture(*this, key, resource.Get(), resource_state));\n        texture->SetHeapPlacement(heap_index, heap_offset, info.SizeInBytes);\n        return texture;\n      }\n      FreeTextureHeapBlock(heap_index, heap_offset, info.SizeInBytes);\n    }\n  }\n  if (FAILED(device->CreateCommittedResource(&ui::d3d12::util::kHeapPropertiesDefault,\n'),
    ('include/rex/graphics/shared_memory.h',
     'graphics/shared_memory.h #1',
     '\n#include <cstdint>\n',
     '\n#include <atomic>\n#include <cstdint>\n'),
    ('include/rex/graphics/shared_memory.h',
     'graphics/shared_memory.h #2',
     '  std::vector<std::pair<uint32_t, uint32_t>> upload_ranges_;\n\n',
     '  std::vector<std::pair<uint32_t, uint32_t>> upload_ranges_;\n  // PARCHE LOCAL - reused by RequestRanges and FilterHotUploads instead of a\n  // new vector per call.\n  std::vector<std::pair<uint32_t, uint32_t>> request_ranges_scratch_;\n  std::vector<std::pair<uint32_t, uint32_t>> hot_filtered_scratch_;\n\n'),
    ('include/rex/graphics/shared_memory.h',
     'graphics/shared_memory.h #3',
     '  void UnlinkWatchRange(WatchRange* range);\n};\n',
     '  void UnlinkWatchRange(WatchRange* range);\n\n  // PARCHE LOCAL - hot pages (gpu_hot_pages). Pages the game rewrites every\n  // frame cost a write fault on the game thread, a VirtualProtect and a\n  // re-upload of up to 256 KB on the GPU thread, every frame. After a few\n  // faults a page stops being protected: every request compares it with a\n  // shadow copy (4 KB memcmp) and uploads only when it really changed.\n  // Pages with texture watches or GPU-written data never become hot (their\n  // consumers need the write fault), and go back to normal as soon as either\n  // appears. hot_pages_ and hot_fault_count_ are protected by the global\n  // critical region; the shadow copies and streaks belong to the GPU thread.\n  bool hot_pages_enabled_ = false;\n  std::vector<uint64_t> hot_pages_;\n  std::vector<uint8_t> hot_fault_count_;\n  std::vector<uint8_t*> hot_shadow_;\n  std::vector<uint16_t> hot_equal_streak_;\n  uint32_t hot_page_count_ = 0;\n  uint64_t hot_stat_checked_ = 0, hot_stat_unchanged_ = 0, hot_stat_uploaded_ = 0;\n  uint64_t hot_stat_classic_pages_ = 0;\n  // Counted on the faulting (game) threads, logged by the GPU thread.\n  std::atomic<uint64_t> stat_invalidations_{0}, stat_invalidated_pages_{0};\n  bool IsPageHot(uint32_t page) const {\n    return (hot_pages_[page >> 6] >> (page & 63)) & 1;\n  }\n  bool PageHasRangeWatch(uint32_t page) const;\n  void CoolPages(uint32_t page_first, uint32_t page_last);\n  void FilterHotUploads();\n};\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #1',
     '#include <rex/bit.h>\n#include <rex/dbg.h>\n#include <rex/graphics/shared_memory.h>\n#include <rex/math.h>\n#include <rex/memory.h>\n\nnamespace rex::graphics {\n\n',
     '#include <rex/bit.h>\n#include <rex/chrono/clock.h>\n#include <rex/cvar.h>\n#include <rex/dbg.h>\n#include <rex/graphics/shared_memory.h>\n#include <rex/logging.h>\n#include <rex/math.h>\n#include <rex/memory.h>\n\n// PARCHE LOCAL - hot pages (see shared_memory.h).\nREXCVAR_DEFINE_BOOL(gpu_hot_pages, true, "GPU",\n                    "Stop write-protecting guest pages the game rewrites every frame and compare "\n                    "them with a copy instead (fewer write faults, VirtualProtect calls and "\n                    "re-uploads on the GPU thread).")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n// PARCHE LOCAL - how far a CPU write fault invalidates around itself.\nREXCVAR_DEFINE_INT32(gpu_invalidation_widening_kb, 256, "GPU",\n                     "A CPU write to uploaded memory invalidates up to this many KB around it "\n                     "(aligned, 4-256): fewer write faults with more, less re-uploading with "\n                     "less. 256 is the original behavior.")\n    .range(4, 256);\n\nnamespace rex::graphics {\n// graphics/command_processor.cpp: log_guest_fps statistics are enabled.\nbool FrameStatsEnabled();\n\nnamespace {\n// Write faults on a page before it becomes hot, and unchanged checks in a row\n// before it goes back to being protected.\nconstexpr uint8_t kHotFaults = 3;\nconstexpr uint16_t kHotCoolAfter = 240;\n}  // namespace\n\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #2',
     '  system_page_flags_valid_and_gpu_written_.assign(num_system_page_flags_, 0);\n\n',
     '  system_page_flags_valid_and_gpu_written_.assign(num_system_page_flags_, 0);\n\n  hot_pages_enabled_ = REXCVAR_GET(gpu_hot_pages) && page_size_log2_ == 12;\n  if (hot_pages_enabled_) {\n    const size_t pages = size_t(kBufferSize) >> page_size_log2_;\n    hot_pages_.assign(num_system_page_flags_, 0);\n    hot_fault_count_.assign(pages, 0);\n    hot_shadow_.assign(pages, nullptr);\n    hot_equal_streak_.assign(pages, 0);\n  }\n\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #3',
     '  num_system_page_flags_ = 0;\n}\n',
     '  num_system_page_flags_ = 0;\n\n  for (uint8_t*& shadow : hot_shadow_) {\n    delete[] shadow;\n    shadow = nullptr;\n  }\n  hot_shadow_.clear();\n  hot_pages_.clear();\n  hot_fault_count_.clear();\n  hot_equal_streak_.clear();\n  hot_page_count_ = 0;\n  hot_pages_enabled_ = false;\n}\n\nbool SharedMemory::PageHasRangeWatch(uint32_t page) const {\n  const uint32_t bucket = (page << page_size_log2_) >> kWatchBucketSizeLog2;\n  for (const WatchNode* node = watch_buckets_[bucket]; node != nullptr;\n       node = node->bucket_node_next) {\n    if (page >= node->range->page_first && page <= node->range->page_last) {\n      return true;\n    }\n  }\n  return false;\n}\n\n// In the global critical region. The pages become ordinary again: they stay\n// invalid, so the next request uploads and protects them the classic way.\nvoid SharedMemory::CoolPages(uint32_t page_first, uint32_t page_last) {\n  if (!hot_pages_enabled_ || !hot_page_count_) {\n    return;\n  }\n  for (uint32_t page = page_first; page <= page_last; ++page) {\n    if (IsPageHot(page)) {\n      hot_pages_[page >> 6] &= ~(uint64_t(1) << (page & 63));\n      hot_fault_count_[page] = 0;\n      --hot_page_count_;\n    }\n  }\n}\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #4',
     '\n  // Allocate and link the nodes.\n',
     '\n  // PARCHE LOCAL - a watched range needs write faults: its pages stop being hot.\n  CoolPages(watch_page_first, watch_page_last);\n\n  // Allocate and link the nodes.\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #5',
     '\n  // Trigger modification callbacks so, for instance, resolved data is loaded to\n',
     '\n  // PARCHE LOCAL - GPU-written data needs the classic path (scaled resolves).\n  if (hot_pages_enabled_ && hot_page_count_) {\n    auto global_lock = global_critical_region_.Acquire();\n    CoolPages(page_first, page_last);\n  }\n\n  // Trigger modification callbacks so, for instance, resolved data is loaded to\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #6',
     '  uint32_t valid_block_last = valid_page_last >> 6;\n\n  {\n    auto global_lock = global_critical_region_.Acquire();\n',
     '  uint32_t valid_block_last = valid_page_last >> 6;\n\n  // PARCHE LOCAL - hot pages are uploaded but neither marked valid nor\n  // protected: every request compares them with their copy instead.\n  bool any_hot = false;\n  {\n    auto global_lock = global_critical_region_.Acquire();\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #7',
     '      }\n      system_page_flags_valid_[i] |= valid_bits;\n',
     '      }\n      if (hot_page_count_ && (valid_bits & hot_pages_[i])) {\n        valid_bits &= ~hot_pages_[i];\n        any_hot = true;\n      }\n      system_page_flags_valid_[i] |= valid_bits;\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #8',
     '\n  if (memory_invalidation_callback_handle_) {\n    memory().EnablePhysicalMemoryAccessCallbacks(\n        valid_page_first << page_size_log2_,\n        (valid_page_last - valid_page_first + 1) << page_size_log2_, true, false);\n  }\n',
     '\n  if (!memory_invalidation_callback_handle_) {\n    return;\n  }\n  if (!any_hot) {\n    memory().EnablePhysicalMemoryAccessCallbacks(\n        valid_page_first << page_size_log2_,\n        (valid_page_last - valid_page_first + 1) << page_size_log2_, true, false);\n    return;\n  }\n  // Protect the runs of pages that are not hot.\n  uint32_t run_first = UINT32_MAX;\n  for (uint32_t page = valid_page_first; page <= valid_page_last + 1; ++page) {\n    const bool protect = page <= valid_page_last && !IsPageHot(page);\n    if (protect && run_first == UINT32_MAX) {\n      run_first = page;\n    } else if (!protect && run_first != UINT32_MAX) {\n      memory().EnablePhysicalMemoryAccessCallbacks(\n          run_first << page_size_log2_, (page - run_first) << page_size_log2_, true, false);\n      run_first = UINT32_MAX;\n    }\n  }\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #9',
     '  // Some texture or buffer is empty, for example - safe to draw in this case.\n  std::vector<std::pair<uint32_t, uint32_t>> merged_ranges;\n  merged_ranges.reserve(count);\n  for (size_t i = 0; i < count; ++i) {\n',
     '  // Some texture or buffer is empty, for example - safe to draw in this case.\n  // PARCHE LOCAL - a persistent vector: this runs for nearly every draw, and a\n  // fresh one cost a heap allocation each time (~3 % of the GPU thread with\n  // the other per-call vectors, MEASURED with the sampling profiler).\n  std::vector<std::pair<uint32_t, uint32_t>>& merged_ranges = request_ranges_scratch_;\n  merged_ranges.clear();\n  for (size_t i = 0; i < count; ++i) {\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #10',
     '\n  if (upload_ranges_.empty()) {\n',
     '\n  if (hot_page_count_) {\n    FilterHotUploads();\n  }\n  if (hot_pages_enabled_ && FrameStatsEnabled()) {\n    for (const auto& range : upload_ranges_) {\n      hot_stat_classic_pages_ += range.second;\n    }\n    static uint64_t last_log = 0;\n    const uint64_t now = rex::chrono::Clock::QueryHostTickCount();\n    const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();\n    if (!last_log) {\n      last_log = now;\n    } else if (now - last_log >= freq * 10) {\n      REXGPU_INFO(\n          "[shared memory] hot pages {} | checked {}, unchanged {}, changed and uploaded {} | "\n          "pages uploaded in total {} | CPU write faults {} invalidating {} pages (widening "\n          "{} KB)",\n          hot_page_count_, hot_stat_checked_, hot_stat_unchanged_, hot_stat_uploaded_,\n          hot_stat_classic_pages_, stat_invalidations_.exchange(0),\n          stat_invalidated_pages_.exchange(0), REXCVAR_GET(gpu_invalidation_widening_kb));\n      hot_stat_checked_ = hot_stat_unchanged_ = hot_stat_uploaded_ = hot_stat_classic_pages_ = 0;\n      last_log = now;\n    }\n  }\n\n  if (upload_ranges_.empty()) {\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #11',
     '  return UploadRanges(upload_ranges_);\n}\n',
     '  return UploadRanges(upload_ranges_);\n}\n\n// PARCHE LOCAL - hot pages: drop the ones that did not change since they were\n// last uploaded (4 KB memcmp against the copy). A page that keeps being equal\n// goes back to the classic path (protected, invalidated by write faults).\nvoid SharedMemory::FilterHotUploads() {\n  const size_t page_size = size_t(1) << page_size_log2_;\n  std::vector<std::pair<uint32_t, uint32_t>>& filtered = hot_filtered_scratch_;\n  filtered.clear();\n  auto append = [&filtered](uint32_t page) {\n    if (!filtered.empty() && filtered.back().first + filtered.back().second == page) {\n      ++filtered.back().second;\n    } else {\n      filtered.emplace_back(page, 1);\n    }\n  };\n  for (const auto& range : upload_ranges_) {\n    for (uint32_t page = range.first; page < range.first + range.second; ++page) {\n      if (!IsPageHot(page)) {\n        append(page);\n        continue;\n      }\n      ++hot_stat_checked_;\n      const uint8_t* guest = memory().TranslatePhysical<const uint8_t*>(page << page_size_log2_);\n      uint8_t*& shadow = hot_shadow_[page];\n      if (shadow && std::memcmp(shadow, guest, page_size) == 0) {\n        ++hot_stat_unchanged_;\n        if (++hot_equal_streak_[page] >= kHotCoolAfter) {\n          // Quiet page: protect it again. It is uploaded now through the\n          // classic path (MakeRangeValid protects it before the copy).\n          auto global_lock = global_critical_region_.Acquire();\n          CoolPages(page, page);\n          hot_equal_streak_[page] = 0;\n          delete[] shadow;\n          shadow = nullptr;\n          append(page);\n        }\n        continue;\n      }\n      if (!shadow) {\n        shadow = new uint8_t[page_size];\n      }\n      std::memcpy(shadow, guest, page_size);\n      hot_equal_streak_[page] = 0;\n      ++hot_stat_uploaded_;\n      append(page);\n    }\n  }\n  upload_ranges_.swap(filtered);\n}\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #12',
     '\n  if (!exact_range) {\n',
     '\n  // PARCHE LOCAL - hot pages: count the write faults on uploaded pages (only\n  // the pages really written, before the range is widened below).\n  if (hot_pages_enabled_) {\n    for (uint32_t page = page_first; page <= page_last; ++page) {\n      const uint64_t bit = uint64_t(1) << (page & 63);\n      if (!(system_page_flags_valid_[page >> 6] & bit) ||\n          (system_page_flags_valid_and_gpu_written_[page >> 6] & bit) || IsPageHot(page)) {\n        continue;\n      }\n      if (hot_fault_count_[page] < 255) {\n        ++hot_fault_count_[page];\n      }\n      if (hot_fault_count_[page] >= kHotFaults && !PageHasRangeWatch(page)) {\n        hot_pages_[page >> 6] |= bit;\n        ++hot_page_count_;\n      }\n    }\n  }\n\n  const uint32_t written_page_first = page_first, written_page_last = page_last;\n  if (!exact_range) {\n'),
    ('src/graphics/shared_memory.cpp',
     'graphics/shared_memory.cpp #13',
     '          (page_last & ~uint32_t(63)) + (std::max(rex::tzcnt(gpu_written_end), uint8_t(1)) - 1);\n    }\n  }\n\n  for (uint32_t i = block_first; i <= block_last; ++i) {\n',
     '          (page_last & ~uint32_t(63)) + (std::max(rex::tzcnt(gpu_written_end), uint8_t(1)) - 1);\n    }\n    // PARCHE LOCAL - gpu_invalidation_widening_kb: clamp the widening to an\n    // aligned window around the pages really written. Everything invalidated\n    // here is copied to the GPU again at the next request (memcpy) and\n    // protected again (VirtualProtect), even if the game never touched it.\n    const uint32_t window_pages = std::clamp(\n        uint32_t(REXCVAR_GET(gpu_invalidation_widening_kb)) >> (page_size_log2_ - 10), 1u, 64u);\n    if (window_pages < 64) {\n      const uint32_t window = uint32_t(1) << rex::log2_ceil(window_pages);\n      page_first = std::max(page_first, written_page_first & ~(window - 1));\n      page_last = std::min(page_last, written_page_last | (window - 1));\n    }\n  }\n  ++stat_invalidations_;\n  stat_invalidated_pages_ += page_last - page_first + 1;\n\n  for (uint32_t i = block_first; i <= block_last; ++i) {\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #1',
     '\n#include <rex/assert.h>\n#include <rex/audio/audio_driver.h>\n',
     '\n#include <algorithm>\n#include <atomic>\n\n#include <rex/assert.h>\n#include <rex/chrono/clock.h>\n#include <rex/audio/audio_driver.h>\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #2',
     'namespace rex::audio {\n\n',
     'namespace rex::audio {\n\n// PARCHE LOCAL - audio diagnostics ([audio] every 10 s, only when something\n// went wrong): chunks the host device had to fill with silence because no\n// frame was queued (sdl_audio_driver.cpp), and guest callbacks that were\n// late or slow. Choppy or cut sound effects show up here.\nstd::atomic<uint64_t> g_audio_underrun_chunks{0};\nstd::atomic<uint64_t> g_audio_played_chunks{0};\n\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #3',
     '  uint32_t diag_pump_count = 0;\n  while (worker_running_) {\n',
     '  uint32_t diag_pump_count = 0;\n  const uint64_t diag_freq = rex::chrono::Clock::QueryHostTickFrequency();\n  uint64_t diag_last_log = rex::chrono::Clock::QueryHostTickCount();\n  uint64_t diag_callbacks = 0, diag_slow_callbacks = 0, diag_lock_waits = 0;\n  uint64_t diag_max_callback_ticks = 0, diag_max_lock_ticks = 0;\n  while (worker_running_) {\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #4',
     '\n      auto global_lock = global_critical_region_.Acquire();\n      uint32_t client_callback = clients_[index].callback;\n      uint32_t client_callback_arg = clients_[index].wrapped_callback_arg;\n      global_lock.unlock();\n\n',
     '\n      const uint64_t lock_start = rex::chrono::Clock::QueryHostTickCount();\n      auto global_lock = global_critical_region_.Acquire();\n      const uint64_t lock_ticks = rex::chrono::Clock::QueryHostTickCount() - lock_start;\n      uint32_t client_callback = clients_[index].callback;\n      uint32_t client_callback_arg = clients_[index].wrapped_callback_arg;\n      global_lock.unlock();\n      diag_max_lock_ticks = std::max(diag_max_lock_ticks, lock_ticks);\n      if (lock_ticks * 1000 >= diag_freq) {\n        ++diag_lock_waits;\n      }\n\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #5',
     '        uint64_t args[] = {client_callback_arg};\n        function_dispatcher_->Execute(worker_thread_->thread_state(), client_callback, args,\n                                      rex::countof(args));\n        if (diag_pump_count < 10) {\n',
     '        uint64_t args[] = {client_callback_arg};\n        const uint64_t callback_start = rex::chrono::Clock::QueryHostTickCount();\n        function_dispatcher_->Execute(worker_thread_->thread_state(), client_callback, args,\n                                      rex::countof(args));\n        const uint64_t callback_ticks =\n            rex::chrono::Clock::QueryHostTickCount() - callback_start;\n        ++diag_callbacks;\n        diag_max_callback_ticks = std::max(diag_max_callback_ticks, callback_ticks);\n        // One frame is 256 samples at 48 kHz, 5.33 ms.\n        if (callback_ticks * 3000 >= diag_freq * 16) {\n          ++diag_slow_callbacks;\n        }\n        if (diag_pump_count < 10) {\n'),
    ('src/audio/audio_system.cpp',
     'audio/audio_system.cpp #6',
     '      pumped = true;\n    }\n',
     '      pumped = true;\n    }\n\n    const uint64_t diag_now = rex::chrono::Clock::QueryHostTickCount();\n    if (diag_now - diag_last_log >= diag_freq * 10) {\n      const uint64_t underruns = g_audio_underrun_chunks.exchange(0);\n      const uint64_t played = g_audio_played_chunks.exchange(0);\n      if (underruns || diag_slow_callbacks || diag_lock_waits) {\n        REXAPU_WARN(\n            "[audio] device got silence for {} of {} chunks | {} guest callbacks, {} over 5.3 ms, "\n            "longest {:.1f} ms | global lock waited over 1 ms {} times, longest {:.1f} ms",\n            underruns, underruns + played, diag_callbacks, diag_slow_callbacks,\n            diag_max_callback_ticks * 1000.0 / diag_freq, diag_lock_waits,\n            diag_max_lock_ticks * 1000.0 / diag_freq);\n      }\n      diag_callbacks = diag_slow_callbacks = diag_lock_waits = 0;\n      diag_max_callback_ticks = diag_max_lock_ticks = 0;\n      diag_last_log = diag_now;\n    }\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #1',
     '#include <array>\n#include <cstring>\n\n',
     '#include <array>\n#include <atomic>\n#include <cstdio>\n#include <chrono>\n#include <cstring>\n#include <string>\n\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #2',
     'REXCVAR_DEFINE_BOOL(audio_mute, false, "Audio", "Mute audio output");\n\n',
     'REXCVAR_DEFINE_BOOL(audio_mute, false, "Audio", "Mute audio output");\n// PARCHE LOCAL - diagnostics: every frame the guest submits, raw (256\n// samples x 6 channels, big-endian float, channel after channel), before\n// audio_mute. For measuring cut or short sound effects without listening.\nREXCVAR_DEFINE_STRING(audio_dump_file, "", "Audio",\n                      "Append every submitted audio frame (raw 6 x 256 big-endian floats) to "\n                      "this file; empty = off");\n\nnamespace rex::audio {\n// PARCHE LOCAL - audio_system.cpp, [audio] diagnostics.\nextern std::atomic<uint64_t> g_audio_underrun_chunks;\nextern std::atomic<uint64_t> g_audio_played_chunks;\n}  // namespace rex::audio\n\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #3',
     '    REXAPU_ERROR("SDL_InitSubSystem(SDL_INIT_AUDIO) failed: {}", SDL_GetError());\n    return false;\n  }\n',
     '    REXAPU_ERROR("SDL_InitSubSystem(SDL_INIT_AUDIO) failed: {}", SDL_GetError());\n    return StartNullOutput();\n  }\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #4',
     '    REXAPU_ERROR("SDL_OpenAudioDeviceStream() failed: {}", SDL_GetError());\n    return false;\n  }\n',
     '    REXAPU_ERROR("SDL_OpenAudioDeviceStream() failed: {}", SDL_GetError());\n    return StartNullOutput();\n  }\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #5',
     '\nvoid SDLAudioDriver::SubmitFrame(uint32_t frame_ptr) {\n',
     '\n// PARCHE LOCAL - no audio device (for example the default output is an HDMI\n// TV that is switched off): before this, the game crashed on start with a\n// guest access violation in the audio thread. Now a thread takes the frames\n// at the rate of the device (256 samples at 48 kHz) and drops them, so the\n// game runs muted.\nbool SDLAudioDriver::StartNullOutput() {\n  if (sdl_stream_) {\n    SDL_DestroyAudioStream(sdl_stream_);\n    sdl_stream_ = nullptr;\n  }\n  REXAPU_WARN("no audio device: running without sound output");\n  null_running_ = true;\n  null_thread_ = std::thread([this]() {\n    using clock = std::chrono::steady_clock;\n    const auto period = std::chrono::nanoseconds(1000000000ll * channel_samples_ / frame_frequency_);\n    auto next = clock::now();\n    while (null_running_.load(std::memory_order_relaxed)) {\n      next += period;\n      std::this_thread::sleep_until(next);\n      std::unique_lock<std::mutex> guard(frames_mutex_);\n      if (frames_queued_.empty()) {\n        g_audio_underrun_chunks.fetch_add(1, std::memory_order_relaxed);\n        continue;\n      }\n      g_audio_played_chunks.fetch_add(1, std::memory_order_relaxed);\n      frames_unused_.push(frames_queued_.front());\n      frames_queued_.pop();\n      semaphore_->Release(1, nullptr);\n    }\n  });\n  return true;\n}\n\nvoid SDLAudioDriver::SubmitFrame(uint32_t frame_ptr) {\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #6',
     '  std::memcpy(output_frame, input_frame, frame_samples_ * sizeof(float));\n\n',
     '  std::memcpy(output_frame, input_frame, frame_samples_ * sizeof(float));\n\n  {\n    // Next to it, <file>.ts: the host QueryPerformanceCounter of each frame.\n    static FILE* dump = nullptr;\n    static FILE* dump_ts = nullptr;\n    static bool dump_tried = false;\n    if (!dump_tried) {\n      dump_tried = true;\n      const std::string path = REXCVAR_GET(audio_dump_file);\n      if (!path.empty()) {\n        dump = std::fopen(path.c_str(), "wb");\n        dump_ts = std::fopen((path + ".ts").c_str(), "wb");\n      }\n    }\n    if (dump) {\n      std::fwrite(input_frame, sizeof(float), frame_samples_, dump);\n      std::fflush(dump);\n    }\n    if (dump_ts) {\n      const uint64_t now = SDL_GetPerformanceCounter();\n      std::fwrite(&now, sizeof(now), 1, dump_ts);\n      std::fflush(dump_ts);\n    }\n  }\n\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #7',
     'void SDLAudioDriver::Shutdown() {\n  if (sdl_stream_) {\n',
     'void SDLAudioDriver::Shutdown() {\n  if (null_thread_.joinable()) {\n    null_running_ = false;\n    null_thread_.join();\n  }\n  if (sdl_stream_) {\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #8',
     '      }\n      std::memset(data, 0, len);\n',
     '      }\n      g_audio_underrun_chunks.fetch_add(1, std::memory_order_relaxed);\n      std::memset(data, 0, len);\n'),
    ('src/audio/sdl/sdl_audio_driver.cpp',
     'sdl/sdl_audio_driver.cpp #9',
     '    } else {\n      auto buffer = driver->frames_queued_.front();\n',
     '    } else {\n      g_audio_played_chunks.fetch_add(1, std::memory_order_relaxed);\n      auto buffer = driver->frames_queued_.front();\n'),
    ('include/rex/audio/sdl/sdl_audio_driver.h',
     'sdl/sdl_audio_driver.h #1',
     '\n#include <mutex>\n#include <queue>\n#include <stack>\n\n',
     '\n#include <atomic>\n#include <mutex>\n#include <queue>\n#include <stack>\n#include <thread>\n\n'),
    ('include/rex/audio/sdl/sdl_audio_driver.h',
     'sdl/sdl_audio_driver.h #2',
     '                          int total_amount);\n\n',
     '                          int total_amount);\n  // PARCHE LOCAL - without an audio device: consume the frames silently.\n  bool StartNullOutput();\n\n'),
    ('include/rex/audio/sdl/sdl_audio_driver.h',
     'sdl/sdl_audio_driver.h #3',
     '  std::mutex frames_mutex_ = {};\n};\n',
     '  std::mutex frames_mutex_ = {};\n  std::thread null_thread_;\n  std::atomic<bool> null_running_{false};\n};\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #1',
     '\n#include <rex/audio/xma/context.h>\n',
     '\n#include <algorithm>\n#include <atomic>\n#include <string>\n\n#include <rex/chrono/clock.h>\n#include <rex/audio/xma/context.h>\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #2',
     "\nvoid XmaDecoder::WorkerThreadMain() {\n  while (worker_running_) {\n    // Okay, let's loop through XMA contexts to find ones we need to decode!\n",
     '\n// PARCHE LOCAL - [xma] every 10 s: how many contexts the game holds and how\n// many are playing, to see whether voices leak (sound effects cut short after\n// a while).\nnamespace {\nstd::atomic<uint64_t> g_xma_allocations{0}, g_xma_releases{0}, g_xma_allocation_failures{0};\n// Per context in the last 10 s: kicks and output blocks written.\nstd::atomic<uint32_t> g_xma_ctx_kicks[320];\nstd::atomic<uint32_t> g_xma_ctx_blocks[320];\nstd::atomic<uint32_t> g_xma_ctx_clears[320];\n}  // namespace\n\n// Work() with the per-context statistics around it.\nstatic bool XmaWorkCounted(memory::Memory* memory, XmaContext& context, uint32_t id) {\n  // Idle contexts do no work: no snapshot for them (2 x 64 bytes copied and\n  // byte-swapped for all 320 contexts on every worker pass before).\n  if (!context.is_allocated() || !context.is_enabled()) {\n    return context.Work();\n  }\n  XMA_CONTEXT_DATA before(memory->TranslateVirtual(context.guest_ptr()));\n  const bool worked = context.Work();\n  if (worked) {\n    XMA_CONTEXT_DATA after(memory->TranslateVirtual(context.guest_ptr()));\n    const uint32_t count = std::max<uint32_t>(1, after.output_buffer_block_count);\n    const uint32_t blocks =\n        (after.output_buffer_write_offset + count - before.output_buffer_write_offset) % count;\n    g_xma_ctx_kicks[id].fetch_add(1, std::memory_order_relaxed);\n    g_xma_ctx_blocks[id].fetch_add(blocks, std::memory_order_relaxed);\n  }\n  return worked;\n}\n\nvoid XmaDecoder::WorkerThreadMain() {\n  static_assert(kContextCount == 320, "g_xma_ctx_* size");\n  const uint64_t diag_freq = rex::chrono::Clock::QueryHostTickFrequency();\n  uint64_t diag_last_log = rex::chrono::Clock::QueryHostTickCount();\n  uint64_t diag_kicks = 0;\n  while (worker_running_) {\n    const uint64_t diag_now = rex::chrono::Clock::QueryHostTickCount();\n    if (diag_now - diag_last_log >= diag_freq * 10) {\n      uint32_t allocated = 0, output_valid = 0, input_valid = 0;\n      for (uint32_t n = 0; n < kContextCount; n++) {\n        XmaContext& context = contexts_[n];\n        if (!context.is_allocated()) {\n          continue;\n        }\n        ++allocated;\n        XMA_CONTEXT_DATA data(memory()->TranslateVirtual(context.guest_ptr()));\n        output_valid += data.output_buffer_valid ? 1 : 0;\n        input_valid += data.IsAnyInputBufferValid() ? 1 : 0;\n      }\n      std::string active;\n      uint32_t active_count = 0;\n      for (uint32_t n = 0; n < kContextCount; n++) {\n        const uint32_t kicks = g_xma_ctx_kicks[n].exchange(0);\n        const uint32_t blocks = g_xma_ctx_blocks[n].exchange(0);\n        const uint32_t clears = g_xma_ctx_clears[n].exchange(0);\n        if (kicks || clears) {\n          ++active_count;\n          if (active.size() < 1500) {\n            active += fmt::format(" {}:{}k/{}b/{}c", n, kicks, blocks, clears);\n          }\n        }\n      }\n      REXAPU_INFO(\n          "[xma] contexts held {} (output valid {}, input valid {}) | in 10 s: allocated {}, "\n          "released {}, allocation failed {}, worker passes {} | {} contexts used "\n          "(id:kicks/blocks/clears):{}",\n          allocated, output_valid, input_valid, g_xma_allocations.exchange(0),\n          g_xma_releases.exchange(0), g_xma_allocation_failures.exchange(0), diag_kicks,\n          active_count, active);\n      diag_kicks = 0;\n      diag_last_log = diag_now;\n    }\n    // Okay, let\'s loop through XMA contexts to find ones we need to decode!\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #3',
     '      XmaContext& context = contexts_[n];\n      bool worked = context.Work();\n      if (worked) {\n        context.SignalWorkDone();\n',
     '      XmaContext& context = contexts_[n];\n      bool worked = XmaWorkCounted(memory(), context, n);\n      if (worked) {\n        ++diag_kicks;\n        context.SignalWorkDone();\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #4',
     '    // Out of contexts.\n    return 0;\n  }\n\n',
     '    // Out of contexts.\n    g_xma_allocation_failures.fetch_add(1, std::memory_order_relaxed);\n    return 0;\n  }\n  g_xma_allocations.fetch_add(1, std::memory_order_relaxed);\n\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #5',
     '  context_bitmap_.Release(context_id);\n}\n',
     '  context_bitmap_.Release(context_id);\n  g_xma_releases.fetch_add(1, std::memory_order_relaxed);\n}\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #6',
     '        auto& context = contexts_[context_id];\n        if (context.Work()) {\n          context.SignalWorkDone();\n',
     '        auto& context = contexts_[context_id];\n        if (XmaWorkCounted(memory(), context, context_id)) {\n          context.SignalWorkDone();\n'),
    ('src/audio/xma_decoder.cpp',
     'audio/xma_decoder.cpp #7',
     '        context.Clear();\n      }\n',
     '        context.Clear();\n        g_xma_ctx_clears[context_id].fetch_add(1, std::memory_order_relaxed);\n      }\n'),
    ('src/graphics/pipeline/shader/translator_disasm.cpp',
     'shader/translator_disasm.cpp #1',
     '  if (attributes.data_format != xenos::VertexFormat::kUndefined) {\n    out->AppendFormat(", DataFormat={}",\n                      kVertexFetchDataFormats[static_cast<int>(attributes.data_format)].name);\n  }\n',
     '  if (attributes.data_format != xenos::VertexFormat::kUndefined) {\n    // PARCHE LOCAL: formats without a name (not valid for vertex fetches)\n    // as their number; fmt throws on a null string.\n    const char* data_format_name =\n        kVertexFetchDataFormats[static_cast<int>(attributes.data_format)].name;\n    if (data_format_name) {\n      out->AppendFormat(", DataFormat={}", data_format_name);\n    } else {\n      out->AppendFormat(", DataFormat={}", static_cast<int>(attributes.data_format));\n    }\n  }\n'),
    ('src/ui/window_sdl.cpp',
     'ui/window_sdl.cpp #1',
     '  int initial_height = int(SizeToPhysical(GetDesiredLogicalHeight()));\n#endif\n',
     '  int initial_height = int(SizeToPhysical(GetDesiredLogicalHeight()));\n  // PARCHE LOCAL - a window larger than the screen: 1920x1080 logical at\n  // 225 % is 4320x2430 pixels on a 3840x2160 display, centered, so its edges\n  // (and the game\'s HUD) were cut off. Fit it into the usable area (with room\n  // for the frame), keeping the aspect ratio.\n  {\n    SDL_DisplayID display = SDL_GetPrimaryDisplay();\n    if (int32_t monitor_index = REXCVAR_GET(monitor); monitor_index > 0) {\n      int display_count = 0;\n      if (SDL_DisplayID* displays = SDL_GetDisplays(&display_count)) {\n        if (monitor_index <= display_count) {\n          display = displays[monitor_index - 1];\n        }\n        SDL_free(displays);\n      }\n    }\n    SDL_Rect usable = {};\n    if (display && SDL_GetDisplayUsableBounds(display, &usable) && usable.w > 0 &&\n        usable.h > 0) {\n      const int max_width = usable.w * 9 / 10;\n      const int max_height = usable.h * 9 / 10;\n      if (initial_width > max_width || initial_height > max_height) {\n        const double scale = std::min(double(max_width) / double(initial_width),\n                                      double(max_height) / double(initial_height));\n        REXLOG_INFO("Window: {}x{} does not fit the display ({}x{} usable), opening at {}x{}",\n                    initial_width, initial_height, usable.w, usable.h,\n                    int(initial_width * scale), int(initial_height * scale));\n        initial_width = int(initial_width * scale);\n        initial_height = int(initial_height * scale);\n      }\n    }\n  }\n#endif\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #1',
     '#include <rex/audio/xma/helpers.h>\n#include <rex/dbg.h>\n',
     '#include <rex/audio/xma/helpers.h>\n#include <rex/cvar.h>\n#include <rex/dbg.h>\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #2',
     '// https://github.com/koolkdev/libertyv/blob/master/libav_wrapper/xma2dec.c\n\n',
     '// https://github.com/koolkdev/libertyv/blob/master/libav_wrapper/xma2dec.c\n\n// PARCHE LOCAL - XMA fixes from Xenia Canary\'s XmaContextNew, which this\n// decoder is derived from (commits 09dbe2cd3, 505697f98, 7e98ae6de, 6bef1fbed,\n// 7015473a7, aee0871dd, May-September 2026; BSD, like this file). The NFS\n// Carbon recompilation runs with them. Off = this SDK\'s decoder as it was.\n//  - Starved on input, the output write offset is set back to the read offset\n//    and the buffer invalidated: NFS Most Wanted and Carbon use the write\n//    offset as a stall detector (Canary\'s own comment). This is what\n//    tools/parche_desatasco.py forces from outside after 250 ms.\n//  - A frame is drained completely before the work loop ends (NBA Live 06\'s\n//    menu clicks deadlocked the guest audio thread the same way).\n//  - The output buffer is only reported full when the ring really is full,\n//    and a consume-only pass that leaves it empty invalidates it.\n//  - The packet walk follows a sub-stream\'s own skip chain, and a frame whose\n//    header crosses the packet boundary is counted (it was stepped over).\nREXCVAR_DEFINE_BOOL(xma_canary_fixes, true, "Audio",\n                    "XMA decoder fixes from Xenia Canary (stall detection, frame drain, "\n                    "sub-stream skip chain, split frame headers). false = the SDK\'s decoder as "\n                    "it was");\n\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #3',
     '\n  memory::RingBuffer output_rb = PrepareOutputRingBuffer(&data);\n\n',
     "\n  // PARCHE LOCAL - a new stream starts on a silent output buffer. NFS Most\n  // Wanted reuses its 256 contexts round robin and kicks a new sound before\n  // its input buffers are set; that pass writes nothing and invalidates the\n  // buffer (the game needs that), and the game then reads blocks the decoder\n  // has not written yet. On a context's first use they are zero (a few ms of\n  // silence); on a reused one they still held the previous sound, an engine\n  // fragment of ~50 ms before menu clicks after driving.\n  if (!output_cleared_since_clear_ && data.output_buffer_ptr) {\n    output_cleared_since_clear_ = true;\n    if (uint8_t* output = memory()->TranslatePhysical(data.output_buffer_ptr)) {\n      std::memset(output, 0,\n                  std::min<size_t>(size_t(data.output_buffer_block_count) * kOutputBytesPerBlock,\n                                   kOutputMaxSizeBytes));\n    }\n  }\n\n  memory::RingBuffer output_rb = PrepareOutputRingBuffer(&data);\n  const bool fixes = REXCVAR_GET(xma_canary_fixes);\n\n"),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #4',
     '    data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;\n    StoreContextMerged(data, initial_data, context_ptr);\n',
     '    data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;\n    // PARCHE LOCAL - Canary 7e98ae6de: nothing left to read, so the buffer is\n    // done (fixed a hardlock on boot in 565507E4).\n    if (fixes && output_rb.empty()) {\n      data.output_buffer_valid = 0;\n    }\n    StoreContextMerged(data, initial_data, context_ptr);\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #5',
     '\n    if (!data.IsAnyInputBufferValid() || data.error_status == 4) {\n      break;\n',
     "\n    // PARCHE LOCAL - Canary 6bef1fbed: don't abandon a partially consumed\n    // frame. Consume() hands over at most subframe_decode_count blocks per\n    // pass, so the pass that exhausts the input usually leaves the rest of the\n    // frame undelivered; Work() has already cleared is_enabled_ and only\n    // XMAEnableContext sets it again, so a game polling for the remainder\n    // never kicks and nothing else delivers it.\n    if ((!data.IsAnyInputBufferValid() || data.error_status == 4) &&\n        (!fixes || current_frame_remaining_subframes_ == 0)) {\n      break;\n"),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #6',
     '\n  data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;\n\n  if (output_rb.empty()) {\n    data.output_buffer_valid = 0;\n  }\n',
     '\n  if (!fixes) {\n    data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;\n    if (output_rb.empty()) {\n      data.output_buffer_valid = 0;\n    }\n  } else {\n    // PARCHE LOCAL - Canary 09dbe2cd3 and 505697f98.\n    // A pass that started without input can still have written the rest of\n    // the frame it was in (Consume above). Those blocks are delivered as\n    // usual; only a pass that wrote nothing is the stall signal. Resetting\n    // after such a pass too dropped the end of the sound (2026-11-29 review;\n    // possibly the clicks missing in the 2026-10-12 test run).\n    const bool wrote = output_rb.write_offset() / kOutputBytesPerBlock !=\n                       initial_data.output_buffer_write_offset;\n    if (initial_data.IsAnyInputBufferValid() || wrote) {\n      data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;\n    } else {\n      // NFS Carbon and NFS Most Wanted use the write offset as a stall\n      // detector: starved on input, it has to equal the read offset.\n      //\n      // One difference from Canary: when the offsets are already equal,\n      // Canary leaves the buffer valid; here it is invalidated, as this SDK\n      // always did for a pass that wrote nothing. That is the pass NFS Most\n      // Wanted makes when it kicks a reused context before giving it input,\n      // and the silent-buffer note above says the game needs it.\n      data.output_buffer_write_offset = data.output_buffer_read_offset;\n      data.output_buffer_valid = 0;\n    }\n    // The output buffer is full: tell the game. An empty ring with write ==\n    // read means nothing was written, not full, and stays valid.\n    if (remaining_subframe_blocks_in_output_buffer_ == 0 && output_rb.empty()) {\n      data.output_buffer_valid = 0;\n    }\n  }\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #7',
     '  current_frame_remaining_subframes_ = 0;\n  loop_frame_output_limit_ = 0;\n',
     '  current_frame_remaining_subframes_ = 0;\n  output_cleared_since_clear_ = false;\n  loop_frame_output_limit_ = 0;\n'),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #8',
     '    }\n    next_packet_index++;\n  }\n',
     "    }\n    if (!REXCVAR_GET(xma_canary_fixes)) {\n      next_packet_index++;\n      continue;\n    }\n    // PARCHE LOCAL - Canary 7015473a7: no frame starts in this packet, it is\n    // all the continuation of a frame split across the boundary. Follow this\n    // packet's own skip count to the next packet of the same sub-stream; the\n    // next packet in sequence can belong to another one, and stepping onto it\n    // merged the two streams.\n    const uint8_t next_skip = xma::GetPacketSkipCount(next_packet);\n    if (next_skip == 0xFF) {\n      break;\n    }\n    next_packet_index += next_skip + 1;\n  }\n"),
    ('src/audio/xma_context.cpp',
     'audio/xma_context.cpp #9',
     '    if (stream.BitsRemaining() < kBitsPerFrameHeader) {\n      break;\n',
     "    if (stream.BitsRemaining() < kBitsPerFrameHeader) {\n      // PARCHE LOCAL - Canary aee0871dd: this frame's 15-bit header runs into\n      // the next packet, so its size can't be read yet. Count it anyway, or the\n      // caller takes the previous frame for the packet's last and skips past\n      // this one (two frames lost: the next decodes with a stale overlap\n      // window). Size 0 sends it to the split-header path in Decode().\n      if (stream.BitsRemaining() > 0 && REXCVAR_GET(xma_canary_fixes)) {\n        if (stream.offset_bits() == frame_offset) {\n          packet_info.current_frame_ = packet_info.frame_count_;\n          packet_info.current_frame_size_ = 0;\n        }\n        packet_info.frame_count_++;\n      }\n      break;\n"),
    ('include/rex/audio/xma/context.h',
     'xma/context.h #1',
     '  bool carry_valid_ = false;\n  uint8_t pending_output_limit_ = 0;\n',
     "  bool carry_valid_ = false;\n  // The new stream's output buffer was silenced since the context was\n  // cleared (see Work).\n  bool output_cleared_since_clear_ = false;\n  uint8_t pending_output_limit_ = 0;\n"),
    ('src/kernel/xam/xam_input.cpp',
     'xam/xam_input.cpp #1',
     '\n#include <rex/input/input.h>\n',
     '\n#if defined(_WIN32)\n#ifndef WIN32_LEAN_AND_MEAN\n#define WIN32_LEAN_AND_MEAN\n#endif\n#ifndef NOMINMAX\n#define NOMINMAX\n#endif\n#include <windows.h>\n#endif\n#include <rex/input/input.h>\n'),
    ('src/kernel/xam/xam_input.cpp',
     'xam/xam_input.cpp #2',
     '  auto* is = input_system();\n  return is->GetState(actual_user_index, input_state);\n}\n',
     '  auto* is = input_system();\n  const X_RESULT result = is->GetState(actual_user_index, input_state);\n  // PARCHE LOCAL - free camera (NFSMW app/src/freecam.cpp): the game\'s\n  // executable sees every state first (buttons, triggers, sticks) and may\n  // change it; with its free camera on, the camera takes the input and the\n  // game gets none.\n#if defined(_WIN32)\n  using InputFilter = void (*)(uint32_t user_index, int16_t* values);\n  static const InputFilter input_filter = reinterpret_cast<InputFilter>(\n      GetProcAddress(GetModuleHandleW(nullptr), "NfsmwInputFilter"));\n  if (input_filter && result == X_ERROR_SUCCESS && input_state) {\n    auto& pad = input_state->gamepad;\n    int16_t values[7] = {int16_t(uint16_t(pad.buttons)), int16_t(pad.left_trigger),\n                         int16_t(pad.right_trigger),      int16_t(pad.thumb_lx),\n                         int16_t(pad.thumb_ly),           int16_t(pad.thumb_rx),\n                         int16_t(pad.thumb_ry)};\n    input_filter(actual_user_index, values);\n    pad.buttons = uint16_t(values[0]);\n    pad.left_trigger = uint8_t(values[1]);\n    pad.right_trigger = uint8_t(values[2]);\n    pad.thumb_lx = values[3];\n    pad.thumb_ly = values[4];\n    pad.thumb_rx = values[5];\n    pad.thumb_ry = values[6];\n  }\n#endif\n  return result;\n}\n'),
    ('include/rex/system/function_dispatcher.h',
     'system/function_dispatcher.h #1',
     '  mutable std::recursive_mutex dispatch_mutex_;\n};\n',
     '  mutable std::recursive_mutex dispatch_mutex_;\n\n  // PARCHE LOCAL - serializes interrupt dispatches among themselves (vblank\n  // thread, GPU thread PM4_INTERRUPT) without holding the global critical\n  // region while the guest callback runs. See ExecuteInterrupt.\n  std::mutex interrupt_dispatch_mutex_;\n};\n'),
    ('src/system/function_dispatcher.cpp',
     'system/function_dispatcher.cpp #1',
     '#include <rex/assert.h>\n#include <rex/dbg.h>\n',
     '#include <rex/assert.h>\n#include <rex/cvar.h>\n#include <rex/dbg.h>\n'),
    ('src/system/function_dispatcher.cpp',
     'system/function_dispatcher.cpp #2',
     '#include <rex/system/thread_state.h>\n\n',
     '#include <rex/system/thread_state.h>\n\nREXCVAR_DEFINE_BOOL(interrupt_global_lock, false, "CPU",\n                    "Hold the global lock while a guest interrupt callback (vblank, GPU "\n                    "interrupt) runs, as the SDK did. false = interrupts are only serialized "\n                    "among themselves. Takes effect on restart")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\n'),
    ('src/system/function_dispatcher.cpp',
     'system/function_dispatcher.cpp #3',
     '\n  // Hold the global lock during interrupt dispatch.\n  auto global_lock = global_critical_region_.Acquire();\n\n',
     "\n  // PARCHE LOCAL - interrupts without the global lock (from the NFS Carbon\n  // recompilation's SDK patch, measured there on the Android Dante's Inferno\n  // port). Interrupt dispatches are serialized against each other, but the\n  // global critical region is no longer held while the guest callback runs:\n  // the callback is arbitrary recompiled game code (the vblank handler at\n  // 60 Hz and more, PM4_INTERRUPT on the GPU thread), and holding the lock for\n  // its whole run made every write-watch fault, kernel object refcount and\n  // audio callback (audio_system.cpp takes the lock per client) wait for it.\n  // Everything the callback reaches that needs the lock (kernel objects, page\n  // watches, DPC lists) acquires it itself. interrupt_global_lock = true puts\n  // the old behaviour back.\n  // Read once: switched while one dispatch held only the interrupt mutex, the\n  // next took only the global lock and two callbacks ran at the same time\n  // (2026-11-29 review).\n  static const bool use_global_lock = REXCVAR_GET(interrupt_global_lock);\n  std::unique_lock<std::mutex> interrupt_lock;\n  std::unique_lock<std::recursive_mutex> global_lock;\n  if (use_global_lock) {\n    global_lock = global_critical_region_.Acquire();\n  } else {\n    interrupt_lock = std::unique_lock<std::mutex>(interrupt_dispatch_mutex_);\n  }\n\n"),
    ('src/core/cvar.cpp',
     'core/cvar.cpp #1',
     '  (void)GetPendingRestartStorage();\n  auto& index = GetRegistryIndex();\n',
     '  (void)GetPendingRestartStorage();\n  // PARCHE LOCAL - UnregisterFlag writes into the pending values. Built here\n  // (before the first registrar finishes), it is destroyed after every\n  // registrar; built lazily it went first, and a registrar destroyed later\n  // (static destructors at exit) wrote into a destroyed map.\n  (void)GetPendingValuesStorage();\n  auto& index = GetRegistryIndex();\n'),
    ('src/core/cvar.cpp',
     'core/cvar.cpp #2',
     '  size_t pos = idx_it->second;\n  index.erase(idx_it);\n',
     "  size_t pos = idx_it->second;\n  // PARCHE LOCAL - a value that came from the command line or the config goes\n  // back to the pending values, so a plugin that is unloaded and loaded again\n  // gets it back. The GPU plugin is: when the factory returns nothing (the\n  // gpu_backend asked for is not built in), LoadGpuPlugin drops the library,\n  // its cvars unregister, and the fallback load (parche_backend.py)\n  // registered them again with their defaults. From the NFS Carbon\n  // recompilation's SDK patch.\n  {\n    const FlagEntry& outgoing = storage[pos];\n    if (outgoing.source == Source::kCommandLine) {\n      GetPendingValuesStorage()[key].cmdline = outgoing.getter();\n    } else if (outgoing.source == Source::kConfig) {\n      GetPendingValuesStorage()[key].config = outgoing.getter();\n    }\n  }\n  index.erase(idx_it);\n"),
    ('src/core/cvar.cpp',
     'core/cvar.cpp #3',
     '\nstd::string SerializeToTOML() {\n',
     '\n// PARCHE LOCAL - string values as valid TOML basic strings. They were\n// written raw, so a Windows path from the launcher ("D:\\NFSMW\\...", with\n// "\\N") made the whole nfsmw.toml unreadable: LoadConfig drops a file that\n// fails to parse, and every setting the Esc menu saved was lost.\nstatic std::string TomlString(const std::string& value) {\n  static const char kHex[] = "0123456789ABCDEF";\n  std::string out = "\\"";\n  for (const char c : value) {\n    const auto u = static_cast<unsigned char>(c);\n    if (c == \'\\\\\') {\n      out += "\\\\\\\\";\n    } else if (c == \'"\') {\n      out += "\\\\\\"";\n    } else if (c == \'\\n\') {\n      out += "\\\\n";\n    } else if (c == \'\\r\') {\n      out += "\\\\r";\n    } else if (c == \'\\t\') {\n      out += "\\\\t";\n    } else if (u < 0x20 || u == 0x7F) {\n      out += "\\\\u00";\n      out += kHex[u >> 4];\n      out += kHex[u & 0xF];\n    } else {\n      out += c;\n    }\n  }\n  out += \'"\';\n  return out;\n}\n\nstd::string SerializeToTOML() {\n'),
    ('src/core/cvar.cpp',
     'core/cvar.cpp #4',
     '    if (entry.getter() != entry.default_value) {\n      if (entry.type == FlagType::String) {\n        result += entry.name + " = \\"" + entry.getter() + "\\"\\n";\n      } else {\n        result += entry.name + " = " + entry.getter() + "\\n";\n',
     '    if (entry.getter() != entry.default_value) {\n      if (entry.type == FlagType::String) {\n        result += entry.name + " = " + TomlString(entry.getter()) + "\\n";\n      } else {\n        result += entry.name + " = " + entry.getter() + "\\n";\n'),
    ('src/core/cvar.cpp',
     'core/cvar.cpp #5',
     '    if (entry.category == category && entry.getter() != entry.default_value) {\n      if (entry.type == FlagType::String) {\n        result += entry.name + " = \\"" + entry.getter() + "\\"\\n";\n      } else {\n        result += entry.name + " = " + entry.getter() + "\\n";\n',
     '    if (entry.category == category && entry.getter() != entry.default_value) {\n      if (entry.type == FlagType::String) {\n        result += entry.name + " = " + TomlString(entry.getter()) + "\\n";\n      } else {\n        result += entry.name + " = " + entry.getter() + "\\n";\n'),
    ('src/system/mmio_handler.cpp',
     'system/mmio_handler.cpp #1',
     '  if (!range) {\n    // Recheck if the pages are still protected (race condition - another thread\n',
     "  if (!range) {\n    // PARCHE LOCAL - cheap write-watch faults (from the NFS Carbon\n    // recompilation's SDK patch). The access violation callback (the GPU's\n    // shared memory write watch) goes first: it looks the page up in a bitmap\n    // and, if it is watched, unprotects it and reports it. That is the common\n    // case. The race check below (another thread already cleared the watch)\n    // uses QueryProtect, which on Linux reads and parses all of\n    // /proc/self/maps per fault (82 % of the game's main thread on a phone);\n    // now it only runs for faults the callback does not recognize. On Windows\n    // QueryProtect is a VirtualQuery and this changes little.\n    if (access_violation_callback_) {\n      auto lock = global_critical_region_.Acquire();\n      if (access_violation_callback_(std::move(lock), access_violation_callback_context_,\n                                     fault_host_address, is_write)) {\n        return true;\n      }\n    }\n    // Recheck if the pages are still protected (race condition - another thread\n"),
    ('src/system/mmio_handler.cpp',
     'system/mmio_handler.cpp #2',
     '      // Another thread has cleared this watch. Abort.\n      return true;\n    }\n    // The address is not found within any range, so either a write watch or an\n    // actual access violation.\n    if (access_violation_callback_) {\n      return access_violation_callback_(std::move(lock), access_violation_callback_context_,\n                                        fault_host_address, is_write);\n    }\n    return false;\n',
     '      // Another thread has cleared this watch. Abort.\n      return true;\n    }\n    return false;\n'),
    ('CMakeLists.txt',
     'CMakeLists.txt #1',
     '    -fno-char8_t\n)\n\n# Platform detection (supports AMD64 and ARM64)\n',
     '    -fno-char8_t\n)\n\n# PARCHE LOCAL - line tables and a PDB in Release on Windows, so the crash log\n# (build/nfsmw_crash.log) names the SDK\'s functions and lines. Without them the\n# stack only named the nearest export and pointed to unrelated code. Line\n# tables do not change the generated code; /OPT:REF and /OPT:ICF, which /DEBUG\n# turns off by default, are put back.\nif(WIN32)\n    add_compile_options($<$<CONFIG:RELEASE>:-gline-tables-only>)\n    add_link_options("$<$<CONFIG:RELEASE>:LINKER:/DEBUG,/OPT:REF,/OPT:ICF>")\nendif()\n\n# Platform detection (supports AMD64 and ARM64)\n'),
]


def buscar_sdk():
    for c in (os.path.join(os.path.dirname(RAIZ), "rexglue-sdk"), os.path.join(RAIZ, "sdk")):
        if os.path.isdir(os.path.join(c, "src")):
            return c
    return None


def leer(ruta):
    with open(ruta, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def escribir(ruta, texto):
    with open(ruta, "w", encoding="utf-8", newline="") as fh:
        fh.write(texto)


def normalizar(texto, muestra):
    # Los fuentes del SDK pueden venir con CRLF segun core.autocrlf.
    return texto.replace("\n", "\r\n") if "\r\n" in muestra else texto


# Ficheros nuevos del SDK: viven en tools/sdk_nuevos/<ruta en el SDK> y se
# copian tal cual (--revertir los quita si siguen iguales).
NUEVOS = os.path.join(RAIZ, "tools", "sdk_nuevos")


def ficheros_nuevos():
    for base, _, nombres in os.walk(NUEVOS):
        for nombre in nombres:
            origen = os.path.join(base, nombre)
            yield origen, os.path.relpath(origen, NUEVOS)


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "--aplicar"
    sdk = buscar_sdk()
    if not sdk:
        print("[ERROR] No encuentro el SDK en ..\\rexglue-sdk ni en .\\sdk")
        return 1

    for origen, rel in ficheros_nuevos():
        destino = os.path.join(sdk, rel)
        contenido = leer(origen)
        igual = os.path.isfile(destino) and leer(destino) == contenido
        if modo == "--estado":
            print(("[ok] aplicado    " if igual else "[--] sin aplicar ") + rel)
        elif modo == "--revertir":
            if igual:
                os.remove(destino)
                print("[ok] Quitado: " + rel)
            else:
                print("[--] No estaba: " + rel)
        elif igual:
            print("[ok] Ya estaba: " + rel)
        else:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            escribir(destino, contenido)
            print("[ok] Creado: " + rel)

    cambios = {}
    fallos = 0
    for rel, nombre, viejo, nuevo in BLOQUES:
        ruta = os.path.join(sdk, rel)
        texto = cambios.get(ruta) or leer(ruta)
        v, n = normalizar(viejo, texto), normalizar(nuevo, texto)
        puesto = texto.count(n) == 1
        limpio = texto.count(v) == 1 and not puesto

        if modo == "--estado":
            print(("[ok] aplicado    " if puesto else "[--] sin aplicar ") + nombre)
            continue
        if modo == "--revertir":
            if puesto:
                cambios[ruta] = texto.replace(n, v, 1)
                print("[ok] Revertido: " + nombre)
            else:
                print("[--] No estaba: " + nombre)
            continue
        if puesto:
            print("[ok] Ya estaba: " + nombre)
        elif limpio:
            cambios[ruta] = texto.replace(v, n, 1)
            print("[ok] Aplicado: " + nombre)
        else:
            print("[ERROR] El anclaje no aparece una sola vez: %s (%s)" % (nombre, rel))
            fallos += 1

    if fallos:
        print("No se ha tocado nada.")
        return 1
    for ruta, texto in cambios.items():
        escribir(ruta, texto)
    if cambios and modo != "--estado":
        print()
        print("  HAY QUE RECOMPILAR EL SDK Y EL JUEGO (fpscr.h va inline en el codigo generado).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
