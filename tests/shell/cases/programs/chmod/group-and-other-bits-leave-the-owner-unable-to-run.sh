# tier: program
# world: none
echo x > f
chmod go+x f; test -x f && echo go-x || echo go-not
chmod u+x f
chmod go-x f; test -x f && echo still || echo lost
chmod 644 f; chmod u=g f; test -x f && echo copied || echo copied-none
chmod +x f; chmod u=g f; test -x f && echo copied-x || echo copied-none
chmod -x f; chmod +X f; test -x f && echo X-set || echo X-kept-clear
chmod u+x,g-w f; test -x f && echo list || echo list-none
chmod a=rx f; test -x f && echo eq-rx
chmod u=rw f; test -x f || echo eq-rw
