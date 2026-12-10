# tier: program
# world: seed
# stderr: exact
echo new > fresh.txt
cp -i fresh.txt empty.txt; echo "status=$?"
mv -i fresh.txt empty.txt; echo "status=$?"
cp -if fresh.txt empty.txt; echo "status=$?"
mv -fi fresh.txt empty.txt; echo "status=$?"
mv -ni fresh.txt empty.txt; echo "status=$?"
cp -in fresh.txt empty.txt; echo "status=$?"
cp -i fresh.txt new.txt; echo "status=$?"
cat empty.txt new.txt
echo y | cp -i fresh.txt empty.txt; echo "status=$?"
cat empty.txt
echo new > empty.txt
echo n | mv -i fresh.txt empty.txt; echo "status=$?"
mv -if data/words.txt empty.txt; echo "status=$?"
ls; cat empty.txt
mkdir -p into/docs; echo old > into/docs/a.md
cp -ri docs into; echo "status=$?"
cat into/docs/a.md; ls into/docs
mkdir -p d1 d2/d1
mv -i d1 d2; echo "status=$?"
ls -d d1 d2/d1
