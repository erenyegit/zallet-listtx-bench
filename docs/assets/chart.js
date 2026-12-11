/* Before/after chart for the selected case. Data: assets/data.js, generated from the recorded results.
   No network requests, no storage. */
(function () {
  "use strict";
  var D = window.ZLB_DATA;
  var host = document.getElementById("chart");
  var summary = document.getElementById("chart-summary");
  var body = document.getElementById("rounds-body");
  if (!D || !host) { return; }

  var ROWS = [
    { key: "unpatched", label: "Unpatched", sub: "main 7a6ac77", cls: "bar-unpatched" },
    { key: "patched", label: "Patched", sub: "PR #1009, bb792aa", cls: "bar-patched" }
  ];

  function fmtS(v) { return (v >= 0.5 ? v.toFixed(2) : v.toFixed(3)) + " s"; }
  function fmtR(r) { return (r >= 20 ? String(Math.round(r)) : r.toFixed(1)) + "×"; }
  function selected(name, dflt) {
    var el = document.querySelector('input[name="' + name + '"]:checked');
    return el ? el.value : dflt;
  }
  function niceStep(max, target) {
    var raw = max / target, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
  }
  function tickLabel(v) {
    if (v === 0) { return "0"; }
    return String(parseFloat(v.toPrecision(3))) + " s";
  }

  function render() {
    var tierKey = selected("tier", "r2000"), callKey = selected("call", "all"), scale = selected("scale", "linear");
    var tier = D.tiers[tierKey], c = tier.cases[callKey];
    var W = Math.max(300, Math.floor(host.clientWidth));
    var narrow = W < 520;
    var padL = 6, padR = narrow ? 66 : 84, plotW = W - padL - padR;
    var rowH = 72, top = 4, axisGap = 8, axisH = 46;
    var axisY = top + rowH * ROWS.length + axisGap;
    var H = axisY + axisH;
    var all = c.unpatched.concat(c.patched);
    var maxV = Math.max.apply(null, all), minV = Math.min.apply(null, all);
    var x, ticks = [], axisTitle;

    if (scale === "log") {
      var l0 = Math.floor(Math.log10(minV)), l1 = Math.ceil(Math.log10(maxV));
      if (l1 === l0) { l1 += 1; }
      x = function (v) { return padL + (Math.log10(v) - l0) / (l1 - l0) * plotW; };
      for (var e = l0; e <= l1; e++) { ticks.push(Math.pow(10, e)); }
      axisTitle = narrow ? "Seconds per call — log scale, 10× per gridline" :
        "Seconds per call — logarithmic scale (each gridline is 10× the previous)";
    } else {
      var step = niceStep(maxV, narrow ? 4 : 6), n = Math.ceil(maxV / step - 1e-9), topV = n * step;
      x = function (v) { return padL + v / topV * plotW; };
      for (var i = 0; i <= n; i++) { ticks.push(parseFloat((i * step).toPrecision(10))); }
      axisTitle = "Seconds per call — linear scale from 0";
    }

    var med = { unpatched: c.unpatched_median, patched: c.patched_median };
    var s = [];
    var title = tier.label + ", " + c.label + ": median " + fmtS(med.unpatched) + " unpatched vs " +
      fmtS(med.patched) + " patched (9 rounds each); paired speedup " + fmtR(c.paired_ratio_median) +
      " (median of 9 per-round ratios).";
    s.push('<svg viewBox="0 0 ' + W + " " + H + '" width="' + W + '" height="' + H + '" role="img" aria-labelledby="chart-svg-title">');
    s.push('<title id="chart-svg-title">' + title.replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</title>");
    ticks.forEach(function (t) {
      var tx = x(t).toFixed(1);
      s.push('<line class="grid" x1="' + tx + '" x2="' + tx + '" y1="' + top + '" y2="' + axisY + '"></line>');
    });
    ROWS.forEach(function (r, idx) {
      var y0 = top + idx * rowH, barY = y0 + 30, barH = 18, cy = barY + barH / 2;
      var vals = c[r.key], m = med[r.key];
      s.push('<text class="row-label" x="' + padL + '" y="' + (y0 + 17) + '">' + r.label +
        ' <tspan class="row-sub">' + r.sub + "</tspan></text>");
      if (scale !== "log") {
        s.push('<rect class="' + r.cls + '" x="' + padL + '" y="' + barY + '" width="' + Math.max(2, x(m) - padL).toFixed(1) + '" height="' + barH + '" rx="2"></rect>');
      }
      s.push('<circle class="ring" cx="' + x(vals[0]).toFixed(1) + '" cy="' + cy + '" r="6.5"></circle>');
      for (var k = 1; k < vals.length; k++) {
        s.push('<circle class="dot" cx="' + x(vals[k]).toFixed(1) + '" cy="' + cy + '" r="4"></circle>');
      }
      if (scale === "log") {
        // drawn after the dots so the median stays visible where they cluster
        s.push('<rect class="' + r.cls + ' median-mark" x="' + (x(m) - 2).toFixed(1) + '" y="' + (barY - 8) + '" width="4" height="' + (barH + 16) + '" rx="1"></rect>');
      }
      var lx = Math.max(x(m), x(Math.max.apply(null, vals))) + 10;
      s.push('<text class="value" x="' + lx.toFixed(1) + '" y="' + (cy + 5) + '">' + fmtS(m) + "</text>");
    });
    s.push('<line class="axis" x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + axisY + '" y2="' + axisY + '"></line>');
    ticks.forEach(function (t, i) {
      var anchor = i === 0 ? "start" : (i === ticks.length - 1 ? "end" : "middle");
      s.push('<text x="' + x(t).toFixed(1) + '" y="' + (axisY + 17) + '" text-anchor="' + anchor + '">' + tickLabel(t) + "</text>");
    });
    s.push('<text class="axis-title" x="' + padL + '" y="' + (axisY + 38) + '">' + axisTitle + "</text>");
    s.push("</svg>");
    host.innerHTML = s.join("");
    if (summary) { summary.textContent = title; }

    if (body) {
      var rows = [];
      for (var j = 0; j < c.unpatched.length; j++) {
        var u = c.unpatched[j], p = c.patched[j];
        rows.push("<tr" + (j === 0 ? ' class="excluded"' : "") + "><td>" + (j + 1) + "</td><td>" +
          (c.unpatched_first[j] ? "Unpatched" : "Patched") + '</td><td class="num">' + u.toFixed(4) +
          '</td><td class="num">' + p.toFixed(4) + '</td><td class="num">' + (u / p).toFixed(1) + "×</td><td>" +
          (j === 0 ? "No (round 1)" : "Yes") + "</td></tr>");
      }
      rows.push('<tr><th scope="row" colspan="2">Median, rounds 2–10</th><td class="num">' + med.unpatched.toFixed(4) +
        '</td><td class="num">' + med.patched.toFixed(4) + '</td><td class="num">' + c.paired_ratio_median.toFixed(1) +
        "× paired</td><td></td></tr>");
      body.innerHTML = rows.join("");
    }
  }

  Array.prototype.forEach.call(document.querySelectorAll('.controls input[type="radio"]'), function (el) {
    el.addEventListener("change", render);
  });
  var pending = false;
  window.addEventListener("resize", function () {
    if (pending) { return; }
    pending = true;
    window.requestAnimationFrame(function () { pending = false; render(); });
  });
  render();
}());
