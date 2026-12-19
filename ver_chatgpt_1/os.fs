\\ Tiny Forth OS/library for Hack.
\\ Definitions here are expanded by the compiler before code generation.

: 2DUP OVER OVER ;
: 2DROP DROP DROP ;
: NIP SWAP DROP ;
: TUCK SWAP OVER ;
: 1+ 1 + ;
: 1- 1 - ;
: 2* DUP + ;
\\ The demo uses ."..." which the compiler renders directly into Hack screen RAM.
