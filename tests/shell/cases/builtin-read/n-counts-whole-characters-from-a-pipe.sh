# tier: language
# world: none
printf 'héllo\n' | { read -n 2 x; echo "pipe x=[$x]"; }
read -n 3 y <<< 'ab\cd'
echo "escape at the count y=[$y]"
printf 'a\\é\\bc\n' | { read -n 3 z; echo "pipe z=[$z]"; }
