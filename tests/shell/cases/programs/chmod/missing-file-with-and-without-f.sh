# tier: program
# world: none
# stderr: exact
echo x > f
chmod +x nope f
echo "status=$?"
test -x f && echo f-set
chmod -f +x nope
echo "status=$?"
