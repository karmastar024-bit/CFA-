"""Guard in-app navigation while an assessment has unsaved changes."""
import streamlit as st


def clear_editor():
    for key in list(st.session_state):
        if key.startswith('edit_') or key in ('assessment_buffer', 'assessment_baseline', 'assessment_errors', 'assessment_dirty', 'editor_key', 'editor_initial', 'overwrite_request'):
            st.session_state.pop(key, None)


def apply_navigation(updates):
    clear_editor()
    st.session_state.pop('pending_navigation', None)
    st.session_state.update(updates)


def navigate(updates):
    if st.session_state.get('assessment_dirty'):
        st.session_state['pending_navigation'] = updates
    else:
        apply_navigation(updates)


def guard_widget(key):
    old = st.session_state.get('navigation_values', {}).get(key)
    new = st.session_state[key]
    if old == new:
        return
    if st.session_state.get('assessment_dirty'):
        st.session_state[key] = old
        st.session_state['pending_navigation'] = {key: new}
    else:
        clear_editor()


def remember(key, value):
    st.session_state.setdefault('navigation_values', {})[key] = value


def dismiss_navigation():
    st.session_state.pop('pending_navigation', None)


def show_navigation_guard(connect):
    if not st.session_state.get('pending_navigation'):
        return

    def leave(save):
        from assessment_editor import save_buffer
        if save and not save_buffer(connect, draft=True):
            return
        apply_navigation(st.session_state.get('pending_navigation', {}))

    @st.dialog('Unsaved assessment', on_dismiss=dismiss_navigation)
    def dialog():
        st.warning('Save a draft before leaving, or discard the changes made since your last save.')
        if st.session_state.get('save_error'):
            st.error(st.session_state.pop('save_error'))
        a, b, c = st.columns(3)
        if a.button('Save draft & leave', on_click=leave, args=(True,), type='primary'):
            st.rerun()
        if b.button('Discard changes', on_click=leave, args=(False,)):
            st.rerun()
        if c.button('Keep assessing', on_click=dismiss_navigation):
            st.rerun()
    dialog()


def browser_leave_guard():
    dirty = 'true' if st.session_state.get('assessment_dirty') else 'false'
    st.html("""<script>
    window.cfaAssessmentDirty = """ + dirty + """;
    if (!window.cfaAssessmentUnloadGuard) {
        window.cfaAssessmentUnloadGuard = function(event) {
            if (window.cfaAssessmentDirty) {
                event.preventDefault();
                event.returnValue = '';
            }
        };
        window.addEventListener('beforeunload', window.cfaAssessmentUnloadGuard);
    }
    </script>""", unsafe_allow_javascript=True)
