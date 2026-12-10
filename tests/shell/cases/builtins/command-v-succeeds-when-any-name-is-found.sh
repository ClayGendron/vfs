# tier: language
# world: none
# stderr: exact
command -v cd nosuch; echo "status $?"
command -v nosuch cd; echo "status $?"
command -v nosuch; echo "status $?"
