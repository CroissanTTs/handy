// Same thresholds and output as pc_bands.c. Borrow the two immutable images.
use std::slice;

/// # Safety
/// a and b must each refer to their stated number of readable, immutable bytes
/// for this call. out points to eight separate, writable, aligned u32 values.
#[no_mangle]
pub unsafe extern "C" fn study_bands(
    a: *const u8, na: usize, b: *const u8, nb: usize, w: u32, h: u32, out: *mut u32,
) -> i32 {
    if a.is_null() || b.is_null() || out.is_null() || w > 4096 || h > 4096 ||
        w * h < 512 * 512 || na != (w * h * 4) as usize || nb != na {
        return -2;
    }
    let a = unsafe { slice::from_raw_parts(a, na) };
    let b = unsafe { slice::from_raw_parts(b, nb) };
    let pitch = w * 4;
    let step = 131072 / pitch;
    let (mut count, mut dirty) = (0usize, 0u32);
    let mut ranges = [0u32; 8];
    let mut y = 0;
    while y < h {
        let bottom = (y + step).min(h);
        let bytes = (y * pitch) as usize..(bottom * pitch) as usize;
        if a[bytes.clone()] != b[bytes] {
            dirty += bottom - y;
            if dirty * 8 > h { return -1; }
            if count > 0 && ranges[2 * count - 1] == y {
                ranges[2 * count - 1] = bottom;
            } else {
                if count == 4 { return -1; }
                ranges[2 * count] = y;
                ranges[2 * count + 1] = bottom;
                count += 1;
            }
        }
        y = bottom;
    }
    unsafe { std::ptr::copy_nonoverlapping(ranges.as_ptr(), out, 2 * count) };
    count as i32
}
