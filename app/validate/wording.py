"""The report is mailed to the person it is about, so it never calls them "the user"."""
import re

VERBS = ("was|is|has|had|spent|worked|used|showed|maintained|experienced|remained|stayed|engaged|focused|"
         "switched|did|arrived|left|kept|made|took|recorded|completed|performed")
SUBJECT = re.compile(rf"\b([Tt])he (?:user|employee) (?=(?:{VERBS})\b)")
OWNER = re.compile(r"\b([Tt])he (?:user|employee)[’']s\b")
AGREE = dict(was="were", has="have")
COUNT = re.compile(r"\b\d+ (?=app switches)")

def names_reader(text):
    return bool(SUBJECT.search(text) or OWNER.search(text))

def plain(text):
    """Speaks to the reader as "you" if the model still wrote "the user". A raw switch count is dropped."""
    if not text: return text
    text = COUNT.sub("many ", text)
    if not names_reader(text): return text
    text = OWNER.sub(lambda m: "Your" if m[1] == "T" else "your", text)
    text = SUBJECT.sub(lambda m: "You " if m[1] == "T" else "you ", text)
    text = re.sub(r"\b([Yy]ou) (was|has)\b", lambda m: f"{m[1]} {AGREE[m[2]]}", text)
    return re.sub(r"\btheir\b", "your", text)
