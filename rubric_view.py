from html import escape
from curriculum_ui import clean_title

import streamlit as st


def show_rubric(topic):
    """Display the selected workbook tool in document order."""
    if "groups" in topic:
        sections = []
        for group in topic["groups"]:
            criteria = []
            for criterion in group["criteria"]:
                lines = "".join(f"<p>{escape(line)}</p>" for line in criterion["lines"])
                criteria.append(f"<li>{lines}</li>")
            sections.append(f'<section><h4>{escape(group["title"])}</h4><ul>{"".join(criteria)}</ul></section>')
        body = '<div class="domains">' + "".join(sections) + "</div>"
    else:
        rows = []
        for row in topic["grid"]:
            values = [value for value, _, _ in row if value]
            heading = any(value.lower().strip(": ") in
                          {"exceeding", "beginning", "domain", "indicators", "learning objectives"}
                          for value in values)
            tag = "th" if heading else "td"
            cells = "".join(
                f'<{tag} rowspan="{height}" colspan="{width}">{escape(clean_title(value) if width > 1 and value.strip().startswith(("D", "C", "P")) else value)}</{tag}>'
                for value, height, width in row
            )
            rows.append(f"<tr>{cells}</tr>")
        body = '<div class="rubric-scroll" tabindex="0" aria-label="Workbook rubric"><table>' + "".join(rows) + "</table></div>"
    st.html(f'<article class="rubric-panel"><header><h3>Assessment rubric</h3>'
            f'<p>{escape(topic["title"])}</p></header>{body}</article>')


def objective_guidance(topic, objective):
    """Match the objective to the original rubric, respecting merged cells."""
    import re
    from difflib import SequenceMatcher
    from assessment_data import LEVELS
    from curriculum_ui import clean_objective
    def normal(text):
        return re.sub(r'[^\w]+', '', clean_objective(text).casefold())
    occupied, rows = {}, []
    for r, source_row in enumerate(topic.get('grid', [])):
        c = 0
        for value, height, width in source_row:
            while (r, c) in occupied:
                c += 1
            for dy in range(height):
                for dx in range(width):
                    occupied[(r + dy, c + dx)] = value
            c += width
        rows.append([occupied.get((r, i), '') for i in range(max((x[1] for x in occupied if x[0] == r), default=-1) + 1)])
    header = next((row for row in rows if sum(str(v).strip() in LEVELS[1:] for v in row) >= 3), None)
    if not header:
        return {}
    columns = {str(v).strip(): i for i, v in enumerate(header) if str(v).strip() in LEVELS[1:]}
    candidates = [(SequenceMatcher(None, normal(objective['text']), normal(str(v))).ratio(), row)
                  for row in rows for i, v in enumerate(row) if i not in columns.values() and v]
    score, best = max(candidates, default=(0, []), key=lambda item: item[0])
    if score < .72:
        return {}
    return {level: best[i] for level, i in columns.items() if i < len(best) and best[i]}
