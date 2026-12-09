# tier: language
# world: none
# stderr: exact
f() { g; }
g() { caller; caller 0; caller 1; caller 5; echo "status $?"; }
f
