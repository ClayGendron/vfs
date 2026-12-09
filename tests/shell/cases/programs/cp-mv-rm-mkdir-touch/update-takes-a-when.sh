# tier: program
# world: none
# stderr: exact
printf "new\n" > s1; printf "old\n" > s2
cp --update=none s1 s2; cat s2
cp --update=none-fail s1 s2; echo "status=$?"; cat s2
cp --update=bogus s1 s2; echo "status=$?"
cp --update=all s1 s2; cat s2
printf "old\n" > s2
mv --update=none s1 s2; cat s1 s2
mv --update=none-fail s1 s2; echo "status=$?"; cat s1 s2
