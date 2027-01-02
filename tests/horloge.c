/* Horloge de PHP avancée par les tests : LD_PRELOAD, décalage en secondes lu dans $HORLOGE.
   Les durées (CLOCK_MONOTONIC) et les dates des fichiers restent réelles.
   Place libre du disque, en octets : lue dans le fichier $HORLOGE.place, s'il existe. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

static long offset(void)
{
    char text[32] = {0};
    const char *path = getenv("HORLOGE");
    int fd = path ? open(path, O_RDONLY) : -1;
    if (fd < 0) return 0;
    if (read(fd, text, sizeof text - 1) < 0) text[0] = 0;
    close(fd);
    return atol(text);
}

int clock_gettime(clockid_t id, struct timespec *ts)
{
    int result = syscall(SYS_clock_gettime, id, ts);
    if (result == 0 && id == CLOCK_REALTIME) ts->tv_sec += offset();
    return result;
}

int gettimeofday(struct timeval *restrict tv, void *restrict tz)
{
    struct timespec ts;
    (void)tz;
    clock_gettime(CLOCK_REALTIME, &ts);
    tv->tv_sec = ts.tv_sec;
    tv->tv_usec = ts.tv_nsec / 1000;
    return 0;
}

time_t time(time_t *out)
{
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    if (out) *out = ts.tv_sec;
    return ts.tv_sec;
}

int statvfs(const char *restrict path, struct statvfs *restrict found)
{
    int (*real)(const char *, struct statvfs *) = dlsym(RTLD_NEXT, "statvfs");
    int result = real(path, found);
    char name[4096];
    snprintf(name, sizeof name, "%s.place", getenv("HORLOGE") ? getenv("HORLOGE") : "");
    FILE *file = fopen(name, "r");
    unsigned long long bytes;
    if (file && result == 0 && fscanf(file, "%llu", &bytes) == 1) {
        found->f_bsize = found->f_frsize = 1;
        found->f_bavail = found->f_bfree = bytes;
    }
    if (file) fclose(file);
    return result;
}

int statvfs64(const char *restrict path, struct statvfs64 *restrict found) __attribute__((alias("statvfs")));
