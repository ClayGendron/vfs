# tier: language
# world: none
# stderr: exact
set -e
readonly r=1
if r=2; then echo then; else echo else; fi
echo next
