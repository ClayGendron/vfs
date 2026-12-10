# tier: program
# world: seed
# stderr: exact
printf "a\n\nb\n" > -f
cat -nE -- -f
cat --number-n -- -f
cat --n -- -f; echo "status=$?"
cat -j -- -f; echo "status=$?"
cat --nosuch -- -f; echo "status=$?"
