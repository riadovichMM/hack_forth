# -*- coding: utf-8 -*-
# ============================================================================
#  HACK FORTH — Forth и «ОС» для компьютера Hack из nand2tetris
#
#  Один файл: ассемблер Hack, эмулятор Hack (ROM+RAM+экран 512x256+клавиатура),
#  генератор forth.asm (ассемблерные примитивы + кросс-компилятор Forth),
#  окно tkinter.
#
#  python3 hackforth.py                  окно с эмулятором
#  python3 hackforth.py --asm forth.asm  записать forth.asm (для CPU Emulator из nand2tetris)
#  python3 hackforth.py --hack forth.hack  записать forth.hack (бинарный код, по строке на команду)
#  python3 hackforth.py --selftest       проверка без окна
# ============================================================================
import os
import sys
import time

# ------------------------------------------------------------------ карта RAM --
SCREEN, SCREEN_END, KBD = 16384, 24576, 24576
SP, RP, IP, W = 0, 1, 2, 3                 # регистры Forth-машины живут в RAM[0..3]
DSTACK, RSTACK = 256, 320                  # дно стека данных и стека возвратов (по 64 слова)
TIB, WBUF, FONT = 384, 512, 640            # строка ввода, буфер слова, шрифт 128x8 слов
DICT0 = 1664                               # начало словаря
V = dict(state=16, base=17, toin=18, ntib=19, dp=20, latest=21, curx=22, cury=23,
         seed=24, ud=25, uc=26, tp=27, tl=28, tneg=29)
BOOTTHREAD = 60                            # RAM[60..61] = xt слова cold
COLS, ROWS = 64, 32                        # текстовая консоль 64x32, клетка 8x8

# ------------------------------------------------------------ ассемблер Hack --
PREDEF = {'SP': 0, 'LCL': 1, 'ARG': 2, 'THIS': 3, 'THAT': 4, 'SCREEN': 16384, 'KBD': 24576}
PREDEF.update({'R%d' % i: i for i in range(16)})

_C6 = {'0': '101010', '1': '111111', '-1': '111010', 'D': '001100', 'A': '110000',
       '!D': '001101', '!A': '110001', '-D': '001111', '-A': '110011', 'D+1': '011111',
       'A+1': '110111', 'D-1': '001110', 'A-1': '110010', 'D+A': '000010', 'D-A': '010011',
       'A-D': '000111', 'D&A': '000000', 'D|A': '010101'}
COMP = {}
for _k, _v in _C6.items():
    COMP[_k] = '0' + _v
    if 'A' in _k:
        COMP[_k.replace('A', 'M')] = '1' + _v
_ALIAS = {'A+D': 'D+A', 'M+D': 'D+M', '1+D': 'D+1', 'A&D': 'D&A', 'M&D': 'D&M', 'A|D': 'D|A', 'M|D': 'D|M'}
DEST = {'': '000', 'M': '001', 'D': '010', 'MD': '011', 'DM': '011', 'A': '100', 'AM': '101',
        'MA': '101', 'AD': '110', 'DA': '110', 'AMD': '111', 'ADM': '111', 'MAD': '111'}
JUMP = {'': '000', 'JGT': '001', 'JEQ': '010', 'JGE': '011', 'JLT': '100', 'JNE': '101',
        'JLE': '110', 'JMP': '111'}


class AsmError(Exception):
    pass


def assemble(lines):
    """Ассемблер Hack. Возвращает (список 16-битных слов, таблица меток)."""
    syms = dict(PREDEF)
    clean = []
    pc = 0
    for ln in lines:
        s = ln.split('//')[0].strip()
        if not s:
            continue
        s = s.replace(' ', '')
        if s[0] == '(':
            name = s[1:-1]
            if name in syms and name not in PREDEF:
                raise AsmError('duplicate label ' + name)
            syms[name] = pc
            continue
        clean.append(s)
        pc += 1
    out, nextvar = [], 16
    for s in clean:
        if s[0] == '@':
            v = s[1:]
            if v.isdigit():
                n = int(v)
            else:
                if v not in syms:
                    syms[v] = nextvar
                    nextvar += 1
                n = syms[v]
            if n > 32767:
                raise AsmError('constant too big: ' + s)
            out.append(n)
        else:
            dest, jump = '', ''
            body = s
            if ';' in body:
                body, jump = body.split(';')
            if '=' in body:
                dest, body = body.split('=')
            comp = _ALIAS.get(body, body)
            if comp not in COMP or dest not in DEST or jump not in JUMP:
                raise AsmError('bad instruction: ' + s)
            out.append(int('111' + COMP[comp] + DEST[dest] + JUMP[jump], 2))
    labels = {k: v for k, v in syms.items() if k not in PREDEF}
    return out, labels


_REV = {v: k for k, v in COMP.items() if not (k.find('M') >= 0 and False)}
_REV_C = {}
for _k, _v in COMP.items():
    _REV_C.setdefault(_v, _k)
_REV_D = {'000': '', '001': 'M', '010': 'D', '011': 'MD', '100': 'A', '101': 'AM', '110': 'AD', '111': 'AMD'}
_REV_J = {v: k for k, v in JUMP.items()}


def disasm(ins):
    if ins < 32768:
        return '@%d' % ins
    b = format(ins, '016b')
    comp = _REV_C.get(b[3:10], '?')
    d, j = _REV_D[b[10:13]], _REV_J[b[13:16]]
    return (d + '=' if d else '') + comp + (';' + j if j else '')


# ------------------------------------------------------------ эмулятор Hack --
def _mk(expr):
    return eval('lambda D,y:(%s)&65535' % expr)


_EXPR = {'101010': '0', '111111': '1', '111010': '65535', '001100': 'D', '110000': 'y',
         '001101': '~D', '110001': '~y', '001111': '-D', '110011': '-y', '011111': 'D+1',
         '110111': 'y+1', '001110': 'D-1', '110010': 'y-1', '000010': 'D+y', '010011': 'D-y',
         '000111': 'y-D', '000000': 'D&y', '010101': 'D|y'}
_F = [lambda D, y: 0] * 128
for _bits, _e in _EXPR.items():
    _f = _mk(_e)
    _F[int('0' + _bits, 2)] = _f
    _F[int('1' + _bits, 2)] = _f


class HackCPU:
    """Процессор Hack: регистры A, D, PC; ROM 32K; RAM 16K + экран 8K + клавиатура."""

    def __init__(self, rom=()):
        self.rom = list(rom) + [0] * (65536 - len(rom))
        self.ram = [0] * 65536
        self.A = self.D = self.pc = 0
        self.dirty = []

    def load(self, rom):
        self.rom = list(rom) + [0] * (65536 - len(rom))
        self.reset(clear_ram=True)

    def reset(self, clear_ram=False):
        self.A = self.D = self.pc = 0
        if clear_ram:
            self.ram[:] = [0] * 65536
            self.dirty[:] = range(SCREEN, SCREEN_END)

    def run(self, n):
        rom, ram, F, dirty = self.rom, self.ram, _F, self.dirty
        A, D, pc = self.A, self.D, self.pc
        i = 0
        while i < n:
            i += 1
            ins = rom[pc]
            if ins < 32768:                       # @value
                A = ins
                pc += 1
                continue
            val = F[(ins >> 6) & 127](D, ram[A] if ins & 4096 else A)
            a_old = A
            if ins & 8:                           # dest M
                ram[A] = val
                if 16384 <= A < 24576:
                    dirty.append(A)
            if ins & 16:                          # dest D
                D = val
            if ins & 32:                          # dest A
                A = val
            j = ins & 7
            if j:
                s = val - 65536 if val & 32768 else val
                if (j & 4 and s < 0) or (j & 2 and s == 0) or (j & 1 and s > 0):
                    pc = a_old
                    continue
            pc += 1
        self.A, self.D, self.pc = A, D, pc
        return i

# ------------------------------------------------- ассемблерные примитивы Forth --
# Модель: «шитый код» с косвенной адресацией.
#   RAM[0]=SP  RAM[1]=RP  RAM[2]=IP  RAM[3]=W  (стек данных растёт вверх, SP — первая свободная ячейка)
#   слово = заголовок в RAM; xt = адрес ячейки кода (CFA); [CFA] = адрес ROM обработчика.
MACROS = {
    'PUSHD': ['@0           // SP', 'A=M          // A = первая свободная ячейка стека', 'M=D          // *SP = D',
              '@0', 'M=M+1        // SP++'],
    'POPD': ['@0           // SP', 'AM=M-1       // SP--, A = адрес вершины', 'D=M          // D = вершина'],
    'RPUSHD': ['@1           // RP', 'A=M', 'M=D          // *RP = D', '@1', 'M=M+1        // RP++'],
    'RPOPD': ['@1           // RP', 'AM=M-1       // RP--', 'D=M          // D = вершина стека возвратов'],
    'JNEXT': ['@NEXT', '0;JMP        // к следующему слову нити'],
    'TOP': ['@0', 'A=M-1       // A = адрес вершины стека'],
    'SHL1': ['A=D          // в Hack нет D+D: удваиваем через A', 'D=D+A        // D *= 2'],
    'SHL8': ['A=D', 'D=D+A'] * 8,
}

# (имя в Forth, метка, текст кода)
PRIMS = []


def prim(name, label, text):
    PRIMS.append((name, label, text.strip('\n')))


def hidden(label, text):
    PRIMS.append((None, label, text.strip('\n')))


hidden('NEXT', '''
(NEXT)               // внутренний интерпретатор: выполнить следующее слово нити
@2                   // IP
A=M                  // A = IP
D=M                  // D = xt (адрес ячейки кода слова)
@2
M=M+1                // IP++
@3
M=D                  // W = xt
A=D
A=M                  // A = [xt] = адрес машинного кода слова
0;JMP                // переходим в код слова
''')

