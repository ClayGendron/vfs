# tier: program
# world: none
# stderr: exact
printf "1\n2\n3\n4\n" > f
head -2 f
head -2c f; echo
head -1q f f
head -n1 -2 f; echo "status=$?"
