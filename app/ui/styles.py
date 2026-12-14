"""Premium CSS design system for Talent Market Scout.

Visual identity:
- Light neutral/off-white background for the main workspace.
- Deep navy sidebar.
- Deep navy primary accent with indigo/blue accents.
- White cards with subtle borders and restrained shadows.
- Modern, readable typography.
- Moderate rounded corners.
- Consistent spacing and alignment.
"""

from __future__ import annotations

CSS = """
<style>
:root {
  --tm-navy: #0f172a;
  --tm-navy-soft: #1e293b;
  --tm-primary: #1d4ed8;
  --tm-primary-hover: #1e40af;
  --tm-indigo: #4f46e5;
  --tm-bg: #f8fafc;
  --tm-surface: #ffffff;
  --tm-border: #e2e8f0;
  --tm-border-soft: #f1f5f9;
  --tm-text: #0f172a;
  --tm-text-secondary: #334155;
  --tm-text-muted: #64748b;
  --tm-text-dim: #94a3b8;
  --tm-success: #059669;
  --tm-success-bg: #f0fdf4;
  --tm-warning: #b45309;
  --tm-warning-bg: #fffbeb;
  --tm-error: #dc2626;
  --tm-error-bg: #fef2f2;
  --tm-radius: 10px;
  --tm-radius-lg: 14px;
  --tm-shadow: 0 1px 2px 0 rgb(0 0 0 / 0.05);
  --tm-shadow-lg: 0 10px 15px -3px rgb(0 0 0 / 0.06), 0 4px 6px -4px rgb(0 0 0 / 0.06);
  --tm-font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}

/* Base page */
html, body, [data-testid="stAppViewContainer"] {
  background: var(--tm-bg);
  color: var(--tm-text);
  font-family: var(--tm-font);
}

header[data-testid="stHeader"] {
  background: transparent;
  border-bottom: none;
  height: 0;
}
[data-testid="stToolbar"] { display: none !important; }
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }

/* Hide Streamlit automatic multi-page navigation entirely */
[data-testid="stSidebarNav"] { display: none !important; }

/* Main content padding */
.block-container {
  padding-top: 1.5rem;
  padding-bottom: 3rem;
  max-width: 1180px;
}

/* ---------------- Sidebar ---------------- */
[data-testid="stSidebar"] {
  background: var(--tm-navy) !important;
  border-right: none;
}
[data-testid="stSidebar"] * {
  color: var(--tm-text) !important;
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div {
  color: inherit !important;
}

.tm-sidebar {
  padding: 0;
}
.tm-sidebar-inner {
  padding: 1.25rem 1rem 0.75rem 1rem;
}

.tm-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 0 1.25rem 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  margin-bottom: 1rem;
}
.tm-brand-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: linear-gradient(135deg, var(--tm-primary), var(--tm-indigo));
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-weight: 800;
  font-size: 16px;
  box-shadow: 0 4px 6px -2px rgb(29, 78, 216 / 0.35);
}
.tm-brand-name {
  font-weight: 700;
  font-size: 17px;
  letter-spacing: -0.2px;
  color: #fff;
}
.tm-brand-desc {
  font-size: 11.5px;
  color: #94a3b8;
  margin-top: 2px;
  letter-spacing: -0.2px;
}

/* Navigation */
.tm-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 1.5rem;
}
.tm-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 8px;
  color: #cbd5e1 !important;
  text-decoration: none;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  border: 1px solid transparent;
  transition: all 0.15s ease;
}
.tm-nav-item:hover {
  background: rgba(255, 255, 255, 0.04);
  color: #e2e8f0 !important;
}
.tm-nav-item.tm-nav-active {
  background: rgba(29, 78, 216, 0.10);
  color: #bfdbfe !important;
  border: 1px solid rgba(29, 78, 216, 0.25);
}
.tm-nav-item .tm-nav-icon {
  width: 20px;
  text-align: center;
  font-size: 15px;
}

/* Sidebar status area */
.tm-sidebar-status {
  margin-top: 1.5rem;
  padding-top: 1rem;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
}
.tm-sidebar-status .tm-status-title {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: #94a3b8;
  margin-bottom: 6px;
  display: block;
}
.tm-sidebar-status .tm-status-value {
  font-size: 12px;
  color: #cbd5e1;
  word-break: break-word;
}

/* ---------------- Headings ---------------- */
h1, h2, h3, h4 {
  color: var(--tm-text);
  font-weight: 600;
  letter-spacing: -0.4px;
}
h1 { font-size: 26px; margin: 0 0 2px 0; }
h2 { font-size: 20px; margin-top: 1.5rem; margin-bottom: 0.5rem; }
h3 { font-size: 16px; margin-top: 1.1rem; margin-bottom: 0.4rem; }

.tm-page-title {
  font-size: 27px;
  font-weight: 700;
  letter-spacing: -0.5px;
  margin: 0 0 2px 0;
}
.tm-page-subtitle {
  font-size: 14.5px;
  color: var(--tm-text-muted);
  margin: 0 0 1.25rem 0;
}

/* ---------------- Divider ---------------- */
.tm-divider {
  border: none;
  border-top: 1px solid var(--tm-border);
  margin: 1.25rem 0;
}

/* ---------------- Cards ---------------- */
.tm-card {
  background: var(--tm-surface);
  border: 1px solid var(--tm-border);
  border-radius: var(--tm-radius-lg);
  padding: 1.25rem 1.25rem 1rem 1.25rem;
  box-shadow: var(--tm-shadow);
  margin-bottom: 1rem;
}
.tm-card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 0.75rem;
}
.tm-card-title {
  font-size: 14.5px;
  font-weight: 600;
  color: var(--tm-text);
}
.tm-card-sub {
  font-size: 12.5px;
  color: var(--tm-text-muted);
  margin-top: 1px;
}

/* ---------------- KPI cards ---------------- */
.tm-kpi-row {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin: 0.5rem 0 1rem 0;
}
.tm-kpi {
  flex: 1 1 190px;
  background: var(--tm-surface);
  border: 1px solid var(--tm-border);
  border-radius: var(--tm-radius);
  padding: 1rem 1rem 0.75rem 1rem;
  box-shadow: var(--tm-shadow);
}
.tm-kpi-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--tm-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.4px;
  margin-bottom: 5px;
}
.tm-kpi-value {
  font-size: 23px;
  font-weight: 700;
  color: var(--tm-text);
  line-height: 1.1;
}
.tm-kpi-delta {
  font-size: 11.5px;
  margin-top: 3px;
}

/* ---------------- Badges ---------------- */
.tm-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}
.tm-badge-high { background: var(--tm-success-bg); color: var(--tm-success); border: 1px solid #bbf7d0; }
.tm-badge-medium { background: #fef3c7; color: #92400e; border: 1px solid #fde68a; }
.tm-badge-low { background: var(--tm-error-bg); color: #b91c1c; border: 1px solid #fecaca; }
.tm-badge-favourable { background: var(--tm-success-bg); color: var(--tm-success); border: 1px solid #bbf7d0; }
.tm-badge-competitive { background: #fef3c7; color: #92400e; border: 1px solid #fde68a; }
.tm-badge-hard { background: var(--tm-error-bg); color: #b91c1c; border: 1px solid #fecaca; }

/* ---------------- Buttons ---------------- */
.stButton > button {
  border-radius: var(--tm-radius);
  font-weight: 600;
  font-size: 14.5px;
  border: 1px solid transparent;
  background: var(--tm-primary);
  color: #fff;
  transition: background 0.15s ease, box-shadow 0.15s ease;
  box-shadow: 0 1px 2px 0 rgb(0 0 0 / 0.05);
}
.stButton > button:hover {
  background: var(--tm-primary-hover);
}
.stButton > button[kind="secondary"] {
  background: var(--tm-surface);
  color: var(--tm-text);
  border: 1px solid var(--tm-border);
}
.stButton > button[kind="secondary"]:hover {
  background: #f1f5f9;
  border-color: var(--tm-border);
}

/* ---------------- Form inputs ---------------- */
.stTextInput > div > div > input,
.stSelectbox > div > div > div,
.stTextArea > div > div > textarea {
  border: 1px solid var(--tm-border);
  border-radius: var(--tm-radius);
  background: var(--tm-surface);
  color: var(--tm-text);
}
.stTextInput > div > div > input:focus,
.stSelectbox > div > div > div:focus {
  border-color: var(--tm-primary);
  box-shadow: 0 0 0 3px rgba(29, 78, 216, 0.12);
}
.stSelectbox > div > div { background: var(--tm-surface); }

/* ---------------- Alerts ---------------- */
.stAlert {
  border-radius: var(--tm-radius);
  border: 1px solid var(--tm-border);
}
.stSuccess {
  background: var(--tm-success-bg);
  color: var(--tm-success);
  border: 1px solid #bbf7d0;
}
.stInfo {
  background: #eff6ff;
  color: #1e3a8a;
  border: 1px solid #bfdbfe;
}
.stWarning {
  background: var(--tm-warning-bg);
  color: #92400e;
  border: 1px solid #fde68a;
}
.stError {
  background: var(--tm-error-bg);
  color: #b91c1c;
  border: 1px solid #fecaca;
}

/* ---------------- Empty state ---------------- */
.tm-empty {
  text-align: center;
  padding: 4rem 1rem;
  color: var(--tm-text-muted);
}
.tm-empty-icon {
  font-size: 48px;
  margin-bottom: 1rem;
  opacity: 0.45;
}

/* ---------------- Clarification panel ---------------- */
.tm-clarify {
  background: var(--tm-surface);
  border: 1px solid var(--tm-border);
  border-radius: var(--tm-radius-lg);
  padding: 1.5rem;
  box-shadow: var(--tm-shadow-lg);
  margin-bottom: 1rem;
}
.tm-clarify h3 {
  margin-top: 0;
  font-size: 17px;
}
.tm-clarify-question {
  margin: 0.75rem 0;
  font-size: 14.5px;
  color: var(--tm-text);
}
.tm-clarify-question .tm-q-label {
  color: var(--tm-indigo);
  font-weight: 600;
}

/* ---------------- Progress stage ---------------- */
.tm-stage {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  font-size: 13.5px;
}
.tm-stage .tm-stage-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--tm-text-dim);
}
.tm-stage .tm-stage-dot.tm-done { background: var(--tm-success); }
.tm-stage .tm-stage-dot.tm-active {
  background: var(--tm-primary);
  box-shadow: 0 0 0 4px rgba(29, 78, 216, 0.2);
  animation: tm-pulse 1.5s infinite;
}
.tm-stage .tm-stage-label { color: var(--tm-text); }
.tm-stage .tm-stage-label.tm-done { color: var(--tm-text-muted); font-weight: 500; }
@keyframes tm-pulse {
  0% { box-shadow: 0 0 0 4px rgba(29, 78, 216, 0.4); }
  70% { box-shadow: 0 0 0 0 rgba(29, 78, 216, 0); }
  100% { box-shadow: 0 0 0 0 rgba(29, 78, 216, 0); }
}

/* ---------------- Salary disclaimer ---------------- */
.tm-salary-note {
  font-size: 12.5px;
  color: var(--tm-text-muted);
  border: 1px dashed var(--tm-border);
  border-radius: var(--tm-radius);
  padding: 8px 12px;
  background: #fafafa;
}

/* ---------------- Table ---------------- */
[data-testid="stDataFrame"] {
  border: 1px solid var(--tm-border);
  border-radius: var(--tm-radius);
  overflow: hidden;
}

/* Links */
a { color: var(--tm-primary); text-decoration: none; }
a:hover { text-decoration: underline; }

/* Tighten radio/vertical spacing */
div[data-testid="stRadio"] > div { gap: 4px; }

/* Ensure form submit buttons inside sidebar don't leak */
[data-testid="stSidebar"] .stButton > button {
  width: 100%;
}
</style>
"""
