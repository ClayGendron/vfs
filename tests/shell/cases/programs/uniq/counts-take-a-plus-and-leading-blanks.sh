# tier: program
# world: none
# stderr: exact
printf 'x a\ny a\nxb\nyb\n' > f
uniq -f +1 f; echo "status=$?"
uniq -s ' 1' f; echo "status=$?"
uniq -w '  +1' f; echo "status=$?"
uniq -f '1 ' f; echo "status=$?"
