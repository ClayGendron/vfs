# tier: program
# world: none
# stderr: exact
echo a | xargs -n x echo; echo "n=$?"
echo a | xargs -n 0 echo; echo "zero=$?"
echo a | xargs -P y echo; echo "p=$?"
echo a | xargs nosuch-command; echo "missing=$?"
echo "it's" | xargs echo; echo "single=$?"
echo 'say "hi' | xargs echo; echo "double=$?"
echo a | xargs --bogus; echo "long=$?"
echo a | xargs -Q; echo "short=$?"
echo a | xargs -n; echo "valueless=$?"