hidden('DOCOL', '''
(DOCOL)              // вход в определение «: ... ;»
@2
D=M                  // D = IP (куда вернуться)
RPUSHD               // положили на стек возвратов
@3
D=M+1                // D = W+1 = первое слово тела
@2
M=D                  // IP = тело
JNEXT
''')

prim('exit', 'P_EXIT', '''
(P_EXIT)             // exit: возврат из определения
RPOPD
@2
M=D                  // IP = снятое со стека возвратов
JNEXT
''')

hidden('DOVAR', '''
(DOVAR)              // слово-переменная: кладёт адрес своих данных (W+1)
@3
D=M+1
PUSHD
JNEXT
''')

hidden('DOCON', '''
(DOCON)              // слово-константа: кладёт значение из W+1
@3
A=M+1
D=M
PUSHD
JNEXT
''')

hidden('DOCREATE', '''
(DOCREATE)           // слово от create: кладёт адрес данных (W+2); если есть does>-нить, входит в неё
@3
D=M
@2
D=D+A                // D = W+2
PUSHD
@3
A=M+1
D=M                  // D = ячейка does> (0, если нет)
@NEXT
D;JEQ                // нет does> — готово
@4
M=D                  // R4 = нить does>
@2
D=M
RPUSHD               // сохранить IP
@4
D=M
@2
M=D                  // IP = нить does>
JNEXT
''')

prim('lit', 'P_LIT', '''
(P_LIT)              // lit: число из следующей ячейки нити -> на стек
@2
A=M
D=M                  // D = число
@2
M=M+1                // IP++
PUSHD
JNEXT
''')

prim('branch', 'P_BRANCH', '''
(P_BRANCH)           // безусловный переход: IP = [IP]
@2
A=M
D=M
@2
M=D
JNEXT
''')

prim('0branch', 'P_ZBRANCH', '''
(P_ZBRANCH)          // переход, если вершина = 0
POPD
@ZB_TAKE
D;JEQ                // ноль -> переход
@2
M=M+1                // иначе пропустить адрес
JNEXT
(ZB_TAKE)
@2
A=M
D=M
@2
M=D                  // IP = [IP]
JNEXT
''')

prim('execute', 'P_EXECUTE', '''
(P_EXECUTE)          // execute ( xt -- )
POPD
@3
M=D                  // W = xt
A=D
A=M                  // A = код слова
0;JMP
''')

prim('dup', 'P_DUP', '''
(P_DUP)
TOP
D=M
PUSHD
JNEXT
''')

prim('drop', 'P_DROP', '''
(P_DROP)
@0
M=M-1
JNEXT
''')

prim('swap', 'P_SWAP', '''
(P_SWAP)             // swap ( a b -- b a )
TOP
D=M
@4
M=D                  // R4 = b
@0
A=M-1
A=A-1
D=M                  // D = a
@0
A=M-1
M=D                  // вершина = a
@4
D=M
@0
A=M-1
A=A-1
M=D                  // второй = b
JNEXT
''')

prim('over', 'P_OVER', '''
(P_OVER)             // over ( a b -- a b a )
@0
A=M-1
A=A-1
D=M
PUSHD
JNEXT
''')

prim('rot', 'P_ROT', '''
(P_ROT)              // rot ( a b c -- b c a )
@0
A=M-1
A=A-1
A=A-1
D=M
@4
M=D                  // R4 = a
@0
A=M-1
A=A-1
D=M                  // D = b
@0
A=M-1
A=A-1
A=A-1
M=D                  // [a] = b
@0
A=M-1
D=M                  // D = c
@0
A=M-1
A=A-1
M=D                  // [b] = c
@4
D=M
@0
A=M-1
M=D                  // [c] = a
JNEXT
''')

prim('>r', 'P_TOR', '''
(P_TOR)
POPD
RPUSHD
JNEXT
''')

prim('r>', 'P_RFROM', '''
(P_RFROM)
RPOPD
PUSHD
JNEXT
''')

prim('r@', 'P_RFETCH', '''
(P_RFETCH)           // r@ и i
@1
A=M-1
D=M
PUSHD
JNEXT
''')
PRIMS.append(('i', 'P_RFETCH', None))

prim('+', 'P_PLUS', '''
(P_PLUS)
@0
AM=M-1               // SP--
D=M                  // D = верхнее
A=A-1
M=D+M                // второе += верхнее
JNEXT
''')

prim('-', 'P_MINUS', '''
(P_MINUS)
@0
AM=M-1
D=M
A=A-1
M=M-D                // второе -= верхнее
JNEXT
''')

prim('and', 'P_AND', '''
(P_AND)
@0
AM=M-1
D=M
A=A-1
M=D&M
JNEXT
''')

prim('or', 'P_OR', '''
(P_OR)
@0
AM=M-1
D=M
A=A-1
M=D|M
JNEXT
''')

prim('xor', 'P_XOR', '''
(P_XOR)              // в Hack нет XOR: a^b = (a|b) - (a&b)
@0
AM=M-1
D=M
@4
M=D                  // R4 = b
@0
A=M-1
D=M                  // D = a
@4
D=D|M
@5
M=D                  // R5 = a|b
@0
A=M-1
D=M
@4
D=D&M                // D = a&b
@5
D=M-D                // D = (a|b)-(a&b)
@0
A=M-1
M=D
JNEXT
''')

prim('invert', 'P_INVERT', '''
(P_INVERT)
@0
A=M-1
M=!M
JNEXT
''')

prim('negate', 'P_NEGATE', '''
(P_NEGATE)
@0
A=M-1
M=-M
JNEXT
''')

prim('1+', 'P_INC', '''
(P_INC)
@0
A=M-1
M=M+1
JNEXT
''')

prim('1-', 'P_DEC', '''
(P_DEC)
@0
A=M-1
M=M-1
JNEXT
''')

prim('2*', 'P_TWOSTAR', '''
(P_TWOSTAR)
@0
A=M-1
D=M
M=D+M
JNEXT
''')

prim('0=', 'P_ZEQ', '''
(P_ZEQ)              // 0= ( x -- флаг )
@0
A=M-1
D=M
M=-1                 // считаем «истина»
@ZEQ_END
D;JEQ
@0
A=M-1
M=0                  // нет — «ложь»
(ZEQ_END)
JNEXT
''')

prim('0<', 'P_ZLT', '''
(P_ZLT)
@0
A=M-1
D=M
M=-1
@ZLT_END
D;JLT
@0
A=M-1
M=0
(ZLT_END)
JNEXT
''')

prim('=', 'P_EQ', '''
(P_EQ)
POPD                 // D = b
@0
A=M-1
D=M-D                // D = a-b
M=-1
@EQ_END
D;JEQ
@0
A=M-1
M=0
(EQ_END)
JNEXT
''')

prim('<', 'P_LT', '''
(P_LT)               // a b < : a<b со знаком (с учётом переполнения)
POPD
@4
M=D                  // R4 = b
@0
A=M-1
D=M
@5
M=D                  // R5 = a
@4
D=M
@LT_BNEG
D;JLT                // b < 0
@5
D=M
@LT_T
D;JLT                // b>=0, a<0 -> истина
@LT_CMP
0;JMP
(LT_BNEG)
@5
D=M
@LT_F
D;JGE                // b<0, a>=0 -> ложь
(LT_CMP)             // знаки совпадают: a-b не переполняется
@5
D=M
@4
D=D-M
@LT_T
D;JLT
(LT_F)
@0
A=M-1
M=0
JNEXT
(LT_T)
@0
A=M-1
M=-1
JNEXT
''')

prim('u<', 'P_ULT', '''
(P_ULT)              // a<b без знака
POPD
@4
M=D
@0
A=M-1
D=M
@5
M=D
@4
D=M
@ULT_BNEG
D;JLT                // b >= 32768
@5
D=M
@LT_F
D;JLT                // b<32768, a>=32768 -> ложь
@LT_CMP
0;JMP
(ULT_BNEG)
@5
D=M
@LT_T
D;JGE                // b>=32768, a<32768 -> истина
@LT_CMP
0;JMP
''')

prim('@', 'P_FETCH', '''
(P_FETCH)            // @ ( адрес -- значение )
@0
A=M-1
D=M                  // D = адрес
A=D
D=M                  // D = RAM[адрес]
@0
A=M-1
M=D
JNEXT
''')
PRIMS.append(('c@', 'P_FETCH', None))

prim('!', 'P_STORE', '''
(P_STORE)            // ! ( x адрес -- )
POPD
@4
M=D                  // R4 = адрес
POPD                 // D = x
@4
A=M
M=D                  // RAM[адрес] = x
JNEXT
''')
PRIMS.append(('c!', 'P_STORE', None))

prim('+!', 'P_PLUSSTORE', '''
(P_PLUSSTORE)        // +! ( n адрес -- )
POPD
@4
M=D
POPD
@4
A=M
M=D+M
JNEXT
''')

prim('sp0', 'P_SP0', '''
(P_SP0)              // сбросить стек данных
@256
D=A
@0
M=D
JNEXT
''')

prim('rp0', 'P_RP0', '''
(P_RP0)              // сбросить стек возвратов
@320
D=A
@1
M=D
JNEXT
''')

prim('depth', 'P_DEPTH', '''
(P_DEPTH)
@0
D=M
@256
D=D-A
PUSHD
JNEXT
''')

prim('lshift', 'P_LSHIFT', '''
(P_LSHIFT)           // lshift ( x n -- x<<n )
POPD
@4
M=D                  // R4 = n
(LS_L)
@4
D=M
@LS_E
D;JLE
@0
A=M-1
D=M
M=D+M                // x *= 2
@4
M=M-1
@LS_L
0;JMP
(LS_E)
JNEXT
''')

