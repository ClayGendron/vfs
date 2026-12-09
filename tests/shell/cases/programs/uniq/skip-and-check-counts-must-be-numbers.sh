# tier: program
# world: none
# stderr: exact
printf 'a b\n' > f
uniq -f abc f; echo "status=$?"
uniq -s abc f; echo "status=$?"
uniq -w abc f; echo "status=$?"
uniq --skip-fields=-1 f; echo "status=$?"
uniq -w 99999999999999999999 f; echo "status=$?"
