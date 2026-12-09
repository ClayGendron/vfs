# tier: program
# world: none
# stderr: exact
echo abc | tr a; echo "status=$?"
echo abc | tr -ds a; echo "status=$?"
