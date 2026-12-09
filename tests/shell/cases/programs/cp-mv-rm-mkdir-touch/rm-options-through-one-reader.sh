# tier: program
# world: seed
# stderr: exact
touch a b c -- -x
rm -fv a missing
rm --verb b
rm --v c; echo "status=$?"
rm -j c; echo "status=$?"
rm --nosuch c; echo "status=$?"
rm --interactive=never --forc c missing; echo "status=$?"
rm -- -x; ls -- -x; echo "status=$?"
