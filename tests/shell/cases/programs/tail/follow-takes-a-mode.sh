# tier: program
# world: none
# stderr: exact
printf "a\n" > f
tail --follow=bogus f; echo "status=$?"
