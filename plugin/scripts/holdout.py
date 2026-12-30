"""
Keeps a board's held-out results away from the models that write its ideas.

A holdout judges winners, so an ideator that reads a held-out result can aim at it, and passing
then proves little. The board's own files keep every result; ideators get text that went through
`redact` or `redact_code`, and rows without the held-out columns. Config `holdout` names the first
held-out year (default "2026"; "" turns this off). Every later year is held out too: its results come in after
the board's score was fixed, and winners are judged on them.
"""

import io
import re
import tokenize
from datetime import date

REMOVED = "[held-out result removed]"
MONTH = r"(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*"
# Words that make a mention of the period a result, or the pass/fail itself, rather than a date.
RESULT = re.compile(r"%|\bpp\b|\breturn|\bveto|\bgate|\bpass|\bfail|\bfloor|\bscore|\bdraw|\bDD\b|\bCAGR|\bsharpe|\bP&L|\bPnL"
                    r"|\bgain|\blos[st]|\bmade|\bearn|\bpositive|\bnegative|\bprofit|\bexpect|\bpredict|[-+~]\s?\d+\.\d", re.IGNORECASE)
# "veto" and "gate" alone are ordinary trading words, so they count only when they judge a candidate.
SEALED = re.compile(r"\bhold[-\s]?outs?\b|\bheld[-\s]?out\b|\bvetoed (?:by [-+\d.]+\s?(?:%|pp)|to 0)|\bgen\d+-\d+\b[^.;,]{0,40}\bvetoed\b"
                    r"|\breturn veto\b", re.IGNORECASE)
# A verdict with no year in it. On a board with a holdout, "the gate" is nearly always the holdout's.
GATE = re.compile(r"\b(?:pass|miss|fail)(?:es|ed|s|ing)?\s+(?:the|both|all|every|its|that)\s+(?:return\s+)?gates?\b|\bgate[-\s]pass"
                  r"|\bauto-?fail", re.IGNORECASE)
OOS = re.compile(r"\bOOS\b|\bout[-\s]of[-\s]sample\b", re.IGNORECASE)
OOS_VERDICT = re.compile(r"\bsupport|\bseparat|\bbest\b|\bbeat|\bgain|\brais|\breliev|\breturn|\balpha\b|\d\s?x\b|%", re.IGNORECASE)
# "5.1669 @ +82.14%", "3.52/+71.6%" and "gen13-014 +42.7%" are how some notes write a held-out return.
AT_RETURN = re.compile(r"(?<=\d)\s*[@/]\s*[-+\u2212]\d[\d.]*\s?(?:%|pp)|(?<=\d-\d\d\d)\s+\(?[-+\u2212]\d[\d.]*\s?%\)?")
SIGNED = re.compile(r"(?<![\w.])[-+\u2212]\s?\d")
OTHER_YEAR = re.compile(r"\b(?:19|20)\d\d\b")
FIGURE = re.compile(r"(?<![\w.])[-+\u2212]?(\d*\.\d+|\d+)(?![\w.]*\d)(\s?(?:%|pp))?")
NUMBER = re.compile(r"[\s(\[*]*[-+~\u2212]?\d[\d.,]*\s?(?:%|pp|x)?")
BULLET = re.compile(r"\s*(?:[-*#>+]\s|\d+[.)]\s)")
CLAUSE = re.compile(r"\n(?=\s*(?:[-*#>+]\s|\d+[.)]\s))|(?<=[;,:!?)\]])\s+|(?<=[.])\s+|\s+(?=[(\[])|\s+[-\u2013\u2014|]+\s+|\s+(?:and|or|but|while|whereas)\s+")


