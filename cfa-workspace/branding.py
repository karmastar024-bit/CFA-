"""Local, transparent workbook logos with their original aspect ratios."""
from base64 import b64encode
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).with_name("assets")


def logo(name, alt):
    encoded = b64encode((ASSETS / name).read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{encoded}" alt="{alt}">'


def show_branding():
    emblem = logo("national-emblem.png", "National emblem of Bhutan")
    education = logo("education-logo.png", "Education logo from the CFA workbook")
    st.sidebar.html(f'<div class="menu-logos">{emblem}{education}</div>')
    st.html(f'''<header class="portfolio-header">
        {emblem}
        <div><strong>Ministry of Education and Skills Development</strong>
        <span>Department of School Education</span>
        <span>Centre for School Curriculum Development</span>
        <h2>Continuous Formative Assessment</h2>
        <p>Students Assessment Portfolio</p></div>
        {education}
    </header>''')
