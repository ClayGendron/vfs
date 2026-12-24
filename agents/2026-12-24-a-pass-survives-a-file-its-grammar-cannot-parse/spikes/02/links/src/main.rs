#![allow(dead_code)]
mod links; mod imports;
use std::{cell::RefCell, io::BufRead, ops::ControlFlow, time::Instant, fs};
use tree_sitter::{Parser, ParseOptions, ParseState, Tree};
#[derive(Default, Clone, Debug)]
pub struct C { parses:u64, calls:u64, reads:u64, state:u64, rec:u64, bad:u64, maxcalls:u64 }
thread_local!{ static N: RefCell<C> = RefCell::new(C::default()); }
pub trait Counted { fn counted(&mut self, body:&[u8])->Option<Tree>; }
impl Counted for Parser { fn counted(&mut self, body:&[u8])->Option<Tree>{
  let (mut calls,mut bad,mut st,mut rec)=(0u64,0u64,0u64,0u64); let reads=std::cell::Cell::new(0u64);
  let mut p=|s:&ParseState|{calls+=1;bad+=s.has_error() as u64;st=s.scanner_byte_count();rec=s.recovery_count() as u64;ControlFlow::Continue(())};
  let mut r=|o:usize,_|{reads.set(reads.get()+1);let mut e=body.len().min((o/1024+1)*1024);while e<body.len()&&body[e]&0xC0==0x80{e+=1}body.get(o..e).unwrap_or_default()};
  let t=self.parse_with_options(&mut r,None,Some(ParseOptions::new().progress_callback(&mut p)));
  N.with_borrow_mut(|n|{n.parses+=1;n.calls+=calls;n.maxcalls=n.maxcalls.max(calls);n.reads+=reads.get();n.state+=st;n.rec+=rec;n.bad+=bad}); t } }
fn main(){ let mut lp=links::RefParser::default(); let mut ip=imports::PythonImportParser::default();
 for l in std::io::stdin().lock().lines(){ let l=l.unwrap(); let (g,p)=l.split_once('\t').unwrap(); let Ok(b)=fs::read(p) else{continue};
  N.set(C::default()); let t=Instant::now(); let n= if g=="markdown"{links::markdown_refs(&mut lp,&b).len()}else{imports::python_imports(&mut ip,&b).len()}; let c=N.take();
  println!("{g}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{n}\t{:.4}\t{p}",b.len(),c.parses,c.calls,c.reads,c.state,c.rec,c.bad,c.maxcalls,t.elapsed().as_secs_f64()); } }
