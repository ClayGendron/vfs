# tier: program
# world: none
# stderr: exact
mkdir w; cd w; echo x > a
rm ''; echo "rm=$?"
rm -rf ''; echo "rm-rf=$?"
rm -r ''; echo "rm-r=$?"
mkdir ''; echo "mkdir=$?"
mkdir -p ''; echo "mkdir-p=$?"
touch ''; echo "touch=$?"
rmdir ''; echo "rmdir=$?"
chmod +x ''; echo "chmod=$?"
cp '' a; echo "cp-from=$?"
cp a ''; echo "cp-to=$?"
mv '' a; echo "mv-from=$?"
cd ..; rmdir w 2>/dev/null; ls w
