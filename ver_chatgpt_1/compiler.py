#!/usr/bin/env python3
"""
Tiny Forth -> Hack Assembly compiler for Nand2Tetris.

Usage:
    python compiler.py os.fs program.fs -o output.asm

This is an ahead-of-time compiler: Forth source is translated to Hack assembly.
The data stack starts at RAM[256], and RAM[0] is the stack pointer.
"""

from __future__ import annotations
import argparse
import re
from pathlib import Path

SCREEN = 16384
STACK_BASE = 256
MAX_STACK = 2048

FONT = {
    " ": ["00000"]*7,
    "A": ["01110","10001","10001","11111","10001","10001","10001"],
    "B": ["11110","10001","10001","11110","10001","10001","11110"],
    "C": ["01111","10000","10000","10000","10000","10000","01111"],
    "D": ["11110","10001","10001","10001","10001","10001","11110"],
    "E": ["11111","10000","10000","11110","10000","10000","11111"],
    "F": ["11111","10000","10000","11110","10000","10000","10000"],
    "G": ["01111","10000","10000","10111","10001","10001","01111"],
    "H": ["10001","10001","10001","11111","10001","10001","10001"],
    "I": ["11111","00100","00100","00100","00100","00100","11111"],
    "J": ["00111","00010","00010","00010","10010","10010","01100"],
    "K": ["10001","10010","10100","11000","10100","10010","10001"],
    "L": ["10000","10000","10000","10000","10000","10000","11111"],
    "M": ["10001","11011","10101","10101","10001","10001","10001"],
    "N": ["10001","11001","10101","10011","10001","10001","10001"],
    "O": ["01110","10001","10001","10001","10001","10001","01110"],
    "P": ["11110","10001","10001","11110","10000","10000","10000"],
    "Q": ["01110","10001","10001","10001","10101","10010","01101"],
    "R": ["11110","10001","10001","11110","10100","10010","10001"],
    "S": ["01111","10000","10000","01110","00001","00001","11110"],
    "T": ["11111","00100","00100","00100","00100","00100","00100"],
    "U": ["10001","10001","10001","10001","10001","10001","01110"],
    "V": ["10001","10001","10001","10001","10001","01010","00100"],
    "W": ["10001","10001","10001","10101","10101","10101","01010"],
    "X": ["10001","10001","01010","00100","01010","10001","10001"],
    "Y": ["10001","10001","01010","00100","00100","00100","00100"],
    "Z": ["11111","00001","00010","00100","01000","10000","11111"],
    "!": ["00100","00100","00100","00100","00100","00000","00100"],
    ".": ["00000","00000","00000","00000","00000","00110","00110"],
    ",": ["00000","00000","00000","00000","00110","00100","01000"],
    ":": ["00000","00110","00110","00000","00110","00110","00000"],
    "-": ["00000","00000","00000","11111","00000","00000","00000"],
    "?": ["01110","10001","00001","00010","00100","00000","00100"],
}

TOKEN_RE = re.compile(r'\.\s*"([^"]*)"|"([^"]*)"|(\([^)]*\))|(\\[^\n]*)|(\S+)')

def tokenize(source: str):
    out = []
    for m in TOKEN_RE.finditer(source):
        if m.group(1) is not None:
            out.append(("STRING", m.group(1)))
        elif m.group(2) is not None:
            out.append(("STRING", m.group(2)))
        elif m.group(3) is not None or m.group(4) is not None:
            continue
        else:
            out.append(("WORD", m.group(5)))
    return out

