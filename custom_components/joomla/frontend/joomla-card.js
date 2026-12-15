/* The Joomla card of Home Assistant's joomla integration: the site as a visitor sees it, inside a dashboard.
 *
 *   type: custom:joomla-card
 *   site: ...            # optional: a config entry ID or title, when there are several Joomla sites
 *   access: registered   # which articles: registered (Public and Registered, as a signed-in member sees them),
 *                        # public (as a visitor who is not signed in) or all
 *   per_page: 10         # articles on a page before "More articles"
 *   header: true         # false: no logo, tagline or menu (the articles only)
 *
 * Like the site's own template (Joomla's Cassiopeia): its header with the logo and tagline, a menu of the categories,
 * the articles as a blog (featured ones on Home), each one's page with its full text, and the footer. The colours,
 * logo and tagline are the site's own, read from its home page.
 *
 * The page's address can open it elsewhere: ?joomla_article=12 opens an article, ?joomla_category=8 a category.
 *
 * Its data comes from the integration over the websocket (joomla/site), when it opens and again when the site's
 * Content event entity changes (an article added or changed). The articles' HTML is cleaned before it is shown: only
 * text, formatting, lists, tables, links and pictures are kept; scripts, frames, forms, styles and event attributes
 * are dropped, and links open in a new tab.
 *
 * Plain JavaScript, no build step and no library: one custom element with a shadow root.
 *
 * Copyright (c) 2026 Cassar & Son Industries L.L.C.
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

const ACCESS = { public: [1, 5], registered: [1, 2], all: null };

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// ------------------------------------------------------------------ article HTML, cleaned

const KEEP = new Set([
  "a", "abbr", "b", "blockquote", "br", "caption", "cite", "code", "dd", "del", "div", "dl", "dt", "em", "figcaption",
  "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "ins", "kbd", "li", "mark", "ol", "p", "pre", "q",
  "s", "small", "span", "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u", "ul",
]);
// Dropped with everything in them.
const DROP = new Set([
  "script", "style", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "input", "button", "select",
  "textarea", "option", "noscript", "template", "svg", "math", "link", "meta", "base", "head", "title", "video",
  "audio", "source", "track", "canvas", "dialog", "portal",
]);
const ATTRS = { a: ["href", "title"], img: ["src", "alt", "title", "width", "height"], td: ["colspan", "rowspan"],
  th: ["colspan", "rowspan", "scope"], ol: ["start"], abbr: ["title"], q: ["cite"], blockquote: ["cite"] };

/** An http(s) or mailto URL, made absolute against the site; null for anything else (javascript:, data:...). */
function safeUrl(value, base, mail) {
  const v = String(value || "").split("#joomlaImage")[0].trim();
  if (!v) return null;
  try {
    const u = new URL(v, base.endsWith("/") ? base : `${base}/`);
    if (u.protocol === "http:" || u.protocol === "https:" || (mail && u.protocol === "mailto:")) return u.href;
  } catch (e) { /* not a URL */ }
  return null;
}

/** A size attribute as the browser takes it: 24, "24px" (as editors write it) or, for a picture, "50%". Null for
 *  anything else. */
function sizeValue(raw, percent) {
  const m = /^\s*(\d{1,4})\s*(px|%)?\s*$/i.exec(String(raw));
  if (!m || (m[2] === "%" && !percent)) return null;
  return m[2] === "%" ? `${m[1]}%` : m[1];
}

/** A picture's width and height from its style (style="width: 24px"), the style itself being dropped. */
function styleSize(style) {
  const out = {};
  for (const [, name, value] of String(style || "").matchAll(/(?:^|;)\s*(width|height)\s*:\s*([^;]+)/gi)) {
    const v = sizeValue(value, true);
    if (v) out[name.toLowerCase()] = v;
  }
  return out;
}

