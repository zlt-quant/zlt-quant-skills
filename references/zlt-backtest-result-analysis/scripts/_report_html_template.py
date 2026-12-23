"""Offline HTML/CSS/JS report template and safe single-pass substitution for report_html."""
from __future__ import annotations

import json
import re

from _report_html_data import die


TEMPLATE = u"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>__TITLE__</title>
<style>
  /* 统一消费智量通（ZLT）Web UI 设计令牌，终端看板版式，离线自包含（不引 webfont）。
     数字一律走等宽（JetBrains Mono / SF Mono / Consolas），涨红跌绿，回撤独立琥珀色。 */
  :root{
    --bg-app:#F7F8FA;--bg-surface-0:#FFFFFF;--bg-surface-1:#F0F2F5;--bg-surface-2:#E3E6EA;
    --bg-row-hover:#F0F2F5;--bg-selected:#F0F5F9;--border-selected:#B5D2EE;
    --fg-1:#16181D;--fg-2:#383D45;--fg-3:#6C737D;--fg-4:#9BA1AB;--fg-link:#246DB2;
    --border-subtle:#F0F2F5;--border-default:#E3E6EA;--border-strong:#CDD2D9;--border-focus:#1683E8;
    --brand-blue-400:#2593F4;--brand-blue-500:#1683E8;--brand-blue-600:#246DB2;
    --info-bg:#F0F5F9;--info-border:#B5D2EE;--info-text:#246DB2;
    --success-bg:#EDF7F2;--success-border:#A8D5C1;--success-text:#2E7D5B;
    --warning-bg:#FEF3C7;--warning-border:#FCD34D;--warning-text:#92400E;
    --danger-bg:#FEF2F2;--danger-border:#FECACA;--danger-text:#B62520;
    --radius-xs:4px;--radius-sm:8px;--radius-pill:999px;
    --control-h-sm:28px;--control-h-md:36px;--scrollbar-thumb:#CDD2D9;--scrollbar-thumb-hover:#9BA1AB;
    --ease-continuity:cubic-bezier(.32,.72,0,1);--ease-reorder:ease-in-out;--motion-fast:120ms;
    --dur-expand-mobile:480ms;--dur-panel-mobile:380ms;--dur-pill-mobile:420ms;
    --dur-expand-desktop:300ms;--dur-panel-desktop:250ms;--dur-pill-desktop:280ms;
    --dur-key-trigger:180ms;--stagger-step:25ms;--dur-reduced-fade:150ms;
    --page:#FFFFFF;--shell:#F7F8FA;--ink:#16181D;--muted:#383D45;--faint:#6C737D;
    --rule:#E3E6EA;--rule-soft:#F0F2F5;--fill:#F0F2F5;
    --blue:#1B469A;--accent:#1683E8;--red:#D62C26;--green:#059669;--amber:#D97706;
    --sans:system-ui,-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Hiragino Sans GB","Segoe UI",sans-serif;
    --mono:"JetBrains Mono","SF Mono",Consolas,"Liberation Mono",monospace;
    color-scheme:light;
  }
  [data-theme="dark"]{
    --bg-app:#0C0D10;--bg-surface-0:#16181D;--bg-surface-1:#24272D;--bg-surface-2:#383D45;
    --bg-row-hover:#1D2026;--bg-selected:#12273A;--border-selected:#1E568A;
    --fg-1:#F7F8FA;--fg-2:#CDD2D9;--fg-3:#9BA1AB;--fg-4:#4B515A;--fg-link:#85B7E5;
    --border-subtle:#24272D;--border-default:#383D45;--border-strong:#4B515A;--border-focus:#85B7E5;
    --info-bg:#12273A;--info-border:#1E568A;--info-text:#85B7E5;
    --success-bg:#123528;--success-border:#2E7D5B;--success-text:#4ADE80;
    --warning-bg:#3B2505;--warning-border:#92400E;--warning-text:#FBBF24;
    --danger-bg:#3B1212;--danger-border:#991B1B;--danger-text:#F87171;
    --scrollbar-thumb:#383D45;--scrollbar-thumb-hover:#4B515A;
    --page:#16181D;--shell:#0C0D10;--ink:#F7F8FA;--muted:#CDD2D9;--faint:#9BA1AB;
    --rule:#383D45;--rule-soft:#24272D;--fill:#24272D;
    --accent:#1683E8;--red:#DE5651;--green:#10B981;--amber:#FBBF24;
    color-scheme:dark;
  }
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{scrollbar-width:thin;scrollbar-color:var(--scrollbar-thumb) transparent}
  ::-webkit-scrollbar{width:10px;height:10px}
  ::-webkit-scrollbar-track{background:transparent}
  ::-webkit-scrollbar-thumb{background:var(--scrollbar-thumb);background-clip:padding-box;border:2px solid transparent;border-radius:var(--radius-pill)}
  ::-webkit-scrollbar-thumb:hover{background:var(--scrollbar-thumb-hover)}
  body{background:var(--bg-app);color:var(--ink);line-height:1.62;padding:18px 16px 28px;
       font-family:var(--sans);font-size:13px;-webkit-font-smoothing:antialiased}
  .wrap{max-width:1120px;margin:0 auto;background:transparent;border:0;padding:0}

  :focus-visible{outline:2px solid var(--border-focus);outline-offset:2px;border-radius:var(--radius-xs)}
  @media (prefers-reduced-motion:reduce){
    *,*::before,*::after{animation-duration:var(--dur-reduced-fade)!important;animation-iteration-count:1!important;transition-duration:var(--dur-reduced-fade)!important;transition-property:opacity,color,background-color,border-color!important;scroll-behavior:auto!important}
    .limitations summary:active{transform:none!important}
  }

  /* 报头：字标在左，出具信息与主题切换在右。两个 flex 子项，**不要**再加 ::after。 */
  .masthead{display:flex;align-items:center;justify-content:space-between;gap:20px;
            padding-bottom:12px;border-bottom:1px solid var(--border-default)}
  .wordmark{height:28px;display:block}
  [data-theme="dark"] .wordmark,[data-theme="dark"] footer img{filter:brightness(0) invert(1);opacity:.92}
  .mast-right{display:flex;align-items:center;gap:12px;text-align:right;font-size:11.5px;color:var(--faint);line-height:1.5;
              white-space:nowrap}
  .mast-right .t{font-family:var(--mono);color:var(--faint)}
  .theme-toggle{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;
                padding:0;border:0;border-radius:var(--radius-xs);
                background:transparent;color:var(--fg-3);
                cursor:pointer;flex:none;transition:color var(--motion-fast) ease,background var(--motion-fast) ease}
  .theme-toggle:hover{color:var(--fg-1);background:var(--bg-surface-1)}
  h1{font-size:22px;font-weight:700;letter-spacing:0;line-height:1.35;
     margin:16px 0 6px;max-width:32em;color:var(--fg-1)}
  .lead{font-size:13px;color:var(--fg-2);max-width:56em;line-height:1.7}
  .runmeta{margin-top:10px;padding:8px 12px;background:var(--bg-surface-0);
           border:1px solid var(--border-default);border-radius:var(--radius-sm);
           font-size:12px;color:var(--fg-3);font-variant-numeric:tabular-nums}

  .result-summary{font-size:14.5px;line-height:1.7}
  .result-summary p{color:var(--muted);font-size:12.5px;margin-top:4px}
  .research-gate.limitations{border:1px solid var(--warning-border);border-radius:var(--radius-sm);
                             background:var(--warning-bg);padding:10px 14px;color:var(--warning-text)}
  .limitations summary{cursor:pointer;font-size:12px;line-height:1.6}
  .limitations summary:active{transform:translateY(1px)}
  .src,code,.tname{overflow-wrap:anywhere}
  .decision{display:grid;grid-template-columns:auto minmax(0,1fr);gap:14px;align-items:start;
            padding:14px 16px;border:1px solid var(--info-border);border-radius:var(--radius-sm);
            background:var(--bg-surface-0)}
  .decision.reject{border-color:var(--warning-border);background:var(--bg-surface-0)}
  .decision.blocked{border-color:var(--danger-border);background:var(--bg-surface-0)}
  .decision-state{align-self:start;padding:4px 10px;background:var(--info-bg);color:var(--info-text);
                  border:1px solid var(--info-border);border-radius:var(--radius-pill);
                  text-align:center;font-size:11.5px;font-weight:600;white-space:nowrap}
  .decision.reject .decision-state{background:var(--warning-bg);color:var(--warning-text);border-color:var(--warning-border)}
  .decision.blocked .decision-state{background:var(--danger-bg);color:var(--danger-text);border-color:var(--danger-border)}
  .decision-title{font-size:16px;font-weight:700;line-height:1.45;margin-bottom:4px;color:var(--fg-1)}
  .decision-copy p{font-size:12.5px;color:var(--fg-2);margin-top:4px}
  .decision-action{color:var(--fg-1)!important}
  .decision-reliability{color:var(--fg-3)!important;font-size:11.5px!important}
  a{color:var(--fg-link);text-decoration:none}
  a:hover{text-decoration:underline}

  section{margin-top:14px}
  section:not(.overview){background:var(--bg-surface-0);border:1px solid var(--border-default);
                         border-radius:var(--radius-sm);padding:16px 18px}
  section.overview>h2{border-bottom:0;margin-bottom:10px;padding-bottom:0}
  h2{font-size:14.5px;font-weight:600;color:var(--fg-1);display:flex;align-items:center;
     gap:8px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--border-subtle)}
  h2 .no{font-family:var(--mono);font-size:11px;color:var(--info-text);background:var(--info-bg);
         border:1px solid var(--info-border);border-radius:var(--radius-xs);
         padding:1px 6px;font-weight:600;letter-spacing:0}
  h2 .side{margin-left:auto;font-size:11.5px;color:var(--fg-3);font-weight:400}
  h3{font-size:13px;font-weight:600;margin:18px 0 8px;color:var(--fg-1)}

  /* 指标区：4 张独立圆角 KPI 卡片，与行情看板同源。 */
  .metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));
           gap:10px;margin-top:12px}
  .metric{padding:12px 14px;background:var(--bg-surface-0);border:1px solid var(--border-default);
          border-radius:var(--radius-sm);min-width:0}
  .m-label{font-size:11.5px;color:var(--fg-3)}
  .m-value{font-family:var(--mono);font-size:24px;font-weight:700;line-height:1.3;
           margin:4px 0 3px;letter-spacing:0;color:var(--fg-1)}
  .m-note{font-size:11px;color:var(--fg-3);line-height:1.5}
  .up{color:var(--red)}
  .down{color:var(--green)}
  .dd{color:var(--amber)}

  /* 表格：默认去纵向网格线，对齐行情面板与 zlt-table；月度热力表保留格线。 */
  table{width:100%;border-collapse:collapse;font-size:12.5px;
        font-variant-numeric:tabular-nums;border:0;background:var(--bg-surface-0)}
  .table-scroll{width:100%;max-width:100%;overflow-x:auto;overscroll-behavior-inline:contain;
                border:1px solid var(--border-default);border-radius:var(--radius-xs)}
  .table-scroll:focus{outline:2px solid var(--border-focus);outline-offset:2px}
  th{background:var(--bg-surface-1);color:var(--fg-2);font-weight:600;padding:8px 10px;
     text-align:right;white-space:nowrap;font-size:11.5px;border:0;border-bottom:1px solid var(--border-default)}
  th:first-child{text-align:left}
  td{padding:8px 10px;border:0;border-bottom:1px solid var(--border-subtle);text-align:right;
     font-family:var(--mono);color:var(--fg-1)}
  tbody tr:last-child td{border-bottom:0}
  td.tname{text-align:left;white-space:nowrap;font-weight:600;font-family:var(--sans)}
  td.twin{color:var(--fg-3);white-space:nowrap;font-size:11.5px;font-family:var(--sans)}
  td.band{text-align:left;color:var(--fg-3);font-size:11.5px;font-family:var(--sans)}
  .rt th:last-child{text-align:left}
  .rt th:nth-child(3),.rt td:nth-child(3){text-align:center}
  tr.row-star td{background:var(--bg-selected)}
  tr.row-star td:first-child{box-shadow:inset 3px 0 0 var(--accent)}
  tbody tr:hover td{background:var(--bg-row-hover)}
  .tag-primary{color:var(--info-text);background:var(--info-bg);border:1px solid var(--info-border);
               border-radius:var(--radius-xs);font-size:10px;margin-left:8px;
               font-weight:600;padding:1px 5px;vertical-align:middle;font-family:var(--sans)}
  .rate{font-size:11px;padding:2px 8px;border-radius:var(--radius-pill);font-weight:600;font-family:var(--sans)}
  .r-a{color:var(--success-text);background:var(--success-bg)}
  .r-b{color:var(--info-text);background:var(--info-bg)}
  .r-c{color:var(--warning-text);background:var(--warning-bg)}
  .r-d{color:var(--danger-text);background:var(--danger-bg)}
  .na{color:var(--fg-3);font-family:var(--sans);font-size:11.5px}
  .miss{color:var(--red);font-weight:700;font-family:var(--sans);font-size:11.5px}
  .hint{color:var(--fg-3);font-size:11px;font-family:var(--sans)}
  .cost-v{text-align:left;font-family:var(--sans);font-size:12.5px}
  .cost-rc{text-align:center;font-family:var(--sans);font-size:11.5px;white-space:nowrap}
  .rc-ok{color:var(--success-text)}
  .rc-bad{color:var(--danger-text);font-weight:700}
  .rc-na{color:var(--fg-3)}
  .ct{max-width:820px}
  .st td:first-child,.ct td:first-child{white-space:nowrap}
  .rules{margin:2px 0 2px 18px}
  .rules li{font-size:12.5px;margin-bottom:6px}
  .method-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px 24px}
  .method-list li{list-style:none;margin:0;font-size:12px}
  .method-list span{display:inline-block;min-width:48px;margin-right:8px;font-weight:700}
  .check-ok{color:var(--success-text)}
  .check-miss{color:var(--danger-text)}
  .method-note{font-size:11.5px!important;color:var(--fg-3)!important;margin-top:8px}
  .nb-miss{border-left-color:var(--red);background:var(--danger-bg)}
  .nb-miss h4{color:var(--danger-text)}
  .nb-ok{border-left-color:var(--success-text)}
  .nb-ok h4{color:var(--success-text)}
  .cell-note{font-size:10.5px;color:var(--warning-text);font-family:var(--sans);
             font-weight:400;line-height:1.4;margin-top:2px;white-space:nowrap}
  .warn-inline{color:var(--warning-text);font-weight:700}
  tr.row-bench td{background:var(--bg-surface-1);border-top:1px solid var(--border-default)}
  .drv{font-size:9.5px;color:var(--fg-3);font-weight:400;margin-left:5px;
       font-family:var(--sans)}

  /* 月度收益表：保留细格线以便分辨色阶，涨红跌绿同前。 */
  td.mt{font-size:11.5px;padding:6px 4px;text-align:center;border:1px solid var(--border-subtle)}
  td.mt-void{border:1px solid var(--border-subtle);background:repeating-linear-gradient(45deg,transparent,transparent 4px,
             var(--border-subtle) 4px,var(--border-subtle) 5px)}
  td.mt-year{font-weight:700;border-left:1px solid var(--border-default);text-align:center;
             font-size:12px}
  .mt-table th{padding:6px 4px;font-size:11px;border-right:1px solid var(--border-subtle)}
  .mt-table th:last-child{border-right:0}
  .print-mt-detail{display:none}

  /* 告警与研究门禁卡片 */
  .audit{margin-top:12px;padding:12px 16px;border:1px solid var(--danger-border);
         border-left:4px solid var(--red);border-radius:var(--radius-sm);background:var(--danger-bg)}
  .au-h{font-size:13.5px;font-weight:700;color:var(--danger-text);margin-bottom:5px}
  .au-sub{font-size:12px;color:var(--fg-2);line-height:1.75}
  .au-run{margin-top:9px;font-size:12.5px;color:var(--fg-2)}
  .au-run ul{margin:3px 0 0 18px}
  .au-run li{font-size:12px;color:var(--fg-2);margin-bottom:3px}

  .research-gate{margin-top:12px;padding:12px 16px;border:1px solid var(--warning-border);
                 border-left:4px solid var(--amber);border-radius:var(--radius-sm);background:var(--warning-bg)}
  .research-gate.blocked{border-color:var(--danger-border);border-left-color:var(--red);background:var(--danger-bg)}
  .rg-h{font-size:13.5px;font-weight:700;color:var(--warning-text);margin-bottom:5px}
  .research-gate.blocked .rg-h{color:var(--danger-text)}
  .research-gate>p,.research-gate li,.gate-notices p{font-size:12px;line-height:1.72;color:var(--fg-2)}
  .research-gate ul{margin:7px 0 8px 18px}
  .gate-notices{padding-top:8px;border-top:1px solid var(--border-default)}
  .gate-notices p{color:var(--fg-3);margin-bottom:4px}

  .kvgrid{display:grid;grid-template-columns:repeat(2,1fr);gap:0 36px}
  .kv{display:flex;justify-content:space-between;gap:16px;padding:7px 2px;
      border-bottom:1px solid var(--border-subtle);font-size:12.5px}
  .kv .k{color:var(--fg-3)}
  .kv .v{font-family:var(--mono);white-space:nowrap;font-weight:600;color:var(--fg-1)}

  /* 标的下拉控件美化 */
  .trade-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;margin-bottom:8px}
  .trade-toolbar label{font-size:12.5px;font-weight:500;color:var(--fg-2)}
  .select-wrap{position:relative;display:inline-flex;align-items:center}
  .select-wrap::after{content:"";position:absolute;right:10px;width:6px;height:6px;
                      border-right:1.5px solid var(--fg-3);border-bottom:1.5px solid var(--fg-3);
                      transform:translateY(-2px) rotate(45deg);pointer-events:none}
  #trade-security{appearance:none;-webkit-appearance:none;min-height:32px;min-width:148px;
                  padding:0 28px 0 10px;border:1px solid var(--border-strong);border-radius:var(--radius-xs);
                  background:var(--bg-surface-0);color:var(--fg-1);font-family:var(--mono);font-size:12.5px;
                  cursor:pointer;transition:border-color var(--motion-fast) ease}
  #trade-security:hover{border-color:var(--border-focus)}
  #trade-security:focus-visible{outline:none;border-color:var(--border-focus);box-shadow:0 0 0 2px rgba(22,131,232,.25)}
  #trade-security:disabled{opacity:.5;cursor:not-allowed}
  .trade-toolbar #trade-status{margin-top:0}

  .chart{width:100%;height:376px;margin-top:2px}
  .chart-sm{width:100%;height:296px;margin-top:2px}
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:20px}
  .grid2>*{min-width:0}
  .chart-caption{font-size:11.5px;color:var(--fg-3);margin-top:6px}

  /* 独立圆角折叠卡片 */
  .disclosures{display:flex;flex-direction:column;gap:10px;margin-top:14px}
  details.disclosure{background:var(--bg-surface-0);border:1px solid var(--border-default);
                     border-radius:var(--radius-sm);overflow:hidden}
  section details.disclosure{margin-top:10px;background:var(--bg-surface-1);border-radius:var(--radius-xs)}
  details.disclosure>summary{cursor:pointer;padding:12px 16px;font-size:13px;
                             font-weight:600;color:var(--fg-1);list-style:none;display:flex;
                             align-items:center;gap:8px;transition:background var(--motion-fast) ease,color var(--motion-fast) ease}
  details.disclosure>summary::-webkit-details-marker{display:none}
  details.disclosure>summary::before{content:"▸";font-size:11px;color:var(--fg-3);display:inline-block;
                                     transition:transform var(--motion-fast) var(--ease-continuity)}
  details.disclosure[open]>summary::before{transform:rotate(90deg);color:var(--fg-link)}
  details.disclosure>summary:hover{background:var(--bg-row-hover);color:var(--fg-link)}
  details.disclosure>summary .summary-note{margin-left:auto;color:var(--fg-3);
                                           font-size:11.5px;font-weight:400}
  details.disclosure[open]>summary{color:var(--fg-link);border-bottom:1px solid var(--border-subtle)}
  .disclosure-body{padding:4px 16px 18px}
  .disclosure-body h3:first-child{margin-top:14px}

  ul{margin:5px 0 2px 18px}
  li{margin-bottom:7px;font-size:13px;color:var(--fg-2)}
  .note-block{padding:10px 14px;margin:10px 0;background:var(--bg-surface-1);
              border:1px solid var(--border-default);border-left:3px solid var(--border-strong);
              border-radius:var(--radius-xs)}
  .note-block h4{font-size:13px;font-weight:600;margin-bottom:5px;color:var(--fg-1)}
  .note-block p{font-size:12.5px;color:var(--fg-2);margin-bottom:7px}
  .note-block p:last-child{margin-bottom:0}
  .nb-find{border-left-color:var(--accent);background:var(--info-bg);border-color:var(--info-border)}
  .nb-find h4{color:var(--info-text)}
  .nb-risk{border-left-color:var(--amber);background:var(--warning-bg);border-color:var(--warning-border)}
  .nb-risk h4{color:var(--warning-text)}
  .nb-warn{border-left-color:var(--red);background:var(--danger-bg);border-color:var(--danger-border)}
  .nb-warn h4{color:var(--danger-text)}
  .nb-warn li{color:var(--fg-2)}
  .alert-advisory{font-size:12px!important;color:var(--fg-3)!important;
                  margin-top:9px!important;padding-top:8px;
                  border-top:1px solid var(--border-subtle)}
  .nb-warn .alert-advisory-list li,.alert-advisory-list li{color:var(--fg-3);
                                                           font-size:12.5px}
  .signal{padding:12px 16px;margin-top:12px;background:var(--danger-bg);
          border:1px solid var(--danger-border);border-left:3px solid var(--red);border-radius:var(--radius-xs)}
  .signal .txt{font-size:13px;color:var(--danger-text)}
  .signal-note{margin-top:4px;color:var(--fg-3);font-size:11px}

  .disc{font-size:11.5px;color:var(--fg-3);line-height:1.85;padding:12px 14px;
        margin-top:14px;background:var(--bg-surface-0);border:1px solid var(--border-default);
        border-radius:var(--radius-sm)}
  /* font-weight 要显式写：.src 也被当成 h3 里的副标题用，不写就继承 h3 的 600。 */
  .src{font-size:11.5px;color:var(--faint);line-height:1.9;font-weight:400}
  code{font-family:var(--mono);font-size:11.5px;color:var(--fg-link);background:var(--bg-surface-1);
       padding:1px 5px;border-radius:var(--radius-xs)}
  footer{display:flex;align-items:center;justify-content:center;gap:9px;
         margin-top:20px;padding-top:14px;border-top:1px solid var(--border-default);
         color:var(--faint);font-size:11px}
  footer img{width:15px;height:15px;opacity:.85}
  footer .sep{color:var(--border-strong)}
  footer .site{color:var(--fg-link);text-decoration:none;font-weight:600}
  footer .site:hover{text-decoration:underline}
  @media(max-width:920px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
    .grid2{grid-template-columns:1fr;gap:0}}
  @media(max-width:620px){body{padding:10px 12px 20px}
    .masthead{align-items:center;gap:8px;flex-wrap:wrap}
    .mast-right{text-align:right;white-space:normal;font-size:10.5px;gap:8px}
    .wordmark{height:22px;max-width:46%}
    h1{font-size:19px;margin-top:12px}
    h2{align-items:flex-start;flex-wrap:wrap;gap:7px}
    h2 .side{flex-basis:100%;margin-left:0;line-height:1.5}
    section:not(.overview){padding:12px 14px}
    .decision{grid-template-columns:1fr;gap:8px;padding:12px 14px}
    .decision-state{justify-self:start}
    .metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
    .metric{padding:10px 12px}
    .m-value{font-size:20px}
    .kvgrid,.method-list{grid-template-columns:1fr}
    .kv{align-items:flex-start;gap:12px}
    .kv .k{min-width:0}
    .kv .v{max-width:58%;white-space:normal;text-align:right;overflow-wrap:anywhere}
    .table-scroll table{min-width:680px}
    .table-scroll .ct{min-width:640px}
    details.disclosure>summary{flex-wrap:wrap;padding:11px 14px}
    details.disclosure>summary .summary-note{flex-basis:100%;margin-left:18px}
    .disclosure-body{padding:4px 14px 16px}
    .chart{height:310px}.chart-sm{height:270px}
    footer{flex-wrap:wrap;text-align:center}}
  @media screen{
    html[data-embed="t3"],html[data-embed="t3"] body{background:transparent}
    html[data-embed="t3"] body{padding:4px 2px 12px}
    html[data-embed="t3"] .theme-toggle{display:none}
  }
  @media print{
    :root,[data-theme="dark"]{
      --bg-app:#FFFFFF;--bg-surface-0:#FFFFFF;--bg-surface-1:#F0F2F5;--bg-row-hover:#FFFFFF;
      --bg-selected:#F0F5F9;--fg-1:#16181D;--fg-2:#383D45;--fg-3:#6C737D;--fg-link:#246DB2;
      --border-subtle:#F0F2F5;--border-default:#E3E6EA;--border-strong:#CDD2D9;
      --page:#FFFFFF;--shell:#FFFFFF;--ink:#16181D;--muted:#383D45;--faint:#6C737D;
      --rule:#E3E6EA;--rule-soft:#F0F2F5;--fill:#F0F2F5;--red:#D62C26;--green:#059669;--amber:#D97706;
      color-scheme:light;
    }
    body{background:#fff;padding:0}
    .wrap{border:none;max-width:none;padding:0}
    .theme-toggle{display:none}
    .wordmark,footer img{filter:none!important;opacity:1!important}
    section:not(.overview),details.disclosure,.metric,.decision,.disc{border-radius:0;box-shadow:none}
    .table-scroll{overflow:visible;border-radius:0}
    .table-scroll table{min-width:0}
    details.disclosure>summary{display:none}
    details.disclosure>.disclosure-body{display:block!important;padding:8px 0 12px}
    tr,.kv,.audit,.research-gate,.note-block,.signal,.chart,.chart-sm,.metric{
      break-inside:avoid;page-break-inside:avoid}
    .print-mt-detail{display:block;margin-top:2px;color:var(--muted);
                     font-family:var(--sans);font-size:8px;line-height:1.3;white-space:normal}
    /* 打印时浏览器默认丢掉背景色。这几处的**颜色就是数据**：月度表的深浅是幅度、
       评级徽标、告警块、主版本行。丢了不是变难看，是那一层信息整个消失，
       而报告是要被打成 PDF 发出去的。 */
    td.mt,td.mt-void,.rate,.audit,.research-gate,.note-block,.signal,tr.row-star td,h2 .no{
      -webkit-print-color-adjust:exact;print-color-adjust:exact}}
</style>
</head>
<body>
<div class="wrap">

<div class="masthead">
  <img class="wordmark" src="data:image/png;base64,__WORDMARK__" alt="智量通科技"/>
  <div class="mast-right">
    <div>量化研究 · 回测报告<br/><span class="t">__STAMP__</span></div>
    <button type="button" id="report-theme-toggle" class="theme-toggle" aria-pressed="false" aria-label="切换为深色模式" title="切换为深色模式"></button>
  </div>
</div>

<h1>__TITLE__</h1>
<div class="lead">__LEAD__</div>
<div class="runmeta">__SUBTITLE__</div>

<section class="overview">
  <h2><span class="no">01</span>回测结论<span class="side">主版本　__PRIMARY__</span></h2>
  __RUNFACTS__
  __DATAPREPARATION__
  __DECISION__
  <div class="metrics">__CARDS__</div>
  __RESEARCHGATE__
  __PERIODWARNING__
  __AUDIT__
  __WARNINGS__
</section>

__COMPARISON__

<section>
  <h2><span class="no">__NGROWTH__</span>收益走势<span class="side">策略与同期基准</span></h2>
  <div id="c-growth" class="chart"></div>
  <div class="chart-caption">蓝线为主版本，灰色虚线为基准。拖动下方滑块可查看局部区间。</div>
</section>

<section>
  <h2><span class="no">__NTRADES__</span>成交点图<span class="side">主版本实际成交</span></h2>
  <div class="trade-toolbar">
    <label for="trade-security">标的</label>
    <span class="select-wrap"><select id="trade-security" aria-label="买卖点标的"></select></span>
    <p id="trade-status" class="chart-caption"></p>
  </div>
  <div id="c-trades" class="chart" style="height:390px"></div>
  <div class="chart-caption">散点按回测记录的成交价绘制。悬停或点击查看价格、数量和时间来源；缺少有效成交价的记录列在图下。</div>
  <details id="unplaced-trades" class="disclosure" hidden><summary id="unplaced-title"></summary><div class="disclosure-body" id="unplaced-list"></div></details>
  <details class="disclosure" id="chart-notes"><summary>成交点数据口径</summary><div class="disclosure-body" id="trade-notes"></div></details>
</section>

__NARRATIVE__

<div class="disclosures">
  <details class="disclosure">
    <summary>风险与年度表现<span class="summary-note">超额、回撤、仓位和分期收益</span></summary>
    <div class="disclosure-body">
      <h3>累计超额收益</h3>
      <div id="c-excess" class="chart-sm"></div>
      <div class="src" style="margin-top:6px">__CURVESRC__</div>
      <h3>回撤与仓位　<span class="src">__DDNOTE__</span></h3>
      <div class="grid2">
        <div id="c-dd" class="chart-sm"></div>
        <div id="c-pos" class="chart-sm"></div>
      </div>
      <h3>分年度与分月收益</h3>
      <div id="c-year" class="chart-sm"></div>
      <div class="table-scroll" role="region" aria-label="分年度收益" tabindex="0"><table style="margin-top:16px">__ANNUAL__</table></div>
      __MONTHLY__
    </div>
  </details>

  <details class="disclosure">
    <summary>指标与交易明细<span class="summary-note">评级、持仓、委托和成本敏感性</span></summary>
    <div class="disclosure-body">
      <h3>核心指标评级</h3>
      <div class="table-scroll" role="region" aria-label="核心指标评级" tabindex="0"><table class="rt">__RATINGS__</table></div>
      <div class="src" style="margin-top:8px">__RATENOTE__</div>
      <h3>补充指标</h3>
      <div class="kvgrid">__SUPP__</div>
      <h3>委托与成本</h3>
      <div class="kvgrid">__COST__</div>
      __SLIPPAGE__
    </div>
  </details>

  <details class="disclosure" id="assumptions">
    <summary>策略规则与回测假设<span class="summary-note">信号、执行、成本和基准</span></summary>
    <div class="disclosure-body">
      <h3>策略规则</h3>
      __RULES__
      __UNIVERSECHECK__
      __METHODOLOGY__
      <h3>成本假设</h3>
      __COSTASSUMPTIONS__
      <h3>基准</h3>
      <div class="kvgrid" style="max-width:640px">__BENCHDECL__</div>
      __BENCHCHECK__
      <h3>A 股执行约束</h3>
      __CAVEATS__
    </div>
  </details>

  <details class="disclosure">
    <summary>审计与复现<span class="summary-note">回测 ID、数据文件和摘要口径</span></summary>
    <div class="disclosure-body">
      <div class="src">__SOURCES__</div>
      <h3>摘要口径说明</h3>
      <div class="src">以下为 <code>backtest_summary.py</code> 随摘要给出的口径说明，原样转录，未作删改。</div>
      __NOTES__
    </div>
  </details>
</div>

<div class="disc"><b>免责声明</b>　本报告由智量通回测产物自动生成，仅供研究参考，不构成投资建议。
市场有风险，投资需谨慎。历史回测表现不预示未来收益，任何投资决策应结合自身风险承受能力独立判断。</div>

<footer>
  <img src="data:image/png;base64,__GLYPH__" alt=""/>
  <span>智量通科技 · zlt-backtest-result-analysis · __STAMP__</span>
  <span class="sep">·</span>
  <a class="site" href="https://www.zltkj.site/" target="_blank"
     rel="noopener noreferrer">更多量化研究工具 www.zltkj.site</a>
</footer>

</div>
<script>__ECHARTS__</script>
<script>
var DATA = __DATA__;
var PALETTE = __PALETTE__;
var LINE_TYPES = __LINETYPES__;
var FONT = 'system-ui,-apple-system,"PingFang SC","Microsoft YaHei","Segoe UI",sans-serif';
var CHARTS = [];
var CHART_BINDINGS = [];

function readToken(name, fallback) {
  var value = getComputedStyle(document.documentElement).getPropertyValue(name);
  return value ? value.trim() : fallback;
}
function chartTheme() {
  var dark = document.documentElement.getAttribute('data-theme') === 'dark';
  return {
    dark: dark,
    fg1: readToken('--fg-1', dark ? '#F7F8FA' : '#16181D'),
    fg2: readToken('--fg-2', dark ? '#CDD2D9' : '#383D45'),
    fg3: readToken('--fg-3', dark ? '#9BA1AB' : '#6C737D'),
    surface: readToken('--bg-surface-0', dark ? '#16181D' : '#FFFFFF'),
    border: readToken('--border-default', dark ? '#383D45' : '#E3E6EA'),
    grid: readToken('--border-subtle', dark ? '#24272D' : '#F0F2F5'),
    accent: readToken('--accent', '#1683E8'),
    red: readToken('--red', dark ? '#DE5651' : '#D62C26'),
    green: readToken('--green', dark ? '#10B981' : '#059669'),
    amber: readToken('--amber', dark ? '#FBBF24' : '#D97706'),
    primaryLine: dark ? '#2593F4' : PALETTE[0],
    benchLine: dark ? '#6C737D' : '#9BA1AB',
    zoomFill: dark ? 'rgba(22,131,232,.18)' : 'rgba(22,131,232,.09)',
    ddArea: dark ? 'rgba(251,191,36,.14)' : 'rgba(217,119,6,.10)'
  };
}
function seriesColor(index, theme) {
  if (index === 0) { return theme.primaryLine; }
  return PALETTE[index % PALETTE.length];
}
function resizeCharts() {
  CHARTS.forEach(function (chart) { chart.resize(); });
}

function mk(id, optionBuilder) {
  var el = document.getElementById(id);
  if (!el) { return; }
  var chart = echarts.init(el);
  var renderFn = function () { chart.setOption(optionBuilder(), true); };
  renderFn();
  CHARTS.push(chart);
  CHART_BINDINGS.push(renderFn);
}
window.addEventListener('resize', resizeCharts);
function lineOpt(unit, key, withBenchmark, mark) {
  var theme = chartTheme();
  var series = [];
  DATA.runs.forEach(function (run, i) {
    var color = seriesColor(i, theme);
    var s = {
      name: run.label, type: 'line', showSymbol: false,
      lineStyle: { width: i === 0 ? 2.6 : 1.5,
                   type: LINE_TYPES[i % LINE_TYPES.length],
                   color: color },
      itemStyle: { color: color },
      data: run.series[key]
    };
    // 最大回撤区间只标在主版本上：多版本各标一块，图会糊成一片。
    // **画线还是画阴影由 Python 决定（DATA.ddMode），不在这里判。** 这段 JS 无论
    // 走哪个分支都会原样出现在 HTML 文本里，判断留在这儿的话，测试只能搜到模板
    // 文本、搜不到行为 —— 实测把分支条件改成 false，断言照样全绿。
    if (mark && i === 0) {
      if (DATA.ddMode === 'line') {
        // 峰谷同日（或抽稀后落到同一格）：markArea 是一块零宽阴影，什么都看不见。
        s.markLine = {
          silent: true, symbol: 'none',
          lineStyle: { color: theme.amber, type: 'dashed', width: 1.2 },
          label: { show: true, position: 'end', color: theme.amber, fontSize: 11,
                   formatter: DATA.ddLabel },
          data: [{ xAxis: DATA.ddWindow[0] }]
        };
      } else if (DATA.ddMode === 'area') {
        s.markArea = {
          silent: true,
          itemStyle: { color: theme.ddArea },
          label: { show: true, position: 'insideTop', color: theme.amber, fontSize: 11,
                   formatter: DATA.ddLabel },
          data: [[{ xAxis: DATA.ddWindow[0] }, { xAxis: DATA.ddWindow[1] }]]
        };
      }
    }
    series.push(s);
  });
  if (withBenchmark && DATA.runs.length && DATA.runs[0].series.benchmark) {
    series.push({
      name: '基准', type: 'line', showSymbol: false,
      lineStyle: { width: 1.2, type: 'dashed', color: theme.benchLine },
      itemStyle: { color: theme.benchLine },
      data: DATA.runs[0].series.benchmark
    });
  }
  return {
    animation: false,
    textStyle: { fontFamily: FONT, color: theme.fg2 },
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: theme.surface, borderColor: theme.border,
      borderWidth: 1, textStyle: { color: theme.fg1, fontSize: 12 },
      valueFormatter: function (v) {
        return v === null || v === undefined ? '—' : v.toFixed(2) + unit; } },
    legend: { top: 0, type: 'scroll', icon: 'roundRect', itemWidth: 14, itemHeight: 3,
              textStyle: { fontSize: 12, color: theme.fg2 },
              pageTextStyle: { color: theme.fg3 } },
    grid: { left: 56, right: 18, top: 40, bottom: 54 },
    xAxis: { type: 'category', data: DATA.dates, boundaryGap: false,
             axisLine: { lineStyle: { color: theme.border } },
             axisTick: { show: false },
             axisLabel: { color: theme.fg3, fontSize: 11 } },
    yAxis: { type: 'value', axisLine: { show: false }, axisTick: { show: false },
             axisLabel: { formatter: '{value}' + unit, color: theme.fg3, fontSize: 11 },
             splitLine: { lineStyle: { color: theme.grid } } },
    dataZoom: [ { type: 'inside' },
                { type: 'slider', height: 14, bottom: 12, borderColor: theme.border,
                  backgroundColor: theme.surface, fillerColor: theme.zoomFill,
                  handleStyle: { color: theme.accent },
                  textStyle: { color: theme.fg3, fontSize: 10 } } ],
    series: series
  };
}
var reportThemeMedia = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
var reportManualTheme = false;
var reportThemeBtn = document.getElementById('report-theme-toggle');
var REPORT_SUN_SVG = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1"/></svg>';
var REPORT_MOON_SVG = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13.2 9.8A5.5 5.5 0 0 1 6.2 2.8a5.5 5.5 0 1 0 7 7z"/></svg>';
function syncReportThemeBtn() {
  if (!reportThemeBtn) { return; }
  var dark = document.documentElement.getAttribute('data-theme') === 'dark';
  var label = dark ? '切换为浅色模式' : '切换为深色模式';
  reportThemeBtn.innerHTML = dark ? REPORT_SUN_SVG : REPORT_MOON_SVG;
  reportThemeBtn.setAttribute('aria-pressed', dark ? 'true' : 'false');
  reportThemeBtn.setAttribute('aria-label', label);
  reportThemeBtn.setAttribute('title', label);
}
function applyReportTheme(theme, redraw) {
  document.documentElement.setAttribute('data-theme', theme === 'dark' ? 'dark' : 'light');
  syncReportThemeBtn();
  if (redraw) {
    CHART_BINDINGS.forEach(function (fn) { fn(); });
    drawTrades();
  }
}
var reportT3Style = document.getElementById('t3-theme');
var reportIsT3Embed = Boolean(reportT3Style && String(reportT3Style.tagName || '').toUpperCase() === 'STYLE');
if (reportIsT3Embed) {
  document.documentElement.setAttribute('data-embed', 't3');
}
function readReportT3Theme(styleEl) {
  if (!styleEl || String(styleEl.tagName || '').toUpperCase() !== 'STYLE') { return null; }
  var css = String(styleEl.textContent || '');
  if (css.indexOf('@media (prefers-color-scheme:') !== -1) { return null; }
  var match = /^\\s*:root\\{color-scheme:(light|dark);/.exec(css);
  return match ? match[1] : null;
}
var initialT3Theme = readReportT3Theme(reportT3Style);
if (initialT3Theme) { reportManualTheme = true; }
applyReportTheme(initialT3Theme || (reportThemeMedia && reportThemeMedia.matches ? 'dark' : 'light'), false);
if (reportThemeBtn) {
  reportThemeBtn.addEventListener('click', function () {
    reportManualTheme = true;
    var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyReportTheme(next, true);
  });
}
if (reportThemeMedia && reportThemeMedia.addEventListener) {
  reportThemeMedia.addEventListener('change', function (e) {
    if (!reportManualTheme) { applyReportTheme(e.matches ? 'dark' : 'light', true); }
  });
}
if (window.addEventListener) {
  window.addEventListener('message', function (event) {
    if (!event) { return; }
    var parentWin = window.parent;
    var fromParent = Boolean(parentWin && parentWin !== window && event.source === parentWin);
    var fromT3Self = Boolean(reportIsT3Embed && (!parentWin || parentWin === window) && event.source === window);
    if (!fromParent && !fromT3Self) { return; }
    var msg = event.data;
    if (!msg || msg.jsonrpc !== '2.0' || msg.method !== 'ui/notifications/host-context-changed') { return; }
    var nextTheme = msg.params && msg.params.theme;
    if (nextTheme !== 'light' && nextTheme !== 'dark') { return; }
    reportManualTheme = true;
    if (document.documentElement.getAttribute('data-theme') === nextTheme) { return; }
    applyReportTheme(nextTheme, true);
  });
}
mk('c-growth', function () { return lineOpt('%', 'growth', true, false); });
// Plot recorded fills independently of optional market context.
var tradeData = DATA.tradeChart || {dates:[], securities:[], notes:[]};
var tradeSelect = document.getElementById('trade-security');
var tradeNotes = document.getElementById('trade-notes');
(tradeData.notes || []).forEach(function (note) {
  var p = document.createElement('p'); p.textContent = note; tradeNotes.appendChild(p);
});
(tradeData.securities || []).forEach(function (security, index) {
  var option = document.createElement('option'); option.value = index;
  option.textContent = security.code; tradeSelect.appendChild(option);
});
var tradeChart = echarts.init(document.getElementById('c-trades')); CHARTS.push(tradeChart);
var tradeDate = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit'});
var tradeClock = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
var tradeInitialized = false;
var reportReducedMotion = function () {
  return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
};
function drawTrades(animateChange) {
  var theme = chartTheme();
  var security = tradeData.securities[Number(tradeSelect.value) || 0];
  if (!security) {
    tradeSelect.disabled = true;
    document.getElementById('c-trades').style.display = 'none';
    document.getElementById('trade-status').textContent = '未发现可展示的成交记录。';
    return;
  }
  var hasClose = security.prices.some(function (price) { return price !== null; });
  var unplaced = security.trades.filter(function(trade) { return trade.price === null; });
  var statusEl = document.getElementById('trade-status');
  statusEl.textContent = security.trades.length + ' 条汇总成交记录 · ' +
    (security.trades.length - unplaced.length) + ' 条可绘制' + (hasClose ? ' · 附不复权收盘价' : '');
  if (animateChange && tradeInitialized && typeof statusEl.animate === 'function') {
    statusEl.animate([{ opacity: 0.35 }, { opacity: 1 }], { duration: reportReducedMotion() ? 150 : 200, easing: 'ease-out' });
  }
  var list = document.getElementById('unplaced-list'); list.textContent = '';
  document.getElementById('unplaced-trades').hidden = !unplaced.length;
  document.getElementById('unplaced-title').textContent = unplaced.length + ' 条记录未绘制：缺少有效成交价';
  unplaced.forEach(function(trade) {
    var row=document.createElement('p');
    row.textContent=trade.time + '（' + trade.time_source + '） ' + ({buy:'买',sell:'卖',unknown:'方向未知'}[trade.side]) + ' · 数量 ' + trade.quantity + ' · 成交均价 ' + (trade.price === null ? '未提供' : trade.price);
    list.appendChild(row);
  });
  var series = [];
  if (hasClose) {
    series.push({name:'日线收盘价（不复权）',type:'line',showSymbol:true,symbolSize:3,connectNulls:false,
      data:security.prices.map(function (price,index) {
        var day=tradeData.dates[index]; return {name:day,value:[Date.parse(day+'T15:00:00+08:00'),price]};
      }),lineStyle:{color:theme.primaryLine,width:1.8},itemStyle:{color:theme.primaryLine}});
  }
  ['buy','sell','unknown'].forEach(function (side,index) {
    var names = ['买','卖','方向未知'];
    var grouped = {};
    security.trades.filter(function (trade) {return trade.side === side && trade.price !== null;}).forEach(function (trade) {
      var key = trade.timestamp_ms + ':' + trade.price;
      (grouped[key] || (grouped[key] = [])).push(trade);
    });
    series.push({name:names[index],type:'scatter',xAxisIndex:0,yAxisIndex:0,
      symbol:index === 2 ? 'diamond' : 'triangle',symbolRotate:index === 1 ? 180 : 0,
      symbolSize:13,itemStyle:{color:[theme.red,theme.green,theme.amber][index]},
      label:{show:true,formatter:names[index],position:index === 1 ? 'bottom' : 'top',distance:7,color:theme.fg2},
      clip:false,
      data:Object.keys(grouped).map(function (key) {
        var fills=grouped[key]; return {value:[fills[0].timestamp_ms,fills[0].price],fills:fills};
      })});
  });
  var doAnimate = !!(animateChange && tradeInitialized && !reportReducedMotion());
  var animDur = doAnimate ? (window.innerWidth <= 700 ? 360 : 260) : 0;
  tradeChart.setOption({animation:doAnimate,animationDuration:animDur,animationDurationUpdate:animDur,
    animationEasing:'cubicOut',animationEasingUpdate:'cubicOut',
    backgroundColor:'transparent',textStyle:{fontFamily:FONT,color:theme.fg2},
    grid:{left:55,right:20,top:35,bottom:65},
    tooltip:{trigger:'item',triggerOn:'mousemove|click',confine:true,enterable:true,
      backgroundColor:theme.surface,borderColor:theme.border,borderWidth:1,textStyle:{color:theme.fg1,fontSize:12},
      formatter:function (params) {
      var div=document.createElement('div');
      div.style.cssText='max-width:240px;max-height:180px;overflow:auto;white-space:normal;overflow-wrap:anywhere';
      if (params.data && params.data.fills) {
        div.textContent=params.seriesName + ' · ' + params.data.fills.length + ' 条记录';
        params.data.fills.forEach(function (trade) {
          var line=document.createElement('div');
          line.textContent=trade.time + '（' + trade.time_source + '） 数量 ' + trade.quantity + '，成交价 ' + trade.price;
          div.appendChild(line);
        });
      } else {div.textContent=params.name + ' 日线收盘价（不复权） ' + params.value[1];}
      return div;
    }},
    xAxis:{type:'time',axisLine:{onZero:false,lineStyle:{color:theme.border}},axisLabel:{fontSize:10,margin:14,hideOverlap:true,color:theme.fg3,
      formatter:function (time) {return tradeDate.format(time)+'\\n'+tradeClock.format(time);}},splitLine:{lineStyle:{color:theme.grid}}},
    yAxis:{type:'value',name:hasClose ? '价格（元）' : '成交价（元）',nameTextStyle:{color:theme.fg3},scale:true,
      axisLabel:{color:theme.fg3},splitLine:{lineStyle:{color:theme.grid}}},
    dataZoom:[{type:'inside'},{type:'slider',bottom:5,height:15,borderColor:theme.border,backgroundColor:theme.surface,
      fillerColor:theme.zoomFill,handleStyle:{color:theme.accent},textStyle:{color:theme.fg3,fontSize:10}}],series:series},true);
  tradeInitialized = true;
}
tradeSelect.addEventListener('change',function () { drawTrades(true); }); drawTrades(false);
mk('c-excess', function () { return lineOpt('%', 'excess', false, false); });
mk('c-dd', function () { return lineOpt('%', 'drawdown', false, true); });
mk('c-pos', function () { return lineOpt('%', 'position', false, false); });
mk('c-year', function () {
  var theme = chartTheme();
  return {
    animation: false,
    textStyle: { fontFamily: FONT, color: theme.fg2 },
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, backgroundColor: theme.surface,
               borderColor: theme.border, borderWidth: 1, textStyle: { color: theme.fg1, fontSize: 12 } },
    legend: { top: 0, type: 'scroll', icon: 'roundRect', itemWidth: 14, itemHeight: 3,
              textStyle: { fontSize: 12, color: theme.fg2 }, pageTextStyle: { color: theme.fg3 } },
    grid: { left: 56, right: 18, top: 40, bottom: 30 },
    xAxis: { type: 'category', data: DATA.years, axisTick: { show: false },
             axisLine: { lineStyle: { color: theme.border } },
             axisLabel: { color: theme.fg3, fontSize: 11 } },
    yAxis: { type: 'value', axisLine: { show: false }, axisTick: { show: false },
             axisLabel: { formatter: '{value}%', color: theme.fg3, fontSize: 11 },
             splitLine: { lineStyle: { color: theme.grid } } },
    series: DATA.runs.map(function (run, i) {
      return { name: run.label, type: 'bar', barMaxWidth: 34,
               itemStyle: { color: seriesColor(i, theme), borderRadius: [3, 3, 0, 0] },
               data: DATA.years.map(function (y) { return run.annual[y]; }) };
    })
  };
});

