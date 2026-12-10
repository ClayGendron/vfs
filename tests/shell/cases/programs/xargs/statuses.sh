# tier: program
# world: none
# stderr: exact
echo a b | xargs -n 1 false; echo "false: $?"
echo a | xargs -t echo; echo "t: $?"
echo a | xargs nosuch; echo "missing: $?"
printf 'f1\nf2\n' > list; touch f1; xargs ls < list; echo "ls: $?"