/** The article's HTML as a fragment of safe nodes only. */
function cleanHtml(html, base) {
  const doc = new DOMParser().parseFromString(`<body>${html || ""}</body>`, "text/html");
  const out = document.createDocumentFragment();
  const walk = (src, dst) => {
    for (const node of [...src.childNodes]) {
      if (node.nodeType === Node.TEXT_NODE) { dst.append(node.data); continue; }
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      const tag = node.localName;
      if (DROP.has(tag)) continue;
      if (!KEEP.has(tag)) { walk(node, dst); continue; }   // an unknown wrapper: its content is kept
      const el = document.createElement(tag);
      for (const name of ATTRS[tag] || []) {
        const raw = node.getAttribute(name);
        if (raw == null) continue;
        if (name === "href" || name === "src" || name === "cite") {
          const url = safeUrl(raw, base, name === "href");
          if (url) el.setAttribute(name, url);
        } else if (name === "width" || name === "height") {
          const v = sizeValue(raw, tag === "img");
          if (v) el.setAttribute(name, v);
        } else if (["colspan", "rowspan", "start"].includes(name)) {
          if (/^\d{1,4}$/.test(raw)) el.setAttribute(name, raw);
        } else {
          el.setAttribute(name, raw.slice(0, 300));
        }
      }
      if (tag === "a") { el.setAttribute("target", "_blank"); el.setAttribute("rel", "noopener noreferrer"); }
      if (tag === "img") {
        el.setAttribute("loading", "lazy");
        el.setAttribute("referrerpolicy", "no-referrer");
        for (const [name, v] of Object.entries(styleSize(node.getAttribute("style")))) {
          if (!el.hasAttribute(name)) el.setAttribute(name, v);
        }
      }
      if (tag === "img" && !el.getAttribute("src")) continue;
      walk(node, el);
      dst.append(el);
    }
  };
  walk(doc.body, out);
  return out;
}

// ------------------------------------------------------------------ the card

class JoomlaCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._site = null;
    this._ui = { menu: null, category: null, article: null, shown: 0, q: "" };
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("input", (e) => this._input(e));
    this.shadowRoot.addEventListener("submit", (e) => e.preventDefault());
    this._onLocation = () => this._fromUrl();
  }

  setConfig(config) {
    const access = config.access || "registered";
    if (!(access in ACCESS)) throw new Error("access is one of registered, public, all");
    const per = Number(config.per_page ?? 10);
    if (!Number.isInteger(per) || per < 1 || per > 50) throw new Error("per_page is a number from 1 to 50");
    const changed = this._config && this._config.site !== config.site;
    this._config = { ...config, access, per_page: per };
    this._ui.shown = per;
    if (changed) { this._site = null; this._load(); }
    this._draw();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
    // The site's Content event changed (an article was added, changed, published...): read the site again.
    const id = this._site?.content_entity;
    const state = id ? hass.states[id]?.state : undefined;
    if (id && this._contentState !== undefined && state !== this._contentState) this._load(true);
    if (id) this._contentState = state;
  }

  connectedCallback() {
    window.addEventListener("location-changed", this._onLocation);
    this._fromUrl();
  }

  disconnectedCallback() {
    window.removeEventListener("location-changed", this._onLocation);
  }

  getCardSize() { return 12; }
  getGridOptions() { return { columns: "full" }; }
  static getStubConfig() { return { access: "registered", per_page: 10, header: true }; }
  static getConfigElement() { return document.createElement("joomla-card-editor"); }

  /** Opens the article or category the address names (see the top of this file). */
  _fromUrl() {
    const p = new URLSearchParams(window.location.search);
    const article = Number(p.get("joomla_article")) || null;
    const category = Number(p.get("joomla_category")) || null;
    if (!article && !category) return;
    if (window.location.search === this._urlSeen) return;
    this._urlSeen = window.location.search;
    this._ui = { ...this._ui, article, category: article ? this._ui.category : category, shown: this._config?.per_page || 10 };
    this._draw();
    this.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  async _load(refresh = false) {
    if (!this._hass || this._loading) return;
    this._loading = true;
    try {
      const msg = { type: "joomla/site", refresh };
      if (this._config?.site) msg.site = this._config.site;
      this._site = await this._hass.callWS(msg);
      this._error = null;
      const id = this._site.content_entity;
      this._contentState = id ? this._hass.states[id]?.state : undefined;
    } catch (err) {
      this._error = err.message || err.code || String(err);
    } finally {
      this._loading = false;
      this._draw();
    }
  }

  // ---------------------------------------------------------------- the data

  get _articles() {
    const levels = ACCESS[this._config?.access || "registered"];
    return (this._site?.articles || []).filter((a) => !levels || levels.includes(a.access));
  }

  /** The site's menu items the card's access level sees, in the site's order (none: the card makes its own menu
   *  of the categories). */
  get _menu() {
    const levels = ACCESS[this._config?.access || "registered"];
    return (this._site?.menu || []).filter((m) => !levels || levels.includes(m.access));
  }

  /** The menu item shown now: the one chosen, else the home page's (else the first that lists articles). */
  get _menuItem() {
    const menu = this._menu;
    return menu.find((m) => m.id === this._ui.menu)
      || menu.find((m) => m.home) || menu.find((m) => ["featured", "category", "all"].includes(m.kind)) || null;
  }

  /** The blog's list: what the menu item shows (Featured Articles: the featured ones, of its categories when it
   *  names some; with none featured, its namesake category's), a category its own; without a menu, Home shows the
   *  featured articles (all when none is). */
  _list() {
    let list = this._articles;
    const q = this._ui.q.trim().toLowerCase();
    if (q) {
      const text = (a) => `${a.title} ${a.intro} ${a.full}`.replace(/<[^>]*>/g, " ").toLowerCase();
      return list.filter((a) => text(a).includes(q));
    }
    if (this._ui.category) return list.filter((a) => a.catid === this._ui.category);
    const item = this._menuItem;
    if (item?.kind === "category") return list.filter((a) => a.catid === item.target);
    if (item?.kind === "all") return list;
    if (item?.kind === "featured") {
      const featured = list.filter((a) => a.featured && (!item.categories?.length || item.categories.includes(a.catid)));
      if (featured.length) return featured;
      // Nothing featured for it: the category of the same name (a "Home" item, a "Home" category), else nothing,
      // never every article.
      const name = item.title.trim().toLowerCase();
      const same = (this._site.categories || []).find((c) => c.title.trim().toLowerCase() === name);
      return same ? list.filter((a) => a.catid === same.id) : [];
    }
    const featured = list.filter((a) => a.featured);
    return featured.length ? featured : list;
  }

  _date(iso) {
    if (!iso) return "";
    const lang = this._hass?.locale?.language || navigator.language;
    return new Date(iso).toLocaleDateString(lang, { year: "numeric", month: "long", day: "numeric" });
  }

  // ---------------------------------------------------------------- events

  _click(e) {
    const el = e.target.closest("[data-go]");
    if (!el) return;
    e.preventDefault();
    const [what, id] = el.dataset.go.split(":");
    const n = Number(id) || null;
    if (what === "home") this._ui = { ...this._ui, menu: null, category: null, article: null, q: "", shown: this._config.per_page };
    else if (what === "category") this._ui = { ...this._ui, category: n, article: null, q: "", shown: this._config.per_page };
    else if (what === "menu") {
      const item = this._menu.find((m) => m.id === n);
      if (!item) return;
      if (item.kind === "link") { window.open(item.url, "_blank", "noopener,noreferrer"); return; }
      this._ui = { ...this._ui, menu: n, category: null, q: "", shown: this._config.per_page,
        article: item.kind === "article" ? item.target : null };
    }
    else if (what === "article") this._ui = { ...this._ui, article: n };
    else if (what === "back") this._ui = { ...this._ui, article: null };
    else if (what === "more") this._ui = { ...this._ui, shown: this._ui.shown + this._config.per_page };
    else if (what === "reload") { this._load(true); return; }
    this._draw();
    if (what !== "more") this.shadowRoot.querySelector(".site")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  _input(e) {
    if (e.target.name !== "q") return;
    this._ui = { ...this._ui, q: e.target.value, article: null, shown: this._config.per_page };
    this._draw(true);
  }

  // ---------------------------------------------------------------- drawing

  _vars() {
    const c = this._site?.colors || {};
    const v = (name, fallback) => c[name] || fallback;
    const primary = v("cassiopeia-color-primary", "#112855");
    return [
      `--j-header-bg:${v("headerbg", primary)}`,
      `--j-header-color:${v("headercolor", "#fff")}`,
      `--j-footer-bg:${v("footerbg", primary)}`,
      `--j-footer-color:${v("footercolor", "#fff")}`,
      `--j-bg:${v("body-bg", "#fff")}`,
      `--j-color:${v("body-color", "#22262a")}`,
      `--j-link:${v("link-color", v("cassiopeia-color-link", "#224faa"))}`,
      `--j-link-hover:${v("link-hover-color", v("cassiopeia-color-hover", "#424077"))}`,
      `--j-btn-bg:${v("btnbg", primary)}`,
      `--j-btn-color:${v("btncolor", "#fff")}`,
      `--j-btn-bg-hover:${v("btnbgh", v("cassiopeia-color-hover", "#424077"))}`,
      `--j-btn-color-hover:${v("btncolorh", "#fff")}`,
    ].join(";");
  }

  _draw(keepFocus = false) {
    const root = this.shadowRoot;
    const focus = keepFocus ? root.activeElement?.name : null;
    const caret = keepFocus ? root.activeElement?.selectionStart : null;
    if (!this._config) return;
    const s = this._site;
    let body;
    if (this._error && !s) {
      body = `<div class="note">Cannot show the Joomla site: ${esc(this._error)}</div>`;
    } else if (!s) {
      body = `<div class="note">Loading the site…</div>`;
    } else {
      const article = this._ui.article ? this._articles.find((a) => a.id === this._ui.article) : null;
      body = `${this._config.header === false ? "" : this._header(s)}
        <main class="main">${article ? this._page(article) : this._blog()}</main>
        <footer class="footer"><div>Copyright © ${new Date().getFullYear()} ${esc(s.title)}.</div>
          ${this._leftOut(s)}
          <div class="muted"><a href="${esc(s.url)}/" target="_blank" rel="noopener noreferrer">Open the site</a>
          · <a href="#" data-go="reload">Read it again</a></div></footer>`;
    }
    root.innerHTML = `<style>${CSS}</style><ha-card><div class="site" style="${this._vars()}">${body}</div></ha-card>`;
    // The articles' text: cleaned nodes, never HTML strings.
    for (const el of root.querySelectorAll("[data-html]")) {
      const a = this._articles.find((x) => x.id === Number(el.dataset.html));
      if (!a) continue;
      el.append(cleanHtml(el.dataset.part === "all" ? `${a.intro}${a.full}` : a.intro, s.url));
    }
    // A picture the browser cannot load (the site not reachable from it, or http on an https page): the logo
    // becomes the site's name, an article's picture goes away, never a broken image.
    const logo = root.querySelector(".logo");
    if (logo) logo.addEventListener("error", () => {
      const name = document.createElement("span");
      name.className = "brand-name";
      name.textContent = s.title;
      logo.replaceWith(name);
    }, { once: true });
    for (const img of root.querySelectorAll(".intro-image img, .full-image img, .text img")) {
      img.addEventListener("error", () => (img.closest("figure") || img).remove(), { once: true });
    }
    if (focus) {
      const el = root.querySelector(`[name="${focus}"]`);
      el?.focus();
      if (caret != null) el?.setSelectionRange?.(caret, caret);
    }
  }

  /** Why some published articles are not shown: scheduled, expired, in an unpublished category, or another
   *  access level than the card's. Nothing when all are shown. */
  _leftOut(s) {
    const lo = s.left_out || {};
    const access = (s.articles || []).length - this._articles.length;
    const parts = [
      lo.scheduled ? `${lo.scheduled} scheduled for later` : "",
      lo.expired ? `${lo.expired} expired` : "",
      lo.category ? `${lo.category} in an unpublished category` : "",
      access ? `${access} for another access level (card setting: access)` : "",
    ].filter(Boolean);
    const n = (lo.scheduled || 0) + (lo.expired || 0) + (lo.category || 0) + access;
    return n ? `<div class="muted left-out">${n} published article${n > 1 ? "s" : ""} not shown: ${esc(parts.join(", "))}.</div>` : "";
  }

  /** The menu's links: the site's own menu items when the card could read them (a sub-item marked with a dash, as
   *  Joomla's menus show them), else Home and the categories. */
  _menuLinks(item, cats) {
    const menu = this._menu;
    const plain = !this._ui.category && !this._ui.q;
    if (!menu.length) {
      return item("home", "Home", plain)
        + cats.map((c) => item(`category:${c.id}`, c.title, this._ui.category === c.id && !this._ui.q)).join("");
    }
    const current = this._menuItem;
    const top = Math.min(...menu.map((m) => m.level));
    return menu.map((m) => item(`menu:${m.id}`, `${m.level > top ? "– " : ""}${m.title}${m.kind === "link" ? " ↗" : ""}`,
      plain && current?.id === m.id)).join("");
  }

  _header(s) {
    const logo = s.logo?.src
      ? `<img class="logo" src="${esc(s.logo.src)}" alt="${esc(s.logo.alt || s.title)}" referrerpolicy="no-referrer">`
      : `<span class="brand-name">${esc(s.title)}</span>`;
    const used = new Set(this._articles.map((a) => a.catid));
    const cats = (s.categories || []).filter((c) => used.has(c.id));
    const item = (go, label, on) => `<a href="#" data-go="${go}" class="${on ? "active" : ""}">${esc(label)}</a>`;
    return `<header class="header">
      <div class="brand"><a href="#" data-go="home">${logo}</a>
        ${s.description ? `<div class="tagline">${esc(s.description)}</div>` : ""}</div>
      <nav class="menu">${this._menuLinks(item, cats)}
        <input class="search" name="q" type="search" placeholder="Search" value="${esc(this._ui.q)}" aria-label="Search the articles">
      </nav></header>`;
  }

  _info(a) {
    const rows = [
      a.author ? `<dd>Written by: ${esc(a.author)}</dd>` : "",
      a.category ? `<dd>Category: <a href="#" data-go="category:${a.catid}">${esc(a.category)}</a></dd>` : "",
      a.published ? `<dd>Published: ${esc(this._date(a.published))}</dd>` : "",
      `<dd>Hits: ${esc(a.hits)}</dd>`,
    ].join("");
    return `<dl class="info"><dt class="sr">Details</dt>${rows}</dl>`;
  }

  _blog() {
    const all = this._list();
    const list = all.slice(0, this._ui.shown);
    const cat = this._ui.category ? (this._site.categories || []).find((c) => c.id === this._ui.category) : null;
    const heading = this._ui.q ? `Search: ${this._ui.q}` : cat ? cat.title : this._menuItem?.title || "Home";
    if (!list.length) {
      return `<h1 class="page-title">${esc(heading)}</h1><div class="note">${this._ui.q ? "No article matches." : "No articles here yet."}</div>`;
    }
    const items = list.map((a) => {
      const img = a.image_intro
        ? `<figure class="intro-image"><img src="${esc(a.image_intro.src)}" alt="${esc(a.image_intro.alt)}" loading="lazy" referrerpolicy="no-referrer"></figure>` : "";
      const more = a.full ? `<p class="readmore"><a class="btn" href="#" data-go="article:${a.id}">Read more: ${esc(a.title)}</a></p>` : "";
      return `<article class="item${a.featured ? " featured" : ""}">
        ${img}<div class="item-body">
        <h2 class="item-title"><a href="#" data-go="article:${a.id}">${esc(a.title)}</a></h2>
        ${this._info(a)}
        <div class="text" data-html="${a.id}" data-part="intro"></div>
        ${more}</div></article>`;
    }).join("");
    const rest = all.length - list.length;
    return `<h1 class="page-title">${esc(heading)}</h1><div class="blog">${items}</div>
      ${rest > 0 ? `<p class="more"><a class="btn" href="#" data-go="more">More articles (${rest})</a></p>` : ""}`;
  }

  _page(a) {
    const img = a.image_full || a.image_intro;
    return `<p class="back"><a href="#" data-go="back">← Back</a></p>
      <article class="item-page">
        <h1 class="page-title">${esc(a.title)}</h1>
        ${this._info(a)}
        ${img ? `<figure class="full-image"><img src="${esc(img.src)}" alt="${esc(img.alt)}" referrerpolicy="no-referrer"></figure>` : ""}
        <div class="text" data-html="${a.id}" data-part="all"></div>
        <p class="muted"><a href="${esc(a.link)}" target="_blank" rel="noopener noreferrer">Open this article on the site ↗</a></p>
      </article>`;
  }
}

const CSS = `
  :host { display: block; }
  ha-card { display: block; overflow: hidden; }
  .site { background: var(--j-bg); color: var(--j-color); font-family: Roboto, "Segoe UI", system-ui, sans-serif;
    font-size: 1rem; line-height: 1.5; }
  .site a { color: var(--j-link); }
  .site a:hover { color: var(--j-link-hover); }
  .note { padding: 24px; color: var(--secondary-text-color, #666); }
  .header { background: var(--j-header-bg); color: var(--j-header-color); padding: 16px 24px 0; }
  .header a { color: var(--j-header-color); text-decoration: none; }
  .brand { padding-bottom: 12px; }
  .logo { max-height: 110px; max-width: 100%; display: block; }
  .brand-name { font-size: 1.75rem; font-weight: 700; }
  .tagline { margin-top: 6px; font-size: 0.95rem; }
  .menu { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 20px; padding: 8px 0 12px;
    border-top: 1px solid color-mix(in srgb, var(--j-header-color) 25%, transparent); }
  .menu a { padding: 4px 0; border-bottom: 2px solid transparent; }
  .menu a.active, .menu a:hover { border-bottom-color: currentColor; }
  .search { margin-left: auto; padding: 4px 10px; border-radius: 4px; border: 1px solid #ccc; font: inherit;
    font-size: 0.9rem; min-width: 140px; background: #fff; color: #222; }
  .main { padding: 16px 24px 24px; }
  .page-title { font-size: 1.9rem; font-weight: 700; margin: 0.2em 0 0.6em; line-height: 1.2; }
  .blog { display: grid; gap: 20px; }
  .item { border: 1px solid #dfe3e7; border-radius: 4px; background: #fff; color: #22262a; overflow: hidden; }
  .item a:not(.btn) { color: var(--j-link); }
  .item-body { padding: 16px 20px; }
  .item-title { font-size: 1.4rem; margin: 0 0 6px; line-height: 1.25; }
  .item-title a { text-decoration: none; }
  .intro-image img, .full-image img { display: block; width: 100%; max-height: 360px; object-fit: cover; }
  .full-image { margin: 0 0 16px; }
  figure { margin: 0; }
  .info { display: flex; flex-wrap: wrap; gap: 2px 16px; margin: 0 0 10px; font-size: 0.85rem; color: #555; }
  .info dd { margin: 0; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .text { overflow-wrap: anywhere; }
  .text img { max-width: 100%; height: auto; vertical-align: middle; }
  .text table { border-collapse: collapse; max-width: 100%; display: block; overflow-x: auto; }
  .text td, .text th { border: 1px solid #dfe3e7; padding: 4px 8px; }
  .text pre { overflow-x: auto; background: #f3f4f6; padding: 8px; }
  .text blockquote { border-left: 4px solid #dfe3e7; margin: 0.5em 0; padding: 0.2em 1em; color: #555; }
  .btn { display: inline-block; padding: 6px 14px; border-radius: 4px; text-decoration: none;
    background: var(--j-btn-bg); color: var(--j-btn-color) !important; border: 1px solid var(--j-btn-bg); }
  .btn:hover { background: var(--j-btn-bg-hover); color: var(--j-btn-color-hover) !important; }
  .readmore { margin: 12px 0 0; }
  .more { text-align: center; margin: 20px 0 0; }
  .back { margin: 0 0 8px; }
  .item-page { background: #fff; color: #22262a; border: 1px solid #dfe3e7; border-radius: 4px; padding: 16px 20px; }
  .muted { font-size: 0.85rem; opacity: 0.85; margin-top: 16px; }
  .footer { background: var(--j-footer-bg); color: var(--j-footer-color); padding: 16px 24px; font-size: 0.9rem; }
  .footer a { color: var(--j-footer-color); }
  .footer .muted { margin-top: 4px; }
  @media (max-width: 600px) {
    .header, .main, .footer { padding-left: 14px; padding-right: 14px; }
    .search { margin-left: 0; width: 100%; }
    .page-title { font-size: 1.5rem; }
  }
`;

/** The card's visual editor: Home Assistant's own form (ha-form), shown with the card's defaults filled in, so a
 *  card written as just `type: custom:joomla-card` shows its header switch on, as the card does. */
const EDITOR_SCHEMA = [
  { name: "site", selector: { config_entry: { integration: "joomla" } } },
  {
    name: "access",
    selector: {
      select: {
        mode: "dropdown",
        options: [
          { value: "registered", label: "Public and Registered (as a signed-in member sees it)" },
          { value: "public", label: "Public only (as a visitor who is not signed in)" },
          { value: "all", label: "All access levels" },
        ],
      },
    },
  },
  { name: "per_page", selector: { number: { min: 1, max: 50, step: 1, mode: "box" } } },
  { name: "header", selector: { boolean: {} } },
];
const EDITOR_LABELS = {
  site: "Joomla site",
  access: "Which articles",
  per_page: "Articles before \"More articles\"",
  header: "Show the header (logo, tagline and menu)",
};
const EDITOR_HELP = {
  site: "Only needed with several Joomla sites: the first one otherwise.",
  header: "Off: the articles only.",
};
const EDITOR_DEFAULTS = { access: "registered", per_page: 10, header: true };

class JoomlaCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  async _update() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      // ha-form is Home Assistant's; it is loaded with the card editors, which loadCardHelpers can bring in.
      if (!customElements.get("ha-form") && window.loadCardHelpers) {
        const helpers = await window.loadCardHelpers();
        const entities = await helpers.createCardElement({ type: "entities", entities: [] });
        await entities.constructor.getConfigElement?.();
      }
      if (this._form) return;
      this._form = document.createElement("ha-form");
      this._form.schema = EDITOR_SCHEMA;
      this._form.computeLabel = (item) => EDITOR_LABELS[item.name] || item.name;
      this._form.computeHelper = (item) => EDITOR_HELP[item.name] || "";
      this._form.addEventListener("value-changed", (ev) => this._changed(ev));
      this.append(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { ...EDITOR_DEFAULTS, ...this._config };
  }

  _changed(ev) {
    ev.stopPropagation();
    const config = { ...this._config, ...ev.detail.value };
    if (!config.site) delete config.site;
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }
}

if (!customElements.get("joomla-card-editor")) customElements.define("joomla-card-editor", JoomlaCardEditor);

if (!customElements.get("joomla-card")) {
  customElements.define("joomla-card", JoomlaCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "joomla-card",
    name: "Joomla site",
    description: "The Joomla site as a visitor sees it: its header and menu, the articles as a blog, each with its page.",
    documentationURL: "https://github.com/jcassar/ha-joomla/blob/main/docs/dashboard.md",
  });
}
