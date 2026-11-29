/**
 * @file        rex/graphics/frame_pacer.h
 * @brief       PARCHE LOCAL - ritmo de fotogramas (frame_pacing_fps).
 *
 * Lo usan dos sitios, segun frame_pacing_at_guest:
 *  - VdSwap (kernel, hilo del juego): el juego espera su turno al entregar el
 *    fotograma, como en la Xbox, y no puede adelantarse. Es lo que se usa.
 *  - XE_SWAP (procesador de comandos): la version anterior. El juego se
 *    adelantaba y el anillo guardaba ~3 fotogramas: MEDIDO 49,8 ms desde el
 *    VdSwap hasta la salida, de los que la espera del ritmo eran 14,8.
 *
 * Solo cabecera: el estado vive en variables estaticas de la funcion inline,
 * una copia por DLL, y en cada momento solo la usa uno de los dos sitios.
 */
#pragma once

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>

#include <rex/chrono/clock.h>
#include <rex/cvar.h>
#include <rex/logging.h>
#include <rex/thread.h>

#if defined(_WIN32)
#include <windows.h>
#include <dwmapi.h>  // solo el tipo DWM_TIMING_INFO; la funcion se busca en tiempo de ejecucion
#endif

namespace rex::graphics {

struct FramePacerTiming {
  double late_ms = 0.0;    // cuanto llego tarde el fotograma a su turno
  double sleep_ms = 0.0;   // cuanto se espero
  double over_ms = 0.0;    // cuanto se paso el Sleep
  double period_ms = 0.0;  // periodo usado
  bool reset = false;      // el reloj se reengancho (carga, pausa)
};

// Un fotograma cada 1/fps segundos, contando desde el turno PREVISTO y no desde
// el real, para que un retraso suelto no desplace a todos los demas.
//
// display_lock: el periodo es un multiplo exacto del refresco real que da el
// compositor (DwmGetCompositionTimingInfo, en unidades de QPC como nuestro
// reloj) y la fase queda phase_percent de refresco despues de un vblank. Hace
// falta con vsync: un monitor "de 120 Hz" midio 120,2429 Hz y con un reloj
// propio de 60,000 fps habia un tiron cada 8,3 s. Sin vsync y con
// G-Sync/FreeSync NO: el "vblank" del compositor es nuestro propio present y
// recolocar la fase sobre el desplazaba el reloj hasta medio refresco.
// The display's refresh rate in Hz as its mode sets it (G-Sync / FreeSync
// do not change that; DWM's composition timing follows our own presents
// with variable refresh, so it cannot be used to stay under the refresh).
// The monitor of this process's foreground window, else the primary one;
// looked up again every 2 s (a window moved to another monitor). 0 unknown.
inline double NominalRefreshHz() {
#if defined(_WIN32)
  static double hz = 0.0;
  static uint64_t next_query = 0;
  const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();
  const uint64_t now = rex::chrono::Clock::QueryHostTickCount();
  if (now >= next_query) {
    next_query = now + freq * 2;
    HMONITOR monitor = nullptr;
    const HWND foreground = GetForegroundWindow();
    DWORD process = 0;
    if (foreground && GetWindowThreadProcessId(foreground, &process) &&
        process == GetCurrentProcessId()) {
      monitor = MonitorFromWindow(foreground, MONITOR_DEFAULTTONEAREST);
    }
    if (monitor || hz == 0.0) {
      MONITORINFOEXW info = {};
      info.cbSize = sizeof(info);
      const wchar_t* device =
          monitor && GetMonitorInfoW(monitor, &info) ? info.szDevice : nullptr;
      DEVMODEW mode = {};
      mode.dmSize = sizeof(mode);
      if (EnumDisplaySettingsW(device, ENUM_CURRENT_SETTINGS, &mode) &&
          mode.dmDisplayFrequency > 1) {
        if (double(mode.dmDisplayFrequency) != hz) {
          REXLOG_INFO("[pacing] display mode refresh {} Hz", mode.dmDisplayFrequency);
        }
        hz = double(mode.dmDisplayFrequency);
      }
    }
  }
  return hz;
#else
  return 0.0;
#endif
}

// G-Sync / FreeSync (frame_pacing_vrr): the highest frame rate that stays
// inside the variable refresh range with some margin, refresh - refresh^2 /
// 3600 (116 at 120 Hz, 138 at 144, 59 at 60). Above the refresh rate the
// display cannot follow: frames tear (V-Sync off) or wait in the swap chain
// for a refresh (V-Sync on, a refresh more latency). 0 unknown.
inline double VrrCapFps() {
  const double hz = NominalRefreshHz();
  return hz > 0.0 ? std::floor(hz - hz * hz / 3600.0) : 0.0;
}

// The rate to pace at: the target, under the VRR cap with frame_pacing_vrr
// (also with no target: "unlimited" then means as fast as the display shows).
inline double PacingFps(int32_t target_fps, bool vrr) {
  double fps = target_fps > 0 ? double(target_fps) : 0.0;
  if (vrr) {
    const double cap = VrrCapFps();
    if (cap > 0.0 && (fps <= 0.0 || fps > cap)) {
      fps = cap;
    }
    // frame_pacing_vrr_multiple (the game's own simulation rate): a multiple
    // of it, so every simulation step stays on screen equally long. A game
    // stepping every 1/60 s at 116 fps showed 4 steps a second for one frame
    // and the rest for two: a jerk in the motion (MEASURED 2026-11-29, NFSMW).
    // With variable refresh any rate shows evenly; at 120 Hz that is 60.
    static const bool multiple_cvar =
        rex::cvar::GetFlagInfo("frame_pacing_vrr_multiple") != nullptr;
    const int32_t multiple =
        multiple_cvar ? rex::cvar::Query<int32_t>("frame_pacing_vrr_multiple") : 0;
    if (multiple > 0 && fps >= double(multiple)) {
      fps = std::floor(fps / double(multiple) + 1e-6) * double(multiple);
    }
  }
  return fps;
}

// frame_pacing_vrr is the GPU plugin's (another DLL): asked by name.
inline bool VrrMode() {
  static const bool exists = rex::cvar::GetFlagInfo("frame_pacing_vrr") != nullptr;
  return exists && rex::cvar::Query<bool>("frame_pacing_vrr");
}

// The latest vblank a presented frame was scanned out on (the swap chain's
// frame statistics, SyncQPCTime, in host ticks), set by the D3D12 presenter;
// 0 unknown. Same DLL as VdSwap (rexruntime), so the same variable. The
// display lock anchors its phase on it: the compositor's qpcVBlank was 2.5 ms
// (30 % of the refresh) off the real scanout in one start of three, MEASURED
// 2026-11-29 against the frame statistics, the same in every other start.
inline std::atomic<uint64_t>& ScanoutVblankTicks() {
  static std::atomic<uint64_t> ticks{0};
  return ticks;
}

// fps is a double so the adaptive pacing (VdSwap) can ask for, say, 83.4.
// lead_ticks (display lock only): the frames start this long before the phase
// point, so that what lands there is the finished frame and not its start
// (frame_pacing_after_swap).
inline FramePacerTiming PaceFrame(double fps, bool display_lock, int32_t phase_percent,
                                  uint64_t lead_ticks = 0) {
  FramePacerTiming t;
  if (!(fps > 0.0)) {
    return t;
  }
  static uint64_t next_flip = 0;
  static uint32_t flips_since_sync = 0;
  const uint64_t freq = rex::chrono::Clock::QueryHostTickFrequency();
  uint64_t period = uint64_t(double(freq) / fps);
  const uint64_t now = rex::chrono::Clock::QueryHostTickCount();
#if defined(_WIN32)
  using DwmTimingFn = HRESULT(WINAPI*)(HWND, DWM_TIMING_INFO*);
  static DwmTimingFn dwm_timing = [] {
    HMODULE dwm = LoadLibraryW(L"dwmapi.dll");
    auto fn = dwm ? reinterpret_cast<DwmTimingFn>(
                        GetProcAddress(dwm, "DwmGetCompositionTimingInfo"))
                  : nullptr;
    if (!fn) {
      REXLOG_WARN("[pacing] no DwmGetCompositionTimingInfo: pacing with our own clock");
    }
    return fn;
  }();
  static uint64_t refresh = 0, vblank = 0;
  if (!display_lock) {
    refresh = 0;  // reloj propio; al volver el enganche se vuelve a medir
  } else if (dwm_timing && (refresh == 0 || ++flips_since_sync >= 60)) {
    flips_since_sync = 0;
    DWM_TIMING_INFO ti = {};
    ti.cbSize = sizeof(ti);
    const HRESULT hr = dwm_timing(nullptr, &ti);
    // Se apunta cada vez que el refresco cambia mas de un 0,05 %.
    if (SUCCEEDED(hr) && ti.qpcRefreshPeriod > 0 &&
        (refresh == 0 ||
         std::abs(double(ti.qpcRefreshPeriod) - double(refresh)) > double(refresh) * 0.0005)) {
      REXLOG_INFO("[pacing] display refresh {:.4f} Hz",
                  double(freq) / double(ti.qpcRefreshPeriod));
    }
    if (SUCCEEDED(hr) && ti.qpcRefreshPeriod > 0) {
      refresh = ti.qpcRefreshPeriod;
      vblank = ti.qpcVBlank;
    }
  }
  if (refresh > 0) {
    // Whole refreshes, rounded up (2 % tolerance): rounded to the nearest,
    // an adaptive 80-119 fps became 120 at 120 Hz, which the scene could not
    // hold, so it alternated 8.3 / 16.7 ms (2026-11-29 review).
    const uint64_t refreshes = std::max<uint64_t>(
        1, uint64_t(std::ceil(double(period) / double(refresh) - 0.02)));
    period = refreshes * refresh;
    // The scanout's own vblank when the presenter has one from the last
    // second, else the compositor's.
    uint64_t anchor = vblank;
    const uint64_t scanout = ScanoutVblankTicks().load(std::memory_order_relaxed);
    if (scanout && now > scanout && now - scanout < freq) {
      anchor = scanout;
      // Logged when it changes by more than 0,5 ms, at most every 10 s.
      int64_t offset = int64_t((scanout + refresh - vblank % refresh) % refresh);
      if (offset > int64_t(refresh / 2)) {
        offset -= int64_t(refresh);
      }
      const double offset_ms = double(offset) * 1000.0 / double(freq);
      static double logged_offset_ms = 1e9;
      static uint64_t next_log = 0;
      if (now >= next_log && std::abs(offset_ms - logged_offset_ms) > 0.5) {
        REXLOG_INFO("[pacing] scanout vblank {:+.2f} ms off the compositor's: locked to the "
                    "scanout",
                    offset_ms);
        logged_offset_ms = offset_ms;
        next_log = now + freq * 10;
      }
    }
    if (next_flip) {
      // Recolocar la fase: vblank + n refrescos + phase_percent de refresco.
      const int64_t phase = int64_t(anchor) + int64_t(refresh * uint64_t(phase_percent) / 100) -
                            int64_t(lead_ticks % refresh);
      const int64_t n =
          int64_t(std::llround(double(int64_t(next_flip) - phase) / double(refresh)));
      next_flip = uint64_t(phase + n * int64_t(refresh));
    }
  }
#endif
  t.period_ms = double(period) * 1000.0 / double(freq);
  if (next_flip && now > next_flip) {
    t.late_ms = double(now - next_flip) * 1000.0 / double(freq);
    // Without the display lock (G-Sync / FreeSync, or no V-Sync) a late frame
    // starts the clock again from now: counted from the missed slot, the next
    // interval came out shorter by the lateness, under the panel's minimum at
    // the G-Sync cap, so it waited a whole refresh for V-Sync (2026-11-29
    // review). With the lock the slots stay on the display's grid.
    if (!display_lock) {
      next_flip = now;
    }
  }
  // Si vamos mas de un periodo tarde (carga, pausa), se reengancha el reloj.
  if (!next_flip || now > next_flip + period) {
    t.reset = next_flip != 0;
    next_flip = now;
  }
  if (now < next_flip) {
    const uint64_t target = next_flip;
    const double left_ms = double(target - now) * 1000.0 / double(freq);
    t.sleep_ms = left_ms;
    // Sleep most of it, then spin without giving the core away: SwitchToThread
    // could hand the rest of a time slice to the renderer's or the texture
    // threads, and that overshoot was never measured (2026-11-29 review).
    if (left_ms > 1.5) {
      rex::thread::Sleep(std::chrono::milliseconds(int(left_ms - 1.0)));
    }
    uint64_t woke = rex::chrono::Clock::QueryHostTickCount();
    while (woke < target) {
#if defined(_WIN32)
      YieldProcessor();
#else
      rex::thread::MaybeYield();
#endif
      woke = rex::chrono::Clock::QueryHostTickCount();
    }
    // How far past its slot the frame was let go (the Sleep and the spin).
    t.over_ms = double(woke - target) * 1000.0 / double(freq);
  }
  next_flip += period;
  return t;
}

}  // namespace rex::graphics