prim('rshift', 'P_RSHIFT', '''
(P_RSHIFT)           // rshift ( x n -- x>>n ), логический сдвиг, по одному биту
POPD
@4
M=D                  // R4 = n
(RS_N)
@4
D=M
@RS_E
D;JLE
@0
A=M-1
D=M
@5
M=D                  // R5 = x
@6
M=0                  // R6 = результат
@2
D=A
@7
M=D                  // R7 = маска источника (2, 4, ...)
@1
D=A
@8
M=D                  // R8 = маска приёмника (1, 2, ...)
@15
D=A
@9
M=D                  // R9 = счётчик 15
(RS_B)
@5
D=M
@7
D=D&M
@RS_SKIP
D;JEQ                // бита нет — пропустить
@8
D=M
@6
M=D|M                // результат |= приёмник
(RS_SKIP)
@7
D=M
M=D+M                // маска источника *= 2
@8
D=M
M=D+M                // маска приёмника *= 2
@9
MD=M-1
@RS_B
D;JGT
@6
D=M
@0
A=M-1
M=D                  // вершина = результат
@4
M=M-1
@RS_N
0;JMP
(RS_E)
JNEXT
''')

prim('(do)', 'P_DO', '''
(P_DO)               // (do) ( предел начало -- ) R: предел, индекс
POPD
@4
M=D                  // R4 = начало
POPD
RPUSHD               // предел
@4
D=M
RPUSHD               // индекс
JNEXT
''')

prim('(loop)', 'P_LOOP', '''
(P_LOOP)             // индекс++ ; если достиг предела — выйти, иначе IP = [IP]
@1
A=M-1
M=M+1                // индекс++
D=M
A=A-1
D=D-M                // D = индекс - предел
@LOOP_EXIT
D;JEQ
@2
A=M
D=M
@2
M=D                  // IP = начало цикла
JNEXT
(LOOP_EXIT)
@1
M=M-1
@1
M=M-1                // выбросить параметры цикла
@2
M=M+1                // пропустить адрес начала
JNEXT
''')

prim('(+loop)', 'P_PLOOP', '''
(P_PLOOP)            // (+loop) ( n -- ): выход, когда пересекли границу предел-1/предел
POPD
@4
M=D                  // R4 = n
@1
A=M-1
D=M                  // D = индекс
A=A-1
D=D-M                // D = индекс - предел = d
@5
M=D                  // R5 = d
@4
D=D+M                // D = d + n
@6
M=D                  // R6 = d'
@1
A=M-1
D=M
@4
D=D+M
@1
A=M-1
M=D                  // индекс += n
@5
D=M
@PL_DPOS
D;JGE
@6
D=M
@PL_EXIT
D;JGE                // d<0, d'>=0 -> конец
@PL_CONT
0;JMP
(PL_DPOS)
@6
D=M
@PL_EXIT
D;JLT                // d>=0, d'<0 -> конец
(PL_CONT)
@2
A=M
D=M
@2
M=D
JNEXT
(PL_EXIT)
@1
M=M-1
@1
M=M-1
@2
M=M+1
JNEXT
''')

prim('j', 'P_J', '''
(P_J)                // индекс внешнего цикла
@1
A=M-1
A=A-1
A=A-1
D=M
PUSHD
JNEXT
''')

prim('unloop', 'P_UNLOOP', '''
(P_UNLOOP)
@1
M=M-1
@1
M=M-1
JNEXT
''')

prim('(s")', 'P_PSQUOTE', '''
(P_PSQUOTE)          // строка в коде: [длина][символы...] -> ( адрес длина )
@2
A=M
D=M                  // D = длина
@4
M=D                  // R4 = длина
@2
D=M+1                // D = IP+1 = адрес символов
PUSHD
@4
D=M
PUSHD
@4
D=M
@2
M=D+M                // IP += длина
@2
M=M+1                // IP += 1 (ячейка длины)
JNEXT
''')

prim('(docol)', 'P_PDOCOL', '''
(P_PDOCOL)
@DOCOL
D=A
PUSHD
JNEXT
''')
prim('(dovar)', 'P_PDOVAR', '''
(P_PDOVAR)
@DOVAR
D=A
PUSHD
JNEXT
''')
prim('(docon)', 'P_PDOCON', '''
(P_PDOCON)
@DOCON
D=A
PUSHD
JNEXT
''')
prim('(docreate)', 'P_PDOCREATE', '''
(P_PDOCREATE)
@DOCREATE
D=A
PUSHD
JNEXT
''')


prim('(halt)', 'P_HALT', '''
(P_HALT)             // (halt): остановка (бесконечный цикл), нужна сборщику программ
(HALT_L)
@HALT_L
0;JMP
''')


def _cell_addr(p, with_x=True):
    """Общий кусок: R5 = адрес первого слова клетки (cury*256+curx/2), R6 = curx&1."""
    t = '''
@23
D=M                  // cury
SHL8                 // * 256 (слов на строку текста)
@16384
D=D+A
@5
M=D                  // R5 = SCREEN + cury*256
@22
D=M
@6
M=D                  // R6 = curx (потом curx mod 2)
@7
M=0                  // R7 = curx / 2
(%(p)s_H)
@6
D=M
@2
D=D-A
@%(p)s_HE
D;JLT                // осталось меньше 2
@6
M=D
@7
M=M+1
@%(p)s_H
0;JMP
(%(p)s_HE)
@7
D=M
@5
M=D+M                // R5 += curx/2
''' % {'p': p}
    return t


prim('draw', 'P_DRAW', '''
(P_DRAW)             // draw ( c -- ): нарисовать символ в клетке (curx, cury)
POPD                 // D = код символа
SHL1
SHL1
SHL1                 // * 8 (8 строк на символ)
@640
D=D+A                // + FONT
@4
M=D                  // R4 = адрес первой строки глифа
''' + _cell_addr('DR') + '''
@8
D=A                  // D = 8
@8
M=D                  // R8 = счётчик строк
(DR_ROW)
@4
A=M
D=M
@9
M=D                  // R9 = строка глифа (8 бит)
@6
D=M
@DR_ODD
D;JGT                // нечётный столбец -> старший байт слова
@255
D=!A                 // D = 0xFF00
@5
A=M
D=D&M                // оставить старший байт слова
@9
D=D|M                // добавить глиф в младший байт
@DR_ST
0;JMP
(DR_ODD)
@9
D=M
SHL8                 // глиф << 8
@10
M=D
@5
A=M
D=M
@255
D=D&A                // оставить младший байт слова
@10
D=D|M
(DR_ST)
@5
A=M
M=D                  // записать слово в экран
@4
M=M+1                // следующая строка глифа
@32
D=A
@5
M=D+M                // следующая пиксельная строка (+32 слова)
@8
MD=M-1
@DR_ROW
D;JGT
JNEXT
''')

prim('cursor', 'P_CURSOR', '''
(P_CURSOR)           // инвертировать клетку курсора (XOR 0xFF / 0xFF00)
''' + _cell_addr('CU') + '''
@6
D=M
@CU_ODD
D;JGT
@255
D=A                  // чётный столбец: маска 0x00FF
@CU_M
0;JMP
(CU_ODD)
@255
D=!A                 // нечётный столбец: маска 0xFF00
(CU_M)
@9
M=D                  // R9 = маска
@8
D=A
@8
M=D                  // R8 = счётчик строк
(CU_ROW)
@5
A=M
D=M                  // D = слово
@9
D=D&M
@10
M=D                  // R10 = слово & маска
@5
A=M
D=M
@9
D=D|M
@10
D=D-M                // (w|m)-(w&m) = w^m
@5
A=M
M=D
@32
D=A
@5
M=D+M
@8
MD=M-1
@CU_ROW
D;JGT
JNEXT
''')

prim('scroll', 'P_SCROLL', '''
(P_SCROLL)           // сдвинуть экран на одну строку текста вверх, нижнюю очистить
@16640
D=A                  // SCREEN + 256
@5
M=D                  // источник
@16384
D=A
@6
M=D                  // приёмник
@7936
D=A
@7
M=D                  // 8192-256 слов
(SC_L)
@5
A=M
D=M
@6
A=M
M=D
@5
M=M+1
@6
M=M+1
@7
MD=M-1
@SC_L
D;JGT
@256
D=A
@7
M=D                  // очистить последние 256 слов
(SC_C)
@6
A=M
M=0
@6
M=M+1
@7
MD=M-1
@SC_C
D;JGT
JNEXT
''')

prim('fill', 'P_FILL', '''
(P_FILL)             // fill ( адрес n x -- )
POPD
@6
M=D                  // R6 = x
POPD
@7
M=D                  // R7 = n
POPD
@5
M=D                  // R5 = адрес
(FILL_L)
@7
D=M
@FILL_E
D;JLE
@6
D=M
@5
A=M
M=D
@5
M=M+1
@7
M=M-1
@FILL_L
0;JMP
(FILL_E)
JNEXT
''')

prim('move', 'P_MOVE', '''
(P_MOVE)             // move ( откуда куда n -- ), копирование вперёд
POPD
@7
M=D
POPD
@6
M=D
POPD
@5
M=D
(MV_L)
@7
D=M
@MV_E
D;JLE
@5
A=M
D=M
@6
A=M
M=D
@5
M=M+1
@6
M=M+1
@7
M=M-1
@MV_L
0;JMP
(MV_E)
JNEXT
''')

prim('(key)', 'P_KEY', '''
(P_KEY)              // дождаться нажатия и отпускания клавиши, вернуть код
(KEY_W1)
@24576
D=M
@KEY_W1
D;JEQ                // ждём нажатия
@4
M=D                  // R4 = код
(KEY_W2)
@24576
D=M
@KEY_W2
D;JNE                // ждём отпускания
@4
D=M
PUSHD
JNEXT
''')

