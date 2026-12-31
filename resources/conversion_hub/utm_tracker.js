/* Drop-in 30-day UTM & Partner Referral attribution script for the Conversion Hub (yourdomain.com). */

(function () {
  var COOKIE_NAME = "gtm_attrib";
  var STORAGE_KEY = "gtm_attrib_v1";
  var MAX_DAYS = 30;
  var TRACKED_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_pillar", "utm_content", "partner"];

  function readParams() {
    var params = new URLSearchParams(window.location.search);
    var found = {};
    var hasAny = false;
    TRACKED_KEYS.forEach(function (key) {
      var val = params.get(key);
      if (val) {
        found[key] = val.trim();
        hasAny = true;
      }
    });
    return hasAny ? found : null;
  }

  function saveAttribution(data) {
    var payload = JSON.stringify(data);
    try {
      localStorage.setItem(STORAGE_KEY, payload);
    } catch (_) {}
    var expires = new Date(Date.now() + MAX_DAYS * 86400 * 1000).toUTCString();
    document.cookie = COOKIE_NAME + "=" + encodeURIComponent(payload) + "; expires=" + expires + "; path=/; SameSite=Lax";
  }

  function loadAttribution() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch (_) {}
    var match = document.cookie.match(new RegExp("(?:^|; )" + COOKIE_NAME + "=([^;]*)"));
    if (match && match[1]) {
      try {
        return JSON.parse(decodeURIComponent(match[1]));
      } catch (_) {}
    }
    return {};
  }

  function applyToFormsAndCal(attrib) {
    if (!attrib || Object.keys(attrib).length === 0) return;
    // Populate matching hidden form inputs automatically
    Object.keys(attrib).forEach(function (key) {
      document.querySelectorAll('input[name="' + key + '"]').forEach(function (el) {
        el.value = attrib[key];
      });
    });
    // Append attribution query params to Cal.com booking links/iframes
    document.querySelectorAll('a[data-cal-link], iframe[data-cal-embed]').forEach(function (node) {
      try {
        var url = new URL(node.getAttribute("href") || node.getAttribute("src") || "", window.location.origin);
        Object.keys(attrib).forEach(function (key) {
          if (!url.searchParams.has(key)) url.searchParams.set(key, attrib[key]);
        });
        if (node.tagName === "A") node.setAttribute("href", url.toString());
        if (node.tagName === "IFRAME") node.setAttribute("src", url.toString());
      } catch (_) {}
    });
  }

  var fresh = readParams();
  if (fresh) saveAttribution(fresh);
  var active = fresh || loadAttribution();
  window.__GTM_ATTRIBUTION__ = active;
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      applyToFormsAndCal(active);
    });
  } else {
    applyToFormsAndCal(active);
  }
})();
