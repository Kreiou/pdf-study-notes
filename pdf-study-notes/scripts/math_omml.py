#!/usr/bin/env python3
"""Pure-Python LaTeX-to-OMML converter, rich-text segmenter, and math lint."""
import re
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

SYMBOLS = {
    # Lowercase Greek
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ϵ",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "ϕ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    # Uppercase Greek
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ",
    "Omega": "Ω",
    # Relations & operators
    "pm": "±", "mp": "∓", "times": "×", "div": "÷", "cdot": "·", "cdots": "⋯",
    "ldots": "…", "dots": "…", "ast": "∗", "star": "⋆", "circ": "∘",
    "bullet": "•", "oplus": "⊕", "otimes": "⊗",
    "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥",
    "geqslant": "≥", "ll": "≪", "gg": "≫", "ne": "≠", "neq": "≠",
    "approx": "≈", "sim": "∼", "simeq": "≃", "cong": "≅", "equiv": "≡",
    "propto": "∝", "parallel": "∥", "perp": "⊥", "mid": "∣",
    "infty": "∞", "partial": "∂", "nabla": "∇", "angle": "∠",
    "degree": "°", "prime": "′", "forall": "∀", "exists": "∃",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆",
    "cup": "∪", "cap": "∩", "emptyset": "∅", "therefore": "∴", "because": "∵",
    # Arrows
    "to": "→", "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "Rightarrow": "⇒", "Leftarrow": "⇐", "Leftrightarrow": "⇔", "iff": "⇔",
    "implies": "⇒", "mapsto": "↦", "uparrow": "↑", "downarrow": "↓",
    # Spacing & escaped punctuation
    ",": "\u2009", ";": "\u2005", ":": "\u2005", " ": " ",
    "quad": "\u2001", "qquad": "\u2001\u2001", "!": "",
    "{": "{", "}": "}", "%": "%", "_": "_", "&": "&", "#": "#", "$": "$",
    "|": "‖",
}

PLAIN_FUNCTIONS = {
    "min", "max", "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "ln", "log", "exp", "lim", "det", "arg", "gcd", "sup", "inf",
    "Re", "Im", "mod", "sgn", "deg",
}

ACCENTS = {
    "hat": "\u0302",
    "bar": "\u0304",
    "overline": "\u0304",
    "tilde": "\u0303",
    "vec": "\u20D7",
    "dot": "\u0307",
    "ddot": "\u0308",
}

NARY_OPS = {
    "sum": "∑",
    "prod": "∏",
    "int": "∫",
    "oint": "∮",
}

# Operators and punctuation that should render upright in OMML
UPRIGHT_CHARS = set("0123456789.,:;!?+-=<>*/()[]{}|±∓×÷·≤≥≪≫≠≈∼≃≅≡∝∥⊥∞∂∇∠°′→←↔⇒⇐⇔↑↓")


def _mrun(text, style=None):
    """Build an <m:r> element. style: None (italic default), 'p' (plain), 'b', 'bi'."""
    if not text:
        return ""
    rpr = f'<m:rPr><m:sty m:val="{style}"/></m:rPr>' if style else ""
    escaped = escape(text)
    space = ' xml:space="preserve"' if text != text.strip() or "  " in text else ""
    return f"<m:r>{rpr}<m:t{space}>{escaped}</m:t></m:r>"