prim('find', 'P_FIND', '''
(P_FIND)             // find ( a -- xt флаг | a 0 ), флаг 1 = immediate, -1 = обычное
POPD
@4
M=D                  // R4 = a (счётная строка)
@21
D=M
@5
M=D                  // R5 = L (латест)
(FD_LOOP)
@5
D=M
@FD_FAIL
D;JEQ                // дошли до конца словаря
@5
A=M+1
D=M                  // длина и флаги
@95
D=D&A                // маска 0x5F: флаг immediate игнорируем, «скрыто» — нет
@4
A=M
D=D-M                // сравнить с длиной искомого
@FD_NEXT
D;JNE
@4
A=M
D=M
@6
M=D                  // R6 = k = длина
(FD_CH)
@6
D=M
@FD_MATCH
D;JEQ                // все символы совпали
@4
D=M
@6
A=D+M
D=M                  // D = a[k]
@7
M=D
@5
D=M+1
@6
A=D+M
D=M                  // D = слово[k]
@7
D=D-M
@FD_NEXT
D;JNE
@6
M=M-1
@FD_CH
0;JMP
(FD_NEXT)
@5
A=M
D=M
@5
M=D                  // L = следующее слово словаря
@FD_LOOP
0;JMP
(FD_MATCH)           // xt = L + 2 + длина
@5
A=M+1
D=M
@31
D=D&A
@5
D=D+M
@2
D=D+A
PUSHD
@5
A=M+1
D=M
@128
D=D&A
@FD_IMM
D;JNE
D=-1
PUSHD
JNEXT
(FD_IMM)
D=1
PUSHD
JNEXT
(FD_FAIL)
@4
D=M
PUSHD
D=0
PUSHD
JNEXT
''')


def expand(text):
    out = []
    for ln in text.split('\n'):
        key = ln.split('//')[0].strip()
        if key in MACROS:
            out.append('// --- %s' % key)
            out.extend(MACROS[key])
        else:
            out.append(ln)
    return out

# ----------------------------------------------------------- исходник Forth-ядра --
# Слова, помеченные «const», — это константы (адреса переменных); остальное — определения на Forth.
# Эти определения кросс-компилируются в «нити» (списки xt) и кладутся в RAM при загрузке.
NUCLEUS = r"""
\ ====== константы: адреса системных переменных и областей RAM ======
const state 16
const base 17
const >in 18
const #tib 19
const dp 20
const latest 21
const curx 22
const cury 23
const seed 24
const ud 25
const uc 26
const tp 27
const tl 28
const tneg 29
const tib 384
const wbuf 512
const font 640
const screen 16384
const kbd 24576
const bl 32

\ ====== стековые и простые слова ======
: nip swap drop ;
: tuck swap over ;
: 2dup over over ;
: 2drop drop drop ;
: 3drop drop drop drop ;
: -rot rot rot ;
: 2swap rot >r rot r> ;
: ?dup dup if dup then ;
: <> = invert ;
: > swap < ;
: u> swap u< ;
: 0> 0 > ;
: here dp @ ;
: abs dup 0< if negate then ;
: min 2dup < if drop else nip then ;
: max 2dup < if nip else drop then ;
: 2/ dup 0< swap 1 rshift swap if $8000 or then ;
: hex 16 base ! ;
: decimal 10 base ! ;
: allot ( n -- ) here over + $3FFF u> if ." dict full" cr abort then dp +! ;
: , ( x -- ) here $3FFF u> if ." dict full" cr abort then here ! 1 allot ;
: c, , ;
: count ( a -- a+1 n ) dup 1+ swap @ ;

\ ====== экран: консоль 64x32, клетка 8x8 (два символа в одном слове) ======
: cr 0 curx ! 1 cury +! cury @ 32 < 0= if scroll 31 cury ! then ;
: emit ( c -- )
   dup 10 = if drop cr exit then
   dup 8 = if drop curx @ if -1 curx +! then exit then
   $7F and draw 1 curx +! curx @ 64 = if cr then ;
: type ( a n -- ) begin dup while over @ emit swap 1+ swap 1- repeat 2drop ;
: space bl emit ;
: spaces ( n -- ) begin dup 0> while space 1- repeat drop ;
: cls screen 8192 0 fill 0 curx ! 0 cury ! ;
: page cls ;
: at-xy ( x y -- ) cury ! curx ! ;

\ ====== клавиатура ======
: key ( -- c ) cursor (key) cursor ;
: expect ( a -- u )
   0
   begin
      key
      dup 128 = if drop cr nip exit then
      dup 129 = if
         drop dup if 1- 8 emit bl emit 8 emit then
      else
         dup 32 < over 126 > or if drop
         else
            over 100 < if dup emit >r 2dup + r> swap ! 1+ else drop then
         then
      then
   again ;

\ ====== арифметика (в Hack нет ни умножения, ни деления) ======
: * ( a b -- p )
   0 >r
   begin dup while
      dup 1 and if over r> + >r then
      1 rshift swap 2* swap
   repeat 2drop r> ;
: u/mod ( n d -- r q )
   ud !  0 16 uc !
   begin
      dup 0< >r
      swap dup 0< 1 and >r  2* swap
      2* r> or
      r>
      over ud @ u< 0= or
      if ud @ - swap 1 or swap then
      -1 uc +!  uc @ 0=
   until
   swap ;
: /mod ( n1 n2 -- r q )
   over 0< >r
   2dup xor 0< >r
   abs swap abs swap
   u/mod
   r> if negate then
   swap r> if negate then swap ;
: / /mod nip ;
: mod /mod drop ;

\ ====== вывод чисел ======
: digit>c ( n -- c ) dup 10 < if '0' + else 87 + then ;
: (u.) ( u -- ) base @ u/mod swap digit>c swap ?dup if recurse then emit ;
: u. (u.) space ;
: . dup 0< if '-' emit negate then u. ;
: ? @ . ;
: (.s) depth if >r recurse r> dup . then ;
: .s ." <" depth . ." > " (.s) cr ;

\ ====== разбор входного потока ======
: eol? >in @ #tib @ < 0= ;
: tc tib >in @ + @ ;
: word ( c -- a )
   >r
   begin eol? 0= tc r@ = and while 1 >in +! repeat
   0
   begin eol? 0= tc r@ <> and over 100 < and while
      tc over wbuf + 1+ !  1+  1 >in +!
   repeat
   eol? 0= if 1 >in +! then
   r> drop wbuf ! wbuf ;
: lower ( c -- c' ) dup 64 > over 91 < and if 32 + then ;
: fold ( a -- )
   dup @
   begin dup while
      over over + dup @ lower swap !
      1-
   repeat 2drop ;
: token bl word dup fold ;

\ ====== словарь ======
: >xt ( l -- xt ) dup 1+ @ $1F and + 2 + ;
: digit ( c -- n|-1 )
   lower dup '0' -
   dup 10 u< if nip else
      drop 'a' - dup 26 u< if 10 + else drop -1 then
   then
   dup base @ u< 0= if drop -1 then ;
: number? ( a -- n -1 | 0 )
   base @ >r
   dup 1+ tp !  @ tl !  0 tneg !
   tl @ 0= if r> drop 0 exit then
   tp @ @ '$' = if 16 base ! 1 tp +! -1 tl +! then
   tp @ @ '-' = if -1 tneg ! 1 tp +! -1 tl +! then
   tl @ 0= if r> base ! 0 exit then
   0
   begin tl @ while
      tp @ @ digit
      dup 0< if 2drop r> base ! 0 exit then
      swap base @ * +
      1 tp +!  -1 tl +!
   repeat
   tneg @ if negate then
   r> base ! -1 ;

\ ====== компилятор ======
: literal ( n -- ) ['] lit , , ; immediate
: reveal latest @ 1+ dup @ $40 invert and swap ! ;
: header ( a -- )
   here latest @ , latest !
   dup @ $40 or ,
   dup @ >r 1+
   begin r@ while dup @ , 1+ r> 1- >r repeat
   r> drop drop ;
: undefined wbuf count type ."  ?" cr abort ;
: ' token find 0= if undefined then ;
: ['] ' literal ; immediate
: [ 0 state ! ; immediate
: ] -1 state ! ;
: immediate latest @ 1+ dup @ $80 or swap ! ;
: : token header (docol) , -1 state ! ;
: ; ['] exit , reveal 0 state ! ; immediate
: recurse latest @ >xt , ; immediate
: create token header (docreate) , 0 , reveal ;
: variable token header (dovar) , 0 , reveal ;
: constant token header (docon) , , reveal ;
: (does>) r> latest @ >xt 1+ ! ;
: does> ['] (does>) , ; immediate

\ ====== управляющие структуры ======
: if ['] 0branch , here 0 , ; immediate
: then here swap ! ; immediate
: else ['] branch , here 0 , swap here swap ! ; immediate
: begin here ; immediate
: until ['] 0branch , , ; immediate
: again ['] branch , , ; immediate
: while ['] 0branch , here 0 , ; immediate
: repeat swap ['] branch , , here swap ! ; immediate
: do ['] (do) , here ; immediate
: loop ['] (loop) , , ; immediate
: +loop ['] (+loop) , , ; immediate

\ ====== строки, комментарии, символы ======
: str, ( a -- ) ['] (s") , dup @ 1+ begin dup while over @ , swap 1+ swap 1- repeat 2drop ;
: s" '"' word str, ; immediate
: ." '"' word state @ if str, ['] type , else count type then ; immediate
: ( ')' word drop ; immediate
: \ #tib @ >in ! ; immediate
: char bl word 1+ @ ;
: [char] char literal ; immediate

\ ====== интерпретатор и оболочка ======
: interpret
   begin
      token dup @
   while
      find ?dup
      if
         1 = state @ 0= or
         if execute else , then
      else
         number?
         if state @ if literal then
         else undefined then
      then
   repeat drop ;
: query tib expect #tib ! 0 >in ! ;
: quit
   0 state !
   begin
      query interpret
      state @ 0= if ."  ok" then cr
   again ;
: abort sp0 rp0 quit ;

\ ====== утилиты ======
: words latest @ begin dup while
      dup 1+ @ $1F and
      curx @ over + 63 > if cr then
      over 2 + swap type space
      @
   repeat drop cr ;
: random seed @ dup 7 lshift xor dup 9 rshift xor dup 8 lshift xor dup seed ! ;
: pixel ( x y -- mask a )
   5 lshift over 4 rshift + screen +
   swap 15 and 1 swap lshift swap ;
: pset ( x y -- ) pixel dup @ rot or swap ! ;
: pclr ( x y -- ) pixel dup @ rot invert and swap ! ;
: pinv ( x y -- ) pixel dup @ rot xor swap ! ;
: delay ( n -- ) 0 do 200 0 do loop loop ;
: key? ( -- c ) kbd @ ;
: cells ;
: cell+ 1+ ;
: 2+ 2 + ;
: 0<> 0= invert ;
: within ( n lo hi -- f ) over - >r - r> u< ;
: array ( n -- ) create here over 0 fill allot ;
: rnd ( n -- r ) random 32767 and swap mod ;
: on ( a -- ) -1 swap ! ;
: off ( a -- ) 0 swap ! ;
: ++ ( a -- ) 1 swap +! ;
: help
   ." words    - list of words" cr
   ." 1 2 + .  - arithmetic" cr
   ." : sq dup * ;   - define a word" cr
   ." 10 0 do i . loop   - loops (inside definitions)" cr
   ." 100 50 pset   - set pixel (x y)" cr
   ." screen kbd    - addresses of video RAM and keyboard" cr ;
: cold
   cls
   ." HACK FORTH" cr
   ." Forth on the nand2tetris Hack computer" cr
   ." type help or words" cr cr
   quit ;
"""


