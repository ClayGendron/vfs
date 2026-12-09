# tier: language
# world: none
echo x > f1 & echo y > f2 & echo z > f3 & wait
for f in f1 f2 f3; do mapfile -t lines < "$f"; echo "$f=${lines[*]}"; done
