# tier: language
# world: none
# stderr: exact
y=1
readonly -n v=y
declare -p v
v=3; echo "$? $v"
declare -p y