class Compiler:
    def __init__(self):
        self.asm = []
        self.label_id = 0
        self.definitions = {}
        self.variables = {}
        self.constants = {}
        self.next_ram = 16
        self.tokens = []
        self.i = 0
        self.call_depth = 0

    def emit(self, *lines):
        self.asm.extend(lines)

    def label(self, prefix="L"):
        self.label_id += 1
        return f"{prefix}_{self.label_id}"

    def push_d(self):
        self.emit("@SP", "A=M", "M=D", "@SP", "M=M+1")

    def pop_d(self):
        self.emit("@SP", "AM=M-1", "D=M")

    def push_number(self, n):
        n = int(n)
        if not -32768 <= n <= 32767:
            raise ValueError(f"Число вне диапазона 16-bit: {n}")
        if n >= 0:
            self.emit(f"@{n}", "D=A")
        elif n == -32768:
            self.emit("@32767", "D=A", "D=D+1")
        else:
            self.emit(f"@{-n}", "D=A", "D=-D")
        self.push_d()

    def screen_text(self, text):
        # Render uppercase 5x7 text at x=16, y=16. Unknown chars become '?'.
        x0, y0 = 16, 16
        pixels = {}
        x = x0
        for ch in text.upper():
            glyph = FONT.get(ch, FONT["?"])
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        px, py = x + gx, y0 + gy
                        addr = SCREEN + py * 32 + px // 16
                        bit_index = px % 16
                        pixels[addr] = pixels.get(addr, 0) | (1 << bit_index)
            x += 6
        for addr, value in sorted(pixels.items()):
            # A-instructions are signed 15-bit constants. For a 16-bit
            # bitmap with bit 15 set, load its complement and invert D.
            if value <= 32767:
                self.emit(f"@{value}", "D=A")
            else:
                self.emit(f"@{65535 - value}", "D=A", "D=!D")
            self.emit(f"@{addr}", "M=D")

    def parse_definitions(self, tokens):
        i = 0
        executable = []
        while i < len(tokens):
            kind, tok = tokens[i]
            if kind == "WORD" and tok == ":":
                if i + 1 >= len(tokens):
                    raise SyntaxError("После ':' ожидается имя слова")
                name = tokens[i+1][1].upper()
                i += 2
                body = []
                while i < len(tokens) and not (tokens[i][0] == "WORD" and tokens[i][1] == ";"):
                    body.append(tokens[i])
                    i += 1
                if i >= len(tokens):
                    raise SyntaxError(f"Не найден ';' в определении {name}")
                self.definitions[name] = body
                i += 1
            elif kind == "WORD" and tok.upper() == "VARIABLE":
                name = tokens[i+1][1].upper()
                self.variables[name] = self.next_ram
                self.next_ram += 1
                i += 2
            elif kind == "WORD" and tok.upper() == "CONSTANT":
                name = tokens[i+1][1].upper()
                # CONSTANT consumes the preceding literal in this compact implementation.
                if not executable or executable[-1][0] != "WORD" or not re.fullmatch(r"-?\d+", executable[-1][1]):
                    raise SyntaxError("CONSTANT должен следовать за числом: 42 CONSTANT ANSWER")
                self.constants[name] = int(executable.pop()[1])
                i += 2
            else:
                executable.append(tokens[i])
                i += 1
        return executable

    def expand_definitions(self, tokens, chain=()):
        expanded = []
        for kind, tok in tokens:
            name = tok.upper()
            if kind == "WORD" and name in self.definitions:
                if name in chain or len(chain) >= 40:
                    raise RuntimeError(f"Рекурсивное определение пока не поддерживается: {name}")
                expanded.extend(self.expand_definitions(self.definitions[name], chain + (name,)))
            else:
                expanded.append((kind, tok))
        return expanded

    def compile_tokens(self, tokens):
        self.tokens = self.expand_definitions(tokens)
        self.i = 0
        while self.i < len(self.tokens):
            kind, tok = self.tokens[self.i]
            self.i += 1
            if kind == "STRING":
                self.screen_text(tok)
            else:
                self.compile_word(tok.upper())

    def compile_word(self, w):
        if w in self.definitions:
            self.compile_user_word(w)
        elif w in self.variables:
            self.emit(f"@{self.variables[w]}", "D=A")
            self.push_d()
        elif w in self.constants:
            self.push_number(self.constants[w])
        elif re.fullmatch(r"-?\d+", w):
            self.push_number(int(w))
        elif w == ".":
            # Print top of stack as a small decimal number is intentionally
            # omitted in this first version; keep the value available instead.
            raise NotImplementedError("Числовой вывод '.' пока не реализован; текст выводится через .\"...\"")
        elif w == "DROP":
            self.pop_d()
        elif w == "DUP":
            self.emit("@SP", "A=M-1", "D=M")
            self.push_d()
        elif w == "SWAP":
            self.pop_d(); self.emit("@R13", "M=D")  # b
            self.pop_d(); self.emit("@R14", "M=D")  # a
            self.emit("@R13", "D=M"); self.push_d()  # b
            self.emit("@R14", "D=M"); self.push_d()  # a
        elif w == "OVER":
            self.emit("@SP", "A=M-1", "D=M", "@R13", "M=D",
                       "@SP", "A=M-1", "A=A-1", "D=M")
            self.push_d()
        elif w == "ROT":
            # (a b c -- b c a)
            self.pop_d(); self.emit("@R13", "M=D")  # c
            self.pop_d(); self.emit("@R14", "M=D")  # b
            self.pop_d(); self.emit("@R15", "M=D")  # a
            self.emit("@R14", "D=M"); self.push_d()
            self.emit("@R13", "D=M"); self.push_d()
            self.emit("@R15", "D=M"); self.push_d()
        elif w == "+":
            self.pop_d(); self.emit("@R13", "M=D")
            self.pop_d(); self.emit("@R13", "D=D+M"); self.push_d()
        elif w == "-":
            self.pop_d(); self.emit("@R13", "M=D")
            self.pop_d(); self.emit("@R13", "D=D-M"); self.push_d()
        elif w == "AND":
            self.pop_d(); self.emit("@R13", "M=D")
            self.pop_d(); self.emit("@R13", "D=D&M"); self.push_d()
        elif w == "OR":
            # Hack has no OR comp; De Morgan: ~(~a & ~b)
            self.pop_d(); self.emit("D=!D", "@R13", "M=D")
            self.pop_d(); self.emit("D=!D", "@R13", "D=D&M", "D=!D"); self.push_d()
        elif w == "INVERT":
            self.pop_d(); self.emit("D=!D"); self.push_d()
        elif w == "NEGATE":
            self.pop_d(); self.emit("D=-D"); self.push_d()
        elif w == "0=":
            self.pop_d()
            yes, end = self.label("TRUE"), self.label("END")
            self.emit(f"@{yes}", "D;JEQ", "D=0", f"@{end}", "0;JMP",
                      f"({yes})", "D=-1", f"({end})")
            self.push_d()
        elif w in ("=", "<", ">"):
            self.pop_d(); self.emit("@R13", "M=D")
            self.pop_d()
            yes, end = self.label("CMP_TRUE"), self.label("CMP_END")
            self.emit("@R13", "D=D-M")
            jump = {"=":"JEQ", "<":"JLT", ">":"JGT"}[w]
            self.emit(f"@{yes}", f"D;{jump}", "D=0", f"@{end}", "0;JMP",
                      f"({yes})", "D=-1", f"({end})")
            self.push_d()
        elif w == "@":
            self.pop_d(); self.emit("A=D", "D=M"); self.push_d()
        elif w == "!":
            self.pop_d(); self.emit("@R13", "M=D")
            self.pop_d(); self.emit("@R13", "A=M", "M=D")
        elif w == "IF":
            end = self.label("IF_END")
            self.pop_d()
            self.emit(f"@{end}", "D;JEQ")
            # Compile until ELSE or THEN.
            self.compile_until({"ELSE", "THEN"})
            stop = self.tokens[self.i-1][1].upper()
            if stop == "ELSE":
                finish = self.label("IF_FINISH")
                self.emit(f"@{finish}", "0;JMP", f"({end})")
                self.compile_until({"THEN"})
                self.emit(f"({finish})")
            else:
                self.emit(f"({end})")
        elif w == "BEGIN":
            start = self.label("BEGIN")
            self.emit(f"({start})")
            self.compile_until({"UNTIL", "AGAIN"})
            stop = self.tokens[self.i-1][1].upper()
            if stop == "UNTIL":
                self.pop_d()
                self.emit(f"@{start}", "D;JEQ")
            else:
                self.emit(f"@{start}", "0;JMP")
        elif w in ("ELSE", "THEN", "UNTIL", "AGAIN", ";"):
            raise SyntaxError(f"Неожиданное управляющее слово: {w}")
        elif w == "CR":
            # Newline is a no-op in the fixed-position text demo.
            pass
        elif w == "EMIT":
            raise NotImplementedError("EMIT пока не реализован; используйте .\"ТЕКСТ\"")
        else:
            raise SyntaxError(f"Неизвестное слово Forth: {w}")

    def compile_until(self, stops):
        while self.i < len(self.tokens):
            kind, tok = self.tokens[self.i]
            self.i += 1
            if kind == "WORD" and tok.upper() in stops:
                return
            if kind == "STRING":
                self.screen_text(tok)
            else:
                self.compile_word(tok.upper())
        raise SyntaxError(f"Не найдено закрывающее слово: {' или '.join(stops)}")

    def compile(self, source_files):
        all_tokens = []
        for path in source_files:
            all_tokens.extend(tokenize(Path(path).read_text(encoding="utf-8")))
        executable = self.parse_definitions(all_tokens)
        self.emit("// Tiny Forth for Hack - generated by compiler.py",
                  "// RAM[0] = data stack pointer; data stack begins at RAM[256]",
                  "@256", "D=A", "@SP", "M=D")
        self.compile_tokens(executable)
        self.emit("(HALT)", "@HALT", "0;JMP")
        return "\n".join(self.asm) + "\n"

def main():
    parser = argparse.ArgumentParser(description="Compile Forth source to Hack assembly")
    parser.add_argument("files", nargs="+", help="Forth source files, in compilation order")
    parser.add_argument("-o", "--output", default="output.asm", help="output .asm file")
    args = parser.parse_args()
    compiler = Compiler()
    try:
        result = compiler.compile(args.files)
        Path(args.output).write_text(result, encoding="utf-8")
        print(f"OK: {args.output} generated ({len(result.splitlines())} assembly lines)")
    except Exception as exc:
        raise SystemExit(f"Compiler error: {exc}")

if __name__ == "__main__":
    main()
