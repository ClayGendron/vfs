# tier: language
# world: none
# stderr: exact
( cd -@ ); echo "cd -@ $?"
cd -Z; echo "cd -Z $?"
cd -LZ; echo "cd -LZ $?"
cd -LP /; echo "cd -LP $?"; pwd
