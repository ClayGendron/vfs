# tier: language
# world: none
# stderr: exact
set -e
x=$((1/0))
echo "next $?"
echo $((1/0))
echo "next $?"
