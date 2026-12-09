# tier: language
# world: none
# stderr: exact
v=1; export v; export -n v; declare -p v
export w=2; export -n w; declare -p w
