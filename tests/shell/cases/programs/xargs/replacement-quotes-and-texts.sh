# tier: program
# world: none
# stderr: exact
printf '  lead  x\n"b c" d\n' | xargs -I{} echo [{}]
echo "a'b" | xargs -I{} echo {}; echo "unmatched: $?"
echo a | xargs -n0 echo; echo "zero: $?"
echo a | xargs -I{} -n1 echo {}
printf 'a\nb\n' | xargs -n2 -I{} echo {}
printf 'a\nb\nc\n' | xargs -I{} -n2 echo {}
: > data.txt
echo x | xargs ./data.txt; echo "not a command: $?"
