# tier: language
# world: none
# stderr: exact
readonly r=1
(set -e; for r in 1; do echo in; done; echo "for on")
echo "for $?"
(set -e; r+=2; echo "append on")
echo "append $?"
