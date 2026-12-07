"""الهوية البصرية الموحدة لتطبيق توليد."""
from __future__ import annotations

import streamlit as st

CSS = """
<style>
:root {
    --rf-ink: #24332d;
    --rf-muted: #6d7972;
    --rf-primary: #3f6658;
    --rf-primary-dark: #2f5145;
    --rf-canvas: #f5f4ef;
    --rf-border: #e4e1d8;
}
html, body, [data-testid="stAppViewContainer"] { direction: rtl; }
[data-testid="stAppViewContainer"] { background: var(--rf-canvas); }
[data-testid="stHeader"] { background: rgba(245,244,239,.94); }
[data-testid="stMainBlockContainer"] { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1480px; }
[data-testid="stSidebar"] { background: #ffffff; border-left: 1px solid var(--rf-border); }
h1, h2, h3, h4, p, label { text-align: right; }
[data-testid="stMarkdownContainer"] p { line-height: 1.8; }
.rf-topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
    background: #ffffff; border: 1px solid var(--rf-border); border-radius: 18px;
    padding: 15px 20px; margin-bottom: 18px;
    box-shadow: 0 3px 14px rgba(20,46,70,.035);
}
.rf-brand { display: flex; align-items: center; gap: 12px; }
.rf-logo {
    width: 43px; height: 43px; border-radius: 13px; display: flex;
    justify-content: center; align-items: center; background: #e7f3f4;
    color: var(--rf-primary); font-size: 23px;
}
.rf-brand-name { color: var(--rf-ink); font-size: 1.25rem; font-weight: 800; line-height: 1.25; }
.rf-brand-sub { color: var(--rf-muted); font-size: .68rem; letter-spacing: .08em; margin-top: 3px; }
.rf-top-note { color: var(--rf-muted); font-size: .82rem; }
.rf-hero {
    background: linear-gradient(115deg, #ffffff 0%, #f0f8f8 100%);
    border: 1px solid #dcebed; border-radius: 22px; padding: 30px 32px;
    margin: 8px 0 22px; box-shadow: 0 8px 26px rgba(20,46,70,.045);
}
.rf-eyebrow { color: var(--rf-primary); font-size: .78rem; font-weight: 750; letter-spacing: .03em; }
.rf-hero-title { color: var(--rf-ink); font-size: 2.05rem; font-weight: 850; margin: 8px 0; line-height: 1.35; }
.rf-hero-copy { color: #526b7f; font-size: 1rem; line-height: 1.9; max-width: 850px; }
.rf-card {
    background: #ffffff; border: 1px solid var(--rf-border); border-radius: 18px;
    padding: 22px 22px 18px; min-height: 205px;
    box-shadow: 0 4px 18px rgba(20,46,70,.035);
}
.rf-card-accent { border-color: #a9d4d7; background: linear-gradient(145deg,#ffffff,#f2f9f9); }
.rf-card-icon { font-size: 1.8rem; margin-bottom: 10px; }
.rf-card-title { color: var(--rf-ink); font-size: 1.08rem; font-weight: 800; margin-bottom: 7px; }
.rf-card-copy { color: var(--rf-muted); font-size: .88rem; line-height: 1.8; min-height: 55px; }
.rf-section-head { color: var(--rf-ink); font-size: 1.3rem; font-weight: 800; margin: 5px 0 4px; }
.rf-section-copy { color: var(--rf-muted); font-size: .88rem; margin-bottom: 16px; }
.rf-info-strip { background: #edf5f7; border: 1px solid #d5e8eb; border-radius: 12px; padding: 12px 15px; color: #31596a; font-size: .84rem; line-height: 1.8; }
.rf-success-strip { background: #eef8f1; border: 1px solid #d2ead9; border-radius: 12px; padding: 12px 15px; color: #24633b; font-size: .86rem; }
.rf-step-caption { color: var(--rf-muted); font-size: .76rem; text-align: center; margin-top: 3px; }
.rf-divider { height: 1px; background: var(--rf-border); margin: 18px 0; }
.stButton > button, .stDownloadButton > button {
    border-radius: 11px; min-height: 43px; font-weight: 650;
    border-color: #d6e1e8; transition: all .15s ease;
}
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {
    background: var(--rf-primary); border-color: var(--rf-primary); color: #ffffff;
}
.stButton > button[kind="primary"]:hover { background: var(--rf-primary-dark); border-color: var(--rf-primary-dark); }
[data-testid="stMetric"] {
    background: #ffffff; border: 1px solid var(--rf-border); border-radius: 14px;
    padding: 14px 16px; box-shadow: 0 3px 12px rgba(20,46,70,.025);
}
[data-testid="stMetricLabel"] { color: #60778b; }
[data-testid="stMetricValue"] { color: var(--rf-ink); }
[data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--rf-border); border-radius: 14px; }
[data-testid="stExpander"] { background: #ffffff; border: 1px solid var(--rf-border); border-radius: 13px; }
[data-testid="stDataFrame"], .stDataFrame { direction: ltr; }
textarea, code, pre, [data-testid="stCode"] { direction: ltr; text-align: left; }
textarea[aria-label="وصف النظام"],
textarea[aria-label="توضيحات إضافية أو إجابات عن أسئلة سابقة (اختياري)"],
textarea[aria-label="إجاباتك عن الأسئلة"] { direction: rtl; text-align: right; }
[data-testid="stTextInputRootElement"] input, [data-testid="stTextAreaRootElement"] textarea { border-radius: 10px; }
[data-testid="stSelectbox"] [data-baseweb="select"] > div { border-radius: 10px; }
hr { border-color: var(--rf-border); }
@media (max-width: 720px) {
    .rf-topbar { padding: 12px 14px; }
    .rf-top-note { display: none; }
    .rf-hero { padding: 22px 18px; }
    .rf-hero-title { font-size: 1.55rem; }
    .rf-card { min-height: 0; }
}

/* Focused source-page experience */
.rf-home-hero {
    position: relative; isolation: isolate; overflow: hidden;
    display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(300px, .85fr);
    align-items: center; gap: 28px; min-height: 340px;
    margin: 10px 0 34px; padding: 38px 42px;
    color: #f8fbff; background: linear-gradient(118deg, #102b43 0%, #173f56 58%, #12545a 100%);
    border: 1px solid #1b5365; border-radius: 25px;
    box-shadow: 0 18px 42px rgba(17, 48, 68, .13);
}
.rf-home-hero:before, .rf-home-hero:after { content: ""; position: absolute; z-index: -1; border-radius: 50%; pointer-events: none; }
.rf-home-hero:before { width: 420px; height: 420px; left: -140px; top: -235px; background: radial-gradient(circle, rgba(67,196,204,.24), transparent 68%); }
.rf-home-hero:after { width: 370px; height: 370px; right: 34%; bottom: -300px; background: radial-gradient(circle, rgba(54,143,179,.22), transparent 70%); }
.rf-home-hero-copy { position: relative; z-index: 1; }
.rf-home-eyebrow { display: inline-flex; align-items: center; gap: 9px; color: #a7e2e4; font-size: .78rem; font-weight: 750; letter-spacing: .02em; }
.rf-eyebrow-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #64d6cf; box-shadow: 0 0 0 5px rgba(100,214,207,.12); }
.rf-home-title { margin: 17px 0 12px; color: #fff; font-size: clamp(2rem, 3.1vw, 2.8rem); font-weight: 850; line-height: 1.38; letter-spacing: -.035em; }
.rf-home-title span { color: #83ded8; }
.rf-home-description { max-width: 680px; margin: 0; color: #d0dfe8; font-size: .98rem; line-height: 2; }
.rf-home-highlights { display: flex; align-items: center; flex-wrap: wrap; gap: 11px; margin-top: 24px; color: #dff4f2; font-size: .77rem; font-weight: 650; }
.rf-home-highlights i { display: inline-block; width: 4px; height: 4px; border-radius: 50%; background: #64d6cf; }
.rf-home-visual { position: relative; min-height: 245px; display: flex; align-items: center; justify-content: center; }
.rf-visual-glow { position: absolute; width: 260px; height: 220px; border-radius: 50%; background: radial-gradient(ellipse, rgba(88,207,205,.2), transparent 70%); filter: blur(5px); }
.rf-schema-window { position: relative; width: min(100%, 390px); padding: 0; overflow: hidden; border: 1px solid rgba(226,244,248,.33); border-radius: 16px; background: rgba(245,251,252,.97); box-shadow: 0 18px 46px rgba(3,19,31,.28); transform: rotate(-2deg); }
.rf-window-bar { height: 33px; display: flex; align-items: center; gap: 5px; padding: 0 12px; background: #eaf1f4; border-bottom: 1px solid #dce7eb; }
.rf-window-bar b { width: 6px; height: 6px; border-radius: 50%; background: #bdccd3; }
.rf-window-bar span { margin-right: auto; color: #8799a4; font: 700 .57rem/1 sans-serif; letter-spacing: .09em; }
.rf-schema-canvas { position: relative; min-height: 205px; padding: 18px 15px 13px; background-image: radial-gradient(#d9e6e9 1px, transparent 1px); background-size: 15px 15px; }
.rf-schema-table { position: absolute; z-index: 1; width: 145px; overflow: hidden; border: 1px solid #cfdee3; border-radius: 9px; background: #fff; box-shadow: 0 5px 13px rgba(20,46,70,.08); }
.rf-table-main { top: 27px; right: 17px; }
.rf-table-child { top: 27px; left: 17px; }
.rf-schema-table-head { padding: 8px 9px; color: #fff; background: #174d60; font: 750 .61rem/1.2 sans-serif; letter-spacing: .055em; }
.rf-schema-table-head span { margin-left: 5px; color: #8be1d9; }
.rf-schema-row { display: flex; align-items: center; justify-content: space-between; padding: 6px 9px; color: #4f6572; border-bottom: 1px solid #edf1f3; direction: ltr; text-align: left; font: 600 .63rem/1.2 ui-monospace, monospace; }
.rf-schema-row:last-child { border-bottom: 0; }
.rf-schema-row small { color: #0c8383; font-size: .52rem; font-weight: 800; }
.rf-schema-link { position: absolute; top: 91px; left: 43%; width: 14%; display: flex; align-items: center; justify-content: center; gap: 4px; color: #138d91; font: 800 .57rem sans-serif; }
.rf-schema-link b { display: block; flex: 1; height: 2px; background: #56b7ae; }
.rf-visual-foot { position: absolute; right: 0; bottom: 12px; left: 0; display: flex; justify-content: center; align-items: center; gap: 7px; color: #58717b; font-size: .63rem; font-weight: 650; }
.rf-visual-check { display: inline-flex; width: 16px; height: 16px; align-items: center; justify-content: center; color: #fff; border-radius: 50%; background: #169c83; font-size: .65rem; }
.rf-floating-chip { position: absolute; z-index: 2; padding: 8px 11px; border: 1px solid rgba(225,245,245,.62); border-radius: 10px; background: rgba(255,255,255,.96); color: #285265; box-shadow: 0 7px 18px rgba(4,26,40,.17); font-size: .64rem; font-weight: 750; white-space: nowrap; }
.rf-chip-top { top: 6px; right: 0; }
.rf-chip-bottom { bottom: 3px; left: 0; color: #147b6f; }
.rf-choice-heading { display: flex; align-items: end; justify-content: space-between; gap: 18px; margin: 0 2px 16px; }
.rf-choice-heading h2, .rf-how-heading h2 { margin: 3px 0 4px; color: #172f44; font-size: 1.42rem; font-weight: 820; }
.rf-choice-heading p { margin: 0; color: #687d8c; font-size: .84rem; }
.rf-choice-kicker { color: #0f8183; font-size: .72rem; font-weight: 800; }
.rf-choice-count { padding: 7px 11px; border: 1px solid #dce7eb; border-radius: 999px; color: #718391; background: #fff; font-size: .68rem; white-space: nowrap; }
.rf-path-card { min-height: 232px; padding: 2px 1px 12px; }
.rf-path-card-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 17px; }
.rf-path-icon { display: flex; width: 45px; height: 45px; align-items: center; justify-content: center; border-radius: 13px; font-size: 1.4rem; font-weight: 800; }
.rf-path-icon-ai { color: #087e83; background: #e4f4f2; }
.rf-path-icon-sql { color: #315b87; background: #eaf1fa; }
.rf-path-tag { padding: 6px 9px; border-radius: 999px; font-size: .65rem; font-weight: 750; }
.rf-tag-ai { color: #167a7e; background: #eaf6f4; }
.rf-tag-sql { color: #42638b; background: #eff4fa; }
.rf-path-card h3 { margin: 0 0 8px; color: #172f44; font-size: 1.15rem; font-weight: 820; }
.rf-path-card p { min-height: 66px; margin: 0; color: #637887; font-size: .82rem; line-height: 1.9; }
.rf-path-points { display: flex; flex-wrap: wrap; gap: 7px 15px; margin-top: 14px; color: #52716f; font-size: .68rem; font-weight: 650; }
.rf-path-points span:before { content: "✓"; margin-left: 5px; color: #168a83; font-weight: 900; }
.rf-how-section { margin-top: 38px; padding: 24px 25px 22px; border: 1px solid #e1e9ed; border-radius: 18px; background: rgba(255,255,255,.72); }
.rf-how-heading { margin-bottom: 19px; }
.rf-how-heading h2 { font-size: 1.13rem; }
.rf-how-grid { display: grid; grid-template-columns: repeat(3,1fr); gap: 18px; }
.rf-how-item { position: relative; padding-right: 45px; }
.rf-how-number { position: absolute; right: 0; top: -1px; display: flex; width: 33px; height: 33px; align-items: center; justify-content: center; border-radius: 10px; color: #0e777a; background: #e6f3f2; font-size: .72rem; font-weight: 850; }
.rf-how-item b { display: block; color: #233d50; font-size: .82rem; }
.rf-how-item p { margin: 4px 0 0; color: #728391; font-size: .73rem; line-height: 1.7; }
.rf-home-note { display: flex; align-items: flex-start; gap: 10px; margin: 16px 2px 4px; padding: 11px 14px; border: 1px solid #dce9ed; border-radius: 12px; background: #edf5f7; }
.rf-home-note > span { display: flex; flex: 0 0 19px; width: 19px; height: 19px; align-items: center; justify-content: center; color: #fff; border-radius: 50%; background: #3c8792; font-size: .7rem; font-weight: 800; }
.rf-home-note p { margin: 0; color: #456474; font-size: .73rem; line-height: 1.75; }
.rf-home-note b { color: #275565; }
.rf-active-path { display: flex; align-items: center; gap: 10px; min-height: 42px; color: #1a3448; }
.rf-active-path span { padding: 5px 9px; color: #0c7b80; background: #e7f3f2; border-radius: 7px; font-size: .68rem; font-weight: 750; }
.rf-active-path b { font-size: .97rem; font-weight: 800; }
.rf-source-intro { margin: 15px 0 22px; }
.rf-source-kicker { display: flex; align-items: center; gap: 10px; color: #0f7f83; font-size: .72rem; font-weight: 800; }
.rf-source-kicker span { padding: 4px 7px; color: #718593; background: #edf2f5; border-radius: 6px; font-size: .61rem; }
.rf-source-intro h2 { margin: 9px 0 6px; color: #172f44; font-size: 1.7rem; font-weight: 850; }
.rf-source-intro p { max-width: 800px; margin: 0; color: #657b8a; font-size: .88rem; line-height: 1.9; }
.rf-form-kicker { color: #108084; font-size: .68rem; font-weight: 800; }
.rf-form-title { margin: 4px 0 15px; color: #1b3448; font-size: 1rem; font-weight: 800; }
.rf-form-footnote { margin-top: 7px; color: #718391; font-size: .71rem; line-height: 1.7; }
.rf-side-card-head { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; }
.rf-side-icon { display: flex; width: 37px; height: 37px; align-items: center; justify-content: center; border-radius: 11px; color: #087e83; background: #e5f4f2; font-size: 1.15rem; }
.rf-side-card-head b { display: block; color: #1b3549; font-size: .85rem; }
.rf-side-card-head small { display: block; margin-top: 3px; color: #778a97; font-size: .65rem; }
.rf-side-description { margin: 0 0 12px; color: #687f8d; font-size: .74rem; line-height: 1.8; }
.rf-connection-status { display: flex; align-items: center; gap: 8px; margin-top: 11px; padding: 8px 9px; border-radius: 9px; font-size: .68rem; font-weight: 700; }
.rf-connection-status span { width: 7px; height: 7px; border-radius: 50%; }
.rf-connection-ready { color: #24764d; background: #edf7f0; }
.rf-connection-ready span { background: #2e9a62; }
.rf-connection-needed { color: #91621d; background: #fbf5e9; }
.rf-connection-needed span { background: #d39a36; }
.rf-side-title { margin-bottom: 12px; color: #1b3549; font-size: .88rem; font-weight: 800; }
.rf-guidance-list { display: grid; gap: 12px; }
.rf-guidance-list > div { display: flex; flex-direction: column; gap: 2px; padding-right: 11px; border-right: 2px solid #c8e3e0; }
.rf-guidance-list b { color: #365366; font-size: .73rem; }
.rf-guidance-list span { color: #768894; font-size: .67rem; line-height: 1.6; }
.rf-mini-note { margin-top: 15px; padding: 10px; border-radius: 9px; background: #f0f5f7; color: #5c7482; font-size: .68rem; line-height: 1.8; }
.rf-action-area { margin-top: 18px; }
.rf-action-area .stButton > button { min-height: 49px; font-size: .88rem; }
div[data-testid="stVerticalBlockBorderWrapper"]:has(.rf-path-card) { height: 100%; border-color: #dce6eb; box-shadow: 0 5px 20px rgba(19,50,70,.035); transition: border-color .15s ease, box-shadow .15s ease; }
div[data-testid="stVerticalBlockBorderWrapper"]:has(.rf-path-card):hover { border-color: #9bcac8; box-shadow: 0 10px 26px rgba(19,75,80,.075); }
div[data-testid="stVerticalBlockBorderWrapper"]:has(.rf-form-title) { border-color: #e0e8ed; box-shadow: 0 4px 16px rgba(20,46,70,.025); }
.rf-home-hero + div { margin-top: 0; }
@media (max-width: 900px) {
    .rf-home-hero { grid-template-columns: 1fr; padding: 30px 28px; }
    .rf-home-visual { min-height: 235px; }
    .rf-how-grid { grid-template-columns: 1fr; gap: 15px; }
    .rf-choice-heading { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 620px) {
    .rf-home-hero { padding: 25px 20px; border-radius: 18px; }
    .rf-home-title { font-size: 1.85rem; }
    .rf-home-visual { min-height: 215px; }
    .rf-schema-window { transform: none; }
    .rf-schema-table { width: 132px; }
    .rf-table-main { right: 8px; }
    .rf-table-child { left: 8px; }
    .rf-floating-chip { font-size: .57rem; }
    .rf-path-card { min-height: 0; }
    .rf-source-intro h2 { font-size: 1.4rem; }
}


/* Unified schema-entry experience */
.rf-unified-hero {
    position: relative; isolation: isolate; overflow: hidden;
    display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(270px, .8fr);
    align-items: center; gap: 28px; margin: 8px 0 30px; padding: 38px 40px;
    border: 1px solid #204c62; border-radius: 24px;
    background: linear-gradient(120deg, #102b43 0%, #164153 62%, #12666a 100%);
    box-shadow: 0 16px 40px rgba(20,46,70,.12);
}
.rf-unified-hero:before, .rf-unified-hero:after {
    content: ""; position: absolute; z-index: -1; border-radius: 50%; pointer-events: none;
}
.rf-unified-hero:before { width: 420px; height: 420px; left: -180px; top: -265px; background: radial-gradient(circle,rgba(103,222,211,.2),transparent 68%); }
.rf-unified-hero:after { width: 340px; height: 340px; right: 31%; bottom: -280px; background: radial-gradient(circle,rgba(59,155,193,.18),transparent 70%); }
.rf-unified-hero-copy { position: relative; z-index: 1; }
.rf-unified-eyebrow { display: inline-flex; align-items: center; gap: 9px; color: #a9e5df; font-size: .75rem; font-weight: 800; }
.rf-unified-eyebrow span { width: 8px; height: 8px; border-radius: 50%; background: #6cd9cf; box-shadow: 0 0 0 5px rgba(108,217,207,.12); }
.rf-unified-hero h1 { margin: 17px 0 12px; color: #fff; font-size: clamp(1.9rem,3.2vw,2.65rem); font-weight: 850; line-height: 1.4; letter-spacing: -.035em; }
.rf-unified-hero h1 em { color: #86e0d8; font-style: normal; }
.rf-unified-hero-copy p { max-width: 730px; margin: 0; color: #d4e2e9; font-size: .9rem; line-height: 2; }
.rf-unified-points { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
.rf-unified-points span { padding: 6px 10px; border: 1px solid rgba(203,239,238,.22); border-radius: 999px; color: #d8efed; background: rgba(255,255,255,.07); font-size: .68rem; font-weight: 650; }
.rf-unified-hero-art { position: relative; display: flex; align-items: center; justify-content: center; min-height: 215px; direction: ltr; }
.rf-unified-art-glow { position: absolute; width: 270px; height: 190px; border-radius: 50%; background: radial-gradient(ellipse,rgba(85,204,195,.2),transparent 70%); filter: blur(7px); }
.rf-unified-art-card { position: absolute; z-index: 1; display: flex; flex-direction: column; gap: 7px; width: 150px; padding: 13px 14px; border: 1px solid #d7e8ec; border-radius: 12px; background: rgba(250,253,254,.97); box-shadow: 0 12px 28px rgba(4,25,38,.2); }
.rf-unified-art-card b { padding-bottom: 7px; border-bottom: 1px solid #e5eef1; color: #173b4f; font: 800 .72rem/1.2 ui-monospace,monospace; }
.rf-unified-art-card small { color: #617887; font: 600 .62rem/1.3 ui-monospace,monospace; }
.rf-art-card-a { top: 16px; right: 6px; }
.rf-art-card-b { bottom: 21px; left: 6px; }
.rf-unified-art-connector { position: absolute; top: 48%; left: 35%; right: 35%; display: flex; align-items: center; gap: 5px; color: #82e1d6; font: 800 .58rem/1 sans-serif; }
.rf-unified-art-connector i { flex: 1; height: 2px; background: #67cfc4; }
.rf-unified-art-foot { position: absolute; bottom: -3px; left: 50%; transform: translateX(-50%); display: flex; align-items: center; gap: 7px; color: #d9efed; font-size: .64rem; font-weight: 700; white-space: nowrap; }
.rf-unified-art-foot span { display: inline-flex; width: 17px; height: 17px; align-items: center; justify-content: center; border-radius: 50%; color: #0c504c; background: #8be0d4; }
.rf-unified-section-heading { display: flex; align-items: end; justify-content: space-between; gap: 16px; margin: 0 3px 15px; }
.rf-unified-kicker { color: #0f7c83; font-size: .7rem; font-weight: 850; }
.rf-unified-section-heading h2 { margin: 4px 0; color: #18344a; font-size: 1.35rem; font-weight: 850; }
.rf-unified-section-heading p { margin: 0; color: #6b7f8f; font-size: .79rem; }
.rf-unified-combo-badge, .rf-unified-optional { display: inline-flex; align-items: center; padding: 6px 10px; border: 1px solid #d9e9e8; border-radius: 999px; color: #176f73; background: #f0f8f7; font-size: .65rem; font-weight: 750; white-space: nowrap; }
.rf-unified-input-head { display: flex; align-items: center; gap: 12px; margin: 2px 0 14px; }
.rf-unified-input-icon { display: flex; flex: 0 0 42px; width: 42px; height: 42px; align-items: center; justify-content: center; border-radius: 13px; font-size: 1.35rem; font-weight: 800; }
.rf-icon-ai { color: #0e7779; background: #e7f5f2; }
.rf-icon-sql { color: #345c85; background: #edf3fa; }
.rf-unified-input-head h3 { margin: 0 0 3px; color: #1b3448; font-size: .96rem; font-weight: 820; }
.rf-unified-input-head p { margin: 0; color: #718391; font-size: .73rem; line-height: 1.7; }
.rf-unified-input-head .rf-unified-optional { margin-right: auto; }
.rf-unified-ai-settings-head { display: flex; align-items: center; gap: 11px; margin-bottom: 5px; }
.rf-unified-ai-settings-head b { display: block; color: #1b3549; font-size: .84rem; }
.rf-unified-ai-settings-head small { display: block; margin-top: 3px; color: #748795; font-size: .68rem; line-height: 1.6; }
.rf-unified-status { margin-top: 8px; padding: 8px 11px; border-radius: 9px; font-size: .7rem; font-weight: 700; }
.rf-unified-status-ready { color: #236847; background: #edf7f0; border: 1px solid #d7ebdc; }
.rf-unified-status-needed { color: #8b641f; background: #fbf6e9; border: 1px solid #eee3c6; }
.rf-unified-mode-note { margin: 14px 0 8px; padding: 12px 15px; border: 1px solid #dbe9ed; border-radius: 12px; color: #4a6676; background: #f3f8fa; font-size: .76rem; line-height: 1.85; }
.rf-unified-mode-note b { margin-left: 5px; color: #1b6870; }
.rf-unified-submit { margin: 20px 0 8px; }
.rf-unified-submit .stButton > button { min-height: 52px; font-size: .9rem; font-weight: 800; box-shadow: 0 6px 16px rgba(15,124,131,.16); }
[data-testid="stVerticalBlockBorderWrapper"]:has(.rf-unified-input-head), [data-testid="stVerticalBlockBorderWrapper"]:has(.rf-unified-ai-settings-head) { border-color: #dfe8ed; box-shadow: 0 5px 19px rgba(20,46,70,.03); }
[data-testid="stTextAreaRootElement"] textarea[aria-label="وصف النظام باللغة العربية"],
[data-testid="stTextAreaRootElement"] textarea[aria-label="تفاصيل إضافية"] { direction: rtl; text-align: right; line-height: 1.9; }
@media (max-width: 900px) {
    .rf-unified-hero { grid-template-columns: 1fr; padding: 30px 26px; }
    .rf-unified-hero-art { min-height: 210px; }
    .rf-unified-section-heading { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 620px) {
    .rf-unified-hero { padding: 24px 19px; border-radius: 18px; }
    .rf-unified-hero h1 { font-size: 1.85rem; }
    .rf-unified-art-card { width: 137px; }
    .rf-art-card-a { right: 0; }
    .rf-art-card-b { left: 0; }
    .rf-unified-art-foot { font-size: .58rem; }
    .rf-unified-input-head { align-items: flex-start; flex-wrap: wrap; }
    .rf-unified-input-head .rf-unified-optional { margin-right: 54px; }
}

.rf-unified-upload-note {
    display: flex; flex-direction: column; justify-content: center; gap: 6px;
    min-height: 83px; height: 100%; padding: 12px 15px;
    border: 1px solid #e0eaee; border-radius: 12px; background: #f7fafb;
}
.rf-unified-upload-note b { color: #24485b; font-size: .78rem; }
.rf-unified-upload-note span { color: #708491; font-size: .7rem; line-height: 1.8; }
[data-testid="stFileUploader"] section { border: 1px dashed #b9cfd5; border-radius: 12px; background: #fbfdfd; }
[data-testid="stFileUploader"] section:hover { border-color: #6da9aa; }
[data-testid="stTextAreaRootElement"] textarea[aria-label="مخطط SQL"] { direction: ltr; text-align: left; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; line-height: 1.55; }
@media (max-width: 720px) {
    .rf-unified-upload-note { min-height: 0; }
}


/* Refined workspace palette and first-page layout */
:root {
    --rf-ink: #24332d;
    --rf-muted: #6d7972;
    --rf-primary: #3f6658;
    --rf-primary-dark: #2f5145;
    --rf-canvas: #f5f4ef;
    --rf-border: #e4e1d8;
    --rf-accent: #b37a52;
    --rf-soft-green: #edf1eb;
}
[data-testid="stAppViewContainer"] { background: var(--rf-canvas); color: var(--rf-ink); }
[data-testid="stHeader"] { background: rgba(245,244,239,.94); }
[data-testid="stMainBlockContainer"] { max-width: 1380px; padding-top: 1.15rem; }
.rf-topbar {
    border-color: #e4e1d8; border-radius: 13px; padding: 12px 18px;
    box-shadow: 0 2px 8px rgba(35,51,45,.025);
}
.rf-logo {
    background: #29483d; color: #f8f6ef; border-radius: 11px;
    font-family: "Segoe UI", Tahoma, sans-serif; font-size: 1.25rem; font-weight: 800;
}
.rf-brand-name { color: #24332d; font-size: 1.19rem; }
.rf-brand-sub { color: #7a837c; letter-spacing: 0; font-size: .67rem; }
.rf-top-note { color: #7a837c; font-size: .76rem; }
.stButton > button, .stDownloadButton > button {
    border-radius: 9px; min-height: 41px; font-weight: 650;
    border-color: #dddcd3; color: #34453d; box-shadow: none;
}
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {
    background: var(--rf-primary); border-color: var(--rf-primary); color: #fff;
}
.stButton > button[kind="primary"]:hover { background: var(--rf-primary-dark); border-color: var(--rf-primary-dark); }
.stButton > button:focus, .stDownloadButton > button:focus { box-shadow: 0 0 0 2px rgba(63,102,88,.18); }
[data-testid="stVerticalBlockBorderWrapper"] {
    border-color: #e4e1d8; border-radius: 13px;
    box-shadow: 0 2px 9px rgba(35,51,45,.025);
}
[data-testid="stExpander"] { border-color: #e4e1d8; border-radius: 10px; }
[data-testid="stTextAreaRootElement"] textarea,
[data-testid="stTextInputRootElement"] input,
[data-testid="stSelectbox"] [data-baseweb="select"] > div {
    border-color: #dcded5; border-radius: 9px;
}
[data-testid="stTextAreaRootElement"] textarea:focus,
[data-testid="stTextInputRootElement"] input:focus {
    border-color: #719181; box-shadow: 0 0 0 1px rgba(63,102,88,.12);
}
[data-testid="stFileUploader"] section {
    border: 1px dashed #c8cfc4; border-radius: 10px; background: #faf9f5;
}
[data-testid="stFileUploader"] section:hover { border-color: #719181; background: #f4f6f0; }
[data-testid="stProgressBar"] > div > div > div { background: var(--rf-primary); }

/* First page: editorial, restrained and task-focused */
.tw-source-hero {
    display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(270px, .75fr);
    gap: 30px; align-items: center; margin: 9px 0 30px; padding: 30px 34px;
    border: 1px solid #dce2d8; border-radius: 16px; background: #ebece5;
}
.tw-source-hero-copy { min-width: 0; }
.tw-source-eyebrow, .tw-source-section-kicker {
    color: #527364; font-size: .72rem; font-weight: 750; letter-spacing: .015em;
}
.tw-source-hero h1 {
    margin: 10px 0 11px; color: #26372f; font-size: clamp(1.8rem, 3vw, 2.55rem);
    line-height: 1.42; font-weight: 780; letter-spacing: -.025em;
}
.tw-source-hero-copy > p {
    max-width: 720px; margin: 0; color: #5f6d65; font-size: .91rem; line-height: 1.95;
}
.tw-source-tags { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
.tw-source-tags span {
    padding: 6px 10px; border: 1px solid #d5dcd1; border-radius: 7px;
    color: #52665a; background: rgba(255,255,255,.52); font-size: .68rem; font-weight: 650;
}
.tw-source-overview {
    padding: 18px 19px; border: 1px solid #d9ded4; border-radius: 12px;
    background: rgba(255,255,255,.67);
}
.tw-source-overview-title { margin-bottom: 14px; color: #33473c; font-size: .79rem; font-weight: 750; }
.tw-overview-step { display: flex; align-items: center; gap: 11px; }
.tw-overview-step > span {
    display: flex; width: 29px; height: 29px; flex: 0 0 29px; align-items: center;
    justify-content: center; border-radius: 8px; color: #f8f7f1; background: #456858;
    font-size: .66rem; font-weight: 750; direction: ltr;
}
.tw-overview-step b { display: block; color: #34463c; font-size: .74rem; font-weight: 750; }
.tw-overview-step small { display: block; margin-top: 2px; color: #78827a; font-size: .65rem; }
.tw-overview-rule { width: 1px; height: 13px; margin: 3px 0 3px 14px; background: #cbd3c8; }
.tw-source-section-head {
    display: flex; align-items: end; justify-content: space-between; gap: 18px; margin: 0 2px 14px;
}
.tw-source-section-kicker { margin-bottom: 4px; font-size: .68rem; }
.tw-source-section-head h2 { margin: 0 0 4px; color: #293a31; font-size: 1.28rem; font-weight: 780; }
.tw-source-section-head p { margin: 0; color: #727c74; font-size: .77rem; line-height: 1.8; }
.tw-combine-note {
    display: inline-flex; flex: 0 0 auto; align-items: center; gap: 7px;
    padding: 7px 10px; border: 1px solid #d9dfd5; border-radius: 8px;
    color: #4e695b; background: #f0f2eb; font-size: .68rem; font-weight: 650;
}
.tw-combine-mark {
    display: inline-flex; width: 18px; height: 18px; align-items: center; justify-content: center;
    border-radius: 5px; color: #fff; background: #537564; font-size: .8rem;
}
.tw-input-heading { display: flex; align-items: center; gap: 11px; margin: 2px 0 14px; }
.tw-input-icon {
    display: flex; width: 38px; height: 38px; flex: 0 0 38px; align-items: center;
    justify-content: center; border-radius: 9px; font-size: .69rem; font-weight: 800; direction: ltr;
}
.tw-input-icon-description { color: #456a58; background: #e9efe8; }
.tw-input-icon-sql { color: #815d42; background: #f2ebe3; }
.tw-input-heading-copy { min-width: 0; }
.tw-input-heading-copy h3 { margin: 0 0 3px; color: #2d3c33; font-size: .91rem; font-weight: 780; }
.tw-input-heading-copy p { margin: 0; color: #748078; font-size: .69rem; line-height: 1.65; }
.tw-optional-label {
    margin-right: auto; padding: 4px 7px; border: 1px solid #e4e3dc; border-radius: 6px;
    color: #7b827b; background: #f8f7f3; font-size: .62rem; white-space: nowrap;
}
.tw-settings-intro {
    display: flex; flex-direction: column; gap: 3px; margin: 15px 0 8px;
    padding-top: 12px; border-top: 1px solid #eceae3;
}
.tw-settings-intro b { color: #384a40; font-size: .75rem; }
.tw-settings-intro span { color: #7a837c; font-size: .66rem; line-height: 1.65; }
.tw-source-summary {
    margin-top: 18px; padding: 14px 16px; border: 1px solid #e0e1d8;
    border-right: 3px solid #829786; border-radius: 10px; background: #faf9f5;
}
.tw-source-summary-title { color: #33463a; font-size: .77rem; font-weight: 780; }
.tw-source-summary p { margin: 4px 0 10px; color: #6d7971; font-size: .72rem; line-height: 1.8; }
.tw-source-summary-status { display: flex; flex-wrap: wrap; gap: 7px; }
.tw-source-summary-status span {
    padding: 4px 8px; border: 1px solid #e4e2da; border-radius: 6px;
    color: #858b84; background: #f7f6f1; font-size: .62rem;
}
.tw-source-summary-status span.is-present {
    border-color: #cbd9ce; color: #436653; background: #edf2ec;
}
.tw-source-action { margin-top: 14px; }
.tw-source-action .stButton > button {
    min-height: 49px; border-radius: 9px; font-size: .83rem; font-weight: 750;
    box-shadow: 0 3px 10px rgba(47,81,69,.10);
}
.tw-source-action .stButton > button:disabled { opacity: .6; box-shadow: none; }
/* The opening panel is intentionally a single editorial column: no decorative step list. */
.tw-source-hero-single {
    display: block;
    padding: 34px 38px;
    background: #ebece5;
}
.tw-source-hero-single .tw-source-hero-copy { max-width: 980px; }
.tw-source-hero-single h1 { max-width: 900px; font-size: clamp(1.9rem, 3vw, 2.45rem); }
.tw-ai-settings-heading {
    display: flex; align-items: flex-start; justify-content: space-between; gap: 18px;
    margin: 1px 0 18px; padding-bottom: 14px; border-bottom: 1px solid #e8e7df;
}
.tw-ai-settings-kicker { color: #527364; font-size: .68rem; font-weight: 800; margin-bottom: 4px; }
.tw-ai-settings-heading h3 { margin: 0 0 5px; color: #293a31; font-size: 1rem; font-weight: 800; }
.tw-ai-settings-heading p { max-width: 850px; margin: 0; color: #6c786f; font-size: .75rem; line-height: 1.8; }
.tw-ai-required-badge {
    flex: 0 0 auto; padding: 6px 9px; border: 1px solid #e8d9c0; border-radius: 7px;
    color: #8a6335; background: #fbf5e9; font-size: .66rem; font-weight: 750;
}
.tw-ai-settings-wrap { margin-top: 18px; }
.tw-ai-settings-wrap [data-testid="stVerticalBlockBorderWrapper"] {
    border-color: #dfe5dc; background: #fcfcf9;
}
.tw-ai-settings-wrap [data-testid="stTextInputRootElement"] input { direction: ltr; text-align: left; }
.tw-field-guidance {
    margin: 8px 0 4px; padding: 9px 11px; border-right: 2px solid #9aab99;
    color: #637168; background: #f5f6f1; font-size: .71rem; line-height: 1.8;
}
.tw-field-guidance b { color: #3d5546; font-weight: 750; }
textarea[aria-label="اكتب وصف النظام بلغة طبيعية"] { direction: rtl !important; text-align: right !important; }
textarea[aria-label="تعريفات SQL"] { direction: ltr !important; text-align: left !important; }
@media (max-width: 920px) {
    .tw-source-hero { grid-template-columns: 1fr; gap: 21px; padding: 25px; }
    .tw-source-overview { max-width: 100%; }
    .tw-source-hero-single { display: block; padding: 28px 25px; }
    .tw-ai-settings-heading { flex-direction: column; }
}
@media (max-width: 760px) {
    .tw-source-section-head { align-items: flex-start; flex-direction: column; }
    .tw-combine-note { white-space: normal; }
}
@media (max-width: 620px) {
    .tw-source-hero { margin-top: 5px; padding: 21px 18px; border-radius: 12px; }
    .tw-source-hero h1 { font-size: 1.65rem; }
    .tw-source-overview { padding: 14px; }
    .tw-source-hero-single { padding: 22px 18px; }
    .tw-input-heading { align-items: flex-start; }
    .tw-input-heading-copy p { font-size: .66rem; }
    .tw-optional-label { margin-right: auto; }
}

div[data-testid="stVerticalBlockBorderWrapper"]:has(.tw-ai-settings-heading) {
    border-color: #dfe5dc; background: #fcfcf9;
}



/* Page 2: calm, review-oriented information hierarchy */
.tw-review-hero {
    display: flex; align-items: flex-end; justify-content: space-between; gap: 22px;
    margin: 10px 0 22px; padding: 25px 29px;
    border: 1px solid #e0e3d9; border-right: 4px solid #496a57;
    border-radius: 14px; background: #fffefa;
}
.tw-review-hero-main { min-width: 0; }
.tw-review-eyebrow { color: #607b68; font-size: .7rem; font-weight: 800; margin-bottom: 7px; }
.tw-review-hero h1 { margin: 0 0 7px; color: #26372f; font-size: clamp(1.55rem, 2.4vw, 2.05rem); font-weight: 790; line-height: 1.45; }
.tw-review-hero p { max-width: 850px; margin: 0; color: #68756d; font-size: .82rem; line-height: 1.9; }
.tw-review-source-pill { flex: 0 0 auto; padding: 7px 11px; border: 1px solid #dfe5da; border-radius: 7px; color: #536b59; background: #f5f7f1; font-size: .67rem; font-weight: 750; }
.tw-review-metric {
    min-height: 86px; padding: 14px 16px; border: 1px solid #e3e5dc;
    border-radius: 12px; background: #fffefa;
}
.tw-review-metric span { display: block; color: #7a837b; font-size: .68rem; font-weight: 650; }
.tw-review-metric strong { display: block; margin-top: 8px; color: #31473a; font-size: 1.55rem; font-weight: 800; line-height: 1.1; }
.tw-review-section-heading {
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
    margin: 28px 1px 12px; padding-bottom: 10px; border-bottom: 1px solid #e3e5dc;
}
.tw-review-section-heading h2 { margin: 0; color: #2c3d32; font-size: 1.02rem; font-weight: 800; }
.tw-review-section-heading p { margin: 4px 0 0; color: #798178; font-size: .72rem; line-height: 1.75; }
.tw-review-count { display: inline-flex; min-width: 28px; height: 27px; padding: 0 8px; align-items: center; justify-content: center; border: 1px solid #e0e5dc; border-radius: 7px; color: #526a58; background: #f3f5ef; font-size: .7rem; font-weight: 800; }
.tw-review-summary-kicker { color: #6c806f; font-size: .68rem; font-weight: 800; }
.tw-review-summary-kicker + h3 { margin: 6px 0 4px; color: #2a3d31; font-size: 1.12rem; font-weight: 800; }
.tw-review-status-chip { display: inline-flex; padding: 5px 9px; border-radius: 6px; font-size: .65rem; font-weight: 750; }
.tw-review-status-chip.is-current { color: #42684d; background: #edf4eb; border: 1px solid #dce8d8; }
.tw-review-source-badge { display: inline-flex; padding: 4px 8px; border-radius: 6px; font-size: .62rem; font-weight: 750; white-space: nowrap; }
.tw-review-source-badge.is-explicit { color: #42664b; background: #eef4ec; border: 1px solid #dfe9dc; }
.tw-review-source-badge.is-inferred { color: #8a6738; background: #f7f1e5; border: 1px solid #ece1ca; }
.tw-review-relation-arrow { text-align: center; color: #62816a; font-size: 1.25rem; font-weight: 800; }
.tw-review-alert { display: flex; flex-direction: column; gap: 4px; margin: 13px 0; padding: 13px 15px; border: 1px solid #e3e5dc; border-right-width: 3px; border-radius: 10px; background: #fffefa; }
.tw-review-alert b { color: #39493d; font-size: .79rem; font-weight: 800; }
.tw-review-alert span { color: #727c72; font-size: .72rem; line-height: 1.75; }
.tw-review-alert-question { border-color: #eadfc9; border-right-color: #b48a4d; background: #fbf8f0; }
.tw-review-alert-warning { border-color: #eadfc9; border-right-color: #b48a4d; background: #fbf8f0; }
.tw-review-alert-success { border-color: #dce7d9; border-right-color: #64836a; background: #f3f7f1; }
.tw-review-alert-info { border-color: #e0e4dc; border-right-color: #849486; background: #f7f8f4; }
.tw-review-approval-heading { margin: 24px 0 10px; padding-top: 18px; border-top: 1px solid #e3e5dc; }
.tw-review-approval-heading h3 { margin: 0 0 5px; color: #2e4135; font-size: 1rem; font-weight: 800; }
.tw-review-approval-heading p { margin: 0; color: #778178; font-size: .73rem; line-height: 1.8; }
.tw-review-divider { height: 1px; margin: 28px 0; background: #e2e4db; }
.tw-review-footer { height: 1px; margin: 28px 0 18px; background: #e2e4db; }
.tw-review-hero + div { margin-top: 6px; }
[data-testid="stExpander"]:has(.tw-review-source-badge) { border-color: #e2e5dc; }
[data-testid="stDataFrame"] { border: 1px solid #e6e8e1; border-radius: 9px; overflow: hidden; }
@media (max-width: 760px) {
    .tw-review-hero { align-items: flex-start; flex-direction: column; padding: 21px 19px; }
    .tw-review-source-pill { align-self: flex-start; }
    .tw-review-metric { min-height: 75px; padding: 11px 12px; }
    .tw-review-metric strong { font-size: 1.3rem; }
}

</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