# ------------------------------------------------------ кросс-компилятор Forth --
class FError(Exception):
    pass


class FCross:
    """Компилирует NUCLEUS в «образ RAM»: словарь с шитым кодом."""

    def __init__(self):
        self.cells = {}
        self.here = DICT0
        self.latest = 0
        self.words = {}
        self.cs = []
        self.cur = None
        self.comp = False
        self.src, self.pos = '', 0
        self.heads = {}

    def put(self, v):
        self.cells[self.here] = v
        self.here += 1

    def header(self, name):
        self.heads[self.here] = name
        self.put(self.latest)
        self.latest = self.here - 1
        self.put(len(name))
        for ch in name:
            self.put(ord(ch))
        self.words[name] = self.here
        return self.here

    def xt(self, name):
        return self.words.get(name, ('xt', name))

    # --- лексер
    def tok(self):
        s, n, p = self.src, len(self.src), self.pos
        while p < n and s[p].isspace():
            p += 1
        if p >= n:
            self.pos = p
            return None
        q = p
        while q < n and not s[q].isspace():
            q += 1
        self.pos = q
        return s[p:q]

    def parse(self, ch):
        p = self.pos + 1
        q = self.src.index(ch, p)
        self.pos = q + 1
        return self.src[p:q]

    def skipline(self):
        q = self.src.find('\n', self.pos)
        self.pos = len(self.src) if q < 0 else q + 1

    @staticmethod
    def num(t):
        if len(t) == 3 and t[0] == "'" and t[2] == "'":
            return ord(t[1])
        try:
            if t[0] == '$':
                return int(t[1:], 16) & 0xFFFF
            return int(t, 10) & 0xFFFF
        except ValueError:
            return None

    def strlit(self, s):
        self.put(self.xt('(s")'))
        self.put(len(s))
        for ch in s:
            self.put(ord(ch))

    # --- примитивы из ассемблера
    def add_prims(self):
        for name, label, _ in PRIMS:
            if name is None:
                continue
            self.header(name)
            self.put(('rom', label))

    def compile_src(self, src):
        self.src, self.pos = src, 0
        while True:
            t = self.tok()
            if t is None:
                break
            if not self.comp:
                self.top(t)
            else:
                self.body(t)
        if self.comp:
            raise FError('unfinished definition ' + str(self.cur))

    def top(self, t):
        if t == ':':
            name = self.tok()
            self.cur = name
            self.header(name)
            self.put(('rom', 'DOCOL'))
            self.comp = True
        elif t == 'const':
            name, val = self.tok(), self.num(self.tok())
            self.header(name)
            self.put(('rom', 'DOCON'))
            self.put(val)
        elif t == 'immediate':
            self.cells[self.latest + 1] |= 0x80
        elif t == '(':
            self.parse(')')
        elif t == '\\':
            self.skipline()
        else:
            raise FError('top-level token: ' + t)

    def body(self, t):
        c = self.cells
        if t == ';':
            self.put(self.xt('exit'))
            self.comp = False
        elif t == '(':
            self.parse(')')
        elif t == '\\':
            self.skipline()
        elif t == 'if':
            self.put(self.xt('0branch')); self.cs.append(self.here); self.put(0)
        elif t == 'then':
            c[self.cs.pop()] = self.here
        elif t == 'else':
            self.put(self.xt('branch')); a2 = self.here; self.put(0)
            c[self.cs.pop()] = self.here
            self.cs.append(a2)
        elif t == 'begin':
            self.cs.append(self.here)
        elif t == 'until':
            self.put(self.xt('0branch')); self.put(self.cs.pop())
        elif t == 'again':
            self.put(self.xt('branch')); self.put(self.cs.pop())
        elif t == 'while':
            self.put(self.xt('0branch')); self.cs.append(self.here); self.put(0)
        elif t == 'repeat':
            w = self.cs.pop(); b = self.cs.pop()
            self.put(self.xt('branch')); self.put(b)
            c[w] = self.here
        elif t == 'do':
            self.put(self.xt('(do)')); self.cs.append(self.here)
        elif t == 'loop':
            self.put(self.xt('(loop)')); self.put(self.cs.pop())
        elif t == '+loop':
            self.put(self.xt('(+loop)')); self.put(self.cs.pop())
        elif t == 'recurse':
            self.put(self.words[self.cur])
        elif t == 'exit':
            self.put(self.xt('exit'))
        elif t == '."':
            self.strlit(self.parse('"')); self.put(self.xt('type'))
        elif t == 's"':
            self.strlit(self.parse('"'))
        elif t == '[char]':
            self.put(self.xt('lit')); self.put(ord(self.tok()[0]))
        elif t == "[']":
            self.put(self.xt('lit')); self.put(self.xt(self.tok()))
        elif t == 'does>':
            self.put(self.xt('(does>)'))
        elif t in self.words:
            self.put(self.words[t])
        else:
            n = self.num(t)
            if n is not None:
                self.put(self.xt('lit')); self.put(n)
            else:
                self.put(('xt', t))          # прямая ссылка

    def finish(self):
        for a, v in list(self.cells.items()):
            if isinstance(v, tuple) and v[0] == 'xt':
                if v[1] not in self.words:
                    raise FError('undefined word: ' + v[1])
                self.cells[a] = self.words[v[1]]
        # начальные значения системных переменных
        for name, val in (('state', 0), ('base', 10), ('toin', 0), ('ntib', 0), ('dp', self.here),
                          ('latest', self.latest), ('curx', 0), ('cury', 0), ('seed', 0xACE1),
                          ('ud', 0), ('uc', 0), ('tp', 0), ('tl', 0), ('tneg', 0)):
            self.cells[V[name]] = val
        # нить загрузки: [cold][cold]
        self.cells[BOOTTHREAD] = self.words['cold']
        self.cells[BOOTTHREAD + 1] = self.words['cold']
        # шрифт 8x8 (из 5x7)
        for code, rows in font_rows().items():
            for r in range(8):
                self.cells[FONT + code * 8 + r] = rows[r]
        for code in range(128):
            if code not in range(32, 127):
                for r in range(8):
                    self.cells.setdefault(FONT + code * 8 + r, 0)
        return self.cells


# ----------------------------------------------------------------- шрифт 5x7 --
_FONT5 = """00 00 00 00 00|00 00 5F 00 00|00 07 00 07 00|14 7F 14 7F 14|24 2A 7F 2A 12|23 13 08 64 62|36 49 56 20 50|00 08 07 03 00
00 1C 22 41 00|00 41 22 1C 00|2A 1C 7F 1C 2A|08 08 3E 08 08|00 80 70 30 00|08 08 08 08 08|00 00 60 60 00|20 10 08 04 02
3E 51 49 45 3E|00 42 7F 40 00|72 49 49 49 46|21 41 49 4D 33|18 14 12 7F 10|27 45 45 45 39|3C 4A 49 49 31|41 21 11 09 07
36 49 49 49 36|46 49 49 29 1E|00 00 14 00 00|00 40 34 00 00|00 08 14 22 41|14 14 14 14 14|00 41 22 14 08|02 01 59 09 06
3E 41 5D 59 4E|7C 12 11 12 7C|7F 49 49 49 36|3E 41 41 41 22|7F 41 41 41 3E|7F 49 49 49 41|7F 09 09 09 01|3E 41 41 51 73
7F 08 08 08 7F|00 41 7F 41 00|20 40 41 3F 01|7F 08 14 22 41|7F 40 40 40 40|7F 02 1C 02 7F|7F 04 08 10 7F|3E 41 41 41 3E
7F 09 09 09 06|3E 41 51 21 5E|7F 09 19 29 46|26 49 49 49 32|03 01 7F 01 03|3F 40 40 40 3F|1F 20 40 20 1F|3F 40 38 40 3F
63 14 08 14 63|03 04 78 04 03|61 59 49 4D 43|00 7F 41 41 41|02 04 08 10 20|00 41 41 41 7F|04 02 01 02 04|40 40 40 40 40
00 03 07 08 00|20 54 54 78 40|7F 28 44 44 38|38 44 44 44 28|38 44 44 28 7F|38 54 54 54 18|00 08 7E 09 02|18 A4 A4 9C 78
7F 08 04 04 78|00 44 7D 40 00|20 40 40 3D 00|7F 10 28 44 00|00 41 7F 40 00|7C 04 78 04 78|7C 08 04 04 78|38 44 44 44 38
FC 18 24 24 18|18 24 24 18 FC|7C 08 04 04 08|48 54 54 54 24|04 04 3F 44 24|3C 40 40 20 7C|1C 20 40 20 1C|3C 40 30 40 3C
44 28 10 28 44|4C 90 90 90 7C|44 64 54 4C 44|00 08 36 41 00|00 00 77 00 00|00 41 36 08 00|02 01 02 04 02"""


