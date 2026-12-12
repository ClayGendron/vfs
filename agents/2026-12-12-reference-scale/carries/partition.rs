//! Decode each disjoint input leaf once. Trusted benchmark streams only.
//! Input file ids follow path order. Each file has ten adjacent chunk ids.
#[allow(dead_code)]
#[path = "../passes/fold.rs"]
mod codec;

use codec::{decode, encode, field, put};
use std::collections::BTreeMap;
use std::io::{self, Read, Write};

type Hit = (u64, u64, u64);

#[derive(Default)]
struct Page {
    metadata: Vec<[u8; 52]>,
    postings: BTreeMap<Vec<u8>, Vec<Hit>>,
}

fn frame(src: &mut impl Read) -> Vec<u8> {
    let mut size = [0; 4];
    src.read_exact(&mut size).unwrap();
    let mut data = vec![0; u32::from_le_bytes(size) as usize];
    src.read_exact(&mut data).unwrap();
    data
}

fn id(buf: &[u8]) -> u64 {
    u64::from_le_bytes(buf[..8].try_into().unwrap())
}

fn main() {
    let (mut src, mut dst) = (io::stdin().lock(), io::stdout().lock());
    let ends: Vec<_> = frame(&mut src).chunks_exact(8).map(id).collect();
    let mut pending: BTreeMap<usize, Page> = BTreeMap::new();
    let mut hits = Vec::new();
    let mut held = 0u64;
    let mut peak = 0;
    for index in 0..ends.len() {
        let data = frame(&mut src);
        let mut stream = data.as_slice();
        while !stream.is_empty() {
            let k = field(&mut stream);
            let v = field(&mut stream);
            if k == b"m" {
                assert_eq!(v.len() % 52, 0);
                for meta in v.chunks_exact(52) {
                    let i = ends.partition_point(|end| *end <= id(meta));
                    assert!(i >= index);
                    pending
                        .entry(i)
                        .or_default()
                        .metadata
                        .push(meta.try_into().unwrap());
                    held += 1;
                }
            } else {
                let term = k[0] == b't';
                hits.clear();
                decode(v, term, &mut hits);
                let mut at = hits.as_slice();
                while !at.is_empty() {
                    let doc = |h: &Hit| if term { (h.0 - 1) / 10 + 1 } else { h.0 };
                    let i = ends.partition_point(|end| *end <= doc(&at[0]));
                    assert!(i >= index);
                    let len = at.partition_point(|h| doc(h) < ends[i]);
                    let bucket = &mut pending.entry(i).or_default().postings;
                    bucket
                        .entry(k.to_owned())
                        .or_default()
                        .extend_from_slice(&at[..len]);
                    at = &at[len..];
                }
            }
        }
        peak = peak.max(held);
        let mut page = pending.remove(&index).unwrap();
        held -= page.metadata.len() as u64;
        page.metadata.sort_unstable_by_key(|v| id(v));
        let mut output = peak.to_le_bytes().to_vec();
        put(&mut output, b"m");
        put(&mut output, page.metadata.as_flattened());
        for (key, mut group) in page.postings {
            group.sort_unstable();
            put(&mut output, &key);
            put(&mut output, &encode(&group, key[0] == b't'));
        }
        dst.write_all(&u32::try_from(output.len()).unwrap().to_le_bytes())
            .unwrap();
        dst.write_all(&output).unwrap();
        dst.flush().unwrap();
    }
    assert!(pending.is_empty() && held == 0);
    assert_eq!(src.read(&mut [0u8]).unwrap(), 0);
}
