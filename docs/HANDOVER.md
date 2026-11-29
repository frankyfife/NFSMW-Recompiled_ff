# Übergabe: NFSMW-Recompiled_ff (Stand 2026-11-29)

Für eine neue Claude-Sitzung (anderes Konto). Zuerst diese Datei lesen, dann `tools/parche_ff.py` (Kopf-Doku), `tools/audiodiag/README.txt` und `README.md`.
For the native renderer also read the status box at the top of `docs/NATIVE_RENDERER.md`; the free camera is in `docs/FREECAM.md`.

## Start here: static check of 2026-11-29 and the work order

On 2026-11-29 the whole fork was checked statically: four review agents read
the code, and every finding below that is marked **confirmed** was then read
again in the code. Nothing was built or run for this check. Line numbers are
from commit a9dbe81 and the patched SDK of that day.

**The user's rule: change the player's settings** (`build\launcher.ini`,
`build\nfsmw.toml`) **and the launcher defaults only when the user asks.** Test values
go on the command line. On the evening of 2026-11-29 the user asked for suitable
settings; section D has what was set and why.

**Status 2026-11-29 evening:**
- **Fixed, tested, pushed** (commit e207ec1 and the commit after it; details and
  measurements in `CHANGELOG.md` 2026-11-29): all of A below, including the smaller
  ones. Exception: the 32-bit index finding was not changed, because no evidence was
  found that NFSMW draws with 32-bit indices.
- **Done from B** (measured; details in `CHANGELOG.md` 2026-11-29 and the
  `parche_ff.py` header):
  - A latency defect found while measuring: a frame stuck in the swap chain queue
    (about 8 ms in one start of two). The drain threshold is 30 %.
  - B1, pace after the hand-off: the game waits for its turn after the Swap
    (`rex_pace_after_swap`). With V-Sync each frame is started so that it is ready
    mid-refresh, anchored on the scanout vblank. Frame start to scanout went from
    22.3 to 18.5-18.9 ms in 8 of 8 starts. The low-latency wait moved there too, and
    measured the same.
  - B2, smoothing: it targets the p95, pads after the native wait, and caps the wait.
    With G-Sync the present interval sd went from 0.71 to 0.14 ms; the old pacing
    had 0.19.
  - B4, the pacer: the refresh count rounds up, the clock re-anchors without the
    lock, and the spin no longer yields with SwitchToThread.
  - B7, partly: the patched vertex shader is hashed only when it changed.
  - Also the native frame done fence and no EcoQoS.
- **Measured and left out** (uncapped driving, `tools\cpuprof` sampler):
  - B3: the native renderer's "GPU wait" is 0.0 ms in every driving window, so there
    is nothing to publish earlier.
  - B5: image to Present is 0.27 ms in total.
  - B6: the drain covers the queued frame; 0 repeated refreshes in 3000.
  - B7, Record: 16 % of the game thread uncapped. That is about 90 ns per draw,
    already with SSE2 and dirty masks. More would need the fetch constants' dirty
    masks in the D3D device, which have not been located.
  - B8: the renderer thread takes 2.1 ms per frame (25 % at 120 fps), and the frame
    statistics show no hitch (present p99 8.61 ms).
  - B9: the GPU command thread waits 82 % of the time, and the native skip check is
    0.13 %.
  - B10: input does not show in the game thread profile.
- **Settings:** set at the user's request in the evening: G-Sync mode, low-latency
  and adaptive pacing on, about 8 ms from frame start to screen (section D). That also
  turned up an adaptive pacing bug of the new pacing (20 fps), now fixed.
- **Camera jerks in races (user report).** The real cause: NFSMW simulates in fixed
  1/60 s steps (fixed-step accumulator `sub_823A2320`; stepper +28 = fraction of a step
  left, +32 = step length).
  - At 116 fps (G-Sync cap) 4 steps a second stayed on screen for one frame instead of
    two.
  - Fixed in two parts. With VRR the pacer keeps a multiple of 60 under the refresh
    (`frame_pacing_vrr_multiple`, the app sets 60): 60 fps at 120 Hz. And the app keeps
    the step accumulator between boundaries (freecam.cpp `KeepStepPhase`), because at a
    boundary the clock jitter moved steps between frames, also with V-Sync at 120.
  - The `[sim]` log line shows the cadence every 10 s. Measured: every step exactly 1
    frame (G-Sync 60) or 2 frames (V-Sync 120).
  - The earlier VRR smoothing change (median + limit instead of p95) stays but was not
    the cause.
  - Two real game hitches (31 and 40 ms, "no game commands", probably streaming) remain.
  - **Confirmed by the user afterwards:**
    - A race recorded with the NVIDIA app (18:57-18:58): the `[sim]` line showed every
      one of 600 steps per 10 s for exactly 1 frame, presents 15.9-17.6 ms apart.
    - The jerk that remains comes with gear shifts in the low gears. It is the game's
      own camera effect: the user saw the same in Xenia Edge.
    - Do not judge the cadence from such a recording: the recorder samples at a fixed
      120 fps, not in step with the 60 fps G-Sync presents. Even an even picture splits
      into 1/2/3-frame groups there. The `[sim]` line is the reference.
- **HDR output (new):** `hdr_output`, `hdr_paper_white_nits`, `hdr_peak_nits`; launcher
  Display card and Esc menu VIDEO tab.
  - The SDR picture becomes scRGB: highlights stretched up to the peak, UI at the paper
    white.
  - Measured from the HDR desktop with `ffmpeg ddagrab output_fmt=rgbaf16`: highlights at
    1000 nits, HUD and menu at the paper white, the same latency as SDR.
  - On for the player: paper white 200, peak 800 (the user set the peak). The user
    finds HDR good.
  - Possible next step: the native renderer could stretch only the 3D scene, before the
    HUD is drawn. It would need to know where the game's visual treatment pass ends.
