# tier: language
# world: none
for c in $'\f' $'\r'; do
  IFS="$c"
  v="a${c}${c}b"
  set -- $v
  echo "count=$#"
  IFS="$c" read -r x y <<< "${c}p${c}${c}q"
  echo "[$x][$y]"
done
IFS=
x=""
f() { echo "$#"; }
f $x "$x" $x