def _tokenize(expr):
    tokens = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch in " \t\r\n":
            tokens.append(("SPACE", " "))
            i += 1
            while i < n and expr[i] in " \t\r\n":
                i += 1
            continue
        if ch == "\\":
            if i + 1 >= n:
                raise ValueError("公式末尾存在未完成的反斜杠命令")
            nxt = expr[i + 1]
            if nxt.isalpha():
                j = i + 2
                while j < n and expr[j].isalpha():
                    j += 1
                tokens.append(("CMD", expr[i + 1:j]))
                i = j
            else:
                tokens.append(("CMD", nxt))
                i += 2
        elif ch in "{}_^[]":
            tokens.append((ch, ch))
            i += 1
        elif ch == "'":
            tokens.append(("PRIME", "′"))
            i += 1
        elif ch == "-":
            tokens.append(("CHAR", "−"))
            i += 1
        else:
            tokens.append(("CHAR", ch))
            i += 1
    return tokens


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def skip_spaces(self):
        while self.pos < len(self.tokens) and self.tokens[self.pos][0] == "SPACE":
            self.pos += 1

    def pop(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse_seq(self, stop_types=(), stop_cmds=(), style=None, keep_space=False):
        parts = []
        while self.pos < len(self.tokens):
            kind, val = self.peek()
            if kind == "SPACE":
                self.pop()
                if keep_space:
                    parts.append(_mrun(" ", style="p"))
                continue
            if kind in stop_types:
                break
            if kind == "CMD" and val in stop_cmds:
                break
            parts.append(self.parse_atom_with_scripts(style=style, keep_space=keep_space))
        return "".join(parts)

    def parse_group(self, style=None, keep_space=False):
        if not keep_space:
            self.skip_spaces()
        tok = self.peek()
        if tok is None:
            return ""
        if tok[0] == "{":
            self.pop()
            content = self.parse_seq(stop_types=("}",), style=style, keep_space=keep_space)
            if self.peek() is None or self.peek()[0] != "}":
                raise ValueError("公式中缺少闭合的 '}'")
            self.pop()
            return content
        return self.parse_atom(style=style)

    def parse_optional_bracket(self, style=None):
        self.skip_spaces()
        if self.peek() and self.peek()[0] == "[":
            self.pop()
            content = self.parse_seq(stop_types=("]",), style=style)
            if self.peek() is None or self.peek()[0] != "]":
                raise ValueError("公式中缺少闭合的 ']'")
            self.pop()
            return content
        return None

    def parse_delim_char(self):
        self.skip_spaces()
        tok = self.peek()
        if tok is None:
            raise ValueError("\\left 或 \\right 后缺少定界符")
        kind, val = self.pop()
        if kind == "CHAR":
            return "" if val == "." else val
        if kind in ("[", "]"):
            return val
        if kind == "CMD":
            mapping = {
                "{": "{", "}": "}", "|": "‖", "langle": "⟨", "rangle": "⟩",
                "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉",
                "lvert": "|", "rvert": "|", "lVert": "‖", "rVert": "‖",
            }
            if val in mapping:
                return mapping[val]
            if val in SYMBOLS:
                return SYMBOLS[val]
        raise ValueError(f"不支持的定界符: {val}")

    def parse_atom_with_scripts(self, style=None, keep_space=False):
        if not keep_space:
            self.skip_spaces()
        tok = self.peek()
        if tok and tok[0] == "CMD" and tok[1] in NARY_OPS:
            return self.parse_nary(style=style)
        base = self.parse_atom(style=style)
        sub = None
        sup = None
        primes = []
        while True:
            saved = self.pos
            if not keep_space:
                self.skip_spaces()
            if self.peek() and self.peek()[0] in ("_", "^", "PRIME"):
                kind, val = self.pop()
                if kind == "PRIME":
                    primes.append(val)
                elif kind == "_":
                    if sub is not None:
                        raise ValueError("同一符号不能连续出现两个下标 '_'")
                    sub = self.parse_group(style=style)
                elif kind == "^":
                    if sup is not None:
                        raise ValueError("同一符号不能连续出现两个上标 '^'")
                    sup = self.parse_group(style=style)
            else:
                self.pos = saved
                break
        if primes:
            prime_run = _mrun("".join(primes), style="p")
            sup = (prime_run + sup) if sup else prime_run
        if sub is not None and sup is not None:
            return f"<m:sSubSup><m:e>{base}</m:e><m:sub>{sub}</m:sub><m:sup>{sup}</m:sup></m:sSubSup>"
        if sub is not None:
            return f"<m:sSub><m:e>{base}</m:e><m:sub>{sub}</m:sub></m:sSub>"
        if sup is not None:
            return f"<m:sSup><m:e>{base}</m:e><m:sup>{sup}</m:sup></m:sSup>"
        return base

    def parse_nary(self, style=None):
        _, cmd = self.pop()
        op_char = NARY_OPS[cmd]
        sub = ""
        sup = ""
        while True:
            saved = self.pos
            self.skip_spaces()
            if self.peek() and self.peek()[0] in ("_", "^"):
                kind, _ = self.pop()
                if kind == "_":
                    sub = self.parse_group(style=style)
                else:
                    sup = self.parse_group(style=style)
            else:
                self.pos = saved
                break
        self.skip_spaces()
        body = self.parse_atom_with_scripts(style=style) if self.peek() and self.peek()[0] not in ("}", "]") else ""
        sub_hide = "" if sub else '<m:subHide m:val="1"/>'
        sup_hide = "" if sup else '<m:supHide m:val="1"/>'
        return (
            f'<m:nary><m:naryPr><m:chr m:val="{escape(op_char)}"/>'
            f'{sub_hide}{sup_hide}</m:naryPr>'
            f'<m:sub>{sub}</m:sub><m:sup>{sup}</m:sup><m:e>{body}</m:e></m:nary>'
        )

    def parse_atom(self, style=None):
        self.skip_spaces()
        tok = self.peek()
        if tok is None:
            return ""
        kind, val = tok
        if kind == "{":
            return self.parse_group(style=style)
        if kind in ("[", "]"):
            self.pop()
            return _mrun(val, style="p")
        if kind == "CHAR":
            self.pop()
            if style is not None:
                return _mrun(val, style=style)
            # Upright for digits, operators, CJK characters; italic for Latin variables
            is_upright = val in UPRIGHT_CHARS or ord(val) > 0x2E7F
            return _mrun(val, style="p" if is_upright else None)
        if kind == "CMD":
            self.pop()
            if val in ("frac", "dfrac", "tfrac"):
                num = self.parse_group(style=style)
                den = self.parse_group(style=style)
                return f"<m:f><m:num>{num}</m:num><m:den>{den}</m:den></m:f>"
            if val == "sqrt":
                deg = self.parse_optional_bracket(style=style)
                radicand = self.parse_group(style=style)
                if deg is None:
                    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{radicand}</m:e></m:rad>'
                return f"<m:rad><m:deg>{deg}</m:deg><m:e>{radicand}</m:e></m:rad>"
            if val in ("text", "textrm"):
                return self.parse_group(style="p", keep_space=True)
            if val in ("mathrm", "operatorname", "rm"):
                return self.parse_group(style="p")
            if val in ("mathbf", "textbf", "bf"):
                return self.parse_group(style="b")
            if val in ("boldsymbol", "bm"):
                return self.parse_group(style="bi")
            if val == "mathit":
                return self.parse_group(style=None)
            if val == "left":
                beg = self.parse_delim_char()
                inner = self.parse_seq(stop_cmds=("right",), style=style)
                if not (self.peek() and self.peek() == ("CMD", "right")):
                    raise ValueError("\\left 缺少配对的 \\right")
                self.pop()
                end = self.parse_delim_char()
                return (
                    f'<m:d><m:dPr><m:begChr m:val="{escape(beg)}"/>'
                    f'<m:endChr m:val="{escape(end)}"/></m:dPr>'
                    f"<m:e>{inner}</m:e></m:d>"
                )
            if val in ACCENTS:
                target = self.parse_group(style=style)
                if val == "overline":
                    return f'<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e>{target}</m:e></m:bar>'
                return f'<m:acc><m:accPr><m:chr m:val="{escape(ACCENTS[val])}"/></m:accPr><m:e>{target}</m:e></m:acc>'
            if val in PLAIN_FUNCTIONS:
                return _mrun(val, style="p")
            if val in SYMBOLS:
                sym = SYMBOLS[val]
                if not sym:
                    return ""
                if style is not None:
                    return _mrun(sym, style=style)
                # Lowercase Greek letters are italicized like math variables; operators & uppercase Greek upright
                is_lower_greek = "α" <= sym <= "ω" or sym in "ϵεϑϖϱςϕφ"
                return _mrun(sym, style=None if is_lower_greek else "p")
            raise ValueError(f"不支持的 LaTeX 命令: \\{val}")
        raise ValueError(f"公式中存在意外符号: {val}")


def latex_to_omml(expr):
    """Convert a LaTeX math string into a valid <m:oMath> XML string."""
    cleaned = expr.strip()
    if not cleaned:
        raise ValueError("公式内容不能为空")
    tokens = _tokenize(cleaned)
    parser = _Parser(tokens)
    inner = parser.parse_seq()
    if parser.pos != len(tokens):
        raise ValueError(f"公式存在未解析的剩余内容: {tokens[parser.pos:]}")
    xml = f'<m:oMath xmlns:m="{OMML_NS}">{inner}</m:oMath>'
    ET.fromstring(xml)
    return xml


def parse_rich_segments(text):
    """Parse inline `$math$` and `**bold**` segments (preserving escaped `\\$`).

    Returns a list of tuples:
      ("text", str, bool_bold)
      ("math", str, bool_bold)
    """
    segments = []
    i = 0
    n = len(text)
    bold = False
    buf = []

    def flush():
        if buf:
            segments.append(("text", "".join(buf), bold))
            buf.clear()

    while i < n:
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "$":
            buf.append("$")
            i += 2
            continue
        if text[i:i + 2] == "**":
            flush()
            bold = not bold
            i += 2
            continue
        if text[i] == "$":
            if i + 1 < n and text[i + 1] == "$":
                raise ValueError("行内文本请使用单个 $...$ 包裹公式；独立公式请使用 equation 块")
            flush()
            j = i + 1
            math_chars = []
            closed = False
            while j < n:
                if text[j] == "\\" and j + 1 < n and text[j + 1] == "$":
                    math_chars.append("\\$")
                    j += 2
                    continue
                if text[j] == "$":
                    closed = True
                    j += 1
                    break
                math_chars.append(text[j])
                j += 1
            if not closed:
                raise ValueError(f"行内公式缺少闭合的 '$': {text[i:i+40]}")
            expr = "".join(math_chars).strip()
            if not expr:
                raise ValueError("存在空的行内公式 '$$'")
            segments.append(("math", expr, bold))
            i = j
            continue
        buf.append(text[i])
        i += 1
    if bold:
        raise ValueError(f"存在未闭合的加粗标记 '**': {text[:40]}")
    flush()
    return segments


# Matches plain-text math like V_in1, I_SS, M_1, R_D, g_m, r_O, A_v, ΔV_in1,
# while avoiding filenames (build_docx.py) and long snake_case identifiers.
_PLAIN_SUBSCRIPT_RE = re.compile(
    r"(?<![A-Za-z0-9_/`])"
    r"((?:[Δμλγ]|(?:[A-Za-z]{1,2}))_[A-Za-z0-9]+(?:,[A-Za-z0-9]+)?)"
    r"(?![A-Za-z0-9_.]*(?:\.(?:py|json|png|pdf|docx|md|txt|yaml|yml)\b))"
)
_BARE_LATEX_RE = re.compile(r"\\(?:frac|sqrt|mathrm|Delta|mu|lambda|gamma|le|ge|ll|gg|approx|parallel)\b")
_BACKTICK_RE = re.compile(r"`[^`]*`")
_URL_RE = re.compile(r"https?://\S+")


def find_unformatted_math(text):
    """Detect raw plain-text subscript pseudo-math or unescaped LaTeX outside $...$."""
    issues = []
    for kind, content, _ in parse_rich_segments(text):
        if kind != "text":
            continue
        scrubbed = _BACKTICK_RE.sub(" ", _URL_RE.sub(" ", content))
        for match in _PLAIN_SUBSCRIPT_RE.finditer(scrubbed):
            issues.append(match.group(1))
        for match in _BARE_LATEX_RE.finditer(scrubbed):
            issues.append(match.group(0))
    return issues
