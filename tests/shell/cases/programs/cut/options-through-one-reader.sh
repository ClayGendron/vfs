# tier: program
# world: seed
# stderr: exact
printf "a,b\nc\n" > -f
cut -sd, -f2 -- -f
cut --fi=1 --d , -- -f
cut --c 1 -- -f; echo "status=$?"
cut -j -- -f; echo "status=$?"
cut --nosuch -- -f; echo "status=$?"
cut -f; echo "status=$?"
cut -d; echo "status=$?"
