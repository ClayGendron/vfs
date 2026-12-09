# tier: program
# world: none
# stderr: exact
printf "a\na\nb\nc\nc\n" > f
uniq --all-repeated=separate f
echo ---
uniq --all-repeated=prepend f
echo ---
uniq --all-repeated=none f
uniq --all-repeated=bogus f; echo "status=$?"
