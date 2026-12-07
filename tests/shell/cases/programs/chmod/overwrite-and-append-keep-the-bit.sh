# tier: program
# world: none
echo one > s.sh
chmod +x s.sh
echo two > s.sh
test -x s.sh && echo overwrite-kept
echo three >> s.sh
test -x s.sh && echo append-kept
cat s.sh
