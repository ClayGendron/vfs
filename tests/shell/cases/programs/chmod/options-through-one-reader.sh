# tier: program
# world: none
# stderr: exact
touch f
chmod --qui +x missing; echo "status=$?"
chmod --n +x f; echo "status=$?"
chmod -j +x f; echo "status=$?"
chmod --nosuch +x f; echo "status=$?"
chmod +x f && chmod -- -x f && test -x f; echo "status=$?"
