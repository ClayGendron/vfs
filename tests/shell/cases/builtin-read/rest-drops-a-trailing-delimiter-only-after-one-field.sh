# tier: language
# world: none
for s in '1,2,' '1,2,,' '1,2, ' '1,2 ,' '1, 2 , '; do
  IFS=, read a b <<< "$s"
  echo "comma [$s] a=[$a] b=[$b]"
  IFS=', ' read a b <<< "$s"
  echo "comma-space [$s] a=[$a] b=[$b]"
done