var DISCLOSURES = Array.prototype.slice.call(document.querySelectorAll('details'));
var REPORT_EASE = 'cubic-bezier(.32, .72, 0, 1)';
function followingBlocks(detail) {
  var out = [], node = detail.nextElementSibling;
  while (node) { out.push(node); node = node.nextElementSibling; }
  var host = detail.parentElement;
  if (host && (host.classList.contains('disclosures') || host.tagName === 'SECTION')) {
    var afterHost = host.nextElementSibling;
    while (afterHost) { out.push(afterHost); afterHost = afterHost.nextElementSibling; }
  }
  return out;
}
function cancelDisclosureAnims(detail) {
  if (detail.__anims) {
    detail.__anims.forEach(function (a) { try { a.cancel(); } catch (e) {} });
    detail.__anims = null;
  }
}
DISCLOSURES.forEach(function (detail) {
  detail.addEventListener('toggle', function () {
    if (detail.open) { window.requestAnimationFrame(resizeCharts); }
  });
  var summary = detail.querySelector(':scope > summary');
  if (!summary) { return; }
  summary.addEventListener('click', function (e) {
    var body = detail.querySelector(':scope > .disclosure-body') || summary.nextElementSibling;
    if (!body || typeof body.animate !== 'function') { return; }
    e.preventDefault();
    cancelDisclosureAnims(detail);
    var reduced = reportReducedMotion();
    var dur = reduced ? 150 : (window.innerWidth <= 700 ? 380 : 260);
    var followers = followingBlocks(detail);
    if (!detail.open) {
      var before = followers.map(function (el) { return { el: el, top: el.getBoundingClientRect().top }; });
      detail.open = true;
      resizeCharts();
      var anims = [];
      if (reduced) {
        anims.push(body.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, easing: 'ease-out' }));
      } else {
        anims.push(body.animate([
          { opacity: 0, clipPath: 'inset(0 0 100% 0)', transform: 'translate3d(0,-6px,0)' },
          { opacity: 0.3, clipPath: 'inset(0 0 40% 0)', transform: 'translate3d(0,-2px,0)', offset: 0.45 },
          { opacity: 1, clipPath: 'inset(0 0 0 0)', transform: 'translate3d(0,0,0)' }
        ], { duration: dur, easing: REPORT_EASE }));
        before.forEach(function (item) {
          var dy = item.top - item.el.getBoundingClientRect().top;
          if (Math.abs(dy) > 0.5 && typeof item.el.animate === 'function') {
            anims.push(item.el.animate([
              { transform: 'translate3d(0,' + dy + 'px,0)' },
              { transform: 'translate3d(0,0,0)' }
            ], { duration: dur, easing: REPORT_EASE }));
          }
        });
      }
      detail.__anims = anims;
      var lead = anims[0];
      if (lead) { lead.onfinish = function () { if (detail.__anims === anims) { detail.__anims = null; } }; }
    } else {
      var h = body.getBoundingClientRect().height;
      var closeAnims = [];
      var closeDur = reduced ? 150 : Math.round(dur * 0.88);
      if (reduced) {
        closeAnims.push(body.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150, easing: 'ease-out' }));
      } else {
        closeAnims.push(body.animate([
          { opacity: 1, clipPath: 'inset(0 0 0 0)', transform: 'translate3d(0,0,0)' },
          { opacity: 0, clipPath: 'inset(0 0 100% 0)', transform: 'translate3d(0,-4px,0)' }
        ], { duration: closeDur, easing: REPORT_EASE }));
        if (h > 1) {
          followers.forEach(function (el) {
            if (typeof el.animate === 'function') {
              closeAnims.push(el.animate([
                { transform: 'translate3d(0,0,0)' },
                { transform: 'translate3d(0,' + (-h) + 'px,0)' }
              ], { duration: closeDur, easing: REPORT_EASE }));
            }
          });
        }
      }
      detail.__anims = closeAnims;
      var closeLead = closeAnims[0];
      if (closeLead) {
        closeLead.onfinish = function () {
          if (detail.__anims !== closeAnims) { return; }
          detail.__anims = null;
          detail.open = false;
        };
      } else {
        detail.open = false;
      }
    }
  });
});
var PRINT_DISCLOSURE_STATE = [];
var PRINT_PREV_THEME = null;
window.addEventListener('beforeprint', function () {
  DISCLOSURES.forEach(cancelDisclosureAnims);
  PRINT_PREV_THEME = document.documentElement.getAttribute('data-theme');
  if (PRINT_PREV_THEME === 'dark') { applyReportTheme('light', true); }
  PRINT_DISCLOSURE_STATE = DISCLOSURES.map(function (detail) { return detail.open; });
  DISCLOSURES.forEach(function (detail) { detail.open = true; });
  window.requestAnimationFrame(resizeCharts);
});
window.addEventListener('afterprint', function () {
  if (PRINT_PREV_THEME === 'dark') { applyReportTheme('dark', true); }
  DISCLOSURES.forEach(function (detail, index) { detail.open = PRINT_DISCLOSURE_STATE[index]; });
  window.requestAnimationFrame(resizeCharts);
});
</script>
</body>
</html>
"""

COMPARISON_SECTION = """<section>
  <h2><span class="no">02</span>版本对比</h2>
  <div class="table-scroll" role="region" aria-label="回测版本明细" tabindex="0"><table>__ROWS__</table></div>
  <div class="src" style="margin-top:10px">__GATENOTE__</div>
