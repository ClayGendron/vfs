# tier: language
# world: none
declare -A m=([k]=v)
declare -n r='m[k]'
echo "r=$r len=${#r}"
r+=w
echo "m[k]=${m[k]}"
a=(1 2 3)
declare -n e='a[2]'
e+=0
echo "a=${a[*]}"
declare -n s=s 2>&1
echo "status=$?"
