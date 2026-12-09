# tier: program
# world: seed
# stderr: exact
printf "a\nA\nb\n" > -f
uniq -ci -- -f
uniq --cou --ig -- -f
uniq --s 1 -- -f; echo "status=$?"
uniq -j -- -f; echo "status=$?"
uniq --nosuch -- -f; echo "status=$?"
uniq -f; echo "status=$?"
