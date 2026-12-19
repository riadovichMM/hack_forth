\ lib.fs - маленькая библиотека (первый файл)
: stars ( n -- ) begin dup 0> while 42 emit 1- repeat drop ;
: line-of ( n -- ) stars cr ;
: square ( n -- ) dup 0 do dup line-of loop drop ;
