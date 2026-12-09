# tier: program
# world: none
printf 'alpha\nbeta\ngamma\n' > a
printf 'beta\n' > b
printf 'none\n' > c
grep -Z beta a b
grep -Zl beta a b c
grep -ZL beta a b c
grep -Zc beta a b
grep --null -n -A1 beta a b
grep -Z beta a
grep -Zbo eta a b
echo "status=$?"
