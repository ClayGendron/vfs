# tier: program
# world: none
# stderr: exact
printf "a\nb\n" > f
sort --check=silent f; echo "status=$?"
sort --check=bogus f; echo "status=$?"
