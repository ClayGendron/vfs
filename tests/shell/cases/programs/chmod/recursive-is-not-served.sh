# tier: program
# world: none
mkdir d
echo x > d/f
chmod -R +x d
echo "status=$?"
test -x d/f && echo set || echo unset
