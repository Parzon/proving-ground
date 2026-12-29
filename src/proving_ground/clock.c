/* Moves the clock of one program: loaded with LD_PRELOAD, adds $PROVING_SHIFT seconds to the time of day.
   Only the time of day: waiting and measuring go on as usual. (libfaketime 0.9.10 also changes the waiting, and then
   time.sleep of Python 3.13 fails with "Invalid argument".) */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>

static long shift(void) {
    static long seconds, is_read;
    if (!is_read) {
        const char *given = getenv("PROVING_SHIFT");
        seconds = given ? atol(given) : 0;
        is_read = 1;
    }
    return seconds;
}

int clock_gettime(clockid_t clock, struct timespec *now) {
    static int (*real)(clockid_t, struct timespec *);
    if (!real) real = dlsym(RTLD_NEXT, "clock_gettime");
    int result = real(clock, now);
    if (!result && (clock == CLOCK_REALTIME || clock == CLOCK_REALTIME_COARSE)) now->tv_sec += shift();
    return result;
}

int gettimeofday(struct timeval *restrict now, void *restrict zone) {
    struct timespec exact;
    (void)zone;
    if (clock_gettime(CLOCK_REALTIME, &exact)) return -1;
    now->tv_sec = exact.tv_sec;
    now->tv_usec = exact.tv_nsec / 1000;
    return 0;
}

time_t time(time_t *result) {
    struct timespec exact;
    clock_gettime(CLOCK_REALTIME, &exact);
    if (result) *result = exact.tv_sec;
    return exact.tv_sec;
}

/* Some waits are given a time of day at which they end, made from the clock above. The kernel does not know that
   clock, so the shift is taken off again. An end that is no time of day (a count since the start) is left alone. */
static struct timespec real_end(const struct timespec *end) {
    struct timespec now, result = *end;
    clock_gettime(CLOCK_REALTIME, &now);
    if (shift() && end->tv_sec >= now.tv_sec - 5) result.tv_sec -= shift();
    return result;
}

int sem_timedwait(sem_t *restrict sem, const struct timespec *restrict end) {
    static int (*real)(sem_t *, const struct timespec *);
    if (!real) real = dlsym(RTLD_NEXT, "sem_timedwait");
    struct timespec moved = real_end(end);
    return real(sem, &moved);
}

int pthread_cond_timedwait(pthread_cond_t *restrict condition, pthread_mutex_t *restrict mutex,
                           const struct timespec *restrict end) {
    static int (*real)(pthread_cond_t *, pthread_mutex_t *, const struct timespec *);
    if (!real) real = dlvsym(RTLD_NEXT, "pthread_cond_timedwait", "GLIBC_2.3.2");
    struct timespec moved = real_end(end);
    return real(condition, mutex, &moved);
}
