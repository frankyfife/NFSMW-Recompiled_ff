// Crash report for host crashes (Windows): the exception and a symbolized
// stack of the crashing thread go to nfsmw_crash.log next to the executable
// (the PDBs next to the executables give the names). Covers unhandled
// exceptions, abort() and std::terminate; a __fastfail does not reach it.
//
// The report is written by a thread of its own while the crashing thread
// waits (2026-11-29 review): after a stack overflow the crashing thread has no
// stack left for dbghelp, and a fault inside the report (heap corruption,
// fopen, dbghelp) re-entered the filter and locked the report mutex a second
// time on the same thread, so the process hung instead of exiting.

#if defined(_WIN32)

#include <windows.h>
#include <dbghelp.h>

#include <atomic>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <exception>

#pragma comment(lib, "dbghelp.lib")

namespace {

// One report at a time; the thread writing it, so a fault inside the report
// is recognized and not reported again.
CRITICAL_SECTION g_lock;
std::atomic<DWORD> g_writer_thread{0};

struct Job {
  const char* what;
  EXCEPTION_RECORD record;
  bool has_record;
  CONTEXT context;
  HANDLE thread;  // the crashing thread, duplicated (it waits meanwhile)
  DWORD thread_id;
};

void LogPath(char* path, size_t size) {
  DWORD n = GetModuleFileNameA(nullptr, path, DWORD(size));
  if (n == 0 || n >= size) {
    strcpy_s(path, size, "nfsmw_crash.log");
    return;
  }
  char* slash = strrchr(path, '\\');
  if (slash) {
    slash[1] = '\0';
  } else {
    path[0] = '\0';
  }
  strcat_s(path, size, "nfsmw_crash.log");
}

void WriteStack(FILE* out, HANDLE thread, CONTEXT context) {
  HANDLE process = GetCurrentProcess();
  static bool initialized = false;
  if (!initialized) {
    initialized = true;
    SymSetOptions(SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS | SYMOPT_LOAD_LINES);
    SymInitialize(process, nullptr, TRUE);
  }
  STACKFRAME64 frame = {};
  frame.AddrPC.Offset = context.Rip;
  frame.AddrPC.Mode = AddrModeFlat;
  frame.AddrFrame.Offset = context.Rbp;
  frame.AddrFrame.Mode = AddrModeFlat;
  frame.AddrStack.Offset = context.Rsp;
  frame.AddrStack.Mode = AddrModeFlat;
  for (int i = 0; i < 48; ++i) {
    if (!StackWalk64(IMAGE_FILE_MACHINE_AMD64, process, thread, &frame, &context, nullptr,
                     SymFunctionTableAccess64, SymGetModuleBase64, nullptr) ||
        !frame.AddrPC.Offset) {
      break;
    }
    const DWORD64 address = frame.AddrPC.Offset;
    char module_name[MAX_PATH] = "?";
    const DWORD64 module_base = SymGetModuleBase64(process, address);
    if (module_base) {
      GetModuleFileNameA(HMODULE(module_base), module_name, MAX_PATH);
    }
    const char* short_name = strrchr(module_name, '\\');
    short_name = short_name ? short_name + 1 : module_name;
    alignas(SYMBOL_INFO) char buffer[sizeof(SYMBOL_INFO) + 512] = {};
    SYMBOL_INFO* symbol = reinterpret_cast<SYMBOL_INFO*>(buffer);
    symbol->SizeOfStruct = sizeof(SYMBOL_INFO);
    symbol->MaxNameLen = 511;
    DWORD64 displacement = 0;
    IMAGEHLP_LINE64 line = {sizeof(IMAGEHLP_LINE64)};
    DWORD line_displacement = 0;
    const bool has_symbol = SymFromAddr(process, address, &displacement, symbol);
    const bool has_line = SymGetLineFromAddr64(process, address, &line_displacement, &line);
    fprintf(out, "  #%02d %s+0x%llx %s+0x%llx", i, short_name,
            (unsigned long long)(address - module_base), has_symbol ? symbol->Name : "?",
            (unsigned long long)displacement);
    if (has_line) {
      fprintf(out, " (%s:%lu)", line.FileName, line.LineNumber);
    }
    fprintf(out, "\n");
  }
}

DWORD WINAPI WriteReport(void* parameter) {
  Job& job = *static_cast<Job*>(parameter);
  g_writer_thread.store(GetCurrentThreadId());
  char path[MAX_PATH];
  LogPath(path, sizeof(path));
  FILE* out = nullptr;
  if (fopen_s(&out, path, "a") != 0 || !out) {
    return 0;
  }
  SYSTEMTIME time;
  GetLocalTime(&time);
  fprintf(out, "%04u-%02u-%02u %02u:%02u:%02u thread %lu: %s", time.wYear, time.wMonth, time.wDay,
          time.wHour, time.wMinute, time.wSecond, job.thread_id, job.what);
  if (job.has_record) {
    fprintf(out, " code 0x%08lx at %p", job.record.ExceptionCode, job.record.ExceptionAddress);
    if (job.record.ExceptionCode == EXCEPTION_ACCESS_VIOLATION &&
        job.record.NumberParameters >= 2) {
      fprintf(out, " (%s 0x%llx)", job.record.ExceptionInformation[0] ? "write" : "read",
              (unsigned long long)job.record.ExceptionInformation[1]);
    }
  }
  fprintf(out, "\n");
  fflush(out);
  WriteStack(out, job.thread, job.context);
  fclose(out);
  return 0;
}

void Report(const char* what, const EXCEPTION_RECORD* record, const CONTEXT& context) {
  // A fault while writing a report: leave it to the default handling.
  if (g_writer_thread.load() == GetCurrentThreadId()) {
    return;
  }
  EnterCriticalSection(&g_lock);
  // Static: the crashing thread's stack may be nearly exhausted.
  static Job job;
  job.what = what;
  job.has_record = record != nullptr;
  if (record) {
    job.record = *record;
  }
  job.context = context;
  job.thread_id = GetCurrentThreadId();
  job.thread = nullptr;
  DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &job.thread, 0,
                  FALSE, DUPLICATE_SAME_ACCESS);
  HANDLE writer = CreateThread(nullptr, 1024 * 1024, WriteReport, &job, 0, nullptr);
  if (writer) {
    WaitForSingleObject(writer, 15000);
    CloseHandle(writer);
  }
  if (job.thread) {
    CloseHandle(job.thread);
  }
  g_writer_thread.store(0);
  LeaveCriticalSection(&g_lock);
}

void ReportHere(const char* what) {
  CONTEXT context;
  RtlCaptureContext(&context);
  Report(what, nullptr, context);
}

LONG WINAPI UnhandledFilter(EXCEPTION_POINTERS* info) {
  Report("unhandled exception", info->ExceptionRecord, *info->ContextRecord);
  return EXCEPTION_CONTINUE_SEARCH;
}

struct Install {
  Install() {
    InitializeCriticalSection(&g_lock);
    // Some stack for the filter itself after a stack overflow.
    ULONG guarantee = 64 * 1024;
    SetThreadStackGuarantee(&guarantee);
    SetUnhandledExceptionFilter(UnhandledFilter);
    std::signal(SIGABRT, [](int) { ReportHere("abort"); });
    std::set_terminate([] {
      ReportHere("std::terminate");
      std::abort();
    });
  }
} g_install;

}  // namespace

#endif
