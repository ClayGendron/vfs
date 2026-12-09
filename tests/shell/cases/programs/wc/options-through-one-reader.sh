# tier: program
# world: seed
# stderr: exact
printf "a b\nc\n" > -f
wc -lw -- -f
wc --wo -- -f
wc --li -- -f
wc -j -- -f; echo "status=$?"
wc --nosuch -- -f; echo "status=$?"
wc --lines=x -- -f; echo "status=$?"
