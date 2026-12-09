# tier: program
# world: seed
# stderr: exact
touch -cm nofile; ls nofile; echo "status=$?"
touch --no-c nofile; ls nofile; echo "status=$?"
touch --n x; echo "status=$?"
touch -j x; echo "status=$?"
touch --nosuch x; echo "status=$?"
touch -- -z && ls -- -z
