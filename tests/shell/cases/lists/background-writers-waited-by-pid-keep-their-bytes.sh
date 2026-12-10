# tier: language
# world: none
echo x > f1 & echo y > f2 & wait $!
wait
mapfile -t b < f2
echo "f2=${b[*]}"