class Holdout:
    def __init__(self, period, values=(), recorded=True):
        """`values`: the board's own held-out results, as fractions, so a bare copy of one is caught too.
        `recorded`: the board keeps such results. If not, "misses both gates" is about its other gates."""
        self.period = str(period or "").strip()
        self.years, self.label = [self.period], self.period
        if re.fullmatch(r"(?:19|20)\d\d", self.period):
            # Three years past today, for forecasts. More would catch plain numbers such as 2048.
            first = int(self.period)
            self.years = [str(y) for y in range(first, max(first, date.today().year) + 4)]
            self.label = f"{self.period} and later"
        self.recorded = recorded
        self.values = {f"{abs(v):.{n}f}" for v in values for n in range(1, 17)}
        self.percents = {f"{abs(v) * 100:.{n}f}" for v in values for n in range(1, 17)}
        if self.period:
            first = re.escape(self.period[-2:])
            year = f"(?:{'|'.join(map(re.escape, self.years))})"
            yy = f"(?:{'|'.join(re.escape(y[-2:]) for y in self.years)})"
            # "2027", "H1 27" and "Q3'28", but not "0.2027", "Q4 28%", "1h30" or the quoted number '28'.
            later = rf"{yy}\b(?!\s?(?:%|pp\b|x\b)|[.,]\d|['\"\u2019])"
            self.names = re.compile(rf"(?<!\d)(?<!(?<![\d.])\d\.){year}(?!\d)|\bH[12][-\s/'\u2019]*{first}\b|(?<!\d\.)\b{first}[-\s]?H[12]\b|['\u2019]{first}\b"
                                    rf"|\b[12]H[-\s'\u2019]?{first}\b|(?-i:\b(?:H[12]|Q[1-4])[-\s/'\u2019]*{later}|(?<!\d\.)\b{yy}[-\s]?(?:H[12]|Q[1-4])\b"
                                    rf"|\b(?:[12]H|[1-4]Q)[-\s'\u2019]?{later}|['\u2019]{later})", re.IGNORECASE)
            self.date = re.compile(rf"(?<!\d){year}[-/]\d\d(?:[-/]\d\d)?\b|\b{MONTH}\s+(?:\d{{1,2}},?\s+)?{year}\b"
                                   rf"|\b(?:19|20)\d\d\s?(?:to|through|-|\u2013)\s?{year}\b(?![-/]\d)|\b20\d\d-{yy}\b", re.IGNORECASE)
            self.assigned = re.compile(rf"([\w\"']*{year}\w*[\"']?\s*[=:]\s*~?[\"']?)[-+]?\d+\.\d+(?:e-?\d+)?")

    def __bool__(self):
        return bool(self.period)

    def leaks(self, text):
        """True when `text` names the held-out period other than as a plain date, or the holdout itself."""
        if not self.period:
            return False
        if (SEALED.search(text) or (self.recorded and GATE.search(text)) or AT_RETURN.search(text)
                or (OOS.search(text) and OOS_VERDICT.search(text))):
            return True
        if self.values and any(m[1] in (self.percents if m[2] else self.values) and len(m[1].replace(".", "").lstrip("0")) >= 4
                               for m in FIGURE.finditer(text)):
            return True  # four figures of a real result are no coincidence; three can be
        return bool(self.names.search(self.date.sub("", text)) or (self.date.search(text) and RESULT.search(text)))

    def for_board(self, rows):
        """This holdout with the held-out results found in the board's own CSV `rows`."""
        values, recorded = [], False
        for row in rows if self.period else ():
            # A launcher may have dropped the columns and left the refusals in.
            recorded = recorded or bool(SEALED.search(row.get("rejection_reason") or ""))
            for name, value in row.items():
                if name and self._held_year(name):
                    recorded = True
                    try:
                        values.append(float(value))
                    except (TypeError, ValueError):
                        pass
        return Holdout(self.period, set(values), recorded)

    def redact(self, text):
        """`text` with every clause that leaks replaced by REMOVED, and held-out table columns blanked."""
        if not self.period or not text:
            return text
        out, prose, columns = [], [], None

        def flush():
            if prose:
                out.append(self._clauses("\n".join(prose)))
                prose.clear()

        for line in text.split("\n"):
            if not line.lstrip().startswith("|"):
                columns = None
                prose.append(line)
                if not line.strip():
                    flush()
                continue
            flush()
            cells = line.split("|")
            if columns is None:
                columns = {i for i, c in enumerate(cells) if len(c.split()) < 4 and self.leaks(c)}
                hide = columns
            elif any(self.leaks(c) for i, c in enumerate(cells) if i not in columns):
                # The row is about the holdout and its figure can be in any cell; only candidate IDs stay.
                hide = {i for i, c in enumerate(cells) if re.search(r"\d", c) and not re.fullmatch(r"[\s*`]*gen\d+-\d+[\s*`]*", c)}
            else:
                hide = columns
            out.append("|".join(" - " if i in hide and not re.fullmatch(r"\s*:?-+:?\s*", c) else self._clauses(c)
                                for i, c in enumerate(cells)))
        flush()
        return "\n".join(out)

    def _clauses(self, text):
        """A paragraph less its leaking clauses. Text is often wrapped, so a clause may span lines."""
        if not self.leaks(text):
            return text
        text = AT_RETURN.sub(" " + REMOVED, text)
        kept, pos, colon, trail = [], 0, False, False
        for m in [*CLAUSE.finditer(text), None]:
            end = m.start() if m else len(text)
            clause, gap = text[pos:end], text[end:m.end()] if m else ""
            gone = self.leaks(clause)
            if not gone and NUMBER.match(clause) and colon:
                gone = True  # "2026: +8.6%", "2025-01-01 to 2026-08-06: +41%"
            elif not gone and trail and not OTHER_YEAR.search(clause):
                # The figures of a removed clause go on in the same sentence: "H1-2026 (+8.6%), -6.8% vs hold".
                gone = bool(SIGNED.search(clause) or re.fullmatch(NUMBER.pattern + r"[\s)\].;,*]*", clause))
            stop = clause.rstrip().endswith((".", ";")) or ("\n" in gap and bool(BULLET.match(text[m.end():])))
            colon = clause.rstrip().endswith((":", "=")) and (gone or bool(self.names.search(clause)))
            trail = (gone or trail) and not stop
            kept.append((REMOVED if gone else clause, gap, gone))
            pos = m.end() if m else end
        result, last = "", False
        for clause, gap, gone in kept:
            if not (gone and last):
                result += clause + gap
            last = gone
        return result

    def redact_code(self, source):
        """Python source with leaking comments and docstrings redacted. In the code itself only decimals given to a
        name with the period in it change, to 0.0."""
        if not self.period or not self.names.search(source) and not self.leaks(source):
            return source
        source = self.assigned.sub(r"\g<1>0.0", source)  # `return_2026_expected=0.33`, in code or in a string
        lines = source.splitlines(keepends=True)
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        except (tokenize.TokenError, SyntaxError, IndentationError):
            return "".join(self._comment(line) for line in lines)
        edits, before = [], tokenize.NEWLINE
        for tok in tokens:
            text = tok.type == tokenize.COMMENT or (tok.type == tokenize.STRING and before in (
                tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.ENCODING))
            if text and self.leaks(tok.string):
                edits.append(tok)
            if tok.type not in (tokenize.COMMENT, tokenize.NL):
                before = tok.type
        for tok in reversed(edits):
            (r1, c1), (r2, c2) = tok.start, tok.end
            new = self._string(tok.string) if tok.type == tokenize.STRING else "#" + self.redact(tok.string[1:])
            joined = lines[r1 - 1][:c1] + new + lines[r2 - 1][c2:]
            lines[r1 - 1:r2] = [joined]
        return "".join(lines)

    def _string(self, literal):
        m = re.match(r"([a-zA-Z]*)('''|\"\"\"|'|\")", literal)
        head, quote = m.group(0), m.group(2)
        return head + self.redact(literal[len(head):-len(quote)]) + quote

    def _comment(self, line):
        code, mark, comment = line.partition("#")
        return code + mark + self.redact(comment) if mark else line

    def _held_year(self, name):
        return any(y in name for y in self.years)

    def hidden_column(self, name):
        """True for a CSV column that holds a held-out result, or text that can quote one."""
        return bool(self.period) and (self._held_year(name) or bool(re.search(r"hold_?out|sealed|veto", name, re.IGNORECASE))
                                      or name in ("rejection_reason", "validation_error", "error", "notes"))