def font_rows():
    """ASCII 32..126 -> по 8 слов (строки клетки 8x8, бит0 = левый пиксель)."""
    glyphs = [g for g in _FONT5.replace('\n', '|').split('|') if g.strip()]
    assert len(glyphs) == 95
    out = {}
    for i, g in enumerate(glyphs):
        cols = [int(x, 16) for x in g.split()]
        rows = []
        for r in range(8):
            b = 0
            for c in range(5):
                if (cols[c] >> r) & 1:
                    b |= 1 << (c + 1)
            rows.append(b)
        out[32 + i] = rows
    # служебные глифы для игр (коды 1..4, их можно печатать через emit)
    out[1] = [0xFF] * 8                                        # сплошной блок
    out[2] = [0xFF, 0x81, 0xBD, 0xBD, 0xBD, 0xBD, 0x81, 0xFF]  # блок с рамкой
    out[3] = [0x00, 0x7E, 0x7E, 0x7E, 0x7E, 0x7E, 0x7E, 0x00]  # малый блок
    out[4] = [0x18, 0x3C, 0x7E, 0x7E, 0x7E, 0x7E, 0x3C, 0x18]  # шарик
    return out


# ---------------------------------------------- сборка forth.asm целиком --
def init_lines(cells, heads):
    """Код начальной загрузки RAM: по 4 команды Hack на слово (ROM нельзя прочитать как данные).
    Длинные серии нулей записываются циклом."""
    out = []
    addrs = sorted(cells)
    i, zr = 0, 0
    isz = lambda a: (not isinstance(cells[a], tuple)) and (cells[a] & 0xFFFF) == 0
    while i < len(addrs):
        a = addrs[i]
        if isz(a):
            j = i
            while j + 1 < len(addrs) and addrs[j + 1] == addrs[j] + 1 and isz(addrs[j + 1]):
                j += 1
            run = j - i + 1
            if run >= 8:
                out += ['// --- RAM[%d..%d] = 0 (цикл)' % (a, a + run - 1),
                        '@%d' % a, 'D=A', '@4', 'M=D          // R4 = указатель',
                        '@%d' % run, 'D=A', '@5', 'M=D          // R5 = счётчик',
                        '(ZR%d)' % zr, '@4', 'A=M', 'M=0', '@4', 'M=M+1', '@5', 'MD=M-1',
                        '@ZR%d' % zr, 'D;JGT']
                zr += 1
                i = j + 1
                continue
        if a in heads:
            out.append('// --- слово «%s»' % heads[a])
        v = cells[a]
        if isinstance(v, tuple):                       # адрес обработчика в ROM
            out += ['@%s // RAM[%d] = адрес кода %s' % (v[1], a, v[1]), 'D=A', '@%d' % a, 'M=D']
        else:
            v &= 0xFFFF
            if v == 0:
                out += ['@%d // RAM[%d] = 0' % (a, a), 'M=0']
            elif v == 1:
                out += ['@%d // RAM[%d] = 1' % (a, a), 'M=1']
            elif v == 0xFFFF:
                out += ['@%d // RAM[%d] = -1' % (a, a), 'M=-1']
            elif v < 32768:
                out += ['@%d // RAM[%d] = %d' % (v, a, v), 'D=A', '@%d' % a, 'M=D']
            else:
                out += ['@%d // RAM[%d] = %d (через !A)' % (65535 - v, a, v), 'D=!A', '@%d' % a, 'M=D']
        i += 1
    return out


def system_asm(cells, heads, title):
    """Собирает всю программу: начальная загрузка + примитивы. cells — образ RAM."""
    lines = ['// ===================================================================',
             '// %s' % title,
             '// Файл создан программой hackforth.py; запускать в CPU Emulator или на своём Hack.',
             '// Экран и клавиатура: стандартные (SCREEN=16384, KBD=24576).',
             '// ===================================================================',
             '// ------ начальная загрузка ------',
             '@256 // стек данных начинается с RAM[256]', 'D=A', '@0', 'M=D          // SP = 256',
             '@320 // стек возвратов начинается с RAM[320]', 'D=A', '@1', 'M=D          // RP = 320',
             '// ------ заполнение RAM: словарь Forth, переменные, шрифт ------']
    lines += init_lines(cells, heads)
    lines += ['// ------ запуск: IP -> нить загрузки ------',
              '@%d // нить загрузки' % BOOTTHREAD, 'D=A', '@2', 'M=D          // IP = BOOTTHREAD',
              '@NEXT', '0;JMP        // поехали',
              '// ------ ассемблерные примитивы ------']
    for name, label, text in PRIMS:
        if text is None:
            continue
        lines.append('// ## %s' % (name if name else label))
        lines += expand(text)
    rom, labels = assemble(lines)
    return dict(lines=lines, rom=rom, labels=labels)


def build_system():
    fc = FCross()
    fc.add_prims()
    fc.compile_src(NUCLEUS)
    cells = fc.finish()
    r = system_asm(cells, fc.heads, 'HACK FORTH: Forth и консоль для компьютера Hack (nand2tetris)')
    r.update(words=fc.words, cells=cells, heads=fc.heads, latest=fc.latest, here=fc.here)
    return r


# -------------------------------------------------------------- «компьютер» --
W_PX, H_PX = 512, 256


