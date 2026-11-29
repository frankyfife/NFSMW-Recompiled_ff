# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [ff fork] - 2026-11-29: fixes from the static check

The defects of the static check of 2026-11-29 (docs/HANDOVER.md, "Start here").

### Added

- **HDR output** (`hdr_output`, `hdr_paper_white_nits`, `hdr_peak_nits`).
  - On a display in HDR mode (Windows HDR on), the SDR picture goes out as scRGB.
  - White sits at the **paper white** (default 200 nits). The brightest highlights (sun,
    lights, reflections) are stretched smoothly up to the **peak brightness**; the
    default is the display's own peak, at most 1000 nits.
  - Menus and overlays stay at the paper white.
  - The launcher's Display card has a switch and both values. The Esc menu's VIDEO tab
    has them too: the switch takes effect after a restart, both brightness values apply
    at once, so they can be set while looking at the display.
  - Measured on the player's TV (paper white 200, peak 1000): the brightest pixel 1000
    nits and 1 % of the picture over 600 nits, all highlights. The HUD and the menu
    stayed at the paper white. Before, the maximum was 240 nits.
  - Alternating runs showed the same latency and frame pacing as SDR.
  - On a display not in HDR mode the output stays SDR, and the log says so.

### Fixed

- **The watchdog no longer reports "stuck" while the game runs.**
  - It raised `[watchdog] 5 s without a single register changing` in about a third of
    the test runs, at loads and in still menus. In that very window the game presented
    59.6 frames a second.
  - It samples the threads' registers once a second, and the game thread spends most
    of each frame in the pacing wait with the same registers.
  - Frames handed over now count as moving. Measured: 0 alarms in 3 runs; the race
    world loads in 1.7 s.
- **A frame stuck in the swap chain queue.** With V-Sync and the game paced at the
  refresh rate (120 fps at 120 Hz), one start in two kept one frame queued for the whole
  session. Measured, same settings: each image waited 8.1 ms instead of 0.27 ms before
  Present, and frame start to output took 14.5 ms instead of 10.8. The presenter now
  notices the queued frame and skips one present, which drains the queue. After the fix,
  4 of 4 starts ended at 0.25-0.31 ms and 10.6-10.7 ms; two of them drained once at
  startup. Later that day the threshold went from 60 % to 30 % of the present interval:
  how long a queued frame blocks depends on where in the refresh the image is ready.
  It now also drains what menu transitions leave queued (3-5 times per start, all in
  menus and loads), never while driving.

- **Settings saved from the Esc menu are read again.**
  - String values are now escaped for TOML (`parche_ff.py`, SDK `cvar.cpp`). The
    launcher's Windows paths had made `nfsmw.toml` unreadable, and the game dropped the
    whole file on every start since 2026-10-02.
  - Session-only settings are no longer saved: the free camera, photo mode, game speed,
    frame time recording and one-shot captures.
  - The file is written when the menu closes, not at every toggle, and through a
    temporary file.
  - Tested: the saved file parses, and it has no free camera values.
- **The free camera only takes the input while it really runs.** The setting alone took
  pad and keyboard from the game, even in the front end. Other controllers (user 1-3)
  get a neutral state while the menu is open or the camera runs; they used to drive the
  car behind them.
- **The launcher keeps the Esc menu's changes.** Settings it passes itself (resolution,
  render scale, MSAA, anisotropic filtering, mipmaps, V-Sync, G-Sync mode, frame rate,
  fullscreen, post-processing, car detail, field of view, Black Edition, unlock all) go
  back to it through `logs\menu_changes.ini`; its arguments used to undo them on the
  next start.
- **APPLY AND RESTART.** Started from the launcher, the launcher now starts the game
  again with its updated arguments. Started without it, the game starts itself again
  with its own command line and priority. Before, it restarted without any arguments:
  no native renderer, normal priority, and the launcher took it for the end of the game.
