# tier: program
# world: none
# stderr: exact
timeout 5 echo hi; echo "echo: $?"
timeout 5 false; echo "false: $?"
printf 'a\nb\n' > f; timeout 5 cat f | head -n 1
timeout 0 true; echo "zero: $?"
timeout x true; echo "bad: $?"
timeout 5; echo "none: $?"
timeout 5 nosuch; echo "missing: $?"
