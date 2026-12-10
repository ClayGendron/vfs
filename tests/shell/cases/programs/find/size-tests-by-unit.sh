# tier: program
# world: seed
echo 'under 1k:'
find . -type f -size -1k | sort
echo 'exactly 1 block:'
find . -type f -size 1 | sort
echo 'over 100 bytes:'
find . -type f -size +100c | sort
echo 'exactly 40 bytes:'
find . -type f -size 40c
echo 'words and megabytes:'
find docs -type f -size 16w -o -type f -size -1M -name 'b*'
echo "status=$?"
