# tier: language
# world: none
# stderr: exact
( export -i x ); echo "export -i $?"
( export -l ); echo "export -l $?"
( export -Z ); echo "export -Z $?"
( readonly -i x ); echo "readonly -i $?"
( readonly -x ); echo "readonly -x $?"
( readonly -Z ); echo "readonly -Z $?"
