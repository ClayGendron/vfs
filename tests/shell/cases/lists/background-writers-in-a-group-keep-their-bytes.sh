# tier: language
# world: none
{ echo x > f1 & echo y > f2 & }
wait
mapfile -t a < f1; mapfile -t b < f2
echo "f1=${a[*]} f2=${b[*]}"
