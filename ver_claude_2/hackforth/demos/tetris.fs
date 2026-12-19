\ tetris.fs - тетрис.
\ Управление: стрелки влево/вправо - сдвиг, вверх - поворот, вниз - на шаг вниз,
\ пробел - сбросить вниз, q - выход.
\ Каждая клетка поля - два символа (код 2), поле 10 x 20.

22 constant ox   4 constant oy             \ положение поля на экране (столбец, строка)

200 array board                            \ 0 - пусто, 1 - занято
create pieces                              \ 7 фигур по 4 клетки (x, y) в квадрате 4x4
   0 , 1 ,  1 , 1 ,  2 , 1 ,  3 , 1 ,     \ I
   1 , 1 ,  2 , 1 ,  1 , 2 ,  2 , 2 ,     \ O
   0 , 1 ,  1 , 1 ,  2 , 1 ,  1 , 2 ,     \ T
   1 , 1 ,  2 , 1 ,  0 , 2 ,  1 , 2 ,     \ S
   0 , 1 ,  1 , 1 ,  1 , 2 ,  2 , 2 ,     \ Z
   0 , 1 ,  1 , 1 ,  2 , 1 ,  2 , 2 ,     \ J
   0 , 1 ,  1 , 1 ,  2 , 1 ,  0 , 2 ,     \ L

variable px   variable py                  \ положение квадрата 4x4 на поле
variable pr   variable pt                  \ поворот (0..3) и тип фигуры (0..6)
variable ox0  variable oy0  variable or0   \ для отката хода
variable score  variable alive  variable lines
variable tick   variable speed  variable lk
variable g      variable ry

: bidx ( x y -- addr ) 10 * + board + ;

\ ---- клетки фигуры
: raw ( k -- x y )                         \ k-я клетка фигуры без поворота
   2 * pt @ 8 * + pieces + dup @ swap 1+ @ ;
: rot90 ( x y -- x' y' ) 3 swap - swap ;
: cell-xy ( k -- x y )                     \ клетка с учётом поворота
   raw pr @
   begin dup while  >r rot90 r> 1-  repeat drop ;
: cell-abs ( k -- bx by )                  \ клетка в координатах поля
   cell-xy py @ + swap px @ + swap ;

\ ---- проверки
: free? ( x y -- f )
   over 0 10 within 0= if 2drop 0 exit then
   dup 0 20 within 0= if 2drop 0 exit then
   bidx @ 0= ;
: fits? ( -- f )
   -1  4 0 do  i cell-abs free? and  loop ;

\ ---- рисование
: cellat ( x y -- ) oy + swap 2 * ox + swap at-xy ;
: put ( x y glyph -- ) >r cellat r@ emit r> emit ;
: show ( glyph -- ) g !  4 0 do  i cell-abs g @ put  loop ;
: show-piece 2 show ;
: hide 32 show ;
: paint ( -- )
   20 0 do  10 0 do
      i j bidx @ if i j 2 put else i j 32 put then
   loop loop ;
: show-score ( -- )
   44 8 at-xy ." SCORE " score @ u.
   44 10 at-xy ." LINES " lines @ u. ;
: frame ( -- )
   20 0 do
      ox 1- oy i + at-xy 124 emit
      ox 20 + oy i + at-xy 124 emit
   loop
   ox 1- oy 20 + at-xy  22 0 do 45 emit loop
   44 4 at-xy ." T E T R I S"
   44 13 at-xy ." arrows: move, turn"
   44 14 at-xy ." space drop, q quit" ;

\ ---- ходы
: save px @ ox0 !  py @ oy0 !  pr @ or0 ! ;
: undo ox0 @ px !  oy0 @ py !  or0 @ pr ! ;
: try ( dx dy dr -- ok? )                  \ попробовать сдвиг/поворот
   save hide
   pr @ + 3 and pr !
   py +!  px +!
   fits? dup 0= if undo then
   show-piece ;

: lock ( -- ) 4 0 do  i cell-abs bidx 1 swap !  loop ;

: row-full? ( y -- f )
   -1 10 0 do  over i swap bidx @ 0<> and  loop nip ;
: drop-row ( y -- )
   ry !
   begin ry @ 0 > while
      10 0 do  i ry @ 1- bidx @   i ry @ bidx !  loop
      -1 ry +!
   repeat
   10 0 do  0 i 0 bidx !  loop ;
: clear-lines ( -- )
   0 19
   begin dup 0 < 0= while
      dup row-full? if  dup drop-row  swap 1+ swap  else 1- then
   repeat drop
   dup if
      dup dup * 100 * score +!
      lines +!
      paint show-score
   else drop then ;

: spawn ( -- ) 7 rnd pt !  0 pr !  3 px !  0 py ! ;
: new-piece ( -- alive? ) spawn fits? dup if show-piece then ;

: settle ( -- )
   lock clear-lines  new-piece alive !  show-score
   lines @ 10 / 6 min 350 * 2500 swap - speed ! ;
: step-down ( -- ) 0 1 0 try if exit then settle ;
: hard-drop ( -- ) begin 0 1 0 try 0= until settle ;

: handle ( k -- )
   dup 130 = if -1 0 0 try drop then
   dup 132 = if  1 0 0 try drop then
   dup 131 = if  0 0 1 try drop then
   dup 133 = if  step-down then
   dup  32 = if  hard-drop then
   113 = if 0 alive ! then ;

: poll ( -- k )                            \ клавиша только в момент нажатия
   key? dup lk @ = if drop 0 else dup lk ! then ;

: play ( -- )
   cls frame
   board 200 0 fill
   0 score !  0 lines !  1 alive !  0 tick !  0 lk !  2500 speed !
   new-piece alive !  show-score
   begin alive @ while
      poll ?dup if handle then
      1 tick +!
      tick @ speed @ = if 0 tick ! step-down then
   repeat ;

: main ( -- )
   play
   44 16 at-xy ." GAME OVER"
   44 18 at-xy ." press any key" key drop cls ;
