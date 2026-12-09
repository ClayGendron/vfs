# tier: language
# world: none
# stderr: exact
declare -A m
k=
m[$k]=y; echo "same line"
echo "status=$? count=${#m[@]}"
