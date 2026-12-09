# tier: program
# world: none
# stderr: exact
printf 'hello\n' > a.txt; : > empty
stat -c '%n %s %F' a.txt empty
stat --format=%s a.txt
stat --printf='%n|%F\n' a.txt
stat -c %n nope; echo "missing: $?"
