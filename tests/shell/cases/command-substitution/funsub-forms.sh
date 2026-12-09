# tier: language
# world: none
n=0
a="${ n=$((n + 1)); echo "one $n"; }"
b=${
  for i in 1 2 3; do echo "line $i"; done
}
c=${ echo "outer ${ echo inner; }"; }
REPLY=kept
d=${| REPLY="v$n"; }
echo "[$a] [$b] [$c] [$d] n=$n REPLY=$REPLY"
f() { local r=${ echo in-f; }; echo "$r"; }
f
declare -f f
