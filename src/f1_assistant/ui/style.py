"""Huksha's local visual system; user/provider text never enters HTML unescaped."""
from functools import lru_cache
from base64 import b64encode
from pathlib import Path
import re


def font_faces():
    assets = Path(__file__).with_name("assets")
    return "\n".join(
        "@font-face{font-family:'Titillium Web';font-style:normal;font-weight:"
        + str(weight) + ";font-display:swap;src:url(data:font/ttf;base64,"
        + b64encode((assets / f"titillium-{weight}.ttf").read_bytes()).decode("ascii")
        + ") format('truetype');}"
        for weight in (400, 600, 700)
    )

# Native Streamlit widgets retain their labels, focus, and event handling.
CSS = """
<style>
:root {--huksha-red:#FF302B;--huksha-text:#F5F5F7;--huksha-muted:#ADB0B8;
 --huksha-border:#35363B;}
.stApp {
 background:radial-gradient(ellipse 170px 380px at 100% -12%,#ff302bc0,transparent 90%),
 radial-gradient(ellipse 46% 52% at 102% -8%,#ff302b85 0%,#9f201c28 43%,transparent 75%),#1B1C1E;
 color:var(--huksha-text);font-family:"Segoe UI",sans-serif;
}
[data-testid="stHeader"] {background:transparent;}
[data-testid="stToolbar"] {visibility:hidden;}
[data-testid="stExpandSidebarButton"] {visibility:visible;}
.stAppDeployButton {display:none;}
.block-container {max-width:1180px;padding:3.5rem 3.5rem 3rem;}
h1,h2,h3 {font-family:"Segoe UI",sans-serif;font-weight:500!important;letter-spacing:-.035em;}
h1 {font-size:2.6rem!important;}
p,li {line-height:1.6;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {color:var(--huksha-muted)!important;}
[data-testid="stSidebar"] {background:#17181A;border-right:1px solid #303135;
 min-width:330px;max-width:550px;}
[data-testid="stSidebar"][data-collapsed="true"] {min-width:0;max-width:0;}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {padding:0;scrollbar-gutter:auto;}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {height:30px;padding:0 12px;margin:0;}
[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] {visibility:visible;}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding:12px 24px 20px;}
[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] {
 height:calc(100dvh - 62px);min-height:0;overflow:hidden;gap:1rem;}
.huksha-brand {display:flex;align-items:center;gap:11px;font-size:1.55rem;font-weight:600;margin:0 0 1rem;}
.huksha-brand svg {width:42px;height:42px;}
.st-key-new_chat button {border-color:#606168;border-radius:10px;min-height:42px;background:transparent;}
.st-key-sidebar_mode,.st-key-sidebar_mode [data-testid="stRadio"] {width:100%!important;}
.st-key-sidebar_mode [role="radiogroup"] {display:flex;gap:0;width:100%;padding:4px;
 border:1px solid var(--huksha-border);border-radius:11px;background:#1F2022;}
.st-key-sidebar_mode [role="radiogroup"] > div {flex:1 1 50%;min-width:0;}
.st-key-sidebar_mode [role="radiogroup"] label {display:flex!important;align-items:center;justify-content:center;
 gap:7px;width:100%;margin:0!important;padding:9px 6px!important;border-bottom:2px solid transparent;
 border-radius:7px;color:var(--huksha-muted);white-space:nowrap;}
.st-key-sidebar_mode [role="radiogroup"] label[data-selected="true"] {background:#292A2D;
 border-bottom-color:var(--huksha-red);color:var(--huksha-text);}
.st-key-sidebar_mode [role="radiogroup"] label > div > div:first-child {display:none;}
.st-key-sidebar_mode [role="radiogroup"] label::before {content:'chat_bubble';font-family:'Material Symbols Rounded';font-size:17px;}
.st-key-sidebar_mode [role="radiogroup"] > div:nth-child(2) label::before {content:'layers';}
.st-key-sidebar_mode [role="radiogroup"] label p {color:inherit;font-size:.86rem;white-space:nowrap;}
.st-key-sidebar_mode + [data-testid="stElementContainer"] {margin-top:5px;}
.st-key-view {width:100%!important;}
.st-key-view [role="radiogroup"] {gap:5px;width:100%;}
.st-key-view [role="radiogroup"] > div {width:100%;}
.st-key-view [role="radiogroup"] label {display:flex!important;align-items:center;padding:9px 10px!important;margin:0!important;
 border-left:3px solid transparent;border-radius:7px;width:100%;gap:10px;}
.st-key-view [role="radiogroup"] label[data-selected="true"] {background:#292A2D;}
.st-key-view [role="radiogroup"] label > div > div:first-child {display:none;}
.st-key-view [role="radiogroup"] label::before {content:'chat_bubble';font-family:'Material Symbols Rounded';color:#D7D8DC;font-size:19px;}
.st-key-view [role="radiogroup"] > div:nth-child(2) label::before {content:'emoji_events';}
.st-key-view [role="radiogroup"] label p {font-size:.95rem;}
[data-testid="stSidebar"] hr {margin:.6rem 0;border-color:#35363B;}
.sidebar-heading {font-size:.88rem;font-weight:600;margin:0 0 8px;}
.st-key-history button {border:0;background:transparent;text-align:left;justify-content:flex-start;
 padding:7px 8px;color:var(--huksha-muted);font-size:.82rem;}
.st-key-history button:hover {background:#292A2D;color:var(--huksha-text);}
.st-key-history button p {white-space:normal;overflow-wrap:anywhere;text-overflow:clip;text-align:left;}
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] .sidebar-footer) {margin-top:auto;}
.sidebar-context-heading {display:flex;align-items:center;justify-content:space-between;gap:8px;margin:4px 0 14px;}
.sidebar-context-heading h2 {font-size:1.05rem!important;margin:0;}
.sidebar-context-heading span {max-width:54%;padding:3px 8px;border:1px solid #5C3332;border-radius:999px;
 color:#FF8A86;font-size:.67rem;overflow-wrap:anywhere;}
[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] >
 [data-testid="stLayoutWrapper"]:has(> .st-key-sidebar_middle) {flex:1 1 auto;min-height:0;overflow-y:auto;}
.st-key-sidebar_middle {min-width:0;padding-right:4px;margin-right:-4px;}
.sidebar-context-card {padding:10px 12px;margin-bottom:9px;background:#202123;
 border:1px solid var(--huksha-border);border-radius:10px;}
.sidebar-context-label {font-size:.65rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--huksha-muted);}
.sidebar-context-value {margin:5px 0 2px;color:var(--huksha-text);font-size:.88rem;overflow-wrap:anywhere;}
.sidebar-context-detail {color:var(--huksha-muted);font-size:.72rem;overflow-wrap:anywhere;}
.sidebar-footer {border-top:1px solid #35363B;padding-top:18px;color:var(--huksha-muted);font-size:.82rem;}
.sidebar-footer span {margin-right:8px;color:#E2E2E6;}
.hero {text-align:center;padding:clamp(40px,13vh,145px) 0 30px;}
.hero-mark {width:80px;height:80px;margin:0 auto 22px;}
.hero-mark svg {width:100%;height:100%;}
.hero p {font-size:1.25rem;color:var(--huksha-muted);margin:0 0 12px;}
.hero h1 {font-size:clamp(2rem,3.4vw,3rem)!important;font-weight:400!important;line-height:1.2;margin:0;padding:0;}
.st-key-suggestions {max-width:850px;margin:0 auto;}
.st-key-suggestions button {width:100%;min-height:118px;padding:20px 22px;border:1px solid #393A3E;
 border-radius:15px;background:#1B1C1E77;align-items:flex-start;text-align:left;justify-content:flex-start;}
.st-key-suggestions button p {font-size:.9rem;line-height:1.5;color:#BEC0C6;}
.st-key-suggestions button strong {display:block;color:#F5F5F7;font-weight:600;font-size:1rem;margin-bottom:8px;}
.st-key-suggestions button:hover {border-color:#BD4440;background:#282020;}
.st-key-suggestions button [data-testid="stIconMaterial"] {color:#E6E6E9;margin-top:2px;margin-right:5px;}
.st-key-suggestions button > div {white-space:normal;overflow:visible;}
.st-key-suggestions button [data-has-shortcut] {align-items:flex-start;}
.st-key-suggestions button [data-testid="stMarkdownContainer"],
.st-key-suggestions button [data-testid="stMarkdownContainer"] p {white-space:normal;overflow:visible;text-overflow:clip;}
[data-testid="stMain"]:has(.st-key-chat_workspace) {
 flex:0 0 auto;height:calc(100dvh - var(--composer-height,150px));
 overflow-y:auto;}
.st-key-chat_workspace {min-height:calc(100dvh - var(--composer-height,150px) - 7rem);gap:12px;}
.st-key-chat_workspace > [data-testid="stLayoutWrapper"]:has(> .st-key-chat_messages) {
 overflow:visible;}
.st-key-chat_messages {padding-bottom:12px;}
.st-key-chat_workspace > [data-testid="stLayoutWrapper"]:has(> .st-key-composer) {flex:0 0 auto;}
.st-key-composer {position:fixed;bottom:0;left:var(--composer-left,50%);z-index:50;
 width:var(--composer-width, min(760px, calc(100% - 2rem)));
 max-width:760px;margin:0; background:#1B1C1E;padding:12px 0 max(14px,env(safe-area-inset-bottom));}
.st-key-prediction_workspace {max-width:1040px;margin:auto;}
.prediction-overview {display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.12fr);
 align-items:stretch;gap:1.5rem;margin-bottom:1.8rem;}
.prediction-summary {display:grid;grid-template-rows:repeat(3,minmax(0,1fr));gap:14px;min-height:100%;}
.prediction-summary-row {display:grid;grid-template-rows:auto 1fr auto;gap:.6rem;min-width:0;
 padding:1.15rem 1.35rem;border:1px solid var(--huksha-border);border-radius:16px;background:#202123;}
.prediction-summary-label {display:flex;align-items:center;gap:.5rem;color:var(--huksha-muted);
 font-size:.72rem;font-weight:600;letter-spacing:.055em;text-transform:uppercase;}
.prediction-summary-label span {color:#9298A0;font-size:.95rem;line-height:1;}
.prediction-summary-main {align-self:center;min-width:0;}
.prediction-summary-main strong {display:block;color:#F5F5F7;font-size:clamp(2rem,3.2vw,2.8rem);
 line-height:1.05;font-weight:700;font-variant-numeric:tabular-nums;}
.prediction-summary-helper {margin:0;color:var(--huksha-muted);font-size:.78rem;line-height:1.35;}
.prediction-progress {position:relative;height:8px;margin-top:1.1rem;border-radius:999px;background:#3C4246;}
.prediction-progress-fill {display:block;height:100%;border-radius:999px;background:#FF625D;}
.prediction-progress-marker {position:absolute;top:-4px;width:3px;height:16px;border-radius:2px;
 background:#FFC857;transform:translateX(-50%);}
.prediction-class {display:inline-flex;align-items:center;gap:.6rem;padding:.45rem .85rem;
 border-radius:999px;font-size:1.35rem;font-weight:700;line-height:1.15;}
.prediction-class.positive {color:#FFB5B1;background:#572523;}
.prediction-class.negative {color:#FFB4B1;background:#4B292B;}
.prediction-class-dot {width:9px;height:9px;border-radius:50%;background:currentColor;}
.prediction-flow {margin-top:1.4rem;}
.prediction-flow h2 {font-size:1.55rem!important;margin:0 0 1rem;line-height:1.2;}
.prediction-chart {width:100%;margin:0;padding:8px;
 border:1px solid var(--huksha-border);border-radius:12px;background:#202123;display:block;cursor:zoom-in;}
.prediction-chart:focus-visible,.prediction-modal-close:focus-visible {outline:2px solid #FF9995;outline-offset:4px;}
.prediction-chart img {display:block;width:100%;height:auto;}
.prediction-chart-modal {display:none;position:fixed;inset:0;z-index:1000;align-items:center;
 justify-content:center;padding:2rem;}
.prediction-chart-modal:target {display:flex;}
.prediction-modal-backdrop {position:absolute;inset:0;background:#090A0CEB;}
.prediction-modal-panel {position:relative;z-index:1;max-width:min(95vw,1100px);max-height:94vh;
 overflow:auto;padding:2.5rem 1rem 1rem;background:#202123;border:1px solid #64656B;border-radius:12px;}
.prediction-modal-panel img {display:block;max-width:100%;max-height:calc(94vh - 4rem);width:auto;height:auto;margin:auto;}
.prediction-modal-close {position:absolute;right:1rem;top:.5rem;color:var(--huksha-text);font-size:.9rem;}
.prediction-answer {font-size:.96rem;line-height:1.6;}
.prediction-answer > :last-child {margin-bottom:0;}
.prediction-answer table {border-collapse:collapse;margin:1rem 0;width:100%;font-size:.88rem;}
.prediction-answer th,.prediction-answer td {border:1px solid var(--huksha-border);padding:.55rem .65rem;
 vertical-align:top;overflow-wrap:anywhere;}
.prediction-answer th {background:#292A2D;text-align:left;}
.prediction-answer h2,.prediction-answer h3 {clear:none;margin:1.5rem 0 .65rem;}
.prediction-model,.prediction-meta,.prediction-note {color:var(--huksha-muted);font-size:.82rem;}
.prediction-model {margin-bottom:1rem;}
.prediction-meta {margin-top:1.5rem;}
.prediction-note {margin-top:1rem;}
.prediction-error {background:#432024;color:#FF8C90;border-radius:8px;padding:.7rem .9rem;margin-bottom:1rem;}
.st-key-prediction_setup {border:1px solid var(--huksha-border);border-radius:16px;padding:20px;background:#202123;}
.st-key-prediction_workspace [data-baseweb="select"] > div,
.st-key-prediction_workspace [data-baseweb="input"],
.st-key-prediction_workspace [data-testid="stNumberInputContainer"] {
 border-color:var(--huksha-border)!important;}
.st-key-prediction_workspace [data-baseweb="select"] > div:focus-within,
.st-key-prediction_workspace [data-baseweb="input"]:focus-within,
.st-key-prediction_workspace [data-testid="stNumberInputContainer"]:focus-within {
 border-color:var(--huksha-muted)!important;}
.st-key-prediction_workspace :is(input,textarea,button,[role="combobox"]):focus-visible,
.st-key-prediction_workspace [role="radiogroup"] label:has(input:focus-visible),
.st-key-view [role="radiogroup"] label:has(input:focus-visible) {outline-color:var(--huksha-muted)!important;}
.st-key-prediction_workspace [data-testid="stSelectbox"] input,
.st-key-prediction_workspace [data-testid="stSelectbox"] button {
 border:0!important;outline:none!important;box-shadow:none!important;}
.st-key-prediction_workspace [data-testid="stSelectbox"] div:has(> input[role="combobox"]):focus-within {
 border-color:var(--huksha-muted)!important;}
[data-testid="stExpander"] {border-color:var(--huksha-border);border-radius:12px;background:#1B1C1E66;}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:var(--huksha-border);}
[data-testid="stChatMessage"] {background:#20212388;border-radius:14px;padding:1.25rem;}
.st-key-chat_workspace [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
 width:fit-content;max-width:80%;margin-left:auto;margin-right:0;
 padding:.8rem 1.1rem;background:#303135;border-radius:18px 18px 4px 18px;}
.st-key-chat_workspace [data-testid="stChatMessageAvatarUser"] {display:none;}
.st-key-chat_workspace [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
 min-width:0;text-align:left;overflow-wrap:anywhere;}
.st-key-chat_workspace [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarCustom"]) {
 margin-left:0;margin-right:auto;}
[data-testid="stChatMessageAvatarAssistant"] {background:#FF302B;color:#17181A;}
[data-testid="stChatMessageAvatarCustom"] {background:transparent;}
[data-testid="stMetric"] {border:1px solid var(--huksha-border);background:#202123;padding:18px;border-radius:12px;}
[data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;font-weight:500;}
.turn-context {display:flex;flex-wrap:wrap;gap:6px;margin:0 0 .75rem;font-size:.78rem;}
.turn-context span {border:1px solid var(--huksha-border);border-radius:999px;padding:2px 10px;color:var(--huksha-muted);
 background:#1B1C1E;font-variant-numeric:tabular-nums;}
.turn-context span b {color:var(--huksha-text);font-weight:600;}
.turn-context span.cached {border-style:dashed;border-color:#FF302B99;}
.turn-context span.cached i {font-style:normal;color:#FF8A86;}
.turn-context span.intent {border-color:#6B2A28;}
button[kind="primary"] {background:var(--huksha-red);color:#170A09!important;font-weight:650;border-color:var(--huksha-red);border-radius:10px;}
button:focus-visible,input:focus-visible,textarea:focus-visible,
[role="combobox"]:focus-visible,summary:focus-visible,
[role="radiogroup"] label:has(input:focus-visible) {outline:2px solid #FF9995!important;outline-offset:4px;}
@media(max-width:760px) {
 .prediction-overview {grid-template-columns:1fr;}
 .block-container {padding:3.5rem 1rem 1.5rem;}
 .hero {padding-top:3vh;}
 .hero h1 {font-size:2rem!important;}
 .composer-note {display:none;}
 .st-key-composer [data-testid="stHorizontalBlock"] {gap:4px;flex-wrap:wrap;}
 .st-key-composer [data-testid="stColumn"] {min-width:120px;}
 .st-key-suggestions [data-testid="stHorizontalBlock"],
 .st-key-prediction_workspace [data-testid="stHorizontalBlock"] {flex-direction:column;}
 .st-key-suggestions [data-testid="stColumn"],
 .st-key-prediction_workspace [data-testid="stColumn"] {width:100%!important;flex:1 1 100%!important;}
 .st-key-suggestions button {min-height:90px;}
}
@media(prefers-reduced-motion:reduce) {*,*::before,*::after {scroll-behavior:auto!important;transition:none!important;}}
</style>
"""

CSS = CSS.replace("<style>", "<style>" + font_faces(), 1)

LOGO_PATH = Path(__file__).with_name("assets") / "huksha.svg"
# The supplied artwork sits centred on a 1254px canvas (paths span ~349-904 x 341-912).
# Cropping the viewBox lets the mark fill its box without editing the source file.
_LOGO_VIEWBOX = "330 330 594 594"


@lru_cache(maxsize=1)
def logo_svg() -> str:
    """The approved Huksha logo, cropped and stripped of its standalone title (lazy file read)."""
    raw = LOGO_PATH.read_text(encoding="utf-8")
    body = re.sub(r"<title>.*?</title>", "", raw, flags=re.S)
    tag = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{_LOGO_VIEWBOX}" aria-hidden="true" focusable="false">'
    body, count = re.subn(r"<svg\b[^>]*>", tag, body, count=1)
    if count != 1 or "<path" not in body:
        raise ValueError("Huksha logo asset is not a usable SVG")
    return body.strip()


def emblem_html() -> str:
    return '<div class="hero-mark">' + logo_svg() + '</div>'


def brand_html() -> str:
    return '<div class="huksha-brand">' + logo_svg() + '<span>Huksha</span></div>'