</section>"""


def js_json(value):
    """JSON for embedding inside <script>.

    `</script>` inside any string — a label, a backtest id — closes the block
    early: `var DATA = {…` is left unterminated and EVERY chart silently
    disappears. U+2028/2029 are line terminators to a JS parser and break the
    same way while looking like ordinary whitespace in an editor. Labels come
    from whoever ran the script, so this is an accident waiting, not an attack.
    """
    return (json.dumps(value, ensure_ascii=False)
            .replace("<", "\\u003c")
            # 这两个字符在编辑器里看着就是空白，直接写字面量太容易被工具吃掉。
            .replace(chr(0x2028), "\\u2028")
            .replace(chr(0x2029), "\\u2029"))


TOKEN_RE = re.compile(r"__[A-Z0-9]+__")


def substitute(template, table):
    """One pass over the template, so a value can never contain another token.

    Sequential str.replace() let a label reading "改进版 __ECHARTS__ 对照" pull
    662 KB of ECharts into a table cell — the report went from 944 KB to 4.0 MB.
    A single pass also catches a template token nobody supplied, instead of
    shipping the literal `__FOO__` into the page.
    """
    missing = []

    def swap(match):
        token = match.group(0)
        if token not in table:
            missing.append(token)
            return token
        return table[token]

    out = TOKEN_RE.sub(swap, template)
    if missing:
        die("模板里有未提供的占位符：%s" % "、".join(sorted(set(missing))))
    return out
