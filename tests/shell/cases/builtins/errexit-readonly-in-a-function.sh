# tier: language
# world: none
# stderr: exact
set -e
readonly r=1
f() { r=2; echo "in f"; }
f
echo after
