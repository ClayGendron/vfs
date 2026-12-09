# tier: program
# world: seed
# stderr: exact
printf "1\n2\n3\n" > -f
tail -qn1 -- -f docs/a.md
tail --li 2 -- -f
tail --li=+2 -- -f
tail --s -- -f; echo "status=$?"
tail -j -- -f; echo "status=$?"
tail --nosuch -- -f; echo "status=$?"
tail -n; echo "status=$?"
