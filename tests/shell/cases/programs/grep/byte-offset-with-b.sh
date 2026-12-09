# tier: program
# world: none
printf 'alpha\nbeta é\nAlpha beta\ngamma\n' > a
printf 'beta\n' > b
grep -b beta a
grep -bo beta a
grep -bn -C1 beta a b
grep -bo -i a a
printf 'é beta\n' | grep -bo beta
grep -bc beta a
grep -bl beta a b
echo "status=$?"
