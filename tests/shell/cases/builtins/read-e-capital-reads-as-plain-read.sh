# tier: language
# world: none
# stderr: exact
read -E x <<< hi; echo "$? $x"
read -rE y <<< "a\b"; echo "$? $y"
