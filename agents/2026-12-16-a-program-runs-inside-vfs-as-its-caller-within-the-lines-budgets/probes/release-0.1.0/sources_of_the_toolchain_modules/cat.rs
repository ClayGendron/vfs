use std::io::{Read,Write};
fn main(){ let a:Vec<String>=std::env::args().collect();
 for f in &a[1..]{ match std::fs::read(f){Ok(b)=>{std::io::stdout().write_all(&b).unwrap();},Err(e)=>{eprintln!("{}: {}: {}",a[0],f,e);std::process::exit(1)}} }
 if a.len()==1 {let mut s=String::new();std::io::stdin().read_to_string(&mut s).unwrap();print!("{}",s.to_uppercase());}
 let w=std::fs::write("out.txt",b"written\n"); eprintln!("cwd {:?} PWD {:?} write out.txt {:?}",std::env::current_dir(),std::env::var("PWD"),w);}
