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
 * the articles as a blog (featured ones on Home), each one's page with its full text, and the footer. A menu item
 * of the Category Carousel type (ha-tandoor's Joomla guide) shows its articles as a carousel, as on the site. The colours,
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

/** A slide's line: the first paragraph with words in it (a recipe's description), else the start of the text,
 *  at most 200 characters, cut at a word. */
const slideText = (html) => {
  const doc = new DOMParser().parseFromString(String(html || ""), "text/html");
  const words = (el) => (el.textContent || "").replace(/\s+/g, " ").trim();
  let text = [...doc.querySelectorAll("p")].map(words).find(Boolean) || words(doc.body);
  if (text.length > 200) text = `${text.slice(0, 200).replace(/\s+\S*$/, "")}…`;
  return text;
};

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

/** The layout styles an article keeps: columns (grid, flex), sizes, spacing, alignment, text and colours. Nothing
 *  that loads (url(), image-set), places outside the article (position, z-index, transform) or runs (expression). */
const STYLE_KEEP = new Set([
  "display", "grid-template-columns", "grid-template-rows", "grid-auto-rows", "grid-auto-columns", "grid-auto-flow",
  "grid-column", "grid-row", "grid-area", "grid-template-areas", "gap", "row-gap", "column-gap", "grid-gap",
  "grid-row-gap", "grid-column-gap", "flex", "flex-direction", "flex-wrap", "flex-flow", "flex-grow", "flex-shrink",
  "flex-basis", "justify-content", "justify-items", "justify-self", "align-items", "align-content", "align-self",
  "place-items", "place-content", "order", "columns", "column-count", "column-width", "width", "max-width",
  "min-width", "height", "max-height", "min-height", "padding", "padding-top", "padding-right", "padding-bottom",
  "padding-left", "margin", "margin-top", "margin-right", "margin-bottom", "margin-left", "text-align",
  "vertical-align", "float", "clear", "font-size", "font-weight", "font-style", "line-height", "text-decoration",
  "text-transform", "letter-spacing", "white-space", "color", "background-color", "border", "border-top",
  "border-right", "border-bottom", "border-left", "border-color", "border-style", "border-width", "border-radius",
  "border-collapse", "list-style-type", "box-sizing", "overflow", "overflow-x", "overflow-y",
]);
const DISPLAY_KEEP = new Set(["block", "inline", "inline-block", "flex", "inline-flex", "grid", "inline-grid",
  "table", "table-row", "table-cell", "list-item", "none"]);

/** An element's style, cleaned to the kept properties with plain values (numbers, units, keywords, colours,
 *  repeat()/minmax()/calc()/rgb()...): no url(), no escapes, no comments. "" when nothing is kept. */
function cleanStyle(style) {
  const out = [];
  for (const part of String(style || "").split(";")) {
    const i = part.indexOf(":");
    if (i < 0) continue;
    const name = part.slice(0, i).trim().toLowerCase();
    const value = part.slice(i + 1).trim().replace(/\s*!important$/i, "");
    if (!STYLE_KEEP.has(name) || !value || value.length > 200) continue;
    if (!/^[\w\s.,%#()/+*'"-]+$/.test(value) || /url|image|expression|attr|var|env|\\|\/\*/i.test(value)) continue;
    if (name === "display" && !DISPLAY_KEEP.has(value.toLowerCase())) continue;
    out.push(`${name}: ${value}`);
  }
  return out.join("; ");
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
      // Its layout style, cleaned (a picture's width and height are read from it below too).
      const style = cleanStyle(node.getAttribute("style"));
      if (style) el.setAttribute("style", style);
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
    // The carousel shown: for which menu item, its slide, and whether the visitor stopped it (as on the site).
    this._slides = { menu: null, index: 0, stopped: false, timer: null, hover: false };
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("keydown", (e) => this._key(e));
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
    this._turn();
  }

  disconnectedCallback() {
    window.removeEventListener("location-changed", this._onLocation);
    clearInterval(this._slides.timer);
    this._slides.timer = null;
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
    return (this._site?.menu || []).filter((m) => this._sees(m.access));
  }

  /** Whether the card's access level sees an item of this access level. */
  _sees(access) {
    const levels = ACCESS[this._config?.access || "registered"];
    return !levels || levels.includes(access);
  }

  /** Every menu's items the card's access level sees: a menu module's link may lead to any of them. */
  get _allMenuItems() {
    return Object.values(this._site?.menus || {}).flat().filter((m) => this._sees(m.access));
  }

  /** The menu item shown now: the one chosen, else the home page's (else the first that lists articles). */
  get _menuItem() {
    const menu = this._menu;
    return this._allMenuItems.find((m) => m.id === this._ui.menu) || menu.find((m) => m.id === this._ui.menu)
      || menu.find((m) => m.home) || menu.find((m) => ["featured", "category", "all"].includes(m.kind)) || null;
  }

  /** The site's modules in a position, as the page now shows them: for the card's access level, and on this page
   *  (the module's menu assignment). The main menu's own module is the header's menu, so not repeated. */
  _modules(...positions) {
    const page = this._menuItem?.id;
    const main = this._site?.main_menu;
    return (this._site?.modules || []).filter((m) => {
      if (!positions.includes(m.position) || !this._sees(m.access)) return false;
      if (m.kind === "menu" && m.position === "menu" && main && m.menutype === main) return false;
      if (m.pages === "only") return page != null && m.assigned.includes(page);
      if (m.pages === "except") return page == null || !m.assigned.includes(page);
      return true;
    });
  }

  /** One module, drawn as Cassiopeia's card style: its title (when shown) over what it shows. */
  _moduleHtml(m) {
    const s = this._site;
    let body = "";
    if (m.kind === "custom") {
      body = `<div class="text" data-module="${m.id}"></div>`;
    } else if (m.kind === "menu") {
      const items = (s.menus?.[m.menutype] || []).filter((i) => this._sees(i.access)
        && i.level >= m.start_level && (!m.end_level || i.level <= m.end_level));
      const current = this._menuItem?.id;
      body = items.length ? `<ul class="mod-menu">${items.map((i) => `<li class="level-${i.level - m.start_level + 1}">
        <a href="#" data-go="menu:${i.id}" class="${i.id === current ? "active" : ""}">${esc(i.title)}${i.kind === "link" ? " ↗" : ""}</a></li>`).join("")}</ul>` : "";
    } else if (m.kind === "login") {
      body = `<a class="btn" href="${esc(s.url)}/index.php?option=com_users&amp;view=login" target="_blank"
        rel="noopener noreferrer">Sign in on the site ↗</a>`;
    } else if (["latest", "popular", "news"].includes(m.kind)) {
      let list = this._articles.filter((a) => !m.categories.length || m.categories.includes(a.catid));
      if (m.featured === "only" || m.featured === "1") list = list.filter((a) => a.featured);
      if (m.featured === "hide" || m.featured === "0") list = list.filter((a) => !a.featured);
      if (m.kind === "popular") list = [...list].sort((a, b) => b.hits - a.hits);
      list = list.slice(0, m.count);
      body = list.length ? `<ul class="mod-list">${list.map((a) => `<li><a href="#" data-go="article:${a.id}">${esc(a.title)}</a></li>`).join("")}</ul>` : "";
    } else {
      body = `<a href="${esc(s.url)}/" target="_blank" rel="noopener noreferrer">Open on the site ↗</a>`;
    }
    if (!body) return "";
    return `<div class="module module-${esc(m.kind)}">
      ${m.show_title && m.title ? `<h3 class="module-title">${esc(m.title)}</h3>` : ""}
      <div class="module-body">${body}</div></div>`;
  }

  /** The modules of some positions, one after the other. */
  _position(...positions) {
    return this._modules(...positions).map((m) => this._moduleHtml(m)).join("");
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
      // Nothing featured for it: nothing, as on the site, whose modules fill the page; without them (the token may
      // not read the modules), the category of the same name (a "Home" item, a "Home" category). Never every article.
      if (this._site.modules?.length) return [];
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
    const to = e.target.closest("[data-slide-to]");
    if (to) {
      e.preventDefault();
      const n = this._slideCount();
      const i = this._slides.index;
      const go = to.dataset.slideTo;
      this._stopSlides();
      this._showSlide(go === "prev" ? (i - 1 + n) % n : go === "next" ? (i + 1) % n : Number(go));
      return;
    }
    if (e.target.closest(".carousel")) this._stopSlides();
    const el = e.target.closest("[data-go]");
    if (!el) return;
    e.preventDefault();
    const [what, id] = el.dataset.go.split(":");
    const n = Number(id) || null;
    if (what === "home") this._ui = { ...this._ui, menu: null, category: null, article: null, q: "", shown: this._config.per_page };
    else if (what === "category") this._ui = { ...this._ui, category: n, article: null, q: "", shown: this._config.per_page };
    else if (what === "menu") {
      const item = this._allMenuItems.find((m) => m.id === n);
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

  /** The arrow keys move the carousel when it has the focus, and stop it, as on the site. */
  _key(e) {
    if (!e.target.closest?.(".carousel") || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    const n = this._slideCount();
    this._stopSlides();
    this._showSlide((this._slides.index + (e.key === "ArrowLeft" ? n - 1 : 1)) % n);
  }

  _slideCount() {
    return this.shadowRoot.querySelectorAll(".carousel .slide").length || 1;
  }

  /** Shows one slide (and its dot), without drawing the card again. */
  _showSlide(i) {
    this._slides.index = i;
    this.shadowRoot.querySelectorAll(".carousel .slide").forEach((el, n) => el.classList.toggle("active", n === i));
    this.shadowRoot.querySelectorAll(".carousel .dots button").forEach((el, n) => {
      el.classList.toggle("active", n === i);
      if (n === i) el.setAttribute("aria-current", "true"); else el.removeAttribute("aria-current");
    });
  }

  _stopSlides() {
    this._slides.stopped = true;
    clearInterval(this._slides.timer);
    this._slides.timer = null;
  }

  /** The slides turn by themselves (paused under the mouse) until the visitor takes over. */
  _turn() {
    clearInterval(this._slides.timer);
    this._slides.timer = null;
    const el = this.shadowRoot.querySelector(".carousel");
    if (!el || this._slides.stopped || !this.isConnected || this._slideCount() < 2) return;
    el.addEventListener("mouseenter", () => { this._slides.hover = true; });
    el.addEventListener("mouseleave", () => { this._slides.hover = false; });
    this._slides.hover = false;
    this._slides.timer = setInterval(() => {
      if (!this._slides.hover && !document.hidden) this._showSlide((this._slides.index + 1) % this._slideCount());
    }, (Number(el.dataset.seconds) || 10) * 1000);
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
        ${this._layout(article ? this._page(article) : this._blog())}
        <footer class="footer">${this._position("footer")}<div>Copyright © ${new Date().getFullYear()} ${esc(s.title)}.</div>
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
    // The custom modules' text: cleaned nodes too.
    for (const el of root.querySelectorAll("[data-module]")) {
      const m = (s?.modules || []).find((x) => x.id === Number(el.dataset.module));
      if (m) el.append(cleanHtml(m.html, s.url));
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
    for (const img of root.querySelectorAll(".carousel .slide img")) {
      img.addEventListener("error", () => {
        const none = document.createElement("div");
        none.className = "no-picture";
        img.replaceWith(none);
      }, { once: true });
    }
    this._turn();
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

  /** The template's layout: the top positions across, then the left sidebar, the content (between main-top and
   *  main-bottom) and the right sidebar as three columns (one on a narrow card), then the bottom positions. */
  _layout(content) {
    const top = this._position("banner", "top-a", "top-b", "below-top", "menu", "search");
    const left = this._position("sidebar-left");
    const right = this._position("sidebar-right");
    const known = new Set(["banner", "top-a", "top-b", "below-top", "menu", "search", "sidebar-left", "sidebar-right",
      "main-top", "main-bottom", "bottom-a", "bottom-b", "footer", "breadcrumbs"]);
    const other = [...new Set((this._site.modules || []).map((m) => m.position).filter((p) => !known.has(p)))];
    const bottom = this._position("bottom-a", "bottom-b", ...other);
    const cls = `${left ? " has-left" : ""}${right ? " has-right" : ""}`;
    return `${top ? `<div class="positions top">${top}</div>` : ""}
      <div class="columns${cls}">
        ${left ? `<aside class="sidebar sidebar-left">${left}</aside>` : ""}
        <main class="main">${this._position("main-top")}${content}${this._position("main-bottom")}</main>
        ${right ? `<aside class="sidebar sidebar-right">${right}</aside>` : ""}
      </div>
      ${bottom ? `<div class="positions bottom">${bottom}</div>` : ""}`;
  }

  /** A Category Carousel menu item: one slide per article (its intro picture, its title and the start of its text,
   *  each opening the article), as many and in the order the menu item says, as carousel.php draws it. */
  _carousel(item) {
    const c = item.carousel;
    if (this._slides.menu !== item.id) this._slides = { ...this._slides, menu: item.id, index: 0, stopped: false };
    let list = [...this._list()];
    const by = {
      rdate: (a, b) => String(b.published || "").localeCompare(String(a.published || "")),
      date: (a, b) => String(a.published || "").localeCompare(String(b.published || "")),
      alpha: (a, b) => a.title.localeCompare(b.title),
    }[c.order];
    if (by) list.sort(by);
    if (c.order === "random") {
      this._shuffle ??= new Map();
      const key = (a) => (this._shuffle.has(a.id) ? 0 : this._shuffle.set(a.id, Math.random()), this._shuffle.get(a.id));
      list.sort((a, b) => key(a) - key(b));
    }
    list = list.slice(0, c.slides);
    const heading = `<h1 class="page-title">${esc(item.title)}</h1>`;
    if (!list.length) return `${heading}<div class="note">No articles here yet.</div>`;
    if (this._slides.index >= list.length) this._slides.index = 0;
    const at = this._slides.index;
    const slides = list.map((a, i) => {
      const pic = a.image_intro
        ? `<img src="${esc(a.image_intro.src)}" alt="${esc(a.image_intro.alt || a.title)}" loading="lazy" referrerpolicy="no-referrer">`
        : `<div class="no-picture"></div>`;
      const text = slideText(a.intro);
      return `<div class="slide${i === at ? " active" : ""}">
        <a href="#" data-go="article:${a.id}" tabindex="-1">${pic}</a>
        <div class="caption"><h2><a href="#" data-go="article:${a.id}">${esc(a.title)}</a></h2>
          ${text ? `<p>${esc(text)}</p>` : ""}</div></div>`;
    }).join("");
    const more = list.length > 1;
    const dots = more ? `<div class="dots">${list.map((a, i) => `<button type="button" data-slide-to="${i}"
      class="${i === at ? "active" : ""}" ${i === at ? 'aria-current="true"' : ""} aria-label="${esc(a.title)}"></button>`).join("")}</div>` : "";
    const arrows = more ? `<button type="button" class="prev" data-slide-to="prev" aria-label="Previous">‹</button>
      <button type="button" class="next" data-slide-to="next" aria-label="Next">›</button>` : "";
    return `${heading}<div class="carousel" tabindex="0" role="region" aria-roledescription="carousel"
      aria-label="${esc(item.title)}" data-seconds="${esc(c.seconds)}">${slides}${arrows}${dots}</div>`;
  }

  _blog() {
    const carousel = this._menuItem;
    if (carousel?.carousel && carousel.kind === "category" && !this._ui.q && !this._ui.category) {
      return this._carousel(carousel);
    }
    const all = this._list();
    const list = all.slice(0, this._ui.shown);
    const cat = this._ui.category ? (this._site.categories || []).find((c) => c.id === this._ui.category) : null;
    const heading = this._ui.q ? `Search: ${this._ui.q}` : cat ? cat.title : this._menuItem?.title || "Home";
    if (!list.length) {
      const filled = !this._ui.q && this._modules("main-top", "main-bottom").length;
      return `<h1 class="page-title">${esc(heading)}</h1>${filled ? "" : `<div class="note">${this._ui.q ? "No article matches." : "No articles here yet."}</div>`}`;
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
  ha-card { container-type: inline-size; }
  .columns { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; padding: 16px 24px 24px; }
  .columns.has-left { grid-template-columns: minmax(170px, 1fr) minmax(0, 3fr); }
  .columns.has-right { grid-template-columns: minmax(0, 3fr) minmax(170px, 1fr); }
  .columns.has-left.has-right { grid-template-columns: minmax(160px, 1fr) minmax(0, 2.6fr) minmax(160px, 1fr); }
  .main { min-width: 0; }
  .positions { padding: 16px 24px 0; }
  .positions.bottom { padding: 0 24px 16px; }
  .carousel { position: relative; outline: none; }
  .carousel:focus-visible { box-shadow: 0 0 0 2px var(--j-link); border-radius: 0.5rem; }
  .carousel .slide { display: none; position: relative; }
  .carousel .slide.active { display: block; animation: slide-in 0.6s ease; }
  @keyframes slide-in { from { opacity: 0.3; } to { opacity: 1; } }
  .carousel .slide img, .carousel .no-picture { display: block; width: 100%; height: 28rem; object-fit: cover;
    border-radius: 0.5rem; }
  .carousel .no-picture { background: #5a6a7a; }
  .carousel .caption { position: absolute; left: 8%; right: 8%; bottom: 2.5rem; padding: 0.75rem 1.25rem;
    border-radius: 0.5rem; background: rgba(0, 0, 0, 0.55); color: #fff; }
  .carousel .caption h2 { font-size: 1.5rem; margin: 0 0 0.25rem; }
  .carousel .caption a { color: #fff; text-decoration: none; }
  .carousel .caption p { margin: 0; font-size: 1rem; }
  .carousel .prev, .carousel .next { position: absolute; top: 0; bottom: 0; width: 15%; border: 0; padding: 0;
    background: none; color: #fff; font-size: 3rem; line-height: 1; cursor: pointer; opacity: 0.6;
    text-shadow: 0 1px 4px rgba(0, 0, 0, 0.7); }
  .carousel .prev:hover, .carousel .next:hover { opacity: 1; }
  .carousel .prev { left: 0; }
  .carousel .next { right: 0; }
  .carousel .dots { position: absolute; left: 15%; right: 15%; bottom: 0.5rem; display: flex; justify-content: center;
    gap: 6px; }
  .carousel .dots button { width: 30px; height: 4px; padding: 0; border: 0; background: #fff; opacity: 0.5;
    cursor: pointer; }
  .carousel .dots button.active { opacity: 1; }
  @container (max-width: 600px) {
    .carousel .slide img, .carousel .no-picture { height: 16rem; }
    .carousel .caption p { display: none; }
  }
  .module { border: 1px solid #dfe3e7; border-radius: 4px; background: var(--j-bg); margin-bottom: 16px; }
  .main > .module { margin-top: 16px; }
  .module-title { margin: 0; padding: 10px 14px; font-size: 1.1rem; border-bottom: 1px solid #dfe3e7;
    background: rgba(0, 0, 0, 0.03); }
  .module-body { padding: 12px 14px; overflow-wrap: anywhere; }
  .module-body ul { list-style: none; margin: 0; padding: 0; }
  .module-body li { padding: 4px 0; }
  .mod-menu .level-2 { padding-left: 14px; } .mod-menu .level-3 { padding-left: 28px; }
  .mod-menu a.active { font-weight: 600; }
  .footer .module { background: transparent; border-color: rgba(255, 255, 255, 0.3); }
  @container (max-width: 760px) {
    .columns, .columns.has-left, .columns.has-right, .columns.has-left.has-right {
      grid-template-columns: minmax(0, 1fr); padding: 12px 16px 16px; }
    .columns .main { order: -1; }
    .positions { padding: 12px 16px 0; }
  }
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
    preview: true,
    documentationURL: "https://github.com/jcassar/ha-joomla/blob/main/docs/dashboard.md",
  });
}
