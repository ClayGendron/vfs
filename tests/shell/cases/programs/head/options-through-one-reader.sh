# tier: program
# world: seed
# stderr: exact
printf "1\n2\n3\n" > -f
head -qn1 -- -f docs/a.md
head --li 2 -- -f
head --by=3 -- -f
head --v -- -f; echo "status=$?"
head -j -- -f; echo "status=$?"
head --nosuch -- -f; echo "status=$?"
head -n; echo "status=$?"
head --lines; echo "status=$?"
