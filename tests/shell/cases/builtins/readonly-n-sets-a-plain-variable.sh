# tier: language
# world: none
# stderr: exact
y=1
readonly -n v=y
declare -p v
v=3; echo "$? $v"
declare -p y
readonly r=1
readonly -n r; echo "again $?"
r=3; echo "not reached"
