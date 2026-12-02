"""GFM footnote labels for the source-position parser used by teaching Markdown."""
from mdit_py_plugins.footnote.index import footnote_def


def label_end(source, start, limit):
    """Return the closing bracket, respecting GFM's escapes in calls and definitions."""
    if not source.startswith("[^", start, limit):
        return None
    pos = start + 2
    while pos < limit and pos - start - 2 <= 999:
        char = source[pos]
        if char == "]":
            return pos if pos > start + 2 else None
        if char in "[ \t\n\r":
            return None
        if char == "\\" and pos + 1 < limit and source[pos + 1] in "[]\\":
            pos += 2
        else:
            pos += 1
    return None


def definition(state, start_line, end_line, silent):
    start = state.bMarks[start_line] + state.tShift[start_line]
    end = label_end(state.src, start, state.eMarks[start_line])
    if end is None or not state.src.startswith(":", end + 1):
        return False
    label = state.src[start + 2:end]
    if "]" not in label:
        return footnote_def(state, start_line, end_line, silent)

    # The upstream container parser stops at the first ']'. Mask only the label
    # while it parses indentation and body tokens, retaining every source offset.
    source = state.src
    first = len(state.tokens)
    state.src = source[:start + 2] + label.replace("]", "_") + source[end:]
    try:
        matched = footnote_def(state, start_line, end_line, silent)
    finally:
        state.src = source
    if matched and not silent:
        state.tokens[first].meta["label"] = label
    return matched


def reference(state, silent):
    end = label_end(state.src, state.pos, state.posMax)
    if end is None:
        return False
    if not silent:
        token = state.push("footnote_ref", "", 0)
        token.meta["label"] = state.src[state.pos + 2:end]
    state.pos = end + 1
    return True


def gfm_footnote_labels(parser):
    parser.block.ruler.before("reference", "footnote_def", definition, {"alt": ["paragraph", "reference"]})
    parser.inline.ruler.after("image", "footnote_ref", reference)
