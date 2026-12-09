# tier: program
# world: none
printf 'a b\n' > f
printf 'a b\n' | wc -
printf 'a b\n' | wc - f
printf 'a b\n' | wc -l -
wc f
