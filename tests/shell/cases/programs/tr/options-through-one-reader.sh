# tier: program
# world: seed
# stderr: exact
echo "aa-bb" | tr -sd - a
echo "aa-bb" | tr --del -- -a
echo "aa-bb" | tr --sq b
echo "aa-bb" | tr -j a b; echo "status=$?"
echo "aa-bb" | tr --nosuch a b; echo "status=$?"
