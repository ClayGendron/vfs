# tier: program
# world: none
# stderr: exact
basename --zero=x a; echo "status=$?"
basename --mult a b
basename --nosuch a; echo "status=$?"
