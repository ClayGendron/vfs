# tier: language
# world: none
x=global
f() {
  local x=local
  declare -g x="from-$x"
  declare -gi n=2+3
  declare -g -a arr=(one two)
  echo "in f: x=$x n=$n"
}
f
echo "after f: x=$x n=$n arr=${arr[*]}"
