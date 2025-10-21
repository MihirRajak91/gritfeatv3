import os
import json
import requests
import streamlit as st

BACKEND_URL = os.getenv('BACKEND_URL', 'http://localhost:8000')
FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:8001')

st.set_page_config(page_title='Sales Agent Dashboard', page_icon='AI', layout='wide')

st.title('Multi-tenant Conversational Sales Agent')

st.sidebar.header('Backend Configuration')
backend_url = st.sidebar.text_input('Backend API URL', BACKEND_URL)
frontend_base = st.sidebar.text_input('Frontend Base URL', FRONTEND_URL)

st.sidebar.header('Authentication')
with st.sidebar.form('token_form'):
    email = st.text_input('Email', value='user@example.com')
    user_id = st.text_input('User ID', value='user-123')
    org_id = st.text_input('Org ID', value='org-abc')
    branch_id = st.text_input('Branch ID', value='branch-001')
    submitted = st.form_submit_button('Get Token')

if submitted:
    try:
        resp = requests.post(
            f"{backend_url}/auth/token",
            json={
                'email': email,
                'user_id': user_id,
                'org_id': org_id,
                'branch_id': branch_id,
            },
            timeout=15,
        )
        resp.raise_for_status()
        token = resp.json()['access_token']
        st.session_state['token'] = token
        st.success('Token retrieved successfully!')
    except Exception as exc:
        st.error(f'Failed to retrieve token: {exc}')

if 'token' not in st.session_state:
    st.warning('Please authenticate first from the sidebar to continue.')
    st.stop()

headers = {'Authorization': f"Bearer {st.session_state['token']}"}

st.header('Document Ingestion')
with st.form('ingest_form'):
    file_path = st.text_input('Server File Path', help='Path to the document on the backend server filesystem')
    ingest_submit = st.form_submit_button('Ingest')

if ingest_submit:
    if not file_path:
        st.warning('Provide a file path before ingesting.')
    else:
        try:
            resp = requests.post(
                f"{backend_url}/api/ingest",
                headers=headers,
                json={'path': file_path},
                timeout=30,
            )
            resp.raise_for_status()
            st.success(json.dumps(resp.json(), indent=2))
        except Exception as exc:
            st.error(f'Ingestion failed: {exc}')

st.header('Chat')
with st.form('chat_form'):
    message = st.text_area('User Message', placeholder='Ask something about the ingested documents...')
    conversation_id = st.text_input('Conversation ID (optional)')
    chat_submit = st.form_submit_button('Send')

if chat_submit:
    if not message.strip():
        st.warning('Enter a message.')
    else:
        payload = {'message': message}
        if conversation_id:
            payload['conversation_id'] = conversation_id
        try:
            resp = requests.post(
                f"{backend_url}/api/chat",
                headers=headers,
                json=payload,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            st.info(data.get('reply', 'No reply generated.'))
            if effects := data.get('effects'):
                st.json(effects)
            st.session_state['last_conversation_id'] = data.get('conversation_id')
        except Exception as exc:
            st.error(f'Chat failed: {exc}')

if cid := st.session_state.get('last_conversation_id'):
    st.caption(f"Continuing conversation: {cid}")

st.header('Google Calendar OAuth')
if st.button('Initiate Google OAuth'):
    try:
        resp = requests.get(
            f"{backend_url}/oauth/google/init",
            headers=headers,
            timeout=15,
        )
        resp.raise_for_status()
        auth_url = resp.json().get('auth_url')
        if auth_url:
            st.info('Open the link below in a new tab to authorize Google Calendar access.')
            st.markdown(f"[Authorize Google Calendar]({auth_url})")
            st.session_state['oauth_pending'] = True
        else:
            st.error('No auth URL returned.')
    except Exception as exc:
        st.error(f'Failed to start OAuth: {exc}')

if st.session_state.get('oauth_pending'):
    st.write('---')
    st.subheader('OAuth Status')
    try:
        status_resp = requests.get(
            f"{backend_url}/oauth/google/status",
            headers=headers,
            timeout=10,
        )
        status_resp.raise_for_status()
        status_payload = status_resp.json()
        if status_payload.get('connected'):
            st.success(f"Calendar linked for {status_payload.get('email') or 'this tenant'}.")
            st.session_state['oauth_pending'] = False
        else:
            st.info('Waiting for Google authorization to complete.')
    except Exception as exc:
        st.warning(f'Unable to confirm status: {exc}')

st.write('---')
st.caption('Frontend URL: ' + frontend_base)
