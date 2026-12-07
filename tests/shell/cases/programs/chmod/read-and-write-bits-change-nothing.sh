# tier: program
# world: none
echo hi > f
chmod 000 f
echo "status=$?"
cat f
echo "status=$?"
