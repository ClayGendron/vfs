use std::collections::BTreeMap;use std::io::Read;
fn main(){let mut s=String::new();std::io::stdin().read_to_string(&mut s).unwrap();let mut m:BTreeMap<&str,(u64,f64)>=BTreeMap::new();
for l in s.lines(){let mut it=l.split(',');if let(Some(k),Some(v))=(it.next(),it.next()){if let Ok(v)=v.trim().parse::<f64>(){let e=m.entry(k).or_default();e.0+=1;e.1+=v;}}}
for(k,(n,t))in m{println!("{k}\t{n}\t{t:.3}\t{:?}",t/n as f64);}}
