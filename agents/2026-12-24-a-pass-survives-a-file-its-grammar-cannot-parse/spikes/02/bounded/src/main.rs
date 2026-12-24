#![allow(dead_code)]
mod bounded; mod links;
use std::{cell::Cell, io::BufRead, time::Instant, fs};
use rayon::prelude::*;
thread_local!{ pub static LAST: Cell<bounded::Meter> = Cell::new(Default::default()); }
fn lang(g:&str)->tree_sitter::Language { match g {"python"=>tree_sitter_python::LANGUAGE.into(),"lua"=>tree_sitter_lua::LANGUAGE.into(),"java"=>tree_sitter_java::LANGUAGE.into(),_=>tree_sitter_md::LANGUAGE.into()} }
fn one(p:&mut tree_sitter::Parser,g:&str,b:&[u8])->(Option<String>,bounded::Meter){ p.set_language(&lang(g)).unwrap(); let mut m=bounded::Meter::new(b.len()); let t=bounded::parse(p,b,&mut m); (t.map(|t|format!("{}:{}",t.root_node().descendant_count(),t.root_node().end_byte())),m) }
fn main(){ let mode=std::env::args().nth(1).unwrap(); let files:Vec<(String,String)>=std::io::stdin().lock().lines().map(|l|{let l=l.unwrap();let(a,b)=l.split_once('\t').unwrap();(a.into(),b.into())}).collect();
 if mode=="links"{ let mut lp=links::RefParser::default(); for (_,p) in files { let b=fs::read(&p).unwrap(); let t=Instant::now(); let n=links::markdown_refs(&mut lp,&b).len(); let m=LAST.get(); println!("{}\t{n}\t{:?}\t{:.3}\t{m:?}\t{p}",b.len(),m.over,t.elapsed().as_secs_f64()); } return }
 let bodies:Vec<(String,Vec<u8>)>=files.into_iter().map(|(g,p)|(g,fs::read(p).unwrap())).collect();
 if mode=="cells"{ for (g,b) in &bodies { let mut p=bounded::parser(); p.set_language(&lang(g)).unwrap(); let cells:Vec<&[u8]>=b.split(|c|*c==0).collect(); let mut m=bounded::Meter::new(b.len()); for c in &cells { bounded::parse(&mut p,c,&mut m); } println!("{g}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{:?}",b.len(),cells.len(),m.calls,m.reads,m.state,m.rec,m.bad,m.over); } return }
 if mode=="cost"{ let bytes:usize=bodies.iter().map(|b|b.1.len()).sum();
   let mut raws=vec![]; { let mut p=tree_sitter::Parser::new(); for _ in 0..5 { let t=Instant::now(); for (g,b) in &bodies { p.set_language(&lang(g)).unwrap(); drop(p.parse(b,None)); } raws.push(t.elapsed().as_secs_f64()); } }
   let mut bs=vec![]; let mut p=bounded::parser(); for _ in 0..5 { let t=Instant::now(); for (g,b) in &bodies { p.set_language(&lang(g)).unwrap(); let mut m=bounded::Meter::new(b.len()); drop(bounded::parse(&mut p,b,&mut m)); } bs.push(t.elapsed().as_secs_f64()); }
   println!("{} files {bytes} bytes raw {raws:?} bounded {bs:?}",bodies.len()); return }
 let single:Vec<_>=bodies.iter().map(|(g,b)|one(&mut bounded::parser(),g,b)).collect();
 let par:Vec<_>=(0..4).flat_map(|_|bodies.par_iter().map_init(bounded::parser,|p,(g,b)|one(p,g,b)).collect::<Vec<_>>()).collect();
 for (i,s) in single.iter().enumerate(){ println!("{} {} {:?} {:?}",bodies[i].0,bodies[i].1.len(),s.0,s.1); }
 let diff=par.iter().enumerate().filter(|(i,r)|{let s=&single[i%bodies.len()]; r.0!=s.0||r.1.over!=s.1.over||r.1.calls!=s.1.calls||r.1.reads!=s.1.reads||r.1.peak!=s.1.peak}).count(); println!("parallel answers that differ from single: {diff} of {}",par.len()); }
