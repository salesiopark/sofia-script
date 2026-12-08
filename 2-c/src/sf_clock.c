/* The clocks of os (표준함수모듈 7), the platform's own:
   - sf_monotonic, for os.monotonic: a clock that never goes back. C11 has none (TIME_MONOTONIC is C23); the
     last way, the calendar clock, is only for a platform with neither.
   - sf_cputime, for os.clock: the CPU time of the process, as Python's time.process_time (user and system
     time; waiting for input does not count). C's clock() is that on POSIX, but the time since the start
     on Windows. */
#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L     /* clock_gettime */
#endif

#include "sf_core.h"

#if !SF_NO_OS                                  /* only os uses these clocks */
#include <time.h>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

double sf_monotonic(void) {
    LARGE_INTEGER count, freq;
    QueryPerformanceCounter(&count);
    QueryPerformanceFrequency(&freq);
    return (double)count.QuadPart / (double)freq.QuadPart;
}

double sf_cputime(void) {
    FILETIME created, ended, kernel, user;
    ULARGE_INTEGER k, u;
    if (!GetProcessTimes(GetCurrentProcess(), &created, &ended, &kernel, &user))
        return (double)clock() / CLOCKS_PER_SEC;
    k.LowPart = kernel.dwLowDateTime;
    k.HighPart = kernel.dwHighDateTime;
    u.LowPart = user.dwLowDateTime;
    u.HighPart = user.dwHighDateTime;
    return (double)(k.QuadPart + u.QuadPart) * 1e-7;   /* 100-nanosecond units */
}
#elif defined(CLOCK_MONOTONIC)
double sf_monotonic(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}
#elif defined(TIME_MONOTONIC)
double sf_monotonic(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_MONOTONIC);
    return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}
#else
double sf_monotonic(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}
#endif

#if !defined(_WIN32)
double sf_cputime(void) {
#if defined(CLOCK_PROCESS_CPUTIME_ID)
    struct timespec ts;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &ts) == 0)
        return (double)ts.tv_sec + ts.tv_nsec / 1e9;
#endif
    return (double)clock() / CLOCKS_PER_SEC;
}
#endif

int sf_localtime(int64_t t, void *out) {
    /* the local time of t into a struct tm; 0 when the platform cannot say. The forms with the caller's
       buffer where there are any: localtime() has one buffer for every thread of the host */
    time_t tt = (time_t)t;
#if defined(_WIN32)
    return localtime_s((struct tm *)out, &tt) == 0;
#elif defined(CLOCK_MONOTONIC)                  /* POSIX (as above) */
    return localtime_r(&tt, (struct tm *)out) != NULL;
#else
    struct tm *p = localtime(&tt);
    if (p == NULL)
        return 0;
    *(struct tm *)out = *p;
    return 1;
#endif
}

#endif
