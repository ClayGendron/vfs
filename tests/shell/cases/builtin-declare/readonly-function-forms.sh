# tier: language
# world: none
f() { echo f-body; }
readonly -f f
declare -F f
declare -Fp f
readonly -pf f
echo "pf status=$?"
unset f
echo "unset status=$? $(f)"
readonly -f nosuch 2>&1
echo "missing status=$?"
export -p q=4
echo "q=$q"
declare -p q
