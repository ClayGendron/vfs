# tier: language
# world: none
# stderr: exact
echo first-error >&2
for i in 1 2; do while IFS= read -r l; do echo "$i $l"; done <<-END; done
	body
