# tier: program
# world: none
printf 'a b\nc\n' | xargs echo
printf 'a b c d e' | xargs -n 2 echo
printf 'x y\nz\n' | xargs -I {} echo [{}]
printf 'one\0two words\0' | xargs -0 -n 1 echo
printf 'p,q,r' | xargs -d , echo
echo "'a b' c\\ d" | xargs -n 1 echo
printf '' | xargs echo none
printf '' | xargs -r echo none
printf 'k\n' | xargs
