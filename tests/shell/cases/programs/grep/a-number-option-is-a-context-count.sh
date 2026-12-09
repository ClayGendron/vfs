# tier: program
# world: none
# stderr: exact
printf "a\nb\nc\nd\ne\n" > f
grep -1 c f
grep -n1 a f
