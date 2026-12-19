\ graphics.fs - графика на экране 512x256: линии, рамки, треугольник Серпинского

variable x0  variable y0  variable x1  variable y1
variable dx  variable dy  variable sx  variable sy  variable er

: line ( x0 y0 x1 y1 -- )            \ линия Брезенхема
   y1 ! x1 ! y0 ! x0 !
   x1 @ x0 @ - abs dx !
   y1 @ y0 @ - abs dy !
   x0 @ x1 @ < if 1 else -1 then sx !
   y0 @ y1 @ < if 1 else -1 then sy !
   dx @ dy @ - er !
   begin
      x0 @ y0 @ pset
      x0 @ x1 @ = y0 @ y1 @ = and 0=
   while
      er @ 2*                        \ e2
      dup dy @ negate > if  dy @ negate er +!  sx @ x0 +!  then
      dx @ < if  dx @ er +!  sy @ y0 +!  then
   repeat ;

: hline ( x y n -- ) begin dup while >r 2dup pset swap 1+ swap r> 1- repeat 3drop ;
: vline ( x y n -- ) begin dup while >r 2dup pset 1+ r> 1- repeat 3drop ;

variable bx  variable by  variable bw  variable bh
: rect ( x y w h -- )                \ рамка
   bh ! bw ! by ! bx !
   bx @ by @ bw @ hline
   bx @ by @ bh @ + 1- bw @ hline
   bx @ by @ bh @ vline
   bx @ bw @ + 1- by @ bh @ vline ;

: star ( -- )                        \ лучи из центра
   256 128
   2dup 20 4 line   2dup 492 4 line   2dup 20 250 line   2dup 492 250 line
   2dup 256 4 line  2dup 256 250 line 2dup 20 128 line   492 128 line ;

variable px  variable py
: rnd3 ( -- 0..2 ) begin random 3 and dup 3 = while drop repeat ;

: sierpinski ( n -- )                \ игра хаоса: n точек
   256 px !  100 py !
   begin dup while
      rnd3
      dup 0= if drop 256 8 else 1 = if 16 246 else 496 246 then then
      py @ + 2/ py !
      px @ + 2/ px !
      px @ py @ pset
      1-
   repeat drop ;

: main ( -- )
   0 0 512 256 rect
   4 4 504 248 rect
   star
   1200 sierpinski
   3 28 at-xy ." graphics demo: lines, rectangles, chaos game " ;