- **XMA: clicks lost with `xma_canary_fixes`.** A decoder pass that started without
  input threw away the rest of the frame it had just written. That was the cause of the
  6 of 20 missing clicks in October. Measured: 20 of 20 clicks, all 45 ms, in two runs.
- **Native renderer:**
  - A resolve destination that changes size is released only after the GPU is done
    with it (it was released at once).
  - RTV and DSV descriptors are reused through free lists, with a bound check.
  - Textures, render targets and resolve destinations unused for 2 minutes are released,
    so video memory no longer grows all session.
  - Textures that failed to load are tried again.
  - The small-resolve readback uses one buffer per frame set.
  - The per-frame texture check is guarded against freed guest pages.
  - After a device removal the emulation draws again, instead of a frozen frame.
  - A missing first render target gets a null RTV (an uninitialized handle was bound).
  - The renderer object outlives static destruction at exit.
  - The video rule no longer marks unrelated textures as dynamic.
  - Measured: driving without a frame limit, the first 10 s windows released 23, 103 and
    90 textures; no new glitches.
- **Native frame hand-over.** The emulator signals when its swap has read a shared
  texture, and the renderer waits for that before drawing into it again (3 textures in
  turn). A renderer 3 frames ahead could overwrite a texture still being read. Measured:
  no loss (355 fps with the wait, 335 without, same drive). An adapter that cannot open
  the native frame is no longer asked every swap; each request waited up to 50 ms.
