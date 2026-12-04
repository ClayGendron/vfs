# tier: program
# world: none
# stderr: exact
printf 'a\n' | nl -w 18446744073709551615; echo "status=$?"
printf 'a\n' | nl -w 2147483648; echo "status=$?"
