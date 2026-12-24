__attribute__((import_module("wasi_snapshot_preview1"),import_name("fd_write"))) int fd_write(int,const void*,int,int*);
struct iov{const char*p;int n;}; static int n;
__attribute__((export_name("_start"))) void _start(void){struct iov v={"hello\n",6};fd_write(1,&v,1,&n);}
