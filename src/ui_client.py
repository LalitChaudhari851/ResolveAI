"""Server-side HTTP client. Credentials live only in one Streamlit session."""

import os

import httpx
import streamlit as st


class UIError(Exception):
    pass


def clear():
    for key in list(st.session_state):
        del st.session_state[key]
    st.query_params.clear()


def send(method, path, **kwargs):
    port = int(os.getenv("RESOLVE_API_PORT", "8000"))
    headers = {}
    if tokens := st.session_state.get("_credentials"):
        headers["Authorization"] = "Bearer " + tokens["access_token"]
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=75, trust_env=False
        ) as client:
            return client.request(method, path, headers=headers, **kwargs)
    except httpx.HTTPError:
        raise UIError("The local API is unavailable. Check the server and retry.") from None


def api(path, method="GET", **kwargs):
    response = send(method, path, **kwargs)
    if response.status_code == 401 and (credentials := st.session_state.get("_credentials")):
        renewal = send(
            "POST", "/v1/auth/refresh", json={"refresh_token": credentials["refresh_token"]}
        )
        if renewal.status_code == 200:
            st.session_state["_credentials"] = renewal.json()
            response = send(method, path, **kwargs)
        if response.status_code == 401:
            clear()
            st.session_state.expired = True
            st.rerun()
    if response.status_code >= 400:
        raise UIError(
            {
                401: "Sign-in failed. Check your credentials.",
                403: "This action is not permitted.",
                404: "The record is unavailable.",
                409: "The record changed or is no longer eligible. Refresh before retrying.",
                422: "Check the supplied fields and try again.",
                429: "Too many attempts. Try again later.",
            }.get(
                response.status_code,
                "The service could not finish the request. Check its status before retrying.",
            )
        )
    return response.json()
