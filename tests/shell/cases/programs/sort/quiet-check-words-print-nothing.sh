# tier: program
# world: none
# stderr: exact
printf 'b\na\n' | sort --check=quiet; echo "status=$?"
printf 'b\na\n' | sort --check=silent; echo "status=$?"
printf 'b\na\n' | sort -C; echo "status=$?"
printf 'a\nb\n' | sort -C; echo "status=$?"