- **The watchdog's "stuck" alarm was false. Fixed.**
  - It came in about a third of the test runs, at loads and in still menus, and
    already did before 2026-11-29.
  - In the very window it named, the game presented 59.6 frames a second.
  - The watchdog samples the threads' registers once a second. The game thread spends
    most of each frame in the pacing wait, always with the same registers, and on a
    loading screen or in a menu the others wait too.
  - Frames handed over (`g_nfsmw_swaps`, counted in the Swap hook) now count as
    moving. Measured: 0 alarms in 3 runs.
  - The race world loads in 1.7 s (from the world files to the player camera).
- **Still open:** nothing from today's work order.
- **Latency now, from frame start to screen** (how to measure: `tools/audiodiag/README.txt`,
  "Frame pacing measurements"):

  | Setting | Frame start to screen |
  |---|---|
  | Morning of 2026-11-29 (old pacing, V-Sync 120) | 22.3 ms |
  | V-Sync 120, new pacing | 18.5 ms |
  | **G-Sync mode, 60 fps (the player's setup)** | **about 9-11 ms in a race** |

  - The G-Sync row is the player's race: 7.7-9.8 ms to the output, plus about 1.5 ms
    from Present to scanout. In circles: 7.2 ms to the output.
  - Not included: the controller (1-4 ms), the TV's processing, and the wait until the
    game reads the input. The game steps 60 times a second, so that wait is about 8 ms
    on average, the same with every setting.
- **V-Sync baseline** (120 fps, V-Sync, display lock 1, smoothing 6; `autonav.ps1 -Fps
  120 -GameRoot D:\NFSMW\_test\game_root_nomovies`):
  - frame start to output 6.1 ms (was 10.7);
  - image to Present 0.27 ms;
  - Present to scanout 12.2 ms;
  - frame start to scanout 18.5 ms (was 22.3);
  - Present at 54 % of the refresh.
- **Test folders:** `D:\NFSMW\_test\game_root_nomovies` and `game_root_movies` hold
  junctions to `build\game_root`. With them, the old key scripts start without the
  intro, or with it.

The mechanical checks all passed (last on the evening of 2026-11-29):
- `generar_parche_ff.py`: 162 blocks and 4 new files (`frame_pacer.h`, the HDR shader
  and its bytecode).
- `e2e_check.py`: True.
- Every modified SDK file is named by a patch script.
- `build\` matches the build outputs.
- All Python tools compile.

### A. Defects to fix, in this order

1. **The Esc menu writes an unreadable `nfsmw.toml`.** (confirmed)
   - Cause: `SerializeToTOML` (SDK `src/core/cvar.cpp`, about line 553)
     writes string values without escaping. The launcher's paths
     (`log_file`, `game_data_root`, `frame_times_dir`) come out as
     `"D:\NFSMW\..."`, and `\N` is an invalid TOML escape.
   - Effect: `LoadConfig` catches the parse error and drops the whole file.
     The player's `build\nfsmw.toml` (saved 2026-10-03) fails to parse, so
     every start since 2026-10-02 has run on launcher arguments and built-in
     defaults only.
   - Fix: escape `\` and `"` in the serializer, as an SDK patch through
     `parche_ff.py`. **Fix it together with 2 and 3**: once the file loads
     again, they become live.
2. **Session-only state is saved, and the free camera then blocks all
   input.** (confirmed)
   - `SaveConfig` writes every non-default cvar, including `freecam`,
     `freecam_photo_mode`, `frame_times_recording` and `game_speed`.
   - `NfsmwInputFilter` (`app/src/freecam.cpp`, about line 329) zeroes all
     game input while `freecam` is true, even before the debug camera runs.
   - Scenario: press F6 in a race, then change any option in the Esc menu.
     With a loadable toml, the next start ignores both pad and keyboard.
   - Fix: do not persist these cvars, and in the filter check that the
     camera really runs.
3. **"APPLY AND RESTART" restarts without arguments.** (confirmed)
   - `RelanzarJuego` (`app/src/nfsmw_app.h`, about line 629) calls
     `ShellExecuteW` without parameters.
   - The new process has no native renderer and runs at normal instead of
     HIGH priority. It may also not find the game folder.
   - The launcher sees its child exit and enables PLAY again.
   - Fix: pass `GetCommandLineW()` on and set the priority.
4. **Gamertag field without a cvar.** (confirmed)
   - `user_profile_name` is defined nowhere. It appears only in
     `nfsmw_menu.cpp` (lines 767, 775, 939) and in the `app/nfsmw.toml`
     comment. The SDK hard-codes "User".
   - Fix: remove the field, or implement it.
5. **`PonerSiNadieLoPidio` overrides explicit settings.** (confirmed)
   - `nfsmw_app.h`, about line 328, uses `HasNonDefaultValue`. An explicit
     `mnk_mode = false` or `--readback_resolve=none` is overwritten.
   - Fix: check the value's source (`GetFlagSource() == kDefault`).
6. **Native renderer: resolve destinations are freed while the GPU may still
   use them.** (confirmed)
   - `app/src/native/renderer.cpp`, about lines 2551-2593: on a size or
     format change, `dest = make_unique` releases the old resource at once.
     `GetTexture`'s reload, by contrast, uses `release_after_flush_`.
   - `texture_ranges_` is keyed by the resource pointer, so a recycled
     pointer can hit a stale descriptor table.
   - Worst case: the device is removed. Not seen so far.
7. **Native renderer: RTV/DSV descriptors are never given back.**
   (confirmed)
   - `rtv_used_` and `dsv_used_` only grow (lines 1039, 1049, 2582, 3095,
     3180). The heaps hold 4096 and 1024 entries, with no bound check.
   - Every re-created render target or resolve destination takes new
     descriptors.
   - Fix: free lists or reuse, plus a bound check.
8. **Native renderer: textures and render targets stay for the whole
   session.** (confirmed in the code; how fast video memory grows is not
   measured)
   - `guest_textures_` loses an entry only when the same key reloads.
   - Measure first: video memory in Task Manager over 30 minutes of
     driving.
   - Then evict textures unused for N frames, after their fence.
9. **XMA, `xma_canary_fixes` branch: leftovers are dropped.** (confirmed)
   - Where: SDK `src/audio/xma_context.cpp`, `Work()`, the end of the fixes
     branch.
   - A pass that starts with no input always sets write = read and
     invalidates the buffer, even when its `Consume()` has just written the
     rest of a frame. That rest is lost.
   - This may be the cause of the 6 of 20 clicks missing in October.
   - Fix: reset only when the pass wrote nothing (compare the write offset
     before and after).
   - Test: the click reproduction in `tools/audiodiag/README.txt`, with the
     fixes on and off.
10. **Cvar pending values are destroyed too early.** (confirmed in the code)
    - `UnregisterFlag` (from `parche_ff.py`; SDK `cvar.cpp`, about line 281)
      writes into `GetPendingValuesStorage()`. That map is built lazily, so
      it is destroyed before the registrars.
    - Static destructors at exit (for example `std::exit` in
      `renderer.cpp:741`) can then touch it.
    - Fix: `(void)GetPendingValuesStorage();` in `RegisterFlag`.
11. **Build scripts.**
    - `tools/dev/sdkbuild.bat`: the game step runs at the repository root.
      Fix: `cd /d "%~dp0..\..\app"`.
    - `gamebuild.bat` and `sdkbuild.bat`: the exit code printed is
      findstr's, not cmake's.
    - `replaybuild.bat`: `%ERRORLEVEL%` is read inside a `( )` block.
    - `--revertir` of diagnostico, anillo, gpu_fallback and presentador:
      they restore `.original` copies, which drops later patches.
      `docs/parches.md` says that mechanism is gone.
    - `e2e_check.py` only compares the files listed in `FICHEROS`.

Smaller ones, from the reports and not read again; check each before fixing:
- `OnConfigurePaths` prefers an ISO next to the exe, which the SDK refuses.
- With the F3 overlay and the Esc DEBUG tab both open, the fps shows double.
- The input filter only covers user 0.
- The crash logger is not reentrancy-safe, and after a stack overflow it
  runs on the exhausted stack.
- One small-resolve readback buffer is shared by both resource sets.
- A failed texture load is cached for the rest of the session.
- After a device removal the emulation stays off behind a frozen frame.
- The "dynamic" texture mark spreads to unrelated textures that change in
  the same 2 frames.
- `interrupt_global_lock` is read on every call, so switching it live
  briefly allows two interrupts at once.

### B. Frame rate and latency: code changes, best first

These are estimates from reading the code. Measure each one with the F10
CSV, PresentMon or CapFrameX, the `[latency]` and `[present]` log lines, or
`tools/cpuprof`.

1. **Pace after the hand-off, not before.** This is the biggest one:
   estimated 5 ms less input-to-photon at about 116 fps, and 13 ms at 60.
   - Today the pace wait and the low-latency wait sit inside `VdSwap`. That
     is before the game's D3D kicks the ring, and before `SwapDone` hands
     the frame to the renderer, so a finished frame waits for the whole
     sleep.
   - Change: move the waits to the post-swap hook (`RenderCaptureSwapDone`)
     through an SDK export.
   - Check first that the Swap kicks right after `VdSwap`, and where the
     game reads the pad.
2. **Smoothing** (SDK `src/graphics/command_processor.cpp`, about lines
   1187-1215; confirmed):
   - The target is the maximum of the last 120 tails. One hitch therefore
     adds up to `smooth_max` (6 ms) to every frame for about a second. Use
     p95, or a decaying maximum.
   - With the native renderer, smoothing runs before `IssueSwap`'s
     `NfsmwNativeFrame` wait, so it does not even out the renderer's part.
     Pad after that wait instead.
3. **Native renderer: publish the frame before the GPU wait.**
   - `shown_serial_` and the shared fence are set only after `Submit`'s
     `ActivateSet` has waited for frame N-1.
   - Signalling right after `ExecuteCommandLists` takes the "GPU wait" off
     the swap path.
   - Where: `parallel.cpp` about line 1020, `renderer.cpp` about lines
     832-848 and 3240.
4. **Pacing clock** (SDK `include/rex/graphics/frame_pacer.h`; confirmed):
   - A frame that is late by less than one period shortens the next
     interval by the same amount (`next_flip += period` counts from the
     missed slot). Under VRR this gives long/short pairs.
   - The display lock rounds the period to the *nearest* refresh count; it
     should round up.
   - The final spin uses `SwitchToThread`, and its overshoot is never
     logged. Use a high-resolution waitable timer plus a short spin.
5. **Present from the GPU thread, not the UI thread.**
   - The achievement toast is always registered as an ImGui drawer (SDK
     `src/ui/presenter.cpp`, about line 1369), which forces the hop to the
     UI thread.
   - Estimated 0.5-1.5 ms less, and less jitter.
6. **Waitable swap chain** (`FRAME_LATENCY_WAITABLE_OBJECT`,
   `SetMaximumFrameLatency(1)`). Today DXGI allows 3 queued frames. This
   helps mainly in bursts and after hitches.
7. **Game thread (the limit):**
   - The 85 D3D hooks read cvars and copy arguments on every call
     (`render_census.cpp`, `Record` in `parallel.cpp`). Check the entry
     first, cache the memory base, and avoid the extra mutex on the game
     thread. Estimated 1-4 % of the game thread.
   - The vertex shader is copied and hashed again at every shader load.
     Compare against the last copy with memcmp first.
8. **Renderer thread:**
   - Skip constant uploads that did not change: estimated 0.1-0.3 ms of
     about 2 ms.
   - Write the pipeline cache off the renderer thread; today it is a
     periodic hitch every 10 s.
   - Use fixed index buffers for fans and quads.
9. **GPU emulation path next to the native renderer:**
   - Skip the texture and vertex residency bookkeeping for fetch constant
     writes while the native renderer draws.
   - Skip empty submissions.
   - Read `NfsmwNativeSkipEmulation` once per primary buffer instead of
     about 5300 times a frame.
   - With `frame_pacing_vrr` on, `EnumDisplaySettingsW` runs every 2 s on
     the game thread. Cache it and refresh on `WM_DISPLAYCHANGE`.
10. **Input:**
    - `InputSystem::GetState` runs `RefreshDevices()` on every poll (SDK
      `src/input/input_system.cpp`, about line 221).
    - The SDL backend returns the state from the UI thread's last pump.

### C. Upstream (as of 2026-11-29)

- **ReXGlue SDK:** `development` is at 0.13.0, 500 commits after our base
  0.10.0. Moving up means porting every `parche_*.py`, which is a large job.
  The smaller pick-ups from 2026-10-18 (`vpkuhus`, sync fences, ...) are
  under "Next for the native renderer" below.
- **NFSMW original:** it has diverged, with its own Vulkan renderer and an
  SDK copy in the repository. Two ideas are worth reading:
  - `7a01650`: vblank on a high-resolution waitable timer instead of
    `Sleep(1)` polling. It matters less here, since we run a 1000 Hz vblank
    and SDL sets a 1 ms timer resolution.
  - `7929767`: audio worker and XMA decoder at time-critical priority on
    PC, against drop-outs when the CPU is full.

### D. Settings (set on 2026-11-29, at the user's request)

The player's launcher settings before, in `build\launcher.ini`:
- custom 120 fps;
- V-Sync on;
- G-Sync / FreeSync mode (`frame_pacing_vrr`) off;
- display lock 1;
- adaptive pacing off;
- low-latency mode off;
- smoothing 6 ms.

The backup is in `build\backup_settings_20261129\`.

The measurements were taken on the player's 120 Hz TV, at 2160p with render scale 2,
from frame start to scanout (`tools/audiodiag/README.txt`):

| Setting | Frame start to scanout | Present interval sd |
|---|---|---|
| V-Sync | 18.5 ms | 0.10-0.14 ms |
| V-Sync + low-latency | 18.6 ms | 0.08 ms |
| G-Sync mode | about 8 ms | 0.09-0.11 ms |
| G-Sync mode + low-latency + adaptive, after the adaptive fix | about 8.3 ms | 0.09 ms |

The TV follows the 116 fps: it refreshes every 8.61 ms, so G-Sync is on in the driver.
The mode presents with V-Sync, so it cannot tear. The user had switched G-Sync off
earlier because of tearing; that was before the mode forced V-Sync and the 116 cap.

**Set:** G-Sync / FreeSync mode on, low-latency on and adaptive pacing on (both
launcher defaults; neutral at the cap). Everything else is unchanged.

**Later that evening:**
- With G-Sync the game now runs at 60 fps on this TV, not 116. The game simulates
  60 steps a second, and 116 fps made the camera jerk (see the status above).
- HDR is on, with paper white 200 and peak 800. The user set the peak.

The player's `launcher.ini` therefore has custom 120 fps, V-Sync on, G-Sync on, display
lock 1, low-latency on, adaptive on, smoothing 6, `hdr=true`, paper white 200, peak 800.

`build\nfsmw.toml` was unreadable: it was from 2026-10-03, with the unescaped paths of
defect A1, so the game dropped it at every start. It was rewritten valid, with the same
values and `frame_pacing_vrr = true`. The launcher passes everything on the command
line anyway.

The first race after every new build stutters for a few seconds while the shader
pipelines are built (measured: hitches up to 166 ms in the first 5 s of driving, none
in the next run).

## Projekt

- **Was:** Windows-Build von frankyfife/NFSMW-Recompiled_ff, statische Recompilation von Need for Speed Most Wanted (Xbox 360) auf dem ReXGlue SDK v0.10.0 (Xenia-basiert). Deutsche ISO.
- **Pfade:**
  - Fork: `D:\NFSMW\NFSMW-Recompiled_ff`
  - SDK: `D:\NFSMW\rexglue-sdk` (git-Clone, Stand v0.10.0, wird nur über Patch-Skripte verändert)
  - Spielordner zum Starten: `D:\NFSMW\NFSMW-Recompiled_ff\build\` mit `nfsmw.exe`, `NFS_Most_Wanted.exe` (Qt-Launcher), DLLs, `nfsmw.toml` und `logs\`
- **Git:**
  - Arbeits-Branch `windows-qt-launcher-and-fixes`. Es wird auf den Branch **und** auf `main` gepusht, das hat der Nutzer freigegeben.
  - Autor: `-c user.name=frankyfife -c user.email=16177808+frankyfife@users.noreply.github.com`
  - Die Commit-Nachricht endet mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Commit-Texte als Datei übergeben (`git commit -F datei`), weil PowerShell bei Anführungszeichen streikt.
  - Everything is pushed; `windows-qt-launcher-and-fixes` = `origin/main` (see `git log`). The cloud branches `claude/pending-emulation-elements-cc5040` and `claude/friendly-allen-gpkvzq` are merged.
  - Fork of madelrandel-blip/NFSMW-Recompiled, first fork commit 2026-09-29.

## Arbeitsweise und Wünsche des Nutzers

- Der Nutzer schreibt Deutsch, also auf Deutsch antworten. Log-Meldungen, ESC-Menü und `nfsmw.toml` sind **Englisch**, Code-Kommentare in den Patches Spanisch (Altbestand) oder Englisch.
- **Messen statt raten:** CapFrameX, eigener Profiler, Log-Statistiken.
- **Keine UAC-Elevation selbst auslösen.** Downloads nur nach ausdrücklicher Erlaubnis. CapFrameX ist erlaubt und liegt unter `D:\NFSMW\_tools\CapFrameX\Portable`, Aufnahmen in `...\Captures`.
- Der Nutzer testet am Fernseher (LG TV über HDMI, 5.1). Spielfenster nicht ungefragt öffnen, solange er spielt. Vorher Bescheid sagen, wenn ein Test mehrere Spielstarts braucht.
- Der Launcher (`NFS_Most_Wanted.exe`) lässt sich nur neu installieren, wenn er geschlossen ist.
- **Test runs must not use the player's saves.** The player's saves are in `Documents\nfsmw\<xuid>\454107D9\00000001\<profile>`. `tools/audiodiag/autonav.ps1` runs with `--user_data_root=%TEMP%\claude\nfsmw_testuser` (parameter `-UserData`), a copy of `Documents\nfsmw` made once at its first run (folders starting with `cache` or `_backup` left out), so key scripts that create or change a profile do not touch the player's. Other test starts should pass their own `--user_data_root` the same way; `tools/dev/menutest.ps1` does not yet (it starts with the player's saves), so give it `-Extra '--user_data_root=...'`.
- `autonav.ps1` starts `build\nfsmw.exe` directly, without `--native_renderer`; which renderer runs then depends on `build\nfsmw.toml` (the local one has `native_renderer = true` at the moment; the shipped `app/nfsmw.toml` does not set it). `-Extra '--native_renderer=false'` forces the GPU emulation. `-Record <mkv>` records the screen (ffmpeg ddagrab, NVENC) for `glitchscan.py` / `markscan.py`; `:<command>` steps type a line into the SDK console.

## Bauen und Einspielen

Die Hilfsskripte liegen in `tools/dev/`. Sie setzen `tools\_entorno_vs.bat` voraus (clang++ mit MSVC-ABI, Ninja Multi-Config).

- **SDK und Spiel normal:** `tools\dev\sdkbuild.bat` (SDK `--target install`, danach das Spiel).
- **SDK debug symbols:** since 2026-10-12 the normal Release build writes PDBs with line tables (`parche_ff.py`, SDK `CMakeLists.txt`), so `build\nfsmw_crash.log` and the profiler name the SDK's functions. `tools\dev\profbuild.bat` is no longer needed for that.
- **`tools\dev\sdkbuild.bat`:** its game step fails ("Could not read presets", it runs at the repository root); build the game with `tools\dev\gamebuild.bat` afterwards.
- **Einspielen:** `rexgpu-xenos.dll/.pdb` und `rexruntime.dll/.pdb` von dort nach `build\` kopieren. Nur wenn kein `nfsmw.exe` läuft.
- **After applying a new `parche_ff.py`:** rebuild the SDK **and** the game (`fpscr.h` is inline in the generated code, so an SDK-only build is not enough), then copy the new `nfsmw.exe`, `rexruntime.dll` and `rexgpu-xenos.dll` into `build\`.
- **Spiel-EXE:** `tools\dev\gamebuild.bat`, danach `app\out\build\win-amd64-release\nfsmw.exe` nach `build\` kopieren.
  - **Nicht** das Target `dist` verwenden, es löscht `build\logs`.
- **Launcher:** `launcher-windows\build.bat /silencioso`.

## Patch-System (wichtig)

- Das SDK wird nie direkt committet. Änderungen sind exakte Textersetzungen in `tools/parche_*.py`.
- `CONSTRUIR.bat` wendet sie in dieser Reihenfolge an: diagnostico, anillo, desatasco, presentador, gpu_fallback, restaurar, velocidad, backend, privilegios, **ff**.
- **`tools/parche_ff.py` wird generiert**, nicht von Hand gepflegt:
  1. SDK-Dateien im Arbeitsbaum ändern.
  2. Neue Dateien in die Liste `FICHEROS` in `tools/generar_parche_ff.py` eintragen. Ganz neue SDK-Dateien kommen nach `NUEVOS` beziehungsweise `tools/sdk_nuevos/`.
  3. `python tools/generar_parche_ff.py` ausführen.
  4. `python tools/dev/e2e_check.py` muss `clean rebuild matches working SDK: True` melden.
  5. Die Beschreibung im Kopf von `parche_ff.py` pflegen (Spanisch, mit MEDIDO-Werten), dann committen.
- **Rules for `parche_ff.py` (English):**
  - It is the tenth patch and runs last, after `parche_presentador` and the others. `generar_parche_ff.py` diffs the patched SDK against a baseline of SDK HEAD + the other nine patches, plus the new files in `tools/sdk_nuevos/` (e.g. `include/rex/graphics/frame_pacer.h`).
  - `python tools/dev/e2e_check.py` must print `clean rebuild matches working SDK: True` before a commit.
  - **Updating an SDK that has an older `parche_ff.py` applied:** first run that older version with `--revertir`, then apply the new one. Over the old one the new one stops with `[ERROR] El anclaje no aparece una sola vez` and writes none of its text replacements ("No se ha tocado nada"); only the new files from `tools/sdk_nuevos/` are already copied before that check.
  - After applying: rebuild SDK **and** game and copy `nfsmw.exe` and the two DLLs (see "Bauen und Einspielen").
- **Cvars:**
  - Cvars der GPU-DLL gehen als `--name=wert` auf die Kommandozeile oder in die `nfsmw.toml`. Toml-Werte für spät registrierte Cvars werden nachgereicht.
  - Der Launcher übergibt fast alles per Kommandozeile, und Kommandozeile schlägt toml.

## Was dieser Fork schon kann (alles committet, Stand 2026-11-10)

New since 2026-10-12 (English):

- **Fixes from the NFS Carbon recompilation** (cloud commit 2eecd3e; tested 8a14b7d; results in `CHANGELOG.md`):
  - Xenia Canary's XMA decoder fixes (`xma_canary_fixes`, on).
  - Interrupts without the global lock (`interrupt_global_lock = false`). Checked: all 428 interrupt-disabled places in the game are `lwarx`/`stwcx.` pairs, atomic without the lock.
  - Cvars survive the GPU plugin being loaded twice.
  - Cheaper write-watch faults (Linux).
  - The user played with all of them and noticed nothing wrong. One muted run missed 6 of 20 pause menu clicks with the XMA fixes on; not repeated.
- **`tools/direct_calls.py` and `NFSMW_THINLTO`** measured: no gain (361 / 363 / 365 fps driving). Both stay off.
- **Measuring uncapped:** pass `--vsync=false`, otherwise V-Sync caps at the display's 120 Hz.
- **Test saves:** Windows' temp cleanup empties `%TEMP%\claude\nfsmw_testuser` now and then (folders kept, files gone), and the game then crashes loading a profile. Since 2026-11-10 `autonav.ps1` copies the saves again when that happens.
- **Videos (2026-11-10):** the native renderer showed the movies frozen on
  their first picture; this is fixed. The player had `build\game_root\Movies`
  renamed to `Movies.bak`, which switched off the story movies too. It is
  `Movies` again since 2026-11-10, at the user's request. Test runs that
  should not show the intro can run from another game folder with
  `autonav.ps1 -GameRoot`. `D:\NFSMW\_test\game_root_movies` holds junctions
  to the same data. See "Videos" in `docs/NATIVE_RENDERER.md`.
- **`vpkuhus` probe (2026-11-10):** the four functions with the codegen bug
  were not called in menu, free roam, pause or the intro movies, so the fix
  is not urgent.
- **Deferred by the user:** the frames held back for a stride mismatch (about one per second with sparks and skid marks; see `docs/NATIVE_RENDERER.md`).

New since 2026-10-01 (English):

- **Native Direct3D 12 renderer** (`app/src/native`, details and status box in `docs/NATIVE_RENDERER.md`):
  - Records the game's D3D library calls on the game thread, draws on its own thread; the picture is shown through the emulator's `IssueSwap`.
  - The Qt launcher always passes `--native_renderer=true --gpu_backend=d3d12`. `nfsmw.exe` started directly (or through the C# fallback launcher) uses the GPU emulation, since the cvar `native_renderer` defaults to false (`app/src/native/parallel.cpp`) and the shipped `nfsmw.toml` does not set it.
  - It only takes over once the emulator's swap can open its frame (Direct3D 12, same GPU; `NfsmwNativeFrameShown`); otherwise the emulation keeps drawing.
  - The GPU emulation still reads the whole PM4 stream (registers, fences, `WAIT_REG_MEM`, interrupts, swaps, tile replays) but skips draws, resolves, ZPD sample counting (since 2026-10-03 also the host occlusion query chain), shader loads (deferred) and its own front buffer.
  - Pipelines cached in `native_pipelines.bin` next to the game (deleted by the dist packaging). Textures with all mip levels since 2026-10-02 (before only level 0), placed in 64 MB heaps, untiled by `native_renderer_texture_threads` workers (default 6): entering an area 76 ms -> 5.9 ms.
  - Settings: `native_renderer_scale` 1-4, `native_renderer_msaa`, `native_renderer_anisotropic`, `native_renderer_mipmaps` (0 game, 1 sharper, 2 off), `post_processing`, `car_lod_highest`, `fov_scale` (0.5-1.6), `freecam_fov` (10-150, default 71.5).
  - Measured uncapped in free roam, 2160p, render scale 2: 298-326 fps driving, about 366-376 standing; renderer thread 1.8-2.3 ms per frame. GPU thread busy 25.7 % -> 22.0 % after step 1 (2026-10-03). Earlier, on 2026-10-01 (uncapped free roam, before supersampling existed; separate runs measured the same way): emulation 148 fps, native 263-271.
- **Frame pacing** (SDK patches in `tools/parche_ff.py`): `frame_pacing_fps` (launcher: 30 / 60 / Unlimited / Custom 10-240), `guest_vblank_rate=1000`, pacing in VdSwap (60 fps: 49.8 -> 19.1 ms frame to screen), low-latency mode (6.0 -> 3.1 ms uncapped), adaptive pacing, smoothing, display lock, one present per game frame. V-Sync on by default since 2026-10-01. G-Sync / FreeSync mode `frame_pacing_vrr` (off by default): paces at min(target, floor(refresh - refresh^2/3600)) = 116 at 120 Hz, also at Unlimited, presented with V-Sync, no display lock; the launcher greys out V-Sync then.
- **Free camera and photo mode** (`docs/FREECAM.md`): F6 or L3 + R3 = the game's debug world camera, F8 (or Y with the free camera on) = photo mode, world paused. Fix 2026-10-02: frames without a simulation step showed the game's 71.5° instead of the zoom at 120 fps (double images; also `fov_scale` while driving).
- **Esc menu** (`app/src/nfsmw_menu.cpp`; controller: Back + Start), tabs VIDEO / GAME / SYSTEM / DEBUG. Changes are saved to `nfsmw.toml`, but the Qt launcher passes its own values on every start, so they win. "Restore defaults" resets only the menu's live settings (since 2026-10-02).
- **Qt launcher** (`launcher-windows/`, built by `launcher-windows\build.bat`; `CONSTRUIR.bat` falls back to the C# launcher `tools/lanzador` only when `launcher-windows\build.bat` fails, e.g. no Qt found): `launcher.ini` next to it, the game's log of a launcher start in `logs\launcher.log` (passed as `--log_file`), an ISO is extracted once (~7 GB) into `build\game_root_cache\<name>`, the game runs at HIGH priority and the launcher is minimized meanwhile. Tabs General and Advanced; it always passes `mnk_mode=true`, `readback_resolve=fast`, `gpu_backend=d3d12`, `native_renderer=true`, `resolution_scale=1`, `native_renderer_scale`, `guest_vblank_rate=1000`, `max_fps=0`, `swap_post_effect=none` (all as `--name=value`).
- **Keys:** Esc = settings menu, F6 = free camera, F8 = photo mode, F10 = frame time recording (CSV in `logs\frametimes`); SDK: F3 debug overlay, F4 settings overlay, the key left of 1 = console. Keyboard as controller (`mnk_mode`): see `src/input/mnk/mnk_input_driver.cpp` in the SDK.
- **Fixes vs the original:** 0xC000008F crash (fpscr), Black Edition byte 0x82A2CE06, German disc, cut/garbled sound effects after driving (XMA, 2f919cb), silent audio output when there is no audio device (e1edcc3), window larger than the screen at 225 % scaling cutting the HUD (df2f763), crash when the police car loads + `nfsmw_crash.log` (a397920), white flashes/stripes in the native renderer (099586c), occlusion query leak (63684bb).
- **More tools:** `tools/audiodiag/autonav.ps1` (scripted runs, own saves, `-Record`, console steps), `glitchscan.py`, `markscan.py`; `tools/replay`; `tools/renderprobe`; `tools/measure_frametimes.bat`; `tools/dev` (sdkbuild / gamebuild / replaybuild / e2e_check).

Older entries (German):

- **Bild und Pacing:**
  - Sonne hinter Gebäuden: ZPD-Occlusion als laufender Zähler.
  - Ein Present pro Frame: G-Sync ohne Tearing.
  - Pacing in VdSwap mit Low-Latency-Modus (ähnlich Reflex) und adaptivem Pacing.
  - Frametime-Aufnahme mit F10.
  - Texturen in D3D12-Heaps: keine Hänger mehr beim Erzeugen.
- **Grafik-Thread schneller** (alles per Profil gemessen; these speed up the GPU emulation path):
  - Hot Pages (`gpu_hot_pages`).
  - Register blockweise schreiben (`gpu_register_block_writes`).
  - Resolve-Rückkopie nur ≤ 64 KB (`readback_resolve_max_kb = 64` in der toml): spart 3,6 GB/s.
  - `clear_memory_page_state = false` (toml).
  - Ergebnis bei Ziel 120 fps in der Stadt: ~90 → 95–118 fps. Der Nutzer ist zufrieden, ein weiterer fps-Vergleich ist **nicht** gewünscht.
- **Launcher, Texte, Doku:**
  - Launcher-Tab „Advanced“ mit allen Schaltern.
  - Unlock-all-Schalter.
  - Englische Logs, Menüs und toml.
  - README mit Fork-Hinweis.
- **Werkzeuge:**
  - `tools/cpuprof/sampler.cpp`: Sampling-Profiler mit Aufrufstapeln für einen Thread, ohne Admin. Bauen mit `tools\dev\buildsampler.bat`, Aufruf: `sampler.exe nfsmw.exe "GPU Commands" 45 out.txt`.
  - `tools/analyze_frametimes.py`: CapFrameX-JSON, PresentMon-CSV, F10-CSV.

## OFFEN 1: Toneffekte nach dem Fahren verzerrt oder abgehackt (fixed in 2f919cb)

> **Fixed in 2f919cb (2026-10-01).** Cause (header of `tools/parche_ff.py`, `src/audio/xma_context.cpp`): the game reuses its 256 XMA contexts round robin and starts a sound before giving it input buffers; that pass writes nothing and invalidates the output, and the game read blocks the decoder had not written yet. The first time round they were zeros, after the pool wrapped they were the previous sound (engine) in front of the menu clicks. Now the output buffer of a new stream (first pass after the context's clear) starts silent. Measured: 20 of 20 clicks clean, 45 ms, after the wrap. Everything below is kept as history; the "Verdacht" and "Nächster Schritt" parts are obsolete. Details: `tools/audiodiag/README.txt`.

**Symptom laut Nutzer:**
- Direkt nach Spielstart klingt alles normal.
- Nach ein paar Metern Fahrt klingen Menü-Klicks im Pausenmenü (Icons wechseln) verkürzt oder abgehackt, Polizeifunk teils „distorted“.
- Gleich bei 60 und 120 fps, auch mit allen Performance-Schaltern aus. Low Latency und Adaptive sind ebenfalls ausgeschlossen.

**Reproduziert, stumm und automatisch** (Details und Tastenskripte in `tools/audiodiag/README.txt`):

```powershell
# Pausenmenü 2x, 20 s Gas, Pausenmenü 2x; Ton landet in %TEMP%\claude\audio_drv1.raw(.ts)
$pm = 'E@2500,J@1500,H@1500,J@1500,H@1500,B@3000'
tools\audiodiag\autonav.ps1 -Name drv1 -Keys ("E*10,S@3000,W*8,S*2@2500,W*4,S@2500,H@1000,S@3000,W*30,$pm,$pm,G*20,W*2,$pm,$pm,P")
python tools\audiodiag\clicks.py drv1      # Länge und Ende jedes Klicks
python tools\audiodiag\envelope.py drv1 <Tastenindex> 220
```

- Die Skripte erwarten `%TEMP%\claude\` als Arbeitsordner. `autonav.ps1` startet `build\nfsmw.exe` mit `--audio_mute=true --audio_dump_file=...`.
- Tastenbelegung im Skript: E = Start/Enter, S = A/Leertaste, B = B/Backspace, H/J = Stick links/rechts, G*n = n Sekunden Gas (Taste O), P = Screenshot.

**Messergebnisse:**
- **Vor der Fahrt:** Jeder Pausenmenü-Klick ist sauber, 40 XMA-Blöcke ≈ 53 ms, ~45 ms hörbar, natürliches Ausklingen.
- **Nach 20 s Gas:**
  - Vor fast jedem Klick spielt ein **~55 ms langes Fragment**: ~83 Hz, Spitzen exakt bei ±0,0240 abgeschnitten (übersteuert, flache Dächer), vorne links und hinten links.
  - Dann folgt harte Stille, dann der saubere Klick.
  - Ein Klick fehlte ganz.
- **XMA-Kontexte:** Das Spiel reserviert beim Start 256 Kontexte und nutzt pro Ton reihum einen frischen. Im Menü sind das ~20 Kontexte pro 10 s, beim Fahren bis zu 237. Der Pool läuft also durch, und Menü-Klicks landen danach auf Kontexten, auf denen vorher Fahrgeräusche liefen.
- **Ausgeschlossen:**
  - Unterläufe am Ausgabegerät (`[audio]`).
  - Langsame Guest-Callbacks (< 0,5 ms).
  - Wartezeiten auf den globalen Lock.
  - XMA-Decoderfehler.
  - Übersteuerung in der Ausgabestufe (Gain 1,0; Spielausgabe < 0,47).
  - Hängender Fehlerstatus 4 (tritt nie auf).
  - Voller Ausgabering, der als leer gilt (ein Block frei lassen ändert nichts).

**Verdacht:** Beim Wiederverwenden eines Kontexts bleibt Zustand vom vorherigen Ton übrig: Format, Decoder oder Ausgabe-Offsets. Der Klick wird dann zuerst falsch dekodiert ausgegeben, danach noch einmal richtig. Relevanter Code:
- `rexglue-sdk/src/audio/xma_context.cpp`: `Work`, `Decode`, `Consume`, `ClearLocked`, `ResetDecoderState`, `PrepareDecoder` (Codec-Neustart über `sample_rate = 0`) und die Verzögerung um einen Frame über `carry_frame_`.
- `src/audio/xma_decoder.cpp`: `WriteRegister` mit Kick, Lock und Clear. Kicks werden dort direkt dekodiert.

**Nächster Schritt:**
- Für Kontexte, die schon einmal benutzt wurden, die ersten Kicks nach `Clear` loggen:
  - `sample_rate` und `is_stereo` alt und neu
  - ob `PrepareDecoder` den Codec neu öffnet
  - Ein- und Ausgabe-Offsets vor und nach `Work`
  - `carry_valid_`
  - Spitzenwert des ersten dekodierten Frames
- Dann mit `drv1` testen. Hilfreich ist auch, die dekodierte Ausgabe pro Kontext in eine Datei zu schreiben, um das Fragment einem Kontext zuzuordnen.

**Diagnose, die schon im SDK-Patch steckt** (bleibt vorerst drin):
- `[audio]` meldet sich nur bei Problemen.
- `[xma]` schreibt alle 10 s eine Zeile: Kontexte mit `id:kicks/blocks/clears`.
- Cvar `audio_dump_file` speichert die Rohdaten (6 × 256 Big-Endian-Floats pro Frame) plus `.ts` mit dem QPC-Zeitstempel jedes Frames.

## Next for the native renderer (proposed)

From "Order proposed" in `docs/NATIVE_RENDERER.md` (step 1 is done and measured):

0. **SDK fixes worth porting** from rexglue-sdk `development` (checked 2026-10-18), not done yet:
   - `6319e23`: `vpkuhus`/`vpkuwus` corrupt the source when vD aliases it. This hits 5 sites in 4 game functions (`sub_8276D2D8`, `sub_8276D520`, `sub_8276D7A8`, `sub_8276DB80`). Fixing them needs a codegen run.
   - `bd833a2`: fences for `sync`/`eieio`. The game has 20 `sync` and 17 `eieio`; today they emit nothing, not even a compiler barrier.
   - `0c7b01a`: leaked kernel objects.
   - `ee20900`: XAM content results compared wrongly.
   - `01ac2a3`: saves truncated instead of deleted on overwrite.
   - The original project (madelrandel-blip) has nothing relevant: an Android port and Vulkan tuning.
1. Diagnostics for the fences: which, how many per frame, who waits and how long.
2. Native fences and read pointer with a time-out fallback; then try `native_renderer_copy_draw_data` and `native_renderer_bound_lead` off.
3. Only then option A (direct submission, bypassing PM4).

## OFFEN 2: kleinere Punkte

- **Unlock-all** (Byte 0x82A2CE00 = 1, im Log bestätigt): Laut Nutzer sind im Tuning-Shop und Autohaus trotzdem keine Teile oder Autos frei. Ungeklärt, vermutlich bauen die Frontend-Listen aus dem Profil oder Spielstand auf.
- **Launcher:** Der aktuelle Build ist installiert.
- **`nfsmw.toml`:** Die Quelle ist `app/nfsmw.toml`. `build\nfsmw.toml` ist zurzeit (2026-10-03) keine Kopie davon, sondern eine vom ESC-Menü oder vom F4-Overlay gespeicherte Fassung (`rex::cvar::SaveConfig`, `# Auto-generated cvar configuration`, 18 Zeilen mit Werten eines Launcher-Starts wie `native_renderer = true`, `frame_pacing_fps = 120`, `log_guest_fps = true`; ohne `readback_resolve_max_kb` und `clear_memory_page_state`).
