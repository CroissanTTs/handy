// Matching native reference for the isolated RC 30 band trial. No capture or I/O.
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#ifdef __APPLE__
#include "ControllerUsage.h"
void study_usage(uint64_t out[4]) {
    ControllerUsage s = controllerUsage();
    out[0] = s.energy_nj;
    out[1] = s.instructions;
    out[2] = s.cycles;
    out[3] = s.pcycles;
}
#endif

// Returns -2 for invalid arguments, -1 for a full diff, otherwise the number
// of disjoint [top, end) ranges in the caller's eight-element buffer.
#ifdef _WIN32
__declspec(dllexport)
#endif
int study_bands(const unsigned char *a, size_t na, const unsigned char *b, size_t nb,
                unsigned w, unsigned h, unsigned out[8]) {
    if (!a || !b || !out || w > 4096 || h > 4096 || w * h < 512 * 512 ||
        na != (size_t)w * h * 4 || nb != na) return -2;
    const unsigned pitch = w * 4, step = 131072 / pitch;
    unsigned count = 0, dirty = 0;
    for (unsigned y = 0; y < h; y += step) {
        unsigned bottom = y + step < h ? y + step : h;
        unsigned start = y * pitch;
        if (!memcmp(a + start, b + start, (bottom - y) * pitch)) continue;
        dirty += bottom - y;
        if (dirty * 8 > h) return -1;
        if (count && out[2 * count - 1] == y) {
            out[2 * count - 1] = bottom;
        } else {
            if (count == 4) return -1;
            out[2 * count] = y;
            out[2 * count + 1] = bottom;
            ++count;
        }
    }
    return (int)count;
}
