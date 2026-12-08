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
 --huksha-border:#35363B;--huksha-sidebar:248px;}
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
 width:var(--huksha-sidebar)!important;min-width:var(--huksha-sidebar)!important;}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {padding:0;scrollbar-gutter:auto;}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {height:30px;padding:0 12px;margin:0;}
[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] {visibility:visible;}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding:12px 24px 20px;}
[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] {min-height:calc(100dvh - 62px);gap:1rem;}
.huksha-brand {display:flex;align-items:center;gap:11px;font-size:1.55rem;font-weight:600;margin:0 0 1rem;}
.huksha-brand svg {width:42px;height:42px;}
.st-key-new_chat button {border-color:#606168;border-radius:10px;min-height:42px;background:transparent;}
.st-key-view {width:100%!important;}
.st-key-view [role="radiogroup"] {gap:5px;width:100%;}
.st-key-view [role="radiogroup"] > div {width:100%;}
.st-key-view [role="radiogroup"] label {display:flex!important;align-items:center;padding:9px 10px!important;margin:0!important;
 border-left:3px solid transparent;border-radius:7px;width:100%;gap:10px;}
.st-key-view [role="radiogroup"] label:has(input:checked) {background:#292A2D;border-left-color:var(--huksha-red);}
.st-key-view [role="radiogroup"] label > div > div:first-child {display:none;}
.st-key-view [role="radiogroup"] label::before {content:'chat_bubble';font-family:'Material Symbols Rounded';color:#D7D8DC;font-size:19px;}
.st-key-view [role="radiogroup"] > div:nth-child(2) label::before {content:'emoji_events';}
.st-key-view [role="radiogroup"] label p {font-size:.95rem;}
[data-testid="stSidebar"] hr {margin:.6rem 0;border-color:#35363B;}
.sidebar-heading {font-size:.88rem;font-weight:600;margin:0 0 8px;}
.st-key-history button {border:0;background:transparent;text-align:left;justify-content:flex-start;
 padding:7px 8px;color:var(--huksha-muted);font-size:.82rem;}
.st-key-history button:hover {background:#292A2D;color:var(--huksha-text);}
.stApp [data-testid="stLayoutWrapper"]:has(> .st-key-session_context) {margin-top:auto;}
.st-key-session_context [data-testid="stExpander"] {background:transparent;border:0;border-top:1px solid #35363B;border-radius:0;}
.st-key-session_context details > summary {padding:1rem 0 .5rem;}
.st-key-session_context [data-testid="stExpander"] details {border:0;}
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
.stApp:has([data-testid="stSidebar"][data-collapsed="true"]) {--huksha-sidebar:0px;}
.st-key-prediction_workspace {max-width:1040px;margin:auto;}
.st-key-prediction_setup {border:1px solid var(--huksha-border);border-radius:16px;padding:20px;background:#202123;}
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
 .stApp {--huksha-sidebar:0px;}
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