- **Smaller fixes:**
  - The startup defaults only fill settings nobody set; an explicit
    `mnk_mode = false` or `--readback_resolve=none` was overwritten.
  - `nfsmw.exe` next to an ISO uses `game_root\` or the launcher's extracted copy (the
    SDK cannot read an ISO), or names the problem.
  - The fps readout no longer doubles with F3 and the Esc DEBUG tab open together.
  - The free camera binds to the player's view (1), not to the first camera seen.
  - Render capture no longer follows non-pointer arguments into unmapped memory.
  - The crash log is written by a thread of its own (after a stack overflow, or a fault
    inside the report, it hung or wrote nothing) next to the executable.
  - `interrupt_global_lock` takes effect on restart; switched live, two interrupts could
    run together.
  - Cvar pending values outlive the registrars at exit.
  - The `[xma]` statistics skip idle contexts.
  - Windows' EcoQoS throttling is switched off for the game.
- **Removed:** the gamertag field of the Esc menu; its setting existed nowhere.
- **Build tools:**
  - `tools/dev/*.bat` report cmake's exit code instead of findstr's.
  - `sdkbuild.bat` builds the game in `app\`; it ran at the repository root and always
    failed.
  - The scripts use paths relative to the repository.
  - `e2e_check.py` also checks that every modified SDK file belongs to a patch script.
  - diagnostico, anillo, desatasco, gpu_fallback and presentador revert by text. Their
    `.original` copies threw away later patches. Tested: all ten patches applied and
    reverted in reverse order give back SDK HEAD exactly.
  - `CONSTRUIR.bat` names the git reset on an SDK build failure.

### Changed

- **Lower latency: the pacing wait comes after the hand-off.** The game used to wait for
  its frame's turn inside VdSwap, before the finished frame's commands reached the GPU,
  so every frame carried a whole period from input read to screen. Now the game's Swap
  hook calls `rex_pace_after_swap` and waits there: the frame goes out at once
  (`frame_pacing_after_swap`, on by default; off restores the old behaviour).
  - With V-Sync the pacer starts each frame so that it is ready in the middle of a
    refresh. It uses the frame's measured duration and the vblank the display really
    scans out on, from the swap chain's frame statistics; the compositor's own value
    was 2.5 ms off in one start of three.
  - Measured at the player's settings (120 fps, 120 Hz, V-Sync), frame start to
    scanout: **18.5-18.9 ms in 8 of 8 starts, was 22.3-23.0 ms**. No repeated refresh
    in 3000, presents 8.07-8.61 ms apart (p1-p99).
  - With a fixed phase instead, the frame landed near the refresh boundary and one frame
    stayed queued for good (24-26 ms).
  - The low-latency wait (`frame_pacing_low_latency`) moved after the hand-off too, with
    or without a frame rate target, so the finished frame's last commands no longer wait
    with the game.
    - Measured uncapped without V-Sync while driving, two runs each: the same within the
      spread (377-387 fps, 4.7-4.9 ms frame start to output).
    - A first measurement of 652 fps was taken in the menu, so it does not count.
  - Adaptive pacing (`frame_pacing_adaptive`, the launcher's default) measured a frame's
    demand from before the previous frame's wait, so it counted the whole period and
    raised it 2 % a frame. With the wait after the hand-off it fell to 20 fps. It now
    measures from the frame's start to the end of its low-latency wait. Measured at
    2160p, render scale 2: 116.0 fps with G-Sync and 120.0 fps with V-Sync, present
    interval sd 0.09 / 0.10 ms.
  - **G-Sync / FreeSync mode measured on a 120 Hz TV** (2160p, render scale 2): about
    8 ms from frame start to screen (6.4 ms to the output, 1.6 ms Present to scanout).
    With V-Sync alone it is 18.5 ms. Presents come 8.35-8.90 ms apart.
  - **Smoother presents with G-Sync / FreeSync.**
    - With variable refresh the smoothing targets every frame it can still even out: the
      slowest one up to the median plus `frame_pacing_smooth_max_ms`. Before, it used
      the 95th percentile.
    - In races the frames took 6.7-11 ms. The slowest 5 % went out late and the next ones
      early, and the TV showed both at once: presents 4-14 ms apart.
    - The `[latency]` line now counts the frames later than the schedule. In circles: 5-7
      per 10 s, by 1.3 ms at most, for 0.2-0.5 ms more latency.
    - This was not the cause of the camera jerks; see the next item.
  - **The camera no longer jerks briefly with G-Sync / FreeSync, nor now and then with
    V-Sync.**
    - The game simulates in fixed steps of 1/60 s, and a frame without a step shows the
      previous pose again. The new `[sim]` log line shows how the steps fall on the
      frames.
    - At 116 fps (G-Sync) 40 of 600 steps per 10 s stayed one frame and the rest two:
      the camera jerked briefly 4 times a second, which shows at speed.
    - With G-Sync / FreeSync the game now runs at a multiple of 60 under the refresh rate
      (`frame_pacing_vrr_multiple`): 60 fps at 120 Hz.
    - At an exact multiple the clock's jitter moved steps between frames whenever a frame
      started on a step boundary: at 60 fps 6-7 frames a second had no step and the next
      had two, and with V-Sync at 120 fps 39 of 600 poses stood for 1 or 3 frames. The
      game's step accumulator is now kept between boundaries; the log shows `[sim] step
      phase moved by ...`.
    - Measured after (3 starts with G-Sync at 60 fps, 1 with V-Sync at 120): every step
      exactly 1 frame and 2 frames, with 1-2 corrections per start, mostly after a load.
      Frame start to output 7.2 ms at 60 fps with G-Sync.
- **Smoothing.**
  - It targets the 95th percentile of the last 120 frames instead of the slowest one,
    since one hitch raised the target for two seconds.
  - It evens out the native renderer's part too.
  - `frame_pacing_smooth_max_ms` now caps how long a frame is held back, not the target.
  - Measured with G-Sync at 116 fps: presents with a standard deviation of 0.14 ms (old
    pacing 0.19 ms), and frame start to output 6.4 ms (old pacing 12.0 ms).
- **Pacer details.**
  - Under V-Sync the refresh count rounds up, so an adaptive 80-119 fps no longer turns
    into 120 at 120 Hz.
  - Without V-Sync lock, a late frame restarts the clock instead of shortening the next
    interval.
  - The final wait spins without giving the core away.
- **Native renderer recording.** The patched vertex shader is hashed again only when it
  changed. Measured uncapped: the hash went from 1.16 % to 0.52 % of the game thread.
- **Measured and left as they are** (thread profiles while driving uncapped):
  - The native frame is not published before the renderer's GPU wait: that wait is
    0.0 ms.
  - The GPU command thread waits 82 % of the time.
  - Recording the D3D calls takes 16 % of the game thread, about 90 ns per draw.
  - Input does not show up in the profile.
  - Details are in `docs/HANDOVER.md`.
- **Tools.** `tools/audiodiag/frametimes_*.py` read the swap chain's frame statistics
  from the F10 CSV: repeated refreshes, Present to scanout, where in the refresh Present
  returns, and the present interval spread with G-Sync. How to measure:
  `tools/audiodiag/README.txt`.

## [ff fork] - 2026-11-10

### Fixed

- **Videos with the native renderer.** The intro, story movies and tutorials
  stood on their first picture. Textures the game rewrites all the time now
  count as dynamic, and their changes are taken at once. The intro now plays
  like it does with the GPU emulation, and driving shows no new glitches.
  Details: [docs/NATIVE_RENDERER.md](docs/NATIVE_RENDERER.md), "Videos".

### Added

- `tools/audiodiag/autonav.ps1 -GameRoot <folder>`: test runs from another
  game folder, for example one with the movies switched on.
- `autonav.ps1` makes its copy of the saves again when Windows' temp cleanup
  has emptied it.

### Checked

- The four game functions with an aliased `vpkuhus` (SDK codegen bug,
  rexglue-sdk `6319e23`: `sub_8276D2D8`, `sub_8276D520`, `sub_8276D7A8` and
  `sub_8276DB80`, all reached through `sub_8277AB40`) were not called in a
  measured run of menu, free roam, pause menu and the intro movies. The fix
  is still worth taking with the next SDK update.

## [ff fork] - 2026-10-12: fixes from the NFS Carbon recompilation

Taken over from [nfs-carbon-recomp](https://github.com/frankyfife/nfs-carbon-recomp_ff)
(same engine, same SDK). Each change that alters behaviour has a setting to turn it off.

Tested on Windows on 2026-10-12, with the native renderer:

- **The user played** with all four changes on and noticed nothing wrong.
- **Two muted runs of the cut-sound reproduction** (`tools/audiodiag/README.txt`), one with
  `xma_canary_fixes` on and one with it off:
  - Every click that played lasted 45 ms and was clean.
  - The `[desatasco]` warning appeared in neither run.
  - With the fixes on, 6 of the 20 pause menu clicks were missing in that one run; with
    them off, none were. Not repeated yet, so it is open whether the fixes or the menu
    timing caused it.
- **`interrupt_global_lock = false` was checked against the game's code.** All 428 places
  where NFS Most Wanted disables interrupts are interlocked operations (one
  `lwarx`/`stwcx.` pair). The recompiled `stwcx.` is a host compare-and-swap, so those
  places stay atomic without the lock.
- **`direct_calls.py` and `NFSMW_THINLTO` bring nothing measurable here**, so both stay
  off. Measured with the native renderer, V-Sync off and no frame limit, on the same
  key script, at autonav's default 720p (fps):

  | Build | Menu | Driving (mean of 11 ten-second windows) |
  |---|---|---|
  | Plain | 650 | 361 (321-397) |
  | Direct calls (109,552 calls made direct) | 650 | 363 |
  | Direct calls + ThinLTO | 650 | 365 |

  The differences are within the spread between windows.
- **SDK crash stacks are readable again.** `parche_ff.py` now gives the SDK's Release
  build line tables and a PDB on Windows. Before, `build/nfsmw_crash.log` named only
  the nearest exports, and all of them pointed to unrelated code. The DLLs come out the
  same size.

### Added

- `tools/direct_calls.py` (opt-in, `set NFSMW_DIRECT_CALLS=1` before `CONSTRUIR.bat`):
  calls between game functions nobody hooks go to `__imp__sub_X` instead of the weak
  `sub_X` alias, so the compiler can inline them. Calls to functions hooked later are put
  back. A separate implementation of the Carbon port's script.
- `NFSMW_THINLTO` CMake option (off): ThinLTO over the game code with lld, so those
  calls can also be inlined across files.

### Fixed

- XMA decoder: Xenia Canary's fixes to the decoder this SDK's is derived from
  (`xma_canary_fixes`, on). A context starved on input sets its write offset back to the
  read offset (the stall signal NFS Most Wanted waits for, which `parche_desatasco.py`
  forced after 250 ms); a frame is drained before the work loop ends; the buffer is only
  reported full when it is; the packet walk follows a sub-stream's skip chain; a frame
  whose header crosses a packet boundary is no longer stepped over.
- Guest interrupt callbacks no longer run holding the global lock
  (`interrupt_global_lock = false`); audio callbacks, write-watch faults and kernel
  objects no longer wait for the vblank handler.
- Settings from the command line or `nfsmw.toml` are kept when the `gpu_backend` fallback
  loads the GPU plugin a second time.
- Write-watch faults no longer parse `/proc/self/maps` (Linux builds).

## [ff fork] - 2026-09-29 to 2026-10-03

Changes of the [frankyfife fork](https://github.com/frankyfife/NFSMW-Recompiled_ff) on top
of 0.0.2 (entries in English; the details and measurements are in the README,
`docs/NATIVE_RENDERER.md`, `docs/FREECAM.md` and the header of `tools/parche_ff.py`).

### Added

- **Native Direct3D 12 renderer** (`app/src/native/`, 2026-10-01): the game's draw calls
  are recorded where its Direct3D library issues them and drawn by a renderer of its own
  on a second thread; the GPU emulation no longer draws. The Qt launcher always starts it
  (`nfsmw.exe` on its own still uses the emulation). Free roam uncapped: 148 fps on this
  fork's emulation path, 263-271 with the native renderer in the same run; 298-326 now
  (2160p, render scale 2).
- Native renderer settings, in the launcher and the Esc menu: render scale 1-4×
  (supersampling), MSAA, anisotropic filtering, mipmaps (game / sharper / off).
- Game options for either renderer: post-processing switch, cars at full detail at any
  distance (car LOD).
- Native renderer: dynamic shadows, occlusion queries (sun glare behind buildings),
  pipelines created in the background, pipeline cache on disk (`native_pipelines.bin`),
  textures loaded in parallel into placed heaps (area entry 76 ms -> 5.9 ms).
- **Free camera** (F6, controller L3 + R3): the game's own debug world camera, with
  zoom (LB / RB). **Photo mode** (F8, controller Y while the free camera is on): the world
  stands still while the camera flies.
- Field of view of the driving camera, 50-160 % (`fov_scale`).
- **G-Sync / FreeSync mode** (`frame_pacing_vrr`, off by default): the frame rate stays just
  under the refresh rate (116 fps at 120 Hz, also at Unlimited), presented with V-Sync.
- New **Qt 6 launcher** (`launcher-windows/`) with General and Advanced tabs; the C#
  launcher stays as the fallback when Qt is missing.
- Even frame pacing at any target (30 / 60 / unlimited / custom) instead of the old
  `max_fps` limiter, paced at the game's `VdSwap` (60 fps: 49.8 -> 19.1 ms from frame
  handoff to the screen), low-latency mode, adaptive pacing, smoothing, lock to the
  display's real refresh, one present per game frame, frame time recording (F10).
- *Unlock everything* option (the game's `UnlockAllThings` flag, experimental).
- English log messages, statistics every 10 s, a line for every late frame, symbolized
  host crashes in `nfsmw_crash.log`.
- Tools: scripted test runs with screen recording and glitch detection
  (`tools/audiodiag/`), a sampling profiler (`tools/cpuprof`), frame replay
  (`tools/replay`), frame time measurement (`tools/measure_frametimes.bat`,
  `tools/analyze_frametimes.py`), the SDK patch generator and its end-to-end check
  (`tools/generar_parche_ff.py`, `tools/dev/e2e_check.py`).

### Changed

- The original's Esc menu is in English now (tabs VIDEO / GAME / SYSTEM / DEBUG), can be
  opened and used with the controller (Back + Start), so the game can be quit without a
  keyboard, and has this fork's options.
- V-Sync is on by default (measured: no tearing at 120 fps on a 120 Hz display, same
  latency).
- The launcher only offers what the native renderer uses (no video engine or graphics
  API choice).
- Next to the native renderer the GPU emulation no longer loads shaders, fetches its own
  front buffer or locks a mutex per draw packet (GPU thread busy 25.7 -> 22.0 %), and it
  only stops drawing once its swap can show the native frame (Direct3D 12 on the same
  GPU).
- *Restore defaults* in the Esc menu resets a fixed list (V-Sync, G-Sync / FreeSync, the
  fields of view, the free camera, game speed, anisotropic / MSAA / mipmaps,
  post-processing, car detail) instead of every setting, which switched the running game
  back to the GPU emulation. Display, frame rate and content options keep the launcher's
  values.
- In the Esc menu, B first closes an open list (or ends editing a value), then the menu;
  the left stick moves like the D-pad; Start alone closes on release.
- Launcher Advanced options are greyed out where they do nothing.

### Fixed

- Crash before the menu with `0xC000008F` (floating-point exceptions masked).
- *New game* crash with the Black Edition flag on (now the single byte `0x82A2CE06`).
- Sound effects cut or garbled after driving a while (XMA output reuse).
- Crash at start without an audio device (silent output instead).
- Window larger than the screen at high display scaling, HUD cut off.
- Crash when the police car loads (native renderer).
- Sun shining through buildings (occlusion queries, GPU emulation and native renderer).
- G-Sync tearing and V-Sync judder from presenting on every monitor refresh.
- Texture streaming hitches on the GPU emulation path (textures in shared heaps).
- One-frame white flashes and stripes, half-loaded textures (native renderer).
- Only the largest mip level of every texture was loaded (distant surfaces shimmered).
- Double images while zooming the free camera, and with a field of view other than
  100 %, at more than 60 fps.
- Memory growing all session from unread occlusion query segments while the native
  renderer draws.

### Not solved

- Multiplayer (the network layer below the solved privilege gate).
- The native renderer does not draw points, lines or rectangle lists; a frame whose HUD
  vertex shader was patched for another layout is held back (about one per second with
  sparks and skid marks).
- Fences are still written by the emulator when it parses them, not when the native
  renderer has drawn (covered by measured workarounds).
- Esc menu changes to settings the launcher also has are overridden by the launcher on
  the next start.

## [0.0.2] - 2026-09-17

### Añadido

- El lanzador acepta un `.iso` directamente: lo extrae solo la primera vez a
  `game_root_cache\` dentro de la carpeta portable y reutiliza esa copia después. Antes
  solo servía apuntar a una carpeta ya extraída (`--game_data_root` exige un directorio,
  el SDK no sabe montar `.iso`).
- Ventana del lanzador redimensionable y con scroll: la banda de portada se estrecha en
  pantallas pequeñas en vez de forzar scroll horizontal, y los ajustes se centran en
  pantallas anchas en vez de quedarse pegados a un lado con un hueco enorme.
- Ajustes del lanzador en dos columnas en vez de una lista larga.
- Tema oscuro para el lanzador.

### Cambiado

- El lanzador arranca por defecto a 1080p + escala x2 en vez de 720p + x1 en una
  instalación nueva (sin `lanzador.json` todavía) — coincide con lo que `nfsmw.toml` ya
  trae configurado de fábrica, en vez de arrancar más bajo que eso sin que nadie lo pida.
- La portada del lanzador cubre el panel entero ("cover", no "fit"): antes dejaba un
  tramo negro vacío debajo en proporciones de ventana altas.
- El juego se lanza con prioridad de proceso más alta.

### Arreglado

- Ventana del lanzador marcada DPI-aware: en monitores con escala de Windows (125%,
  150%...) salía borrosa por el bitmap-stretch de Windows; ahora nítida.
- "Banner duplicado" al agrandar la ventana del lanzador: faltaba
  `ControlStyles.ResizeRedraw` en el panel de la portada, así que al crecer el control
  solo se invalidaba la franja nueva expuesta y quedaba el recorte antiguo debajo.
- `nfsmw.toml` de la carpeta portable había perdido la sección de resolución
  (`video_mode_width`/`video_mode_height`/`resolution_scale`) al restaurar una copia de
  seguridad anterior; repuesta para que coincida con `app/nfsmw.toml` del repositorio.

## [0.0.1] - 2026-09-10

Primera versión ordenada del proyecto. Todo lo de abajo se hizo antes de que existiera
este repositorio; queda registrado aquí porque es el estado del que parte.

### Añadido

- Recompilación estática completa de NFS Most Wanted (2005, Xbox 360, `454107D9`) que
  arranca, pasa el prólogo y llega a mundo abierto.
- `parche_desatasco.py`: arregla el cuelgue del descodificador XMA que mataba el audio al
  salir del garaje y congelaba el juego al volver al menú.
- `parche_presentador.py`: vsync real y limitador de fps. Ninguno de los dos existía en
  el SDK.
- `parche_backend.py`: selector de API gráfica (D3D12 / Vulkan) desde el menú de F4, con
  respaldo automático si la elegida no está compilada.
- `parche_velocidad.py`: velocidad del juego ajustable en porcentaje, 0–200%.
- `parche_restaurar.py`: mejoras del menú de F4 — aviso de reinicio pendiente con botón
  para reiniciar, botón de restaurar la configuración de arranque, deslizadores con
  límites para los ajustes decimales, y la API gráfica en uso a la vista.
- `parche_gpu_fallback.py`: respaldo a WARP si no se puede crear el dispositivo D3D12.
- `parche_privilegios.py`: ajuste `grant_user_privileges` para pasar la puerta de
  privilegios de Xbox Live. Apagado por defecto.
- Lanzador nativo en C#/WinForms con la portada al lado, compilado con el `csc.exe` que
  ya trae Windows. Comparte los ajustes con el lanzador antiguo de PowerShell.
- Escalado de resolución interna hasta x4 desde el lanzador.

### Cambiado

- En la carpeta portable, `NFS_Most_Wanted.exe` pasa a ser **el lanzador** y el juego se
  llama `nfsmw.exe`, para que el icono del juego abra la ventana de opciones.
- El camino RTV de la EDRAM es el que viene elegido: casi duplica los fps en gráficas
  integradas frente a ROV.
- Los ajustes del lanzador se llaman "Tamaño de la ventana" y "Resolución interna", que
  es lo que hacen. Antes eran "Resolución de salida" y "Escala de renderizado" y se
  confundían.

### Arreglado

- El menú de F4 ya no abre siempre con un aviso falso de "hace falta reiniciar".
- Los parches ya no se duplican al ejecutarlos dos veces.
- `comprobar_dist.ps1` reconoce `mscoree.dll` como DLL del sistema, y ya no da por rota
  una carpeta que lleva el lanzador de .NET dentro.

### Sin resolver

- Vulkan renderiza en negro en Intel.
- Franja horizontal con el camino RTV en algunas integradas.
- Multijugador: faltan 114 de 158 funciones de red del SDK, incluidas las del System
  Link, y los manejadores de sesión son stubs. Ver
  [docs/diario/red-y-privilegios.md](docs/diario/red-y-privilegios.md).
