Audio diagnostics (sound effects that sound cut short), solved 2026-10-01

Tools
- [audio] and [xma] lines in the log (see tools/parche_ff.py). [xma] lists
  every XMA context used in the last 10 s as id:kicks/blocks/clears.
- --audio_dump_file=<f>: raw dump of every frame the game submits (6 x 256
  big-endian floats, channel after channel) plus <f>.ts with the QPC time of
  each frame. Written before audio_mute, so tests can run silent.
- autonav.ps1: starts build\nfsmw.exe muted with the dump, plays a key script
  and logs the QPC time of every key press (nav_<name>_keys.txt).
  Keys: E=Start(Enter) S=A(Space) B=B(Backspace) H/J=stick left/right
  W*n=wait n s, P=screenshot, G*n=gas held n s (O key), <key>*<count>@<gap ms>.
  -Windowed for a window (default fullscreen), -Fps 0 for no frame limit.
  Cold start to the hideout menu:   E*10,S@3000,W*8,S*2@2500,W*4
  ... then into free roam:          S@2500,H@1000,S@3000,W*30
  ... pause menu, icons, close:     E@2500,J@1500,H@1500,B@4000
- clicks.py <name>: per icon press, how long the sound lasts and how loud it
  is when it ends. envelope.py <name> <press indices>: 5 ms envelope per
  channel. press_sfx.py / audio_events.py: first attempts, drowned by music.

Findings (2026-09-30, all muted, dump + [xma])
- Host output never runs dry, guest audio callbacks take < 0.5 ms, no XMA
  decoder errors, no clipping (game output peaks < 0.47, output gain 1.0).
- The game takes a fresh XMA context per sound, round robin over its 256.
  A pause menu icon click is 13 kicks / 40 output blocks every time, the 4th
  pause menu exactly like the 1st: 40 blocks of 16-bit stereo = 2560 samples
  = 53 ms, and the dump shows 45 ms of it above the floor, same for all 16
  clicks. The decoder does not cut these clicks.
- In the pause menu everything else is paused: the output between clicks is
  digital silence (0.0000). TVs and receivers on HDMI often mute on digital
  silence and need tens of ms to open again, which eats short sounds.
- Disproved: stale XMA error_status 4 (never happens), full output ring
  looking empty (keeping one block free changes nothing).

Cause and fix (2026-10-01)
- Reproduction: free roam, pause menu clicks, then 3 x 25 s gas with pause
  menus in between (the game takes contexts round robin; driving wraps the
  pool of 256). Clicks after the wrap: 100-110 ms instead of 45 ms with a
  fragment before them, some missing.
  Keys: E*10,S@3000,W*8,S*2@2500,W*4,S@2500,H@1000,S@3000,W*30,$pm,
        G*25,W*2,$pm,G*25,W*2,$pm,G*25,W*2,$pm,$pm   ($pm = E@2500,J@1500,
        H@1500,J@1500,H@1500,B@4000), then clicks.py.
- The game kicks a new sound before its input buffers are set. That pass
  writes nothing and leaves read == write, and the decoder clears
  output_buffer_valid; the game takes that for a full buffer and reads
  blocks the decoder has not written yet (read pointer ahead of the write
  pointer for the whole sound). Without that invalidation the game never
  starts the sound, so it stays. On a context's first use those blocks are
  zero; after the wrap they held the previous sound (engine noise).
- Fix (SDK, src/audio/xma_context.cpp, tools/parche_ff.py): the output
  buffer of a new stream (first pass after the context's clear) is zeroed.
  Measured: all 20 clicks 45 ms and clean in two runs with the pool wrapped.
- autonav.ps1 in the repo had lost the G (gas) command: the car never moved
  and the pool never wrapped, so the bug did not show.

Frame pacing measurements (2026-11-29)
- Record: autonav.ps1 -Fps 120 -GameRoot D:\NFSMW\_test\game_root_nomovies
  -Keys 'E*10,S@3000,W*8,S*2@2500,W*4,S@2500,H@1000,S@3000,W*6,G+a*30'
  -Extra (<the player's --frame_pacing_* flags> + '--frame_times_recording=true',
  '--frame_times_dir=<dir>'). The last 30 s are a drive in circles.
- frametimes_repeats.py <csv> 25: refreshes that repeated a frame and
  Present -> scanout (swap chain frame statistics). frametimes_phase.py <csv>
  25: where in the refresh Present returns (about 95 % = a frame stuck in the
  queue). frametimes_vrr.py <csv> 25: present interval spread with G-Sync.
- Frame start -> scanout = [latency] "frame start -> output" + [present]
  "image -> Present" + Present -> scanout.
- Compare only the same scene: check the draw count in the "[native
  renderer] 10 s" lines (over 1000 = driving). One run of 652 fps "uncapped"
  was the menu, because another program's error dialog had taken the focus and
  the keys went there.
- Screen recordings (-Record, ddagrab) keep only about 48 distinct frames per
  second at 120 Hz: no use for 120 Hz pacing, fine for videos at 60.
- sampler.exe nfsmw.exe "Main XThread" 15 <out.txt> (built from
  tools\cpuprof\sampler.cpp; a build from 2026-10-01 is in %TEMP%\claude)
  profiles one thread: the game thread is "Main XThread", the GPU thread "GPU
  Commands". sampler.exe nfsmw.exe ? 0 lists the thread names.
