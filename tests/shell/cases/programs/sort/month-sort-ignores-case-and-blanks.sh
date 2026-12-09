# tier: program
# world: none
printf 'Mar\nJan\nfeb\n  apr\nxyz\nDECEMBER\n\nja\n' | sort -M
echo --
printf 'Mar\nJan\nfeb\n  apr\nxyz\n' | sort -Mr
