from html import escape

import streamlit as st


def show_rubric(topic):
    """Display the selected workbook tool in document order."""
    source = topic["source"].split(" / ")[0]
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
                f'<{tag} rowspan="{height}" colspan="{width}">{escape(value)}</{tag}>'
                for value, height, width in row
            )
            rows.append(f"<tr>{cells}</tr>")
        body = '<div class="rubric-scroll" tabindex="0" aria-label="Workbook rubric"><table>' + "".join(rows) + "</table></div>"
    st.html(f'<article class="rubric-panel"><header><h3>Assessment rubric</h3>'
            f'<p>{escape(source)} &nbsp;·&nbsp; {escape(topic["tool"].strip())}</p></header>{body}</article>')
