import re


def _luminance(rgb):
    values = [v/255 for v in rgb[:3]]
    return sum(w * (c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4)
               for c, w in zip(values, (.2126, .7152, .0722)))


def _contrast(run, bg):
    r, g, b, a = run["colour"]
    alpha = a/255 * run["opacity"]
    fg = [c*alpha + (1-alpha)*base for c, base in zip((r, g, b), bg)]
    low, high = sorted((_luminance(fg), _luminance(bg)))
    return (high+.05) / (low+.05)


def caption(data):
    body = data.get("caption", "").strip()
    tags = data.get("hashtags", [])
    text = "\n\n".join(part for part in (body, " ".join(tags)) if part)
    problems = []
    if not body:
        problems.append("Add a caption.")
    if re.search(r"\b(?:guarantee\w*|cures?|miracle|risk[- ]free|always works)\b|100\s*%\s*(?:safe|effective)", text, re.I):
        problems.append("Remove promises of a guaranteed result or cure.")
    for link in re.findall(r"(?:\w+://|www\.|javascript:|data:)\S*", text, re.I):
        if not re.fullmatch(r"https://(?:[\w-]+\.)+[a-z]{2,}(?:[/?#][^\s<>]*)?", link.rstrip(".,!?)"), re.I):
            problems.append("Use complete public HTTPS links.")
    hashtags = re.findall(r"(?<!\w)#\S+", text)
    if any(not re.fullmatch(r"#[^\W\d_][^\W_]*", tag) or not tag[1].isupper() or
           (len(tag)>6 and tag.isupper()) for tag in [*tags, *hashtags]):
        problems.append("Start each hashtag word with a capital letter so screen readers can separate the words.")
    if len(set(t.casefold() for t in hashtags)) < len(hashtags):
        problems.append("Remove repeated hashtags.")

    return text, problems
