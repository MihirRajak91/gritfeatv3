import streamlit as st

st.set_page_config(page_title="Calendar Linked", page_icon="?")

st.title("Google Calendar Connected")
st.success("Your Google Calendar is now linked. You can close this tab and return to the main dashboard.")

st.link_button("Go back to dashboard", "http://localhost:8001")
