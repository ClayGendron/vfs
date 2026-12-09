# tier: program
# world: seed
# stderr: exact
printf "Alpha\nbeta\n" > -f
grep -in alpha -- -f
grep --ignore-c --line-n ALPHA -- -f
grep --colo=never -c a -- -f
grep --i a -- -f; echo "status=$?"
grep -j a -- -f; echo "status=$?"
grep --nosuch a -- -f; echo "status=$?"
grep -e; echo "status=$?"
grep --regexp; echo "status=$?"
