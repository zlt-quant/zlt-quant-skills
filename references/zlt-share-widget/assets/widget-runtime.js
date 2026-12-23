var ZLT_WORDMARK_DATA_URI = "__ZLT_WORDMARK_DATA_URI__";
var ZLT_GLYPH_DATA_URI = "__ZLT_GLYPH_DATA_URI__";

var ZLT = (function () {
  var toastTimer = null;

  function toText(v) { return v === null || v === undefined ? "" : String(v); }

  function safeHttpsUrl(raw) {
    var s = toText(raw).trim();
    if (!s) return "";
    try {
      var u = new URL(s);
      if (u.protocol !== "https:") return "";
      if (!u.hostname || u.hostname === "localhost" || u.hostname === "127.0.0.1") return "";
      return u.href;
    } catch (_e) { return ""; }
  }

  function parsePlainNumeric(v) {
    if (typeof v === "number" && isFinite(v)) return v;
    if (typeof v !== "string") return null;
    var s = v.trim();
    if (!/^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$/.test(s) && !/^[+-]?\d{6,}(?:\.\d+)?$/.test(s)) return null;
    var n = Number(s.replace(/,/g, ""));
    return isFinite(n) ? n : null;
  }

  function parseNumeric(v) {
    if (typeof v === "number" && isFinite(v)) return v;
    if (typeof v !== "string") return null;
    var s = v.trim().replace(/,/g, "");
    if (!/^[+-]?\d+(?:\.\d+)?$/.test(s)) return null;
    var n = Number(s);
    return isFinite(n) ? n : null;
  }

  function formatCompactZh(n, decimals) {
    var d = typeof decimals === "number" ? decimals : 2;
    var abs = Math.abs(n);
    if (abs >= 1e12) return (n / 1e12).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) + "万亿";
    if (abs >= 1e8) return (n / 1e8).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) + "亿";
    if (abs >= 1e5) return (n / 1e4).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) + "万";
    return n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function humanizeDisplayVal(v, mode) {
    if (v === null || v === undefined || v === "") return "—";
    var parsed = parsePlainNumeric(v);
    if (parsed !== null) {
      if (mode === "raw") return parsed.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
      if (mode === "num4") return Math.abs(parsed) >= 1e5 ? formatCompactZh(parsed, 2) : parsed.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
      if (mode === "int") return Math.abs(parsed) >= 1e5 ? formatCompactZh(parsed, 2) : Math.round(parsed).toLocaleString("en-US");
      if (mode === "compact" || mode === "amount" || Math.abs(parsed) >= 1e5) return formatCompactZh(parsed, 2);
      return parsed.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    return toText(v);
  }

  function showToast(msg) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("is-show");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("is-show"); }, 1800);
  }

  function fallbackCopy(text, okMsg) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); showToast(okMsg); } catch (_e) { showToast("请长按手动复制"); }
    document.body.removeChild(ta);
  }

  function copyText(text, okMsg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { showToast(okMsg); }).catch(function () { fallbackCopy(text, okMsg); });
    } else {
      fallbackCopy(text, okMsg);
    }
  }

  function extractSchemeFromRules(rules) {
    var found = null;
    if (!rules) return null;
    for (var i = 0; i < rules.length; i++) {
      var rule = rules[i];
      if (!rule) continue;
      var selector = typeof rule.selectorText === "string" ? rule.selectorText.trim() : "";
      if (selector === ":root" && rule.style) {
        var raw = typeof rule.style.getPropertyValue === "function"
          ? rule.style.getPropertyValue("color-scheme")
          : rule.style.colorScheme;
        var val = String(raw || "").trim().toLowerCase();
        if (val === "light" || val === "dark") found = val;
      } else if (rule.cssRules && (rule.conditionText || (rule.media && rule.media.mediaText))) {
        var mediaText = String(rule.conditionText || (rule.media && rule.media.mediaText) || "").trim();
        if (mediaText && typeof window !== "undefined" && typeof window.matchMedia === "function") {
          try {
            if (window.matchMedia(mediaText).matches) {
              var nested = extractSchemeFromRules(rule.cssRules);
              if (nested) found = nested;
            }
          } catch (_e) {}
        }
      }
    }
    return found;
  }

  function readT3InitialTheme(styleEl) {
    if (!styleEl || String(styleEl.tagName || "").toUpperCase() !== "STYLE") return null;
    if (styleEl.sheet) {
      try {
        var sheetTheme = extractSchemeFromRules(styleEl.sheet.cssRules);
        if (sheetTheme) return sheetTheme;
      } catch (_e) {}
    }
    var css = String(styleEl.textContent || "");
    if (css.indexOf("@media (prefers-color-scheme:") !== -1) return null;
    var match = /^\s*:root\{color-scheme:(light|dark);/.exec(css);
    return match ? match[1] : null;
  }

  function initChrome() {
    var docEl = document.documentElement;
    var t3Style = document.getElementById("t3-theme");
    var isT3Embed = Boolean(t3Style && String(t3Style.tagName || "").toUpperCase() === "STYLE");
    if (isT3Embed && docEl && docEl.dataset) {
      docEl.dataset.embed = "t3";
    }
    var initialT3Theme = readT3InitialTheme(t3Style);
    var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    if (docEl && docEl.dataset) {
      docEl.dataset.theme = initialT3Theme || (prefersDark ? "dark" : "light");
    }
    var toggle = document.getElementById("theme-toggle");
    if (toggle) {
      toggle.addEventListener("click", function () {
        if (!docEl || !docEl.dataset) return;
        docEl.dataset.theme = docEl.dataset.theme === "dark" ? "light" : "dark";
      });
    }
    if (window.addEventListener) {
      window.addEventListener("message", function (event) {
        if (!event || !docEl || !docEl.dataset) return;
        var parentWin = window.parent;
        var fromParent = Boolean(parentWin && parentWin !== window && event.source === parentWin);
        var fromT3Self = Boolean(isT3Embed && (!parentWin || parentWin === window) && event.source === window);
        if (!fromParent && !fromT3Self) return;
        var d = event.data;
        if (!d || d.jsonrpc !== "2.0" || d.method !== "ui/notifications/host-context-changed") return;
        var nextTheme = d.params && d.params.theme;
        if (nextTheme === "light" || nextTheme === "dark") {
          docEl.dataset.theme = nextTheme;
        }
      });
      if (document && typeof document.querySelectorAll === "function") {
        var printAccState = null;
        window.addEventListener("beforeprint", function () {
          var accs = Array.prototype.slice.call(document.querySelectorAll("details.acc"));
          printAccState = accs.map(function (el) { return { el: el, open: Boolean(el.open) }; });
          accs.forEach(function (el) { el.open = true; });
        });
        window.addEventListener("afterprint", function () {
          if (!printAccState) return;
          printAccState.forEach(function (item) { item.el.open = item.open; });
          printAccState = null;
        });
      }
    }
    var wm = document.getElementById("el-wordmark");
    if (wm) wm.src = ZLT_WORDMARK_DATA_URI;
    var gl = document.getElementById("el-glyph");
    if (gl) gl.src = ZLT_GLYPH_DATA_URI;
    var copyBtn = document.getElementById("el-copy-prompt");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        var pre = document.getElementById("el-clone-prompt");
        if (pre) copyText(pre.textContent, "已复制复刻提示词");
      });
    }
    try {
      return JSON.parse(document.getElementById("widget-data").textContent || "{}");
    } catch (_e) {
      var titleEl = document.getElementById("el-title");
      if (titleEl) titleEl.textContent = "数据解析失败";
      return null;
    }
  }

  function renderLiveBar(data, opts) {
    var bar = document.getElementById("el-live-bar");
    if (!bar) return;
    var rf = data && data.refresh;
    if (!rf || rf.mode !== "live") {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    var dot = document.getElementById("el-live-dot");
    var isHealthy = rf.status === "active" || rf.status === "fresh" || rf.status === "scheduled";
    dot.className = "live-dot" + (isHealthy ? " is-active" : (rf.status === "degraded" || rf.status === "revoked" ? " is-warn" : ""));
    var label = toText(rf.statusLabel || (opts && opts.fallbackLabel) || "定时自动更新");
    if (opts && opts.appendTimestamp) {
      var tsText = toText(data.timestamp).trim();
      if (label.indexOf("上次") === -1 && tsText && tsText.length <= 24 && !rf.revoked) {
        label = label + " · " + tsText;
      }
    }
    var textEl = document.getElementById("el-live-text");
    textEl.textContent = label;
    textEl.title = label;
    var btn = document.getElementById("el-live-refresh");
    if (btn) btn.hidden = Boolean(rf.revoked);
  }

  function renderDisclosures(disclosures, extraVersion) {
    var sec = document.getElementById("sec-disclosures");
    var discWrap = document.getElementById("el-disclosures");
    if (!sec || !discWrap) return;
    var openTitles = {};
    Array.prototype.forEach.call(discWrap.querySelectorAll("details.acc"), function (el) {
      if (el.open) {
        var s = el.querySelector("summary");
        if (s && s.textContent) openTitles[s.textContent] = true;
      }
    });
    discWrap.replaceChildren();
    var list = Array.isArray(disclosures) ? disclosures.slice() : [];
    var ver = toText(extraVersion).trim();
    if (ver) {
      var hasVer = list.some(function (d) {
        return Array.isArray(d.items) && d.items.some(function (it) { return toText(it).indexOf(ver) !== -1; });
      });
      if (!hasVer) list.push({ title: "数据版本溯源", items: ["数据版本：" + ver] });
    }
    if (!list.length) {
      sec.hidden = true;
      return;
    }
    sec.hidden = false;
    list.forEach(function (d) {
      var det = document.createElement("details");
      det.className = "acc";
      var sum = document.createElement("summary");
      sum.textContent = toText(d.title);
      if (openTitles[sum.textContent]) det.open = true;
      var body = document.createElement("div");
      body.className = "acc-body";
      var ul = document.createElement("ul");
      ul.className = "acc-list";
      (Array.isArray(d.items) ? d.items : []).forEach(function (it) {
        var li = document.createElement("li");
        li.textContent = toText(it);
        ul.appendChild(li);
      });
      body.appendChild(ul);
      det.append(sum, body);
      discWrap.appendChild(det);
    });
  }

  function renderFooterAndClone(data, defaults) {
    var d = defaults || {};
    var disc = document.getElementById("el-disclaimer");
    if (disc) {
      disc.textContent = toText(data.disclaimer || d.disclaimer || "本页面由创作者基于智量通量化数据自主生成，仅供客观数据与可视化展示，不构成任何投资建议、收益承诺或买卖依据。");
    }
    var clone = data.clone || {};
    var pre = document.getElementById("el-clone-prompt");
    if (pre) pre.textContent = toText(clone.prompt) || d.prompt || "请使用智量通量化数据复刻本互动网页。";
    var link = document.getElementById("el-agent-link");
    if (link) link.href = safeHttpsUrl(clone.agentUrl) || "https://www.zltkj.site";
    var ft = document.getElementById("el-footer-text");
    if (ft) ft.textContent = toText(data.footerText || "智量通量化数据");
  }

  function markReady() {
    document.documentElement.setAttribute("data-widget-ready", "1");
    document.documentElement.setAttribute(
      "data-overflow-px",
      String(Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth))
    );
  }

  function initLiveRefresh(opts) {
    var getData = opts.getData;
    var onSnapshot = opts.onSnapshot;
    var syncedToast = opts.syncedToast || "已同步最新快照";
    var pollTimer = null;
    var fetchingLive = false;
    var stoppedPermanently = false;

    function buildSnapshotUrl(force) {
      var cur = getData();
      var rf = cur && cur.refresh;
      var rawEndpoint = rf && typeof rf.endpoint === "string" ? rf.endpoint.trim() : "";
      if (!rawEndpoint || /[\\\x00-\x20]/.test(rawEndpoint) || rawEndpoint.indexOf("//") === 0) return "";
      if (rawEndpoint.charAt(0) !== "/" && rawEndpoint.indexOf("./") !== 0) return "";
      try {
        var resolved = new URL(rawEndpoint, window.location.href);
        if (resolved.origin !== window.location.origin) return "";
        if (resolved.protocol !== "https:" && resolved.protocol !== "http:") return "";
        resolved.hash = "";
        if (force) resolved.searchParams.set("force", "1");
        return resolved.pathname + resolved.search;
      } catch (_e) {
        return "";
      }
    }

    function scheduleNextLivePoll() {
      if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
      if (stoppedPermanently) return;
      var cur = getData();
      var rf = cur && cur.refresh;
      if (!rf || rf.mode !== "live" || rf.revoked) return;
      if (document.visibilityState === "hidden") return;
      var pollSec = Number(rf.clientPollSec);
      if (!isFinite(pollSec) || pollSec <= 0) return;
      var baseSec = Math.max(30, pollSec);
      var effectiveSec = rf.status === "closed" ? Math.max(300, baseSec) : baseSec;
      pollTimer = setTimeout(function () { fetchLiveSnapshot(false); }, effectiveSec * 1000);
    }

    function stopLiveRefresh(statusCode, force) {
      stoppedPermanently = true;
      if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
      var cur = getData();
      if (cur && typeof cur === "object") {
        var nextRf = cur.refresh && typeof cur.refresh === "object" ? cur.refresh : {};
        nextRf.mode = "live";
        nextRf.revoked = true;
        nextRf.status = "revoked";
        nextRf.statusLabel = statusCode === 410
          ? "该分享已撤销或过期，已停止自动刷新"
          : "已停止自动刷新";
        cur.refresh = nextRf;
        renderLiveBar(cur);
      }
      if (force) {
        showToast(statusCode === 410 ? "该分享已撤销或过期，已停止自动更新" : "该分享已停止自动更新");
      }
    }

    function fetchLiveSnapshot(force) {
      if (fetchingLive || stoppedPermanently || !window.fetch) return;
      if (window.location && window.location.protocol === "file:") return;
      var targetUrl = buildSnapshotUrl(force);
      if (!targetUrl) return;
      fetchingLive = true;
      var btn = document.getElementById("el-live-refresh");
      if (btn) btn.disabled = true;
      fetch(targetUrl, { credentials: "omit", cache: "no-store" })
        .then(function (resp) {
          if (resp.status === 410 || resp.status === 404 || resp.status === 400) {
            stopLiveRefresh(resp.status, force);
            return null;
          }
          if (!resp.ok) throw new Error("http_" + resp.status);
          return resp.json();
        })
        .then(function (fresh) {
          if (fresh && typeof fresh === "object" && !Array.isArray(fresh) && fresh.refresh && typeof fresh.refresh === "object") {
            onSnapshot(fresh);
            if (fresh.refresh.revoked) {
              stoppedPermanently = true;
            }
            if (force) {
              if (fresh.refresh.revoked) {
                showToast("创作者已停止自动更新，当前展示历史快照");
              } else if (fresh.refresh.status === "degraded") {
                showToast("上游暂时繁忙，展示最近缓存快照");
              } else if (fresh.refresh.refreshed === true) {
                showToast(syncedToast);
              } else {
                showToast("当前处于休市或冷却期，展示最近缓存快照");
              }
            }
          }
        })
        .catch(function () {
          if (force) showToast("刷新失败，当前保留缓存快照");
        })
        .finally(function () {
          fetchingLive = false;
          if (btn) btn.disabled = false;
          if (!stoppedPermanently) scheduleNextLivePoll();
        });
    }

    var initData = getData();
    if (initData && initData.refresh && initData.refresh.mode === "live") {
      var btn = document.getElementById("el-live-refresh");
      if (btn) btn.addEventListener("click", function () { fetchLiveSnapshot(true); });
      document.addEventListener("visibilitychange", function () {
        if (stoppedPermanently) return;
        var cur = getData();
        var rf = cur && cur.refresh;
        if (document.visibilityState === "visible") {
          if (rf && !rf.revoked) fetchLiveSnapshot(false);
        } else if (pollTimer) {
          clearTimeout(pollTimer);
          pollTimer = null;
        }
      });
      fetchLiveSnapshot(false);
    }
  }

  return {
    toText: toText,
    safeHttpsUrl: safeHttpsUrl,
    parsePlainNumeric: parsePlainNumeric,
    parseNumeric: parseNumeric,
    formatCompactZh: formatCompactZh,
    humanizeDisplayVal: humanizeDisplayVal,
    showToast: showToast,
    copyText: copyText,
    initChrome: initChrome,
    renderLiveBar: renderLiveBar,
    renderDisclosures: renderDisclosures,
    renderFooterAndClone: renderFooterAndClone,
    markReady: markReady,
    initLiveRefresh: initLiveRefresh
  };
})();
