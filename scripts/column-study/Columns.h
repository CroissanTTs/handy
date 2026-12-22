#include <stdint.h>
#include <stddef.h>
#include <unistd.h>
#include <sys/resource.h>
#include <libproc.h>

uint64_t rust_plain(const void *, const void *, size_t, size_t, size_t);
uint64_t rust_single(const void *, const void *, size_t, size_t, size_t);
uint64_t rust_single_rows(const void *, const void *, size_t, size_t, size_t, size_t, size_t);

static inline uint64_t ownEnergyNJ(void) {
    struct rusage_info_v6 val = {0};
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)&val) != 0) return 0;
    return val.ri_energy_nj;
}
