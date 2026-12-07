# tier: program
# world: none
printf 'echo hi\n' > t.sh
chmod +x t.sh
cp t.sh u.sh
mv t.sh v.sh
test -x u.sh && test -x v.sh && echo kept
chmod 644 u.sh; test -x u.sh || echo cleared
mkdir d; cp v.sh d/; mv d e
test -x e/v.sh && echo tree-kept
