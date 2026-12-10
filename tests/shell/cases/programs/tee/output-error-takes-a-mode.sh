# tier: program
# world: none
# stderr: exact
echo x | tee --output-error=warn
echo x | tee --output-error=bogus; echo "status=$?"
