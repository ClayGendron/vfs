# tier: program
# world: none
# stderr: exact
nl -w; echo "status=$?"
printf 'a\nb\n' | nl -v 9223372036854775807; echo "status=$?"
