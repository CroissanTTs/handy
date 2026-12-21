// Synthetic macOS sink only. Read two snapshots from this process, never the host.
#include <libproc.h>
#include <stdint.h>
#include <sys/resource.h>
#include <unistd.h>

typedef struct {
    uint64_t cpu_us, energy_nj, instructions, cycles, pcycles;
} ControllerUsage;

static inline ControllerUsage controllerUsage(void) {
    struct rusage_info_v6 usage = {0};
    struct rusage cpu = {0};
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)&usage) != 0 ||
        getrusage(RUSAGE_SELF, &cpu) != 0) return (ControllerUsage){0};
    uint64_t us = (cpu.ru_utime.tv_sec + cpu.ru_stime.tv_sec) * 1000000ULL +
                  cpu.ru_utime.tv_usec + cpu.ru_stime.tv_usec;
    return (ControllerUsage){us, usage.ri_energy_nj, usage.ri_instructions,
                            usage.ri_cycles, usage.ri_pcycles};
}
