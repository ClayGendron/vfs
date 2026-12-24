//! The spike's stand-in for a kernel over forward blobs: finds each query term in every blob and returns its count.
//! Built by run_kernel.py with `rustc --crate-type cdylib`. Not vfs code and not linked by it.

/// `data` holds `rows` blobs end to end, row `i` at `ends[i-1]..ends[i]`; `needles` likewise. Writes one
/// `(needle, row, tf)` triple a hit into `out` and returns how many.
///
/// # Safety
/// Every pointer must cover the length its neighbour states, and `out` three values for each (row, needle).
#[no_mangle]
pub unsafe extern "C" fn scan(
    data: *const u8,
    ends: *const u64,
    rows: usize,
    needles: *const u8,
    needle_ends: *const u64,
    needle_count: usize,
    out: *mut u32,
) -> usize {
    let ends = std::slice::from_raw_parts(ends, rows);
    let data = std::slice::from_raw_parts(data, ends.last().map_or(0, |e| *e as usize));
    let needle_ends = std::slice::from_raw_parts(needle_ends, needle_count);
    let all = std::slice::from_raw_parts(needles, needle_ends.last().map_or(0, |e| *e as usize));
    let out = std::slice::from_raw_parts_mut(out, rows * needle_count * 3);
    let mut wanted = Vec::new();
    let mut from = 0;
    for end in needle_ends {
        wanted.push(&all[from..*end as usize]);
        from = *end as usize;
    }
    let (mut found, mut from) = (0, 0);
    for (row, end) in ends.iter().enumerate() {
        let blob = &data[from..*end as usize];
        from = *end as usize;
        // A record is a length byte, the term, then its count as a varint: a walk steps from record to record.
        let mut at = 0;
        while at < blob.len() {
            let start = at + 1;
            at = start + blob[at] as usize;
            let term = &blob[start..at];
            let (mut tf, mut shift) = (0u32, 0);
            loop {
                let byte = blob[at];
                at += 1;
                tf |= u32::from(byte & 127) << shift;
                shift += 7;
                if byte < 128 {
                    break;
                }
            }
            for (i, one) in wanted.iter().enumerate() {
                if one.len() == term.len() && *one == term {
                    out[found * 3] = i as u32;
                    out[found * 3 + 1] = row as u32;
                    out[found * 3 + 2] = tf;
                    found += 1;
                }
            }
        }
    }
    found
}
