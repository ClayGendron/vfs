# tier: program
# world: none
# stderr: exact
printf "1\n2\n3\n4\n" > f
tail -2 f
tail +3 f
tail -1c f
tail -2 f f; echo "status=$?"
tail -n1 -2 f; echo "status=$?"
