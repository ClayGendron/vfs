# tier: program
# world: none
echo x > f
chmod 755 f
chmod -x f
echo "status=$?"
test -x f || echo cleared
chmod 644 f
chmod -rwx,u+x f
echo "status=$?"
test -x f && echo set
