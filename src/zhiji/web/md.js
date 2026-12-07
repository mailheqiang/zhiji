/* 知己 Zhiji - tiny, safe Markdown renderer shared by the chat page and the workbench.
   Everything is HTML-escaped first, then formatted; links are limited to http(s). */
"use strict";
function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function inline(s) {
  return s.split(/(`[^`]+`)/g).map(part => {
    if (/^`[^`]+`$/.test(part)) return "<code>" + part.slice(1, -1) + "</code>";
    return part
      .replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, a, b) => b || a)
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
      .replace(/~~([^~]+)~~/g, "<del>$1</del>");
  }).join("");
}
function md(src) {
  const lines = esc(src || "").replace(/\r/g, "").split("\n");
  const out = []; let i = 0;
  const isTable = (l) => /^\s*\|.*\|\s*$/.test(l);
  while (i < lines.length) {
    let l = lines[i];
    if (/^\s*```/.test(l)) {                                   // fenced code
      const buf = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) buf.push(lines[i++]);
      i++; out.push("<pre><code>" + buf.join("\n") + "</code></pre>"); continue;
    }
    if (/^---\s*$/.test(l) && i === 0) {                       // frontmatter
      i++; while (i < lines.length && !/^---\s*$/.test(lines[i])) i++; i++; continue;
    }
    let m;
    if ((m = l.match(/^(#{1,6})\s+(.*)$/))) { const n = Math.min(m[1].length + 1, 4); out.push(`<h${n}>${inline(m[2])}</h${n}>`); i++; continue; }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^\s*&gt;/.test(l)) {
      const buf = []; while (i < lines.length && /^\s*&gt;/.test(lines[i])) buf.push(lines[i++].replace(/^\s*&gt;\s?/, ""));
      out.push("<blockquote>" + md_unescaped(buf.join("\n")) + "</blockquote>"); continue;
    }
    if (isTable(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const row = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map(c => inline(c.trim()));
      const head = row(l); i += 2; const body = [];
      while (i < lines.length && isTable(lines[i])) body.push(row(lines[i++]));
      out.push("<table><thead><tr>" + head.map(c => `<th>${c}</th>`).join("") + "</tr></thead><tbody>" +
        body.map(r => "<tr>" + r.map(c => `<td>${c}</td>`).join("") + "</tr>").join("") + "</tbody></table>");
      continue;
    }
    if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
      const ordered = /^\s*\d+[.)]\s+/.test(l);
      const start = ordered ? parseInt(l.trim(), 10) : 1;
      const ITEM = /^\s*([-*+]|\d+[.)])\s+/, items = [];
      const base = l.match(/^\s*/)[0].length;
      while (i < lines.length) {
        const cur = lines[i];
        const depth = cur.match(/^\s*/)[0].length;
        if (ITEM.test(cur) && depth > base && items.length) {
          // nested item: stays inside its parent as an indented bullet line (never renumbered)
          items[items.length - 1].text += '<br><span class="md-sub">• </span>' + cur.replace(ITEM, "");
        } else if (ITEM.test(cur)) {
          items.push({ depth, text: cur.replace(ITEM, "") });
        } else if (/^\s{2,}\S/.test(cur) && items.length) {
          items[items.length - 1].text += "<br>" + cur.trim();    // continuation line
        } else if (!cur.trim()) {
          // A blank line does not end the list if the list continues right after it.
          let k = i + 1; while (k < lines.length && !lines[k].trim()) k++;
          if (k < lines.length && (ITEM.test(lines[k]) || /^\s{2,}\S/.test(lines[k]))) { i = k; continue; }
          break;
        } else break;
        i++;
      }
      const open = ordered ? `<ol${start > 1 ? ` start="${start}"` : ""}>` : "<ul>";
      out.push(open + items.map(it => `<li>${inline(it.text)}</li>`).join("") + (ordered ? "</ol>" : "</ul>"));
      continue;
    }
    if (!l.trim()) { i++; continue; }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*```|\s*&gt;|\s*([-*+]|\d+[.)])\s+)/.test(lines[i]) && !isTable(lines[i])) buf.push(lines[i++]);
    if (!buf.length) { buf.push(lines[i++]); }
    out.push("<p>" + buf.map(inline).join("<br>") + "</p>");
  }
  return out.join("\n");
}
// blockquote content is already escaped: render without escaping twice
function md_unescaped(s) {
  const unesc = s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
  return md(unesc);
}

