package main
import ("fmt";"os";"io";"strings")
func main(){ for _,f:=range os.Args[1:]{b,e:=os.ReadFile(f); if e!=nil{fmt.Fprintln(os.Stderr,e);os.Exit(1)};os.Stdout.Write(b)}
 if len(os.Args)==1 {b,_:=io.ReadAll(os.Stdin);fmt.Print(strings.ToUpper(string(b)))}
 d,e:=os.Getwd();w:=os.WriteFile("out.txt",[]byte("written\n"),0o644);fmt.Fprintln(os.Stderr,"cwd",d,e,"write out.txt",w)}
