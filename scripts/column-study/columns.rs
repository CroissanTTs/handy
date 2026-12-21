// Optional comparison only. All inputs belong to a Swift Scenario.
// No allocator, retained pointers, copies across the ABI, or product linkage.
use std::ffi::{c_int, c_void};

unsafe extern "C" {
    fn memcmp(a: *const c_void, b: *const c_void, size: usize) -> c_int;
}

#[inline(always)]
unsafe fn equal(a: *const u8, b: *const u8, n: usize) -> bool {
    memcmp(a.cast(), b.cast(), n) == 0
}

#[inline(always)]
unsafe fn scan<const SKIP: bool>(
    buf: *const u8, old: *const u8, w: usize, first: usize, end: usize,
) -> u64 {
    let pitch = w * 4;
    let mut left = w;
    let mut right = 0;
    for row in first..end {
        let a = buf.add(row * pitch);
        let b = old.add(row * pitch);
        if left > 0 && !equal(a, b, left * 4) {
            let mut x = 0;
            while x < left && equal(a.add(x * 4), b.add(x * 4), 4) {
                x += 1;
            }
            left = x;
        } else if SKIP && right == 0 {
            continue;
        }
        if right < w && !equal(a.add(right * 4), b.add(right * 4), (w - right) * 4) {
            let mut x = w;
            while x > right && equal(a.add((x - 1) * 4), b.add((x - 1) * 4), 4) {
                x -= 1;
            }
            right = x;
        }
        if left == 0 && right == w {
            break;
        }
    }
    ((left.min(right) as u64) << 32) | right as u64
}

/// # Safety
/// Both buffers must be readable for end * w * 4 bytes for the duration
/// of the call. The fixture guarantees first <= end <= 4096 and 0 < w <= 4096.
#[no_mangle]
pub unsafe extern "C" fn rust_plain(
    buf: *const u8, old: *const u8, w: usize, first: usize, end: usize,
) -> u64 {
    scan::<false>(buf, old, w, first, end)
}

/// # Safety
/// Identical preconditions to rust_plain.
#[no_mangle]
pub unsafe extern "C" fn rust_single(
    buf: *const u8, old: *const u8, w: usize, first: usize, end: usize,
) -> u64 {
    scan::<true>(buf, old, w, first, end)
}
