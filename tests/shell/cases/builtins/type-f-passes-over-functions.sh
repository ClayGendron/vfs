# tier: language
# world: none
# stderr: exact
f() { :; }
type -f f; echo "status $?"
type -f cd; echo "status $?"
type -tf f; echo "status $?"
