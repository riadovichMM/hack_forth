# Tiny Forth for Nand2Tetris Hack

A small ahead-of-time Forth-to-Hack-Assembly compiler.

## Requirements

- Python 3.10+
- Nand2Tetris tools (or the online CPU Emulator)

## Build

Place `compiler.py`, `os.fs`, and `program.fs` in one directory and run:

```bash
python compiler.py os.fs program.fs -o output.asm
```

Open `output.asm` in the Nand2Tetris CPU Emulator (or assemble it with the supplied assembler), then run the program.

## Files

- `compiler.py` — Forth tokenizer, dictionary, compiler and Hack assembly generator.
- `os.fs` — small Forth standard-word layer.
- `program.fs` — Hello World example.

## Implemented language subset

- Integer literals: `12`, `-7`
- Stack: `DUP`, `DROP`, `SWAP`, `OVER`, `ROT`
- Arithmetic / logic: `+`, `-`, `AND`, `OR`, `INVERT`, `NEGATE`
- Comparisons: `=`, `<`, `>`, `0=`
- Memory: `@`, `!`, `VARIABLE`, `CONSTANT`
- Definitions: `: NAME ... ;`
- Control flow: `IF ELSE THEN`, `BEGIN UNTIL`, `BEGIN AGAIN`
- `." TEXT"` string display

`." TEXT"` is a compile-time screen operation in this first version: the compiler emits Hack instructions that paint a 5x7 uppercase bitmap into Screen memory starting at pixel (16,16). It is not yet a general terminal or runtime string implementation.

## Stack and memory model

- `RAM[0]` (`SP`) is the data-stack pointer.
- Data stack begins at `RAM[256]`.
- `VARIABLE` allocates one RAM cell beginning at `RAM[16]`.
- `CONSTANT` syntax: `42 CONSTANT ANSWER`.
- Hack screen starts at `RAM[16384]`.

## Example

```forth
: DOUBLE DUP + ;
21 DOUBLE
```

The result remains on the data stack. Multiplication (`*`) and numeric output are not part of this initial version.
