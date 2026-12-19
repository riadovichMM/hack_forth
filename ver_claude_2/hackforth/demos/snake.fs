\ snake.fs - змейка. Стрелки управляют, q - выход.
\ Поле 40x20, символы: 1 - тело, 2 - голова, 4 - еда.

12 constant ox   5 constant oy             \ левый верхний угол поля на экране (столбец, строка)
40 constant fw   20 constant fh            \ ширина и высота поля

200 array sx   200 array sy                \ кольцевой буфер клеток змейки
variable hd   variable tl   variable len   \ индекс головы, хвоста, длина
variable dx   variable dy                  \ направление
variable fx   variable fy                  \ еда
variable score   variable alive
variable tick   variable speed
variable qx   variable qy

: at ( x y -- ) oy + swap ox + swap at-xy ;
: plot ( x y glyph -- ) >r at r> emit ;
: next ( i -- i' ) 1+ dup 200 = if drop 0 then ;

: hit? ( x y -- f )                        \ есть ли тут змейка?
   qy ! qx !  0
   len @ 0 do
      tl @ i + dup 200 < 0= if 200 - then
      dup sx + @ qx @ =
      swap sy + @ qy @ =  and or
   loop ;

: food ( -- )                              \ новая еда в свободной клетке
   begin
      fw rnd fh rnd 2dup hit?
   while 2drop repeat
   fy ! fx !  fx @ fy @ 4 plot ;

: walls ( -- )
   ox 1- oy 1- at-xy fw 2 + 0 do 35 emit loop
   ox 1- oy fh + at-xy fw 2 + 0 do 35 emit loop
   fh 0 do
      ox 1- oy i + at-xy 35 emit
      ox fw + oy i + at-xy 35 emit
   loop ;

: show-score ( -- ) ox oy fh + 2 + at-xy ." score " score @ . ;

: init ( -- )
   cls walls
   3 len !  0 tl !  2 hd !
   3 0 do  18 i + sx i + !  10 sy i + !  loop
   3 0 do  sx i + @ sy i + @ 1 plot  loop
   sx 2 + @ sy 2 + @ 2 plot
   1 dx !  0 dy !
   0 score !  1 alive !  0 tick !  1200 speed !
   food show-score ;

: turn ( dx dy -- )                        \ повернуть, но не назад
   2dup dy @ negate = swap dx @ negate = and if 2drop exit then
   dy ! dx ! ;

: steer ( -- )
   key?
   dup 130 = if -1 0 turn then
   dup 132 = if  1 0 turn then
   dup 131 = if  0 -1 turn then
   dup 133 = if  0 1 turn then
   113 = if 0 alive ! then ;

: move-snake ( -- )
   sx hd @ + @ dx @ +                      \ x новой головы
   sy hd @ + @ dy @ +                      \ y новой головы
   2dup 0 fh within 0=  swap 0 fw within 0=  or if 2drop 0 alive ! exit then
   2dup hit? if 2drop 0 alive ! exit then
   sx hd @ + @ sy hd @ + @ 1 plot          \ старая голова становится телом
   hd @ next hd !
   2dup sy hd @ + ! sx hd @ + !            \ записать новую голову
   2dup 2 plot
   fy @ = swap fx @ = and if               \ съели еду
      1 len +!  1 score +!  show-score
      speed @ 300 > if -60 speed +! then
      food
   else                                    \ иначе хвост уходит
      sx tl @ + @ sy tl @ + @ 32 plot
      tl @ next tl !
   then ;

: main ( -- )
   init
   begin alive @ while
      steer
      1 tick +!
      tick @ speed @ = if 0 tick ! move-snake then
   repeat
   ox 8 + oy 8 + at-xy ." GAME OVER"
   ox 4 + oy 10 + at-xy ." press any key" key drop cls ;
