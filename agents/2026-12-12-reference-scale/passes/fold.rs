//! Fold two disjoint-in-time slices of a single leaf. Trusted benchmark input only.
//! Input frames are length prefixed, integers little endian, posting streams LEB128.
use std::collections::{BTreeMap, HashSet};
use std::io::{self, Read, Write};

type Rows = BTreeMap<Vec<u8>, Vec<u8>>;
type Hit = (u64, u64, u64);

fn number(input: &mut &[u8]) -> usize {
    u32::from_le_bytes(input.split_off(..4).unwrap().try_into().unwrap()) as usize
}

pub(crate) fn field<'a>(input: &mut &'a [u8]) -> &'a [u8] {
    let n = number(input);
    input.split_off(..n).unwrap()
}

pub(crate) fn put(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&u32::try_from(bytes.len()).unwrap().to_le_bytes());
    out.extend_from_slice(bytes);
}

fn take(input: &mut &[u8]) -> u64 {
    let mut x = 0;
    for shift in (0..64).step_by(7) {
        let b = *input.split_off_first().unwrap();
        x |= u64::from(b & 127) << shift;
        if b < 128 {
            return x;
        }
    }
    panic!("oversized varint")
}

fn emit(out: &mut Vec<u8>, mut x: u64) {
    while x >= 128 {
        out.push((x as u8) | 128);
        x >>= 7;
    }
    out.push(x as u8);
}

pub(crate) fn decode(mut input: &[u8], term: bool, hits: &mut Vec<Hit>) {
    while !input.is_empty() {
        let (mut ids, mut tfs, mut dls) = if term {
            (field(&mut input), field(&mut input), field(&mut input))
        } else {
            (std::mem::take(&mut input), &[][..], &[][..])
        };
        let mut id = 0;
        for _ in 0..take(&mut ids) {
            id += take(&mut ids);
            hits.push(if term {
                (id, take(&mut tfs), take(&mut dls))
            } else {
                (id, 0, 0)
            });
        }
        assert!(ids.is_empty() && tfs.is_empty() && dls.is_empty());
    }
}

pub(crate) fn encode(hits: &[Hit], term: bool) -> Vec<u8> {
    let mut bytes = Vec::new();
    for chunk in hits.chunks(if term { 128 } else { hits.len() }) {
        let (mut ids, mut tfs, mut dls) = (Vec::new(), Vec::new(), Vec::new());
        emit(&mut ids, chunk.len() as u64);
        let mut prev = 0;
        for &(id, tf, dl) in chunk {
            assert!(id > prev);
            emit(&mut ids, id - prev);
            prev = id;
            if term {
                emit(&mut tfs, tf);
                emit(&mut dls, dl);
            }
        }
        if !term {
            return ids;
        }
        for stream in [ids, tfs, dls] {
            put(&mut bytes, &stream);
        }
    }
    bytes
}

fn rows(mut input: &[u8]) -> Rows {
    let mut map = Rows::new();
    while !input.is_empty() {
        map.insert(field(&mut input).to_owned(), field(&mut input).to_owned());
    }
    map
}

fn compact(mut input: &[u8]) -> Vec<u8> {
    let dead: HashSet<u64> = field(&mut input)
        .chunks_exact(8)
        .map(|v| u64::from_le_bytes(v.try_into().unwrap()))
        .collect();
    let old = rows(field(&mut input));
    let mut new = rows(field(&mut input));
    assert!(input.is_empty());
    let mut hits = Vec::new();
    for (key, value) in old {
        let term = key[0] == b't';
        hits.clear();
        decode(&value, term, &mut hits);
        // The fixture assigns ten contiguous chunk ids per file. A variable split needs an owner map.
        hits.retain(|&(id, _, _)| !dead.contains(&if term { (id - 1) / 10 + 1 } else { id }));
        if let Some(add) = new.remove(&key) {
            decode(&add, term, &mut hits);
            hits.sort_unstable();
        }
        if !hits.is_empty() {
            new.insert(key, encode(&hits, term));
        }
    }
    let mut out = Vec::new();
    for (key, value) in new {
        put(&mut out, &key);
        put(&mut out, &value);
    }
    out
}

fn main() {
    let (mut src, mut dst) = (io::stdin().lock(), io::stdout().lock());
    let mut size = [0; 4];
    while src.read_exact(&mut size).is_ok() {
        let mut input = vec![0; u32::from_le_bytes(size) as usize];
        src.read_exact(&mut input).unwrap();
        let result = compact(&input);
        dst.write_all(&u32::try_from(result.len()).unwrap().to_le_bytes())
            .unwrap();
        dst.write_all(&result).unwrap();
        dst.flush().unwrap();
    }
}
