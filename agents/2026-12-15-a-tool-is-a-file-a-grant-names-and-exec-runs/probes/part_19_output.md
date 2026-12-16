## the words the shell runs
library programs the machine runs itself: 36: basename cat chmod cp cut date dirname env file head hostname ls man mkdir mv nl printenv rm rmdir sed seq sleep sort stat tail tee timeout touch tr tree uname uniq wc which whoami xargs
host programs vfs runs: 12: edit find glob grant grants grep mkedge revoke rmedge search traverse versions
short spellings: {'trav': 'traverse'}
builtins of bash (SHELL_BUILTINS absent from the extension: True)

## where a word's manual is held
shell_manual(name) answers a text for 38 of 48 words
HOST_MANUALS holds 11 texts: edit glob grant grants grep mkedge revoke rmedge search traverse versions
of the 48 words, HOST_MANUALS holds 11; held by neither: []
bytes of all 48 manuals: 42078

## does `NAME --help` print the text held
grep: --help exit 0, 2569 chars; equal to the text held: True
  first line: 'Usage: grep [OPTION]... PATTERNS [FILE]...'
sort: --help exit 0, 1859 chars; equal to the text held: True
  first line: 'Usage: sort [OPTION]... [FILE]...'
search: --help exit 0, 593 chars; equal to the text held: True
  first line: 'Usage: search [-n LIMIT] [--files-from=FILE] QUERY [PATH]...'

## what a line answers
$ type grep sort cd
  exit 0 stdout 'grep is a shell builtin\nsort is a shell builtin\ncd is a shell builtin\n' stderr ''
$ type -a grep
  exit 0 stdout 'grep is a shell builtin\n' stderr ''
$ which grep sort; echo status=$?
  exit 0 stdout 'status=1\n' stderr ''
$ command -v grep
  exit 0 stdout 'grep\n' stderr ''
$ ls /bin; echo status=$?
  exit 0 stdout 'status=2\n' stderr "ls: cannot access '/bin': No such file or directory\n"
$ /bin/grep x /dev/null; echo status=$?
  exit 0 stdout 'status=127\n' stderr 'bash: line 1: /bin/grep: No such file or directory\n'
$ echo $PATH
  exit 0 stdout '/usr/bin:/bin\n' stderr ''

## what the shell answers for each word wasiverse ships
python=none python3=none js=none node=none bun=none qjs=none perl=none jq=none jaq=none awk=none sqlite3=none rg=none ripgrep=none sed=builtin base64=none cmp=none column=none comm=none df=none diff=none du=none less=none ln=none md5sum=none paste=none readlink=none realpath=none rev=none sha256sum=none yes=none 

## what the verbs answer at /bin/grep
stat: [<ErrorKind.not_found: 'vfs.not_found'>]
read: [<ErrorKind.not_found: 'vfs.not_found'>]
ls: [<ErrorKind.not_found: 'vfs.not_found'>]
exec: [<ErrorKind.unsupported: 'vfs.unsupported'>] exit 126