class Machine:
    """Hack + экран 512x256 + клавиатура (очередь нажатий)."""

    def __init__(self, sysinfo=None):
        self.sys = sysinfo or build_system()
        self.labels = self.sys['labels']
        self.cpu = HackCPU(self.sys['rom'])
        self.queue = []
        self.hold = 0
        self.pix = bytearray(b'\xff') * (W_PX * H_PX)
        self._lut = {}
        k1 = self.labels['KEY_W1']
        k2 = self.labels['KEY_W2']
        self.w1 = (k1, k1 + 1, k1 + 2, k1 + 3)     # цикл ожидания нажатия: @KBD D=M @W1 D;JEQ
        self.w2 = (k2, k2 + 1, k2 + 2, k2 + 3)     # цикл ожидания отпускания
        self.reset()

    def reset(self, clear_ram=True):
        if clear_ram:
            self.load_rom(self.sys['rom'], self.sys['labels'])
        else:
            self.cpu.reset()
        self.queue.clear()
        self.hold = 0
        self.cpu.ram[KBD] = 0

    def load_rom(self, rom, labels=None):
        self.cpu.load(rom)
        if labels and 'KEY_W1' in labels:
            self.labels = labels
            k1, k2 = labels['KEY_W1'], labels['KEY_W2']
            self.w1 = (k1, k1 + 1, k1 + 2, k1 + 3)
            self.w2 = (k2, k2 + 1, k2 + 2, k2 + 3)
        else:
            self.w1 = self.w2 = ()
        self.queue.clear()
        self.pix[:] = b'\xff' * (W_PX * H_PX)
        self.cpu.dirty[:] = range(SCREEN, SCREEN_END)
        self.flush()

    def _row(self, w):
        r = self._lut.get(w)
        if r is None:
            r = bytes(0 if (w >> b) & 1 else 255 for b in range(16))
            self._lut[w] = r
        return r

    def flush(self):
        d = self.cpu.dirty
        if not d:
            return False
        ram, pix = self.cpu.ram, self.pix
        for a in d:
            idx = a - SCREEN
            if 0 <= idx < 8192:
                base = (idx >> 5) * W_PX + (idx & 31) * 16
                pix[base:base + 16] = self._row(ram[a])
        d.clear()
        return True

    def frame(self, max_instr=60000, tms=12.0):
        """Один кадр: выполнить команды, доставить клавиши. Возвращает True, если экран изменился."""
        cpu, ram = self.cpu, self.cpu.ram
        if ram[KBD]:
            self.hold -= 1
            if self.hold <= 0:
                ram[KBD] = 0
        if ram[KBD] == 0 and self.queue:
            ram[KBD] = self.queue.pop(0)
            self.hold = 3
        t_end = time.perf_counter() + tms / 1000.0
        done = 0
        while done < max_instr and time.perf_counter() < t_end:
            done += cpu.run(min(2000, max_instr - done))
            pc = cpu.pc
            if pc in self.w1:                        # программа ждёт нажатия
                if ram[KBD] == 0 and self.queue:
                    ram[KBD] = self.queue.pop(0)
                    self.hold = 3
                elif ram[KBD] == 0:
                    break                            # простаиваем до следующего кадра
            elif pc in self.w2 and ram[KBD]:        # ждёт отпускания: клавиша уже прочитана
                ram[KBD] = 0
        return self.flush()

    # ---- для тестов: текст на экране (ищем глифы шрифта)
    def screen_text(self):
        inv = {tuple(r): chr(c) for c, r in font_rows().items()}
        ram = self.cpu.ram
        lines = []
        for row in range(ROWS):
            s = ''
            for col in range(COLS):
                rows = []
                for r in range(8):
                    w = ram[SCREEN + (row * 8 + r) * 32 + col // 2]
                    rows.append((w >> (8 * (col & 1))) & 0xFF)
                s += inv.get(tuple(rows), ' ' if not any(rows) else '#')
            s = s.translate({1: '#', 2: '@', 3: '%', 4: 'o'})
            lines.append(s.rstrip())
        while lines and not lines[-1]:
            lines.pop()
        return '\n'.join(lines)

    def type_text(self, text, frames=3000):
        for ch in text:
            self.queue.append(128 if ch == '\n' else ord(ch))
        for _ in range(frames):
            self.frame(max_instr=400000, tms=2000)
            if not self.queue and self.cpu.pc in self.w1 and self.cpu.ram[KBD] == 0:
                break


    # ------------------------------------------------------------------
    # Загрузка исходников Forth (.fs) прямо в работающую систему
    # ------------------------------------------------------------------
    def run_to_prompt(self, limit=60_000_000):
        """Выполнять, пока программа не остановится в ожидании клавиши."""
        cpu, ram, n = self.cpu, self.cpu.ram, 0
        while n < limit:
            n += cpu.run(2000)
            if cpu.pc in self.w1 and ram[KBD] == 0:
                return True
        return False

    def inject(self, line, limit=40_000_000):
        """Выполнить одну строку Forth без клавиатуры и эха: кладём её в TIB и вызываем interpret.
        Возвращает None или текст ошибки."""
        cpu, ram, L = self.cpu, self.cpu.ram, self.labels
        words = self.sys['words']
        line = ''.join(c if 32 <= ord(c) < 127 else ' ' for c in line.rstrip('\r\n'))
        if len(line) > 120:
            return 'строка длиннее 120 символов'
        for i, c in enumerate(line):
            ram[TIB + i] = ord(c)
        ram[V['ntib']], ram[V['toin']] = len(line), 0
        ram[40], ram[41] = words['interpret'], words['(halt)']       # нить: interpret, (halt)
        ram[IP], cpu.pc = 40, L['NEXT']
        h = L['HALT_L']
        n = 0
        while n < limit:
            n += cpu.run(2000)
            pc = cpu.pc
            if pc == h or pc == h + 1:
                return None
            if pc in self.w1:                      # ошибка: сработал abort и мы вернулись в приглашение
                ln = ram[WBUF]
                tok = ''.join(chr(ram[WBUF + 1 + k] & 127) for k in range(min(ln, 31)))
                return 'неизвестное слово «%s»' % tok
        return 'превышен лимит команд (зациклилась программа?)'

    def load_text(self, text, name='<текст>'):
        """Выполнить текст построчно. Возвращает None или сообщение об ошибке с номером строки."""
        ram = self.cpu.ram
        ram[SP], ram[RP] = DSTACK, RSTACK
        ram[V['state']] = 0
        for n, line in enumerate(text.split('\n'), 1):
            err = self.inject(line)
            if err:
                return '%s:%d: %s\n    %s' % (name, n, err, line.strip())
        if ram[V['state']]:
            return '%s: в конце файла осталось незавершённое определение (нет «;»)' % name
        return None

    def resume_prompt(self):
        """После загрузки файла вернуться в обычное приглашение Forth."""
        cpu, ram, words = self.cpu, self.cpu.ram, self.sys['words']
        ram[SP], ram[RP] = DSTACK, RSTACK
        ram[40] = words['quit']
        ram[IP], cpu.pc = 40, self.labels['NEXT']


# ---------------------------------------------------------------------------
# Сборка программы: файлы .fs -> один .asm
# ---------------------------------------------------------------------------
class BuildError(Exception):
    pass


def build_program(sources, entry='main'):
    """sources — список (имя, текст). Загружаем их в Forth, снимаем образ RAM и
    собираем новую программу Hack: загрузка этого образа + все примитивы."""
    m = Machine()
    if not m.run_to_prompt():
        raise BuildError('Forth не запустился')
    for name, text in sources:
        err = m.load_text(text, name)
        if err:
            raise BuildError(err)
    ram = m.cpu.ram
    here, latest = ram[V['dp']], ram[V['latest']]
    rev = {}
    for lab, addr in m.labels.items():
        rev.setdefault(addr, lab)
    # обход словаря: заголовки и ячейки кода
    heads, cfas, wordxt = {}, [], {}
    L = latest
    while L:
        n = ram[L + 1] & 31
        name = ''.join(chr(ram[L + 2 + i]) for i in range(n))
        xt = L + 2 + n
        heads[L] = name
        cfas.append(xt)
        wordxt.setdefault(name, xt)          # первое найденное = самое новое определение
        L = ram[L]
    cells = {a: v for a, v in m.sys['cells'].items() if a < DICT0}
    for a in range(DICT0, here):
        cells[a] = ram[a]
    for xt in cfas:
        if ram[xt] not in rev:
            raise BuildError('слово в ячейке %d: код %d не найден среди примитивов' % (xt, ram[xt]))
        cells[xt] = ('rom', rev[ram[xt]])
    for name, val in (('state', 0), ('base', 10), ('toin', 0), ('ntib', 0), ('dp', here),
                      ('latest', latest), ('curx', 0), ('cury', 0), ('seed', ram[V['seed']] or 0xACE1),
                      ('ud', 0), ('uc', 0), ('tp', 0), ('tl', 0), ('tneg', 0)):
        cells[V[name]] = val
    if entry in wordxt:
        thread = [wordxt['cls'], wordxt[entry], wordxt['quit']]       # очистить экран, main, затем приглашение
        title = 'HACK FORTH: программа (%s)' % ', '.join(n for n, _ in sources)
    else:
        thread = [wordxt['cold'], wordxt['cold']]
        title = 'HACK FORTH: Forth со своими словами (%s)' % ', '.join(n for n, _ in sources)
    for i in range(BOOTTHREAD, BOOTTHREAD + 3):
        cells.pop(i, None)
    for i, x in enumerate(thread):
        cells[BOOTTHREAD + i] = x
    r = system_asm(cells, heads, title)
    r.update(cells=cells, heads=heads, words=dict(wordxt), here=here, latest=latest, entry=entry in wordxt)
    return r


# ------------------------------------------------------------------ окно Tk --
SPECIAL_KEYS = {'Return': 128, 'KP_Enter': 128, 'BackSpace': 129, 'Left': 130, 'Up': 131,
                'Right': 132, 'Down': 133, 'Home': 134, 'End': 135, 'Prior': 136,
                'Next': 137, 'Insert': 138, 'Delete': 139, 'Escape': 140}
SPECIAL_KEYS.update({'F%d' % i: 140 + i for i in range(1, 13)})
SPEEDS = [2000, 10000, 50000, 200000, 1000000, 5000000]


def parse_hack_file(path):
    """.asm -> ассемблируем; .hack -> строки из нулей и единиц. Возвращает (rom, labels)."""
    text = open(path, encoding='utf-8', errors='replace').read()
    if path.lower().endswith('.hack'):
        rom = [int(s.strip(), 2) for s in text.split() if s.strip()]
        return rom, {}
    return assemble(text.split('\n'))


def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox

    machine = Machine()
    cpu, ram = machine.cpu, machine.cpu.ram
    state = {'running': True, 'n': 0, 'labels': machine.labels, 'forth': True}
    names = {xt: n for n, xt in machine.sys['words'].items()}

    root = tk.Tk()
    root.title('HACK FORTH — Forth на компьютере Hack (nand2tetris)')
    root.configure(bg='#202020')
    SCALE = 2 if root.winfo_screenwidth() >= 1750 else 1

    left = tk.Frame(root, bg='#202020')
    left.pack(side='left', padx=6, pady=6)
    canvas = tk.Canvas(left, width=W_PX * SCALE, height=H_PX * SCALE, bg='white',
                       highlightthickness=2, highlightbackground='#555', highlightcolor='#4a9')
    canvas.pack()
    img_item = canvas.create_image(0, 0, anchor='nw')
    tk.Label(left, bg='#202020', fg='#aaa', anchor='w',
             text='Кликните по экрану, чтобы печатать. Ctrl+V — вставить текст. Экран 512x256, как в nand2tetris.'
             ).pack(fill='x', pady=(4, 0))

    right = tk.Frame(root, bg='#202020')
    right.pack(side='left', fill='y', padx=(0, 6), pady=6)
    mono = ('Courier', 9)

    def mk_text(w, h):
        t = tk.Text(right, width=w, height=h, font=mono, bg='#101010', fg='#d0d0d0',
                    relief='flat', state='disabled', highlightthickness=0)
        t.pack(fill='x', pady=2)
        return t

    def label(text):
        tk.Label(right, text=text, bg='#202020', fg='#888', font=('Courier', 8), anchor='w').pack(fill='x')

    def settext(widget, s):
        widget.config(state='normal')
        widget.delete('1.0', 'end')
        widget.insert('1.0', s)
        widget.config(state='disabled')

    state['img'] = None
    HDR = ('P5\n%d %d\n255\n' % (W_PX, H_PX)).encode()

    def redraw():
        try:
            small = tk.PhotoImage(data=HDR + bytes(machine.pix))
        except tk.TclError:
            small = tk.PhotoImage(width=W_PX, height=H_PX)
            rows = []
            for y in range(H_PX):
                line = machine.pix[y * W_PX:(y + 1) * W_PX]
                rows.append('{' + ' '.join('#000000' if p == 0 else '#ffffff' for p in line) + '}')
            small.put(' '.join(rows))
        big = small.zoom(SCALE, SCALE) if SCALE > 1 else small
        state['img'] = (small, big)
        canvas.itemconfig(img_item, image=big)

    # ---- кнопки
    bar = tk.Frame(right, bg='#202020')
    bar.pack(fill='x')

    def toggle():
        state['running'] = not state['running']
        btn_run.config(text='Пауза' if state['running'] else 'Пуск')
        refresh(True)

    def stepn(n):
        if state['running']:
            toggle()
        cpu.run(n)
        machine.flush()
        redraw()
        refresh(True)

    def reset():
        machine.reset(clear_ram=True)
        state['labels'] = machine.labels
        state['forth'] = True
        redraw()

    def open_prog():
        fn = filedialog.askopenfilename(title='Открыть программу Hack (.asm или .hack)',
                                        filetypes=[('Hack', '*.asm *.hack'), ('Все файлы', '*')])
        if not fn:
            return
        try:
            rom, labels = parse_hack_file(fn)
        except Exception as e:
            messagebox.showerror('Ошибка', str(e))
            return
        machine.load_rom(rom, labels)
        state['labels'] = labels
        state['forth'] = False
        redraw()

    def open_fs():
        fn = filedialog.askopenfilename(title='Открыть программу Forth (.fs)',
                                        filetypes=[('Forth', '*.fs *.fth *.4th *.txt'), ('Все файлы', '*')])
        if not fn:
            return
        text = open(fn, encoding='utf-8', errors='replace').read()
        if not (cpu.pc in machine.w1 or state['running']):
            pass
        machine.run_to_prompt(2_000_000)
        err = machine.load_text(text, os.path.basename(fn))
        if err:
            messagebox.showerror('Ошибка в программе', err)
        machine.resume_prompt()
        machine.flush()
        redraw()

    def save_ram():
        fn = filedialog.asksaveasfilename(defaultextension='.bin', title='Сохранить RAM 0-16383')
        if fn:
            with open(fn, 'wb') as f:
                for w in ram[0:16384]:
                    f.write(bytes((w & 255, w >> 8)))

    def load_ram():
        fn = filedialog.askopenfilename(title='Загрузить RAM 0-16383')
        if not fn:
            return
        data = open(fn, 'rb').read()
        if len(data) != 32768:
            messagebox.showerror('Ошибка', 'Нужен файл ровно 32768 байт (16384 слова).')
            return
        for i in range(16384):
            ram[i] = data[2 * i] | (data[2 * i + 1] << 8)
        cpu.reset()
        machine.queue.clear()
        cpu.dirty[:] = range(SCREEN, SCREEN_END)
        machine.flush()
        redraw()

    def paste(_e=None):
        try:
            txt = root.clipboard_get()
        except tk.TclError:
            return 'break'
        for ch in txt.replace('\r\n', '\n').replace('\r', '\n'):
            if ch == '\n':
                machine.queue.append(128)
            elif ch == '\t':
                machine.queue.append(32)
            elif 32 <= ord(ch) < 127:
                machine.queue.append(ord(ch))
        return 'break'

    btn_run = tk.Button(bar, text='Пауза', width=7, command=toggle)
    btn_run.pack(side='left')
    for text, cmd in (('Шаг', lambda: stepn(1)), ('Шаг×1000', lambda: stepn(1000)), ('Сброс', reset)):
        tk.Button(bar, text=text, command=cmd).pack(side='left', padx=1)
    bar2 = tk.Frame(right, bg='#202020')
    bar2.pack(fill='x', pady=2)
    for text, cmd in (('Открыть .fs', open_fs), ('Открыть .asm/.hack', open_prog), ('Сохранить RAM', save_ram),
                      ('Загрузить RAM', load_ram), ('Вставить', paste)):
        tk.Button(bar2, text=text, command=cmd).pack(side='left', padx=1)

    speed = tk.Scale(right, from_=0, to=len(SPEEDS) - 1, orient='horizontal', showvalue=False,
                     label='Скорость (команд за кадр)', bg='#202020', fg='#ccc',
                     highlightthickness=0, length=330)
    speed.set(3)
    speed.pack(fill='x')

    regs = tk.Label(right, font=mono, bg='#202020', fg='#8fd', anchor='w', justify='left')
    regs.pack(fill='x')
    label('Forth: стек данных (RAM[256..SP)) и стек возвратов (RAM[320..RP))')
    stacks = mk_text(44, 8)
    label('дизассемблер Hack (ROM)')
    dis = mk_text(44, 9)
    row = tk.Frame(right, bg='#202020')
    row.pack(fill='x')
    tk.Label(row, text='RAM, адрес (hex):', bg='#202020', fg='#888', font=('Courier', 8)).pack(side='left')
    memvar = tk.StringVar(value='0000')
    tk.Entry(row, textvariable=memvar, width=6, font=mono).pack(side='left', padx=3)
    memtxt = mk_text(44, 6)

    def sym(addr):
        best, bn = -1, ''
        for n, a in state['labels'].items():
            if best < a <= addr:
                best, bn = a, n
        return '<%s%s>' % (bn, '+%d' % (addr - best) if addr != best else '') if bn else ''

    def sgn(v):
        return v - 65536 if v >= 32768 else v

    def refresh(force=False):
        state['n'] += 1
        if not force and state['n'] % 4:
            return
        regs.config(text='PC=%04X %-18s A=%04X D=%04X M=%04X\nSP=%d RP=%d IP=%d W=%d %s' % (
            cpu.pc, sym(cpu.pc), cpu.A, cpu.D, ram[cpu.A & 0x7FFF] if cpu.A < 32768 else 0,
            ram[0], ram[1], ram[2], ram[3],
            ('слово: ' + names.get(ram[3], '?')) if state['forth'] else ''))
        sp, rp = ram[0], ram[1]
        ds = [ram[a] for a in range(256, sp)] if 256 <= sp < 320 else []
        rs = [ram[a] for a in range(320, rp)] if 320 <= rp < 384 else []
        lines = []
        for k in range(1, 7):
            a = ('%04X %6d' % (ds[-k], sgn(ds[-k]))) if k <= len(ds) else ' ' * 11
            b = ('%04X %s' % (rs[-k], names.get(ram[rs[-k]] if rs[-k] < 32768 else 0, ''))) if k <= len(rs) else ''
            lines.append('%s    %s' % (a, b))
        settext(stacks, '\n'.join(lines))
        out = []
        for a in range(max(0, cpu.pc - 3), cpu.pc + 6):
            mark = '>' if a == cpu.pc else ' '
            out.append('%s%04X %s %-12s %s' % (mark, a, format(cpu.rom[a], '016b'), disasm(cpu.rom[a]),
                                               ''))
        settext(dis, '\n'.join(out))
        try:
            base = int(memvar.get(), 16) & 0xFFF8
        except ValueError:
            base = 0
        rows = ['%04X: %s' % ((base + r * 8) & 0xFFFF,
                              ' '.join('%04X' % ram[(base + r * 8 + k) & 0xFFFF] for k in range(8)))
                for r in range(6)]
        settext(memtxt, '\n'.join(rows))

    def on_key(e):
        if (e.state & 4) and e.keysym.lower() == 'v':
            return paste()
        code = SPECIAL_KEYS.get(e.keysym)
        if code is None and len(e.char) == 1 and 32 <= ord(e.char) < 127:
            code = ord(e.char)
        if code is not None and len(machine.queue) < 4096:
            machine.queue.append(code)
        return 'break'

    canvas.bind('<Button-1>', lambda e: canvas.focus_set())
    canvas.bind('<Key>', on_key)
    root.bind('<Control-v>', paste)
    canvas.focus_set()

    def tick():
        if state['running']:
            if machine.frame(SPEEDS[speed.get()], 14.0):
                redraw()
            refresh()
        root.after(16, tick)

    redraw()
    refresh(True)
    tick()
    root.mainloop()


# ----------------------------------------------------------------------- CLI --
def main(argv):
    if '--build' in argv:
        i = argv.index('--build')
        files = []
        for a in argv[i + 1:]:
            if a.startswith('-'):
                break
            files.append(a)
        out = argv[argv.index('-o') + 1] if '-o' in argv else 'program.asm'
        if not files:
            print('использование: python3 hackforth.py --build hello.fs file2.fs -o program.asm [--hack program.hack]')
            return 2
        sources = [(os.path.basename(f), open(f, encoding='utf-8').read()) for f in files]
        try:
            r = build_program(sources)
        except BuildError as e:
            print('ОШИБКА:', e)
            return 1
        open(out, 'w', encoding='utf-8').write('\n'.join(r['lines']) + '\n')
        print('записан %s: %d команд Hack из 32768, словарь до RAM[%d] (до 16383)' % (out, len(r['rom']), r['here']))
        print('точка входа: %s' % ('слово main (cls, main, потом приглашение Forth)' if r['entry'] else 'нет слова main: запустится обычное приглашение'))
        if '--hack' in argv:
            hp = argv[argv.index('--hack') + 1]
            open(hp, 'w').write('\n'.join(format(w, '016b') for w in r['rom']) + '\n')
            print('записан %s' % hp)
        return 0
    if '--asm' in argv:
        fn = argv[argv.index('--asm') + 1]
        s = build_system()
        open(fn, 'w', encoding='utf-8').write('\n'.join(s['lines']) + '\n')
        print('записан %s: %d строк, %d команд Hack (ROM 32768)' % (fn, len(s['lines']), len(s['rom'])))
        return 0
    if '--hack' in argv:
        fn = argv[argv.index('--hack') + 1]
        s = build_system()
        open(fn, 'w').write('\n'.join(format(w, '016b') for w in s['rom']) + '\n')
        print('записан %s: %d команд' % (fn, len(s['rom'])))
        return 0
    if '--selftest' in argv:
        m = Machine()
        m.frame(max_instr=3000000, tms=20000)
        m.type_text(': sq dup * ; 12 sq .\n')
        txt = m.screen_text()
        print(txt)
        ok = '144  ok' in txt
        print('SELFTEST', 'OK' if ok else 'FAIL')
        return 0 if ok else 1
    run_gui()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
