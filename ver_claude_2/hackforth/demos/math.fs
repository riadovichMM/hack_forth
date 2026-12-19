\ math.fs - вычисления: факториал, Фибоначчи, НОД, простые числа

: fact ( n -- n! )                   \ n! для n >= 1
   1 swap
   begin dup 1 > while
      dup >r * r> 1-
   repeat drop ;

: fib ( n -- f )                     \ n-е число Фибоначчи
   0 1 rot
   begin dup while
      >r swap over + r> 1-
   repeat drop drop ;

: gcd ( a b -- g )                   \ наибольший общий делитель
   begin dup while tuck mod repeat drop ;

200 array flags                      \ решето Эратосфена: flags[i] = 1, если i составное

: mark ( p -- )                      \ отметить кратные p
   dup dup +
   begin dup 200 < while
      1 over flags + !
      over +
   repeat drop drop ;

: ?cr ( -- ) curx @ 57 > if cr then ;   \ перенос строки до того, как число не поместится

: primes ( -- )
   200 2 do
      flags i + @ 0= if  ?cr i .  i mark  then
   loop cr ;

: facts ( -- )
   8 1 do  i . ." ! = " i fact u. cr  loop ;

: fibs ( -- )
   ." fib: " 20 0 do  ?cr i fib u.  loop cr ;

: main ( -- )
   ." --- factorials ---" cr facts cr
   fibs cr
   ." gcd(48,18) = " 48 18 gcd . cr
   ." gcd(1071,462) = " 1071 462 gcd . cr cr
   ." --- primes below 200 ---" cr primes ;
