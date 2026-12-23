"""Bounded arithmetic grammar. No evaluation of Python or screen instructions."""
import re
import operator
from fractions import Fraction
from core import outcome

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
NUMBER = r"[0-9]{1,12}(?:\.[0-9]{1,8})?"


def parse(text):
    if not isinstance(text, str) or len(text)>220:
        return
    s = text.strip().lower().rstrip("?.!؟۔").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789")).replace("×","*").replace("÷","/")
    s = re.sub(r"^(?:hey )?nexus[ ,]+|^please ", "", s)
    s = re.sub(r" and verify (?:that )?the (?:displayed )?result(?: is -?[\d,]+)?$","",s)
    s = re.sub(r"^(?:research:?|search for|search) +","",s)
    explicit = bool(re.search(r"\b(?:calculator|calc)\b", s))
    s = re.sub(r"^(?:open |use |using |in |on )?(?:the )?(?:windows )?(?:calculator|calc)(?: app)?[ ,:]*(?:(?:and |to |mein |se |par )+)?", "", s)
    s = re.sub(r" (?:in|on|using|with) (?:the )?(?:windows )?calculator$", "", s)
    s = re.sub(r"^(?:what is|what's|calculate|compute|solve|evaluate|کتنا ہے) ", "", s)
    s = re.sub(r" (?:karo|kro|kitna hai|کتنا ہے|کرو)$", "", s)
    m = re.fullmatch(fr"(multiply|divide|add|subtract) ({NUMBER}) (by|and|to|from) ({NUMBER})", s)
    if m:
        verb,a,join,b = m.groups()
        if verb=="subtract" and join=="from":
            a,b=b,a
        s = a+dict(multiply="*", divide="/", add="+", subtract="-")[verb]+b
    for pattern, sym in [(r"times|multiplied by|ضرب","*"),("plus|جمع","+"),("minus|منفی","-"),("divided by|تقسیم","/")]:
        s = re.sub(" ("+pattern+") ",sym,s)
    s = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", s)
    if not re.fullmatch(fr"{NUMBER}(?:\s*[+*/-]\s*{NUMBER}){{1,12}}",s):
        return
    return re.sub(r"\s","",s), explicit


def solve(expr):
    tokens = re.split(r"([+*/-])",expr)
    terms = [Fraction(tokens[0])]
    for op, val in zip(tokens[1::2],tokens[2::2]):
        n = Fraction(val)
        if op in "+-":
            terms.append(n if op=="+" else -n)
        else:
            terms[-1] = OPS[op](terms[-1],n)
    return str(sum(terms))


def local_result(text, name):
    match = parse(text)
    if match and match[1] and name in {"web_search","browser_control"}:
        return outcome.blocked(name,"Use the scoped Calculator mission for an application calculation")
    if match and not match[1]:
        try:
            return outcome.done(name,verified=True,evidence=match[0]+" = "+solve(match[0]))
        except ZeroDivisionError:
            return outcome.failed(name,"Division by zero")
