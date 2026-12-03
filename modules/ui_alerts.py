"""
modules/ui_alerts.py
--------------------
Self-contained, 100% offline SweetAlert-style modal notification helper for Streamlit.
Renders an animated modal overlay (success / error / warning / info) on the parent
document with dark/light theme support, animated SVG icons, and backdrop blur.
"""

from __future__ import annotations

import json
import uuid

import streamlit as st
import streamlit.components.v1 as components


SESSION_COOKIE_NAME = "skip_session"
THEME_COOKIE_NAME = "skip_theme"


def queue_cookie(name: str, value: str, max_age: int = 604800) -> None:
    """Queue a browser cookie write/delete to run on the next render cycle."""
    q = list(st.session_state.get("cookie_queue") or [])
    q = [item for item in q if item.get("name") != name]
    q.append({"name": str(name), "value": str(value), "max_age": int(max_age)})
    st.session_state["cookie_queue"] = q


def render_pending_cookies() -> None:
    """Execute any queued browser cookie updates on window.parent.document."""
    actions = st.session_state.pop("cookie_queue", None)
    if not actions:
        return

    payload = json.dumps(actions)
    html_code = f"""
    <script>
    (function() {{
        const actions = {payload};
        const doc = window.parent ? window.parent.document : document;
        actions.forEach(function(a) {{
            if (!a || !a.name) return;
            const k = encodeURIComponent(a.name);
            if (!a.value || a.max_age <= 0) {{
                doc.cookie = k + "=; path=/; max-age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
            }} else {{
                const v = encodeURIComponent(a.value);
                doc.cookie = k + "=" + v + "; path=/; max-age=" + a.max_age + "; SameSite=Lax";
            }}
        }});
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)


def queue_swal(
    title: str,
    text: str = "",
    icon: str = "success",
    timer_ms: int = 0,
    confirm_text: str = "OK",
) -> None:
    """Queue a SweetAlert popup to display on the current or next Streamlit rerun."""
    st.session_state["swal_queue"] = {
        "id": uuid.uuid4().hex,
        "title": title,
        "text": text,
        "icon": icon,
        "timer_ms": int(timer_ms),
        "confirm_text": confirm_text,
    }


def render_pending_swal(theme: str = "dark") -> None:
    """Pop and render any queued SweetAlert modal over the Streamlit viewport."""
    payload = st.session_state.pop("swal_queue", None)
    if not payload:
        return

    is_light = (theme == "light")
    cfg = json.dumps({
        "id": payload["id"],
        "title": payload["title"],
        "text": payload["text"],
        "icon": payload["icon"],
        "timer_ms": payload.get("timer_ms", 0),
        "confirm_text": payload.get("confirm_text", "OK"),
        "is_light": is_light,
    })

    html_code = f"""
    <script>
    (function() {{
        const cfg = {cfg};
        const doc = window.parent ? window.parent.document : document;

        // Avoid duplicate render for same alert id
        const prev = doc.getElementById("av-swal-backdrop");
        if (prev) prev.remove();

        // Inject stylesheet once into parent <head>
        if (!doc.getElementById("av-swal-style")) {{
            const style = doc.createElement("style");
            style.id = "av-swal-style";
            style.textContent = `
                @keyframes avSwalBackdropIn {{
                    from {{ opacity: 0; }}
                    to   {{ opacity: 1; }}
                }}
                @keyframes avSwalPopIn {{
                    0%   {{ opacity: 0; transform: scale(0.84) translateY(10px); }}
                    70%  {{ opacity: 1; transform: scale(1.03) translateY(0); }}
                    100% {{ opacity: 1; transform: scale(1) translateY(0); }}
                }}
                @keyframes avSwalPopOut {{
                    from {{ opacity: 1; transform: scale(1); }}
                    to   {{ opacity: 0; transform: scale(0.92); }}
                }}
                @keyframes avSwalDraw {{
                    from {{ stroke-dashoffset: 100; }}
                    to   {{ stroke-dashoffset: 0; }}
                }}
                @keyframes avSwalProgress {{
                    from {{ width: 100%; }}
                    to   {{ width: 0%; }}
                }}
                #av-swal-backdrop {{
                    position: fixed;
                    inset: 0;
                    z-index: 999999;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    padding: 1rem;
                    background: rgba(2, 6, 23, 0.58);
                    backdrop-filter: blur(5px);
                    -webkit-backdrop-filter: blur(5px);
                    animation: avSwalBackdropIn 0.2s ease-out forwards;
                    font-family: 'Inter', system-ui, -apple-system, sans-serif;
                }}
                #av-swal-card {{
                    width: 100%;
                    max-width: 400px;
                    border-radius: 16px;
                    padding: 1.75rem 1.6rem 1.45rem;
                    text-align: center;
                    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.42);
                    animation: avSwalPopIn 0.28s cubic-bezier(0.22, 1, 0.36, 1) forwards;
                    position: relative;
                    overflow: hidden;
                }}
                #av-swal-card.dark {{
                    background: #131b2e;
                    border: 1px solid #26334d;
                    color: #f1f5f9;
                }}
                #av-swal-card.light {{
                    background: #ffffff;
                    border: 1px solid #e2e8f0;
                    color: #0f172a;
                    box-shadow: 0 20px 50px rgba(15, 23, 42, 0.18);
                }}
                .av-swal-icon {{
                    width: 64px;
                    height: 64px;
                    border-radius: 50%;
                    margin: 0 auto 1rem;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                }}
                .av-swal-icon svg path,
                .av-swal-icon svg line,
                .av-swal-icon svg polyline {{
                    stroke-dasharray: 100;
                    stroke-dashoffset: 100;
                    animation: avSwalDraw 0.45s 0.12s ease-out forwards;
                }}
                .av-swal-title {{
                    font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
                    font-size: 1.18rem;
                    font-weight: 700;
                    margin: 0 0 0.45rem;
                    letter-spacing: -0.01em;
                }}
                .av-swal-text {{
                    font-size: 0.88rem;
                    line-height: 1.55;
                    margin: 0 0 1.25rem;
                    opacity: 0.82;
                    word-break: break-word;
                }}
                .av-swal-btn {{
                    display: inline-flex;
                    align-items: center;
                    justify-content: center;
                    min-width: 112px;
                    padding: 0.56rem 1.35rem;
                    border-radius: 9px;
                    border: none;
                    font-size: 0.86rem;
                    font-weight: 600;
                    color: #ffffff;
                    cursor: pointer;
                    transition: filter 0.15s, transform 0.12s;
                }}
                .av-swal-btn:hover {{ filter: brightness(1.08); transform: translateY(-1px); }}
                .av-swal-btn:active {{ transform: scale(0.98); }}
                .av-swal-bar {{
                    position: absolute;
                    left: 0;
                    bottom: 0;
                    height: 3px;
                }}
            `;
            doc.head.appendChild(style);
        }}

        const palette = {{
            success: {{
                bg: "rgba(16, 185, 129, 0.15)",
                ring: "rgba(16, 185, 129, 0.35)",
                color: "#10b981",
                btn: "linear-gradient(180deg, #10b981 0%, #059669 100%)",
                svg: `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#10b981" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>`
            }},
            error: {{
                bg: "rgba(239, 68, 68, 0.15)",
                ring: "rgba(239, 68, 68, 0.35)",
                color: "#ef4444",
                btn: "linear-gradient(180deg, #ef4444 0%, #dc2626 100%)",
                svg: `<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#ef4444" stroke-width="2.6" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>`
            }},
            warning: {{
                bg: "rgba(245, 158, 11, 0.16)",
                ring: "rgba(245, 158, 11, 0.38)",
                color: "#f59e0b",
                btn: "linear-gradient(180deg, #f59e0b 0%, #d97706 100%)",
                svg: `<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#f59e0b" stroke-width="2.6" stroke-linecap="round"><line x1="12" y1="7" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`
            }},
            info: {{
                bg: "rgba(59, 130, 246, 0.16)",
                ring: "rgba(59, 130, 246, 0.38)",
                color: "#3b82f6",
                btn: "linear-gradient(180deg, #3b82f6 0%, #2563eb 100%)",
                svg: `<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" stroke-width="2.6" stroke-linecap="round"><line x1="12" y1="11" x2="12" y2="17"></line><line x1="12" y1="7" x2="12.01" y2="7"></line></svg>`
            }}
        }};

        const p = palette[cfg.icon] || palette.info;
        const backdrop = doc.createElement("div");
        backdrop.id = "av-swal-backdrop";

        const card = doc.createElement("div");
        card.id = "av-swal-card";
        card.className = cfg.is_light ? "light" : "dark";

        const iconBox = doc.createElement("div");
        iconBox.className = "av-swal-icon";
        iconBox.style.background = p.bg;
        iconBox.style.boxShadow = "0 0 0 6px " + p.ring;
        iconBox.innerHTML = p.svg;

        const titleEl = doc.createElement("h3");
        titleEl.className = "av-swal-title";
        titleEl.textContent = cfg.title;

        const textEl = doc.createElement("p");
        textEl.className = "av-swal-text";
        textEl.textContent = cfg.text;

        const btn = doc.createElement("button");
        btn.className = "av-swal-btn";
        btn.style.background = p.btn;
        btn.textContent = cfg.confirm_text || "OK";

        card.appendChild(iconBox);
        card.appendChild(titleEl);
        if (cfg.text) card.appendChild(textEl);
        card.appendChild(btn);

        let timerHandle = null;
        function closeModal() {{
            if (timerHandle) clearTimeout(timerHandle);
            doc.removeEventListener("keydown", onKey);
            card.style.animation = "avSwalPopOut 0.16s ease-in forwards";
            setTimeout(() => backdrop.remove(), 150);
        }}
        function onKey(e) {{
            if (e.key === "Escape" || e.key === "Enter") closeModal();
        }}

        btn.addEventListener("click", closeModal);
        backdrop.addEventListener("click", (e) => {{
            if (e.target === backdrop) closeModal();
        }});
        doc.addEventListener("keydown", onKey);

        if (cfg.timer_ms > 0) {{
            const bar = doc.createElement("div");
            bar.className = "av-swal-bar";
            bar.style.background = p.color;
            bar.style.animation = "avSwalProgress " + cfg.timer_ms + "ms linear forwards";
            card.appendChild(bar);
            timerHandle = setTimeout(closeModal, cfg.timer_ms);
        }}

        backdrop.appendChild(card);
        doc.body.appendChild(backdrop);
        btn.focus();
    }})();
    </script>
    """
    components.html(html_code, height=0, width=0)
