# tier: language
# world: none
# stderr: exact
set -e
readonly r=1
r=2 true
echo "next $?"
