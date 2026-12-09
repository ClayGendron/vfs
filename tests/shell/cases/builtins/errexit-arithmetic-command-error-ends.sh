# tier: language
# world: none
# stderr: exact
set -e
((1/0))
echo "next $?"
