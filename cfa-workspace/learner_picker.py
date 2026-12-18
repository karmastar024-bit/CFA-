from html import escape

import streamlit as st


def choose_learner(students, scope):
    state_key = f"active_learner_{scope}"
    ids = [student["id"] for student in students]
    if st.session_state.get(state_key) not in ids:
        st.session_state[state_key] = ids[0]
    selected = st.session_state[state_key]
    position = ids.index(selected)
    current = students[position]
    name = current["name"]
    history = " · Left class" if "archived" in current.keys() and current["archived"] else ""
    initials = "".join(part[0] for part in name.split()[:2])

    st.html(f'<div class="learner-identity"><span aria-hidden="true">{escape(initials)}</span>'
            f'<div><strong>{escape(name)}</strong><small>Roll {escape(current["roll"])}'
            f' · Learner {position + 1} of {len(ids)}{history}</small></div></div>')
    with st.container(horizontal=True):
        st.button("Previous", icon=":material/chevron_left:", disabled=position == 0,
                  on_click=st.session_state.update, args=({state_key: ids[max(0, position - 1)]},))
        st.button("Next", icon=":material/chevron_right:", disabled=position == len(ids) - 1,
                  on_click=st.session_state.update, args=({state_key: ids[min(len(ids) - 1, position + 1)]},))
        with st.popover("Find learner", icon=":material/search:"):
            query = st.text_input("Search by name or roll number", key=f"search_{scope}").strip().casefold()
            matches = [s for s in students if query in s["name"].casefold() or query in s["roll"].casefold()]
            if not matches:
                st.caption("No learners match your search.")
            for student in matches:
                st.button(f'{student["name"]} · Roll {student["roll"]}', key=f'pick_{student["id"]}',
                          disabled=student["id"] == selected, width="stretch",
                          on_click=st.session_state.update, args=({state_key: student["id"]},))
    return selected
