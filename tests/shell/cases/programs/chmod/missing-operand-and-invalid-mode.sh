# tier: program
# world: none
# stderr: exact
echo x > f
chmod
echo "status=$?"
chmod +x
echo "status=$?"
chmod abc f
echo "status=$?"
chmod u+x, f
echo "status=$?"
