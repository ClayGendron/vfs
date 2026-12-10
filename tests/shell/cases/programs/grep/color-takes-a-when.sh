# tier: program
# world: none
# stderr: exact
printf "a\n" > f
grep --color=never a f
grep --color=bogus a f > /dev/null; echo "status=$?"
