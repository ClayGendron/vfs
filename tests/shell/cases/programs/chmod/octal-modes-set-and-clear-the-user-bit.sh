# tier: program
# world: none
echo x > f
for mode in 755 644 700 600 4755 0755 0 744 5; do
  chmod "$mode" f
  test -x f && echo "$mode x" || echo "$mode -"
done
