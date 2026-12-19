\ hello.fs - первая программа на Forth для Hack.
\ Слово main запускается автоматически после загрузки,
\ потом появляется обычное приглашение Forth.

: banner ( -- )
   ." ******************************" cr
   ." *   HELLO FROM HACK FORTH    *" cr
   ." ******************************" cr cr ;

: glyphs ( -- )                      \ служебные символы 1..4 (блоки и шарик)
   ." glyphs: " 1 emit space 2 emit space 3 emit space 4 emit cr ;

: countdown ( -- )
   ." countdown: " 10
   begin dup 0> while dup . 1- repeat
   drop ." liftoff!" cr ;

: pad3 ( n -- n )                    \ добавить пробелы слева для ровных столбцов
   dup 10 < if space then
   dup 100 < if space then ;

: table ( -- )                       \ таблица умножения 9x9
   10 1 do
      10 1 do  j i * pad3 .  loop
      cr
   loop ;

: main ( -- )
   banner glyphs countdown cr
   table cr
   ." try: 1 2 + .   or   words   or   help" cr ;
