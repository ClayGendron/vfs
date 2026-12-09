# tier: program
# world: seed
# stderr: exact
echo one | tee -ai -- -f
echo two | tee --app -- -f
cat -- -f
echo x | tee -j y; echo "status=$?"
echo x | tee --nosuch y; echo "status=$?"
