# tier: program
# world: none
printf 'a\n' | nl -w 65536 | wc -c
printf 'a\n' | nl -n ln -w 65536 | wc -c
printf 'a\n' | nl -n rz -w 65536 | wc -c
